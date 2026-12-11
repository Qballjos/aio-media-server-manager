"""
core/auth.py — Local admin authentication, JWT sessions, CSRF, rate limiting.
"""

from __future__ import annotations

import base64
import json
import hashlib
import logging
import re
import secrets
import time
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import bcrypt
import jwt
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException, Request, Response, status

from core import two_factor
from core.file_io import write_private_text
from core.media_users import MediaUsers
from core.settings import Settings, settings
from core.tv_devices import TvDevices
from core.homey_connections import HomeyConnections
from core.passkeys import MAX_PASSKEYS, PasskeyChallenges

logger = logging.getLogger(__name__)

_UNPROCESSABLE = getattr(status, "HTTP_422_UNPROCESSABLE_CONTENT", 422)

COOKIE_ACCESS = "amm_access"
COOKIE_CSRF = "amm_csrf"
CSRF_HEADER = "X-CSRF-Token"
JWT_ALGORITHM = "HS256"
JWT_TTL_SECONDS = 60 * 60 * 24 * 7  # 7 days
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_BYTES = 72
MAX_PERSON_NAME = 80
LOGIN_WINDOW_SECONDS = 15 * 60
LOGIN_MAX_ATTEMPTS = 10
FAILED_LOGIN_ALERT = 5
_SAFE_METHODS = {"GET", "HEAD", "OPTIONS", "TRACE"}
SETUP_TOKEN_ENV = "AMM_SETUP_TOKEN"


def normalize_email(value: str) -> str:
    email = (value or "").strip()
    local, separator, domain = email.partition("@")
    if (
        not local
        or not separator
        or "@" in domain
        or "." not in domain[1:-1]
        or any(char.isspace() for char in email)
    ):
        raise HTTPException(
            status_code=_UNPROCESSABLE,
            detail="A valid email address is required.",
        )
    return email.lower()


def normalize_person_name(value: str | None) -> str:
    """Collapse whitespace. An empty result clears the stored name."""
    name = " ".join(str(value or "").split())
    if len(name) > MAX_PERSON_NAME:
        raise HTTPException(
            status_code=_UNPROCESSABLE,
            detail="Name is too long.",
        )
    return name


@dataclass
class RateLimiter:
    window_seconds: int = LOGIN_WINDOW_SECONDS
    max_attempts: int = LOGIN_MAX_ATTEMPTS
    _hits: dict[str, list[float]] = field(default_factory=dict)

    def allow(self, key: str) -> bool:
        now = time.time()
        stamps = [
            ts for ts in self._hits.get(key, []) if now - ts < self.window_seconds
        ]
        if len(stamps) >= self.max_attempts:
            self._hits[key] = stamps
            return False
        stamps.append(now)
        self._hits[key] = stamps
        return True

    def remaining(self, key: str) -> int:
        now = time.time()
        stamps = [
            ts for ts in self._hits.get(key, []) if now - ts < self.window_seconds
        ]
        return max(0, self.max_attempts - len(stamps))


def _notify_security(subject: str, body: str, level: str = "problem") -> None:
    """Send off the request thread; notify() never raises but channels can be slow."""
    import threading

    from core.notifications import notify

    threading.Thread(
        target=notify, args=("security", subject, body, level), daemon=True
    ).start()


class AuthManager:
    """Filesystem-backed admin password and JWT/CSRF helpers."""

    def __init__(self, app_settings: Settings = settings) -> None:
        self._settings = app_settings
        self._rate = RateLimiter()
        self._factor_rate = RateLimiter()
        self._setup_rate = RateLimiter()
        self._failed_logins = RateLimiter(max_attempts=FAILED_LOGIN_ALERT)
        self._alerted: dict[str, float] = {}
        self.passkey_challenges = PasskeyChallenges()
        self.tv_devices = TvDevices(app_settings.config_dir)
        self.homey_connections = HomeyConnections(app_settings.config_dir)

    @property
    def _secret_path(self) -> Path:
        return self._settings.config_dir / ".jwt_secret"

    @property
    def _auth_path(self) -> Path:
        return self._settings.config_dir / "auth.json"

    @property
    def _setup_token_path(self) -> Path:
        return self._settings.config_dir / ".setup_token"

    def ensure_setup_token(self) -> str:
        """One-time token that authorizes creating the first admin. Empty once an admin exists."""
        if not self.setup_required():
            self._setup_token_path.unlink(missing_ok=True)
            return ""
        path = self._setup_token_path
        try:
            token = path.read_text(encoding="utf-8").strip()
        except OSError:
            token = ""
        if not token:
            token = os.environ.get(
                SETUP_TOKEN_ENV, ""
            ).strip() or secrets.token_urlsafe(24)
            write_private_text(path, token)
        return token

    def check_setup_token(self, supplied: str, client: str = "unknown") -> None:
        # Only wrong tokens count, so a valid setup is never locked out by earlier successes.
        if self._setup_rate.remaining(client) == 0:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many setup attempts. Try again later.",
            )
        expected = self.ensure_setup_token()
        if not expected or not secrets.compare_digest(
            supplied.strip().encode(), expected.encode()
        ):
            self._setup_rate.allow(client)
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid setup token. Find it in the manager log.",
            )

    def jwt_secret(self) -> str:
        path = self._secret_path
        if path.is_file():
            return path.read_text(encoding="utf-8").strip()
        path.parent.mkdir(parents=True, exist_ok=True)
        secret = secrets.token_urlsafe(48)
        path.write_text(secret, encoding="utf-8")
        try:
            path.chmod(0o600)
        except OSError:
            pass
        return secret

    def _read_auth(self) -> dict[str, Any]:
        path = self._auth_path
        if not path.is_file():
            return {}

        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            return value if isinstance(value, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _write_auth(self, payload: dict[str, Any]) -> None:
        path = self._auth_path
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=path.parent, delete=False
            ) as stream:
                temporary = Path(stream.name)
                json.dump(payload, stream, indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            temporary.replace(path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def setup_required(self) -> bool:
        return not bool(self._read_auth().get("password_hash"))

    def username(self) -> str:
        return str(self._read_auth().get("username") or "admin")

    def email(self) -> str:
        return str(self._read_auth().get("email") or "").strip()

    def first_name(self) -> str:
        return str(self._read_auth().get("first_name") or "").strip()

    def last_name(self) -> str:
        return str(self._read_auth().get("last_name") or "").strip()

    def create_admin(self, username: str, password: str, email: str = "") -> None:
        if not self.setup_required():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Admin account already exists.",
            )
        if self._auth_path.exists() or self._secret_path.exists():
            raise HTTPException(
                status_code=409,
                detail="Existing authentication state requires operator recovery.",
            )
        self._validate_password(password)
        hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt())
        payload = {
            "username": username.strip() or "admin",
            "password_hash": hashed.decode("utf-8"),
            "session_version": secrets.token_urlsafe(32),
        }
        if email:
            payload["email"] = email.strip().lower()
        self._write_auth(payload)
        self._setup_token_path.unlink(missing_ok=True)
        logger.info("Created local admin account '%s'.", username)

    def verify_password(self, username: str, password: str) -> bool:
        data = self._read_auth()
        stored_user = data.get("username") or "admin"
        stored_hash = data.get("password_hash")
        ok = False
        if stored_hash:
            # Always run bcrypt so an unknown username costs the same time as a wrong password.
            match = secrets.compare_digest(
                username.encode("utf-8"), str(stored_user).encode("utf-8")
            )
            try:
                ok = (
                    bcrypt.checkpw(
                        password.encode("utf-8"), stored_hash.encode("utf-8")
                    )
                    and match
                )
            except ValueError:
                ok = False
        if not ok and stored_hash:
            self._failed_logins.allow("admin")
        if not ok and stored_hash and self._failed_logins.remaining("admin") == 0:
            self._security_alert(
                "failed_logins",
                "Repeated failed sign-ins",
                f"{FAILED_LOGIN_ALERT} or more sign-ins failed within {LOGIN_WINDOW_SECONDS // 60} minutes.",
            )
        return ok

    def _security_alert(self, key: str, subject: str, body: str) -> None:
        """At most one alert per key per rate-limit window."""
        now = time.time()
        if now - self._alerted.get(key, 0.0) < LOGIN_WINDOW_SECONDS:
            return
        self._alerted = {
            k: ts for k, ts in self._alerted.items() if now - ts < LOGIN_WINDOW_SECONDS
        }
        self._alerted[key] = now
        _notify_security(subject, body)

    def two_factor_enabled(self) -> bool:
        return "two_factor" in self._read_auth()

    def _factor_cipher(self) -> Fernet:
        key = hashlib.sha256(b"amm:two-factor:" + self.jwt_secret().encode()).digest()
        return Fernet(base64.urlsafe_b64encode(key))

    def begin_two_factor(self) -> tuple[str, str]:
        if self.two_factor_enabled():
            raise HTTPException(
                status_code=409, detail="Two-factor authentication is already enabled."
            )
        secret = two_factor.new_secret()
        enrollment = self._factor_cipher().encrypt(
            f"{self._session_version()}:{secret}".encode()
        )
        return secret, enrollment.decode("ascii")

    def enable_two_factor(self, enrollment: str, code: str) -> list[str]:
        data = self._read_auth()
        if "two_factor" in data:
            raise HTTPException(
                status_code=409, detail="Two-factor authentication is already enabled."
            )
        cipher = self._factor_cipher()
        try:
            version, secret = (
                cipher.decrypt(enrollment.encode(), ttl=600).decode().split(":", 1)
            )
        except (InvalidToken, ValueError) as exc:
            raise HTTPException(
                status_code=400, detail="Setup expired. Start again."
            ) from exc
        if version != self._session_version():
            raise HTTPException(status_code=400, detail="Setup expired. Start again.")

        counter = two_factor.match_counter(secret, code.strip())
        if counter is None:
            raise HTTPException(status_code=400, detail="Invalid authenticator code.")
        codes = two_factor.recovery_codes()
        data["two_factor"] = {
            "secret": cipher.encrypt(secret.encode()).decode("ascii"),
            "last_counter": counter,
            "recovery": [two_factor.recovery_digest(item) for item in codes],
        }
        data["session_version"] = secrets.token_urlsafe(32)
        self._write_auth(data)
        _notify_security(
            "Two-factor authentication turned on",
            "Sign-in now requires an authenticator code.",
            "info",
        )
        return codes

    def verify_two_factor(
        self, code: str, *, disable: bool = False, client: str = "unknown"
    ) -> bool:
        data = self._read_auth()
        if "two_factor" not in data:
            return not disable

        # Per source address, so one client cannot lock the administrator out.
        if not self._factor_rate.allow(client):
            self._security_alert(
                f"factor_lockout:{client}",
                "Two-factor verification locked",
                "Too many verification codes were rejected. Codes are refused until the window passes.",
            )
            raise HTTPException(
                status_code=429,
                detail="Too many verification attempts. Try again later.",
            )

        factor = data["two_factor"]
        code = code.strip()
        digest = two_factor.recovery_digest(code)
        matched = next(
            (
                item
                for item in factor["recovery"]
                if secrets.compare_digest(item, digest)
            ),
            None,
        )
        if matched is not None:
            factor["recovery"].remove(matched)
        else:
            try:
                secret = (
                    self._factor_cipher()
                    .decrypt(factor["secret"].encode())
                    .decode("ascii")
                )
            except InvalidToken:
                return False
            counter = two_factor.match_counter(secret, code, factor["last_counter"])
            if counter is None:
                return False
            factor["last_counter"] = counter

        if disable:
            del data["two_factor"]
            data["session_version"] = secrets.token_urlsafe(32)
        self._write_auth(data)
        self._factor_rate._hits.pop(client, None)
        if disable:
            _notify_security(
                "Two-factor authentication turned off",
                "Sign-in no longer requires an authenticator code.",
            )
        return True

    @staticmethod
    def _stored_passkeys(data: dict[str, Any]) -> list[dict[str, Any]]:
        """Return the passkey list, migrating the earlier single-passkey record."""
        items = [
            item
            for item in data.get("passkeys") or []
            if isinstance(item, dict) and item.get("id")
        ]
        legacy = data.get("passkey")
        if (
            isinstance(legacy, dict)
            and legacy.get("id")
            and all(item["id"] != legacy["id"] for item in items)
        ):
            items.insert(0, {"name": "Passkey", "created": 0, **legacy})
        return items

    def passkeys(self) -> list[dict[str, Any]]:
        return self._stored_passkeys(self._read_auth())

    def _save_passkeys(self, data: dict[str, Any], items: list[dict[str, Any]]) -> None:
        data.pop("passkey", None)
        if items:
            data["passkeys"] = items
        else:
            data.pop("passkeys", None)
        self._write_auth(data)

    def add_passkey(self, credential: dict[str, Any]) -> bool:
        data = self._read_auth()
        items = self._stored_passkeys(data)
        if len(items) >= MAX_PASSKEYS or any(
            item["id"] == credential["id"] for item in items
        ):
            return False
        self._save_passkeys(data, [*items, {**credential, "created": int(time.time())}])
        _notify_security(
            "New passkey registered",
            "A passkey was added for the administrator account.",
            "info",
        )
        return True

    def remove_passkey(self, credential_id: str) -> bool:
        data = self._read_auth()
        items = self._stored_passkeys(data)
        remaining = [item for item in items if item["id"] != credential_id]
        if len(remaining) == len(items):
            return False
        self._save_passkeys(data, remaining)
        return True

    def update_passkey_sign_count(self, credential_id: str, sign_count: int) -> None:
        data = self._read_auth()
        items = self._stored_passkeys(data)
        for item in items:
            if item["id"] == credential_id:
                item["sign_count"] = sign_count
        self._save_passkeys(data, items)

    def passkey_session_version(self) -> str:
        return self._session_version()

    def issue_token(self, username: str) -> str:
        return self._issue_token(username, member=False)

    @property
    def media_users(self) -> MediaUsers:
        return MediaUsers(self._settings.config_dir)

    def issue_member_token(
        self,
        provider: str,
        server_id: str,
        account_id: str,
        *,
        library_token: str = "",
    ) -> str:
        """Issue a session after the caller verifies the media account."""
        version = self.media_users.version(provider, server_id, account_id)
        if not version:
            raise HTTPException(
                status_code=403, detail="Media account has no AIO access."
            )
        return self._issue_token(
            account_id,
            member=True,
            grant=[provider, server_id, version],
            library_token=library_token,
        )

    def _library_cipher(self) -> Fernet:
        key = hashlib.sha256(
            b"amm:media-library:" + self.jwt_secret().encode()
        ).digest()
        return Fernet(base64.urlsafe_b64encode(key))

    def member_library_token(self, request: Request) -> str:
        self.authenticate_member_request(request)
        session_id = request.state.manager_session_id
        session = self._settings.config_dir / ".sessions" / session_id
        try:
            encrypted = session.read_bytes()
            return (
                self._library_cipher().decrypt(encrypted, ttl=JWT_TTL_SECONDS).decode()
            )
        except (FileNotFoundError, InvalidToken, UnicodeError) as exc:
            raise HTTPException(
                409, "Sign in again to access your media library."
            ) from exc

    def _issue_token(
        self,
        username: str,
        *,
        member: bool,
        grant: list[str] | None = None,
        library_token: str = "",
    ) -> str:
        now = int(time.time())
        session_id = secrets.token_hex(32)
        sessions = self._settings.config_dir / ".sessions"
        sessions.mkdir(parents=True, exist_ok=True, mode=0o700)
        for path in sessions.iterdir():
            try:
                if path.is_file() and path.stat().st_mtime < now - JWT_TTL_SECONDS:
                    path.unlink(missing_ok=True)
            except OSError:
                pass
        session = sessions / session_id
        if library_token:
            encrypted = (
                self._library_cipher().encrypt(library_token.encode()).decode("ascii")
            )
            write_private_text(session, encrypted)
        else:
            session.touch(mode=0o600)
        payload = {
            "jti": session_id,
            "ver": self._session_version(),
            "sub": username,
            "role": "member" if member else "admin",
            "iat": now,
            "exp": now + JWT_TTL_SECONDS,
        }
        if grant is not None:
            payload["grant"] = grant
        return jwt.encode(payload, self.jwt_secret(), algorithm=JWT_ALGORITHM)

    def decode_token(self, token: str, *, member: bool = False) -> dict[str, Any]:
        try:
            if not self._secret_path.is_file():
                raise jwt.InvalidTokenError("No configured session secret")
            payload = jwt.decode(token, self.jwt_secret(), algorithms=[JWT_ALGORITHM])
            session_id = payload.get("jti", "")
            if not isinstance(session_id, str) or not re.fullmatch(
                r"[0-9a-f]{64}", session_id
            ):
                raise jwt.InvalidTokenError("Missing session")
            if (
                payload.get("ver") != self._session_version()
                or not (self._settings.config_dir / ".sessions" / session_id).is_file()
            ):
                raise jwt.InvalidTokenError("Session revoked")
            expected_role = "member" if member else "admin"
            if payload.get("role", "admin") != expected_role:
                raise HTTPException(
                    status_code=403, detail="This session cannot access this resource."
                )
            if member:
                provider, server_id, version = payload["grant"]
                if (
                    self.media_users.version(provider, server_id, payload["sub"])
                    != version
                ):
                    raise jwt.InvalidTokenError("Media account access revoked")
            return payload
        except jwt.PyJWTError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired session.",
            ) from exc

    def _session_version(self) -> str:
        data = self._read_auth()
        # Bind sessions to credentials as well as the epoch, including older auth files.
        return hashlib.sha256(
            json.dumps(
                [
                    data.get(key, "")
                    for key in ("username", "password_hash", "session_version")
                ]
            ).encode()
        ).hexdigest()

    def revoke_request_session(self, request: Request, *, member: bool = False) -> None:
        self._authenticate_request(request, member=member)
        header = request.headers.get("Authorization", "")
        token = (
            header[7:].strip()
            if header.startswith("Bearer ")
            else request.cookies.get(COOKIE_ACCESS, "")
        )
        payload = self.decode_token(token, member=member)
        (self._settings.config_dir / ".sessions" / payload["jti"]).unlink(
            missing_ok=True
        )

    def update_profile(
        self,
        current_username: str,
        *,
        username: str | None = None,
        email: str | None = None,
        first_name: str | None = None,
        last_name: str | None = None,
    ) -> dict[str, Any]:
        """Update non-password fields for an authenticated administrator."""
        data = self._read_auth()
        if data.get("username") != current_username:
            raise HTTPException(status_code=401, detail="Invalid session.")
        if username is not None:
            data["username"] = username.strip() or current_username
        if email is not None:
            data["email"] = normalize_email(email)
        if first_name is not None:
            data["first_name"] = normalize_person_name(first_name)
        if last_name is not None:
            data["last_name"] = normalize_person_name(last_name)
        self._write_auth(data)
        return {
            key: str(data.get(key) or "")
            for key in ("username", "email", "first_name", "last_name")
        }

    def update_account(
        self,
        current_username: str,
        *,
        current_password: str,
        email: str | None = None,
        new_username: str | None = None,
        new_password: str | None = None,
        first_name: str | None = None,
        last_name: str | None = None,
    ) -> dict[str, Any]:
        if not self.verify_password(current_username, current_password):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Current password is incorrect.",
            )
        data = self._read_auth()
        username = (new_username or current_username).strip() or current_username
        data["username"] = username
        if email is not None:
            data["email"] = normalize_email(email)
        if first_name is not None:
            data["first_name"] = normalize_person_name(first_name)
        if last_name is not None:
            data["last_name"] = normalize_person_name(last_name)
        if new_password:
            self._validate_password(new_password)
            hashed = bcrypt.hashpw(new_password.encode("utf-8"), bcrypt.gensalt())
            data["password_hash"] = hashed.decode("utf-8")
            data["session_version"] = secrets.token_urlsafe(32)
        self._write_auth(data)
        return {
            "username": username,
            "email": str(data.get("email") or ""),
            "first_name": str(data.get("first_name") or ""),
            "last_name": str(data.get("last_name") or ""),
        }

    def set_session_cookies(self, response: Response, token: str) -> str:
        csrf = secrets.token_urlsafe(32)
        secure = self._settings.secure_cookies
        response.set_cookie(
            COOKIE_ACCESS,
            token,
            httponly=True,
            samesite="lax",
            secure=secure,
            max_age=JWT_TTL_SECONDS,
            path="/",
        )
        response.set_cookie(
            COOKIE_CSRF,
            csrf,
            httponly=False,
            samesite="lax",
            secure=secure,
            max_age=JWT_TTL_SECONDS,
            path="/",
        )
        return csrf

    def clear_session_cookies(self, response: Response) -> None:
        response.delete_cookie(
            COOKIE_ACCESS,
            path="/",
            secure=self._settings.secure_cookies,
            httponly=True,
            samesite="lax",
        )
        response.delete_cookie(
            COOKIE_CSRF, path="/", secure=self._settings.secure_cookies, samesite="lax"
        )

    def check_login_rate(self, request: Request) -> None:
        key = request.client.host if request.client else "unknown"
        if not self._rate.allow(key):
            self._security_alert(
                f"lockout:{key}",
                "Sign-in locked",
                f"Too many sign-in attempts from {key}. Sign-in from this address is refused until the window passes.",
            )
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many login attempts. Try again later.",
            )

    def authenticate_request(self, request: Request) -> str:
        return self._authenticate_request(request, member=False)

    def authenticate_member_request(self, request: Request) -> str:
        return self._authenticate_request(request, member=True)

    def _authenticate_request(self, request: Request, *, member: bool) -> str:
        auth_header = request.headers.get("Authorization", "").strip()
        cookie_token = request.cookies.get(COOKIE_ACCESS)
        using_bearer = False
        token = None

        # Explicit Bearer wins so a refresh that still has the httponly session
        # cookie does not require a CSRF header the SPA no longer has in memory.
        if auth_header.startswith("Bearer "):
            token = auth_header[7:].strip()
            using_bearer = True
        elif cookie_token:
            token = cookie_token

        if not token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required.",
            )

        if not member and using_bearer and token.startswith("tv_"):
            return self.tv_devices.authenticate(request, token)
        if not member and using_bearer and token.startswith("homey_"):
            return self.homey_connections.authenticate(request, token)
        payload = self.decode_token(token, member=member)
        username = str(payload.get("sub") or "")
        if not username:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required.",
            )

        # Enforce CSRF only on ambient cookie authentication for mutating methods
        if not using_bearer and request.method.upper() not in _SAFE_METHODS:
            header = request.headers.get(CSRF_HEADER, "")
            cookie = request.cookies.get(COOKIE_CSRF, "")
            if not header or not cookie or not secrets.compare_digest(header, cookie):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="CSRF token missing or invalid.",
                )
        if member:
            provider, server_id, _ = payload["grant"]
            request.state.media_account = (provider, server_id, username)
        request.state.manager_session_id = payload["jti"]
        return username

    @staticmethod
    def _validate_password(password: str) -> None:
        if len(password) < MIN_PASSWORD_LENGTH:
            raise HTTPException(
                status_code=_UNPROCESSABLE,
                detail=f"Password must be at least {MIN_PASSWORD_LENGTH} characters.",
            )
        if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
            raise HTTPException(
                status_code=_UNPROCESSABLE,
                detail=f"Password must be at most {MAX_PASSWORD_BYTES} bytes (bcrypt limit).",
            )


auth_manager = AuthManager()
