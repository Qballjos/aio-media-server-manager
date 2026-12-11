import base64
import json
import struct

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from core import web_push
from core.crypto import SecretStore
from core.settings import Settings


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _browser():
    key = ec.generate_private_key(ec.SECP256R1())
    public = key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return key, _b64(public), _b64(b"0123456789abcdef")


@pytest.fixture
def push(tmp_path, monkeypatch):
    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "d",
        media_dir=tmp_path / "m",
        install_dir=tmp_path / "a",
    )
    monkeypatch.setattr(web_push, "settings", cfg)
    monkeypatch.setattr(web_push, "secret_store", SecretStore(cfg=cfg))
    monkeypatch.setattr(
        web_push, "_resolve", lambda host, port: ["93.184.216.34"]
    )  # no real DNS
    return web_push


def test_encrypt_round_trip():
    ua_key, p256dh, auth = _browser()
    body = web_push.encrypt(b'{"title":"hi"}', p256dh, auth)

    # Decrypt as the browser would (RFC 8291 / RFC 8188).
    salt, (rs, idlen) = body[:16], struct.unpack("!IB", body[16:21])
    as_public, ciphertext = body[21 : 21 + idlen], body[21 + idlen :]
    assert rs == 4096
    shared = ua_key.exchange(
        ec.ECDH(),
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_public),
    )
    ua_public = web_push._b64url_decode(p256dh)
    ikm = web_push._hkdf(
        b"0123456789abcdef", shared, b"WebPush: info\x00" + ua_public + as_public, 32
    )
    cek = web_push._hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = web_push._hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    assert AESGCM(cek).decrypt(nonce, ciphertext, None) == b'{"title":"hi"}\x02'


def test_store_list_and_remove_on_410(push, monkeypatch):
    _, p256dh, auth = _browser()
    push.subscribe(
        {
            "endpoint": "https://push.example/a",
            "keys": {"p256dh": p256dh, "auth": auth},
        },
        "Phone",
    )
    push.subscribe(
        {
            "endpoint": "https://push.example/b",
            "keys": {"p256dh": p256dh, "auth": auth},
        },
        "Laptop",
    )
    rows = push.list_subscriptions()
    assert [r["label"] for r in rows] == ["Phone", "Laptop"]
    assert "endpoint" not in rows[0] and "p256dh" not in rows[0]
    assert len(push.public_key()) == 87

    statuses = {"https://push.example/a": 201, "https://push.example/b": 410}
    sent = []

    class Response:
        def __init__(self, code):
            self.status_code = code

    def fake_post(url, data, headers, **_):
        assert headers["Authorization"].startswith("vapid t=")
        sent.append(url)
        return Response(statuses[url])

    monkeypatch.setattr(push.requests, "post", fake_post)
    push.send_all("Subject", "Body")  # partial success is silent
    assert [r["label"] for r in push.list_subscriptions()] == ["Phone"]

    statuses["https://push.example/a"] = 404
    with pytest.raises(RuntimeError):
        push.send_all("Subject", "Body")
    assert push.list_subscriptions() == []
    with pytest.raises(RuntimeError):
        push.send_all("Subject", "Body")
    assert (
        json.loads((push.settings.config_dir / push.SUBSCRIPTIONS_NAME).read_text())
        == []
    )


def test_rejects_bad_subscription(push):
    with pytest.raises(ValueError):
        push.subscribe(
            {"endpoint": "http://push.example/a", "keys": {"p256dh": "x", "auth": "y"}},
            "",
        )
