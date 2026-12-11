"""Web Push: the manager's notifications delivered to browsers and the installed app.

The VAPID private key lives in the encrypted secret store; subscriptions live in
``config/webpush_subscriptions.json``. Messages are encrypted per RFC 8291 (aes128gcm) and
signed per RFC 8292 (VAPID) with ``cryptography``, then posted with ``requests``. Endpoint URLs
and subscription keys are never logged; logs use the short subscription id.

Each subscription may carry an ``owner`` (a media member's ``[provider, server_id, account_id]``).
Rows without one belong to the administrator. One browser endpoint can have a row per owner (admin
and a member signed in on the same browser); removing one owner's row leaves the others. Every read, removal and send is scoped to one owner,
so the manager's own alerts never reach a member's device and a member's never reach another's.
"""

from __future__ import annotations

import base64
import hashlib
import ipaddress
import json
import logging
import os
import socket
import struct
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import requests
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from core.crypto import secret_store
from core.settings import settings

logger = logging.getLogger(__name__)

SUBSCRIPTIONS_NAME = "webpush_subscriptions.json"
VAPID_SECRET = "webpush_vapid_private_key"
VAPID_SUBJECT = "https://github.com/Qballjos/aio-media-server-manager"
MAX_SUBSCRIPTIONS = 20  # per owner
MAX_TOTAL_SUBSCRIPTIONS = 1000
RECORD_SIZE = 4096
TTL_SECONDS = 24 * 3600
TIMEOUT_SECONDS = 10

_lock = threading.RLock()

Owner = tuple[str, str, str]


def _owner_of(row: dict[str, Any]) -> Owner | None:
    owner = row.get("owner")
    if isinstance(owner, (list, tuple)) and len(owner) == 3:
        return (str(owner[0]), str(owner[1]), str(owner[2]))
    return None


def _same_owner(row: dict[str, Any], owner: Owner | None) -> bool:
    return _owner_of(row) == (tuple(owner) if owner else None)


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def subscription_id(endpoint: str) -> str:
    """Short stable id for a subscription (the frontend computes the same SHA-256 prefix)."""
    return hashlib.sha256(endpoint.encode("utf-8")).hexdigest()[:12]


# --------------------------------------------------------------------------- VAPID keys


def _private_key() -> ec.EllipticCurvePrivateKey:
    with _lock:
        pem = secret_store.get_secret(VAPID_SECRET)
        if pem:
            try:
                key = serialization.load_pem_private_key(
                    pem.encode("ascii"), password=None
                )
                if isinstance(key, ec.EllipticCurvePrivateKey):
                    return key
            except ValueError:
                logger.warning(
                    "Stored Web Push key is unreadable; generating a new one"
                )
            # Subscriptions are bound to the old public key, so they no longer work.
            _save([])
        key = ec.generate_private_key(ec.SECP256R1())
        pem = key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode("ascii")
        secret_store.save_secret(VAPID_SECRET, pem)
        return key


def _raw_public(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )


def public_key() -> str:
    """VAPID application server key (base64url, uncompressed P-256 point)."""
    return _b64url(_raw_public(_private_key().public_key()))


def _vapid_header(endpoint: str, key: ec.EllipticCurvePrivateKey) -> str:
    parts = urlsplit(endpoint)
    header = _b64url(
        json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode()
    )
    claims = _b64url(
        json.dumps(
            {
                "aud": f"{parts.scheme}://{parts.netloc}",
                "exp": int(time.time()) + 12 * 3600,
                "sub": VAPID_SUBJECT,
            },
            separators=(",", ":"),
        ).encode()
    )
    signing_input = f"{header}.{claims}".encode("ascii")
    r, s = decode_dss_signature(key.sign(signing_input, ec.ECDSA(hashes.SHA256())))
    signature = _b64url(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
    return f"vapid t={header}.{claims}.{signature}, k={_b64url(_raw_public(key.public_key()))}"


# --------------------------------------------------------------------------- RFC 8291 encryption


def _hkdf(salt: bytes, ikm: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(
        ikm
    )


def encrypt(
    payload: bytes,
    p256dh: str,
    auth: str,
    *,
    salt: bytes | None = None,
    server_key: ec.EllipticCurvePrivateKey | None = None,
) -> bytes:
    """Encrypt one push message body (single aes128gcm record, RFC 8291)."""
    ua_public = _b64url_decode(p256dh)
    auth_secret = _b64url_decode(auth)
    server_key = server_key or ec.generate_private_key(ec.SECP256R1())
    salt = salt or os.urandom(16)
    as_public = _raw_public(server_key.public_key())
    ua_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public)
    shared = server_key.exchange(ec.ECDH(), ua_key)
    ikm = _hkdf(auth_secret, shared, b"WebPush: info\x00" + ua_public + as_public, 32)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    ciphertext = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)
    return (
        salt + struct.pack("!IB", RECORD_SIZE, len(as_public)) + as_public + ciphertext
    )


# --------------------------------------------------------------------------- endpoint checks

_NAT64 = ipaddress.ip_network("64:ff9b::/96")


def _resolve(host: str, port: int) -> list[str]:
    """Every address ``host`` resolves to (tests replace this; no real DNS there)."""
    return [
        info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    ]


def _is_public(address: str) -> bool:
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address = ipaddress.ip_address(
        address.split("%", 1)[0]
    )
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        elif ip.sixtofour:
            ip = ip.sixtofour
        elif ip in _NAT64:
            ip = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
    return ip.is_global and not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def check_endpoint(endpoint: str) -> None:
    """Allow only https push services on port 443 whose every address is public.

    Members choose the endpoint, so without this the manager would post to (and report on) LAN
    hosts. Checked when subscribing and again before each send; ``requests`` resolves the name
    once more when it connects, so a rebinding DNS server keeps a small window between the two.
    """
    parts = urlsplit(endpoint)
    try:
        port = parts.port or 443
    except ValueError:
        port = 0
    if (
        parts.scheme != "https"
        or not parts.hostname
        or port != 443
        or parts.username
        or parts.password
    ):
        raise ValueError("Push endpoint must be a public https URL")
    try:
        addresses = _resolve(parts.hostname, port)
    except (OSError, UnicodeError) as exc:
        raise ValueError("Push endpoint must be a public https URL") from exc
    if not addresses or not all(_is_public(address) for address in addresses):
        raise ValueError("Push endpoint must be a public https URL")


# --------------------------------------------------------------------------- subscriptions


def _path() -> Path:
    return Path(settings.config_dir) / SUBSCRIPTIONS_NAME


def _load() -> list[dict[str, Any]]:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    return [
        row
        for row in data
        if isinstance(row, dict)
        and row.get("endpoint")
        and row.get("p256dh")
        and row.get("auth")
    ]


def _save(rows: list[dict[str, Any]]) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(rows, handle)
    temporary.replace(path)


def subscribe(sub: dict, label: str, owner: Owner | None = None) -> None:
    """Store a browser PushSubscription (``{endpoint, keys: {p256dh, auth}}``) for ``owner`` (None: admin)."""
    endpoint = str((sub or {}).get("endpoint") or "")
    keys = (sub or {}).get("keys") or {}
    p256dh, auth = str(keys.get("p256dh") or ""), str(keys.get("auth") or "")
    parts = urlsplit(endpoint)
    if parts.scheme != "https" or not parts.netloc or len(endpoint) > 1024:
        raise ValueError("Push endpoint must be an https URL")
    try:
        ua_public, auth_secret = _b64url_decode(p256dh), _b64url_decode(auth)
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public)
    except (ValueError, TypeError) as exc:
        raise ValueError("Push subscription keys are invalid") from exc
    if len(auth_secret) != 16:
        raise ValueError("Push subscription keys are invalid")
    check_endpoint(endpoint)
    row = {
        "id": subscription_id(endpoint),
        "endpoint": endpoint,
        "p256dh": p256dh,
        "auth": auth,
        "label": (label or "").strip()[:80] or "Browser",
        "created": time.time(),
    }
    if owner:
        row["owner"] = list(owner)
    with _lock:
        rows = [
            r
            for r in _load()
            if not (r["endpoint"] == endpoint and _same_owner(r, owner))
        ]
        mine = [r for r in rows if _same_owner(r, owner)] + [row]
        others = [r for r in rows if not _same_owner(r, owner)]
        _save((others + mine[-MAX_SUBSCRIPTIONS:])[-MAX_TOTAL_SUBSCRIPTIONS:])


def unsubscribe(endpoint: str, owner: Owner | None = None) -> None:
    """Remove one of ``owner``'s subscriptions by endpoint URL (or by its short id)."""
    with _lock:
        rows = _load()
        kept = [
            r
            for r in rows
            if not (
                _same_owner(r, owner)
                and (r["endpoint"] == endpoint or r.get("id") == endpoint)
            )
        ]
        if len(kept) != len(rows):
            _save(kept)


def list_subscriptions(owner: Owner | None = None) -> list[dict]:
    return [
        {
            "id": r.get("id") or subscription_id(r["endpoint"]),
            "label": r.get("label") or "Browser",
            "created": r.get("created"),
            "service": urlsplit(r["endpoint"]).hostname or "",
        }
        for r in _load()
        if _same_owner(r, owner)
    ]


# --------------------------------------------------------------------------- sending


def _send_one(
    row: dict[str, Any], payload: bytes, urgency: str, key: ec.EllipticCurvePrivateKey
) -> int:
    check_endpoint(
        row["endpoint"]
    )  # DNS may have changed since the subscription was stored
    body = encrypt(payload, row["p256dh"], row["auth"])
    response = requests.post(
        row["endpoint"],
        data=body,
        headers={
            "Authorization": _vapid_header(row["endpoint"], key),
            "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream",
            "TTL": str(TTL_SECONDS),
            "Urgency": urgency,
        },
        timeout=TIMEOUT_SECONDS,
        allow_redirects=False,
    )
    return response.status_code


def send_all(
    subject: str,
    body: str,
    level: str = "info",
    *,
    owner: Owner | None = None,
    url: str | None = None,
    tag: str | None = None,
) -> None:
    """Push to every subscription of ``owner`` (None: the administrator's devices only).

    Raises RuntimeError when none exist or every send failed.
    """
    rows = [r for r in _load() if _same_owner(r, owner)]
    if not rows:
        raise RuntimeError("No devices are subscribed to Web Push")
    key = _private_key()
    message = {
        "title": (subject or "")[:120],
        "body": (body or "")[:1500],
        "level": level,
        "tag": tag or f"amm-{level}",
    }
    if url:
        message["url"] = url[:500]
    payload = json.dumps(message).encode("utf-8")
    urgency = "high" if level == "problem" else "normal"
    sent, gone, errors = 0, [], []
    for row in rows:
        sid = row.get("id") or subscription_id(row["endpoint"])
        try:
            status = _send_one(row, payload, urgency, key)
        except ValueError as exc:
            logger.warning("Web Push to %s skipped: %s", sid, exc)
            errors.append("endpoint not allowed")
            continue
        except requests.RequestException as exc:
            logger.warning("Web Push to %s failed: %s", sid, type(exc).__name__)
            errors.append("network error")
            continue
        if 200 <= status < 300:
            sent += 1
        elif status in (404, 410):
            logger.info("Web Push subscription %s expired; removing it", sid)
            gone.append(row["endpoint"])
            errors.append("subscription expired")
        else:
            logger.warning("Web Push to %s returned HTTP %s", sid, status)
            errors.append(f"HTTP {status}")
    if gone:
        with _lock:
            # An expired endpoint is gone for every owner that shares it (admin and member in one browser).
            _save([r for r in _load() if r["endpoint"] not in gone])
    if not sent:
        raise RuntimeError(
            f"Web Push failed for every device ({', '.join(sorted(set(errors)))})"
        )


def send_test(owner: Owner | None = None) -> None:
    send_all(
        "Test notification",
        "Web Push from AIO Media Server Manager is working.",
        "info",
        owner=owner,
    )
