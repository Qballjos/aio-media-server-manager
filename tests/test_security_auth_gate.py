"""First-run hardening: setup token, pre-setup gate, wizard auth, browser session and headers."""

from __future__ import annotations

import hashlib
import base64
import re
import stat
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from api.app import create_app, inline_script_hashes
from core import two_factor
from core.auth import auth_manager
from core.settings import Settings
from tests.conftest import ADMIN_PASSWORD, create_admin_session

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def isolated_auth(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    store = Settings(config_dir=tmp_path / "config")
    store.config_dir.mkdir(parents=True)
    monkeypatch.setattr(auth_manager, "_settings", store)
    monkeypatch.delenv("AMM_SETUP_TOKEN", raising=False)
    for limiter in (
        auth_manager._rate,
        auth_manager._factor_rate,
        auth_manager._setup_rate,
    ):
        limiter._hits.clear()
    yield store
    for limiter in (
        auth_manager._rate,
        auth_manager._factor_rate,
        auth_manager._setup_rate,
    ):
        limiter._hits.clear()


def _setup_body(token: str) -> dict:
    return {
        "username": "admin",
        "email": "admin@example.com",
        "password": ADMIN_PASSWORD,
        "setup_token": token,
    }


def test_setup_token_is_private_single_use_and_required(isolated_auth):
    client = TestClient(create_app())
    token = auth_manager.ensure_setup_token()
    path = isolated_auth.config_dir / ".setup_token"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert (
        auth_manager.ensure_setup_token() == token
    )  # stable across restarts until used

    assert client.post("/api/auth/setup", json=_setup_body("")).status_code == 403
    assert (
        client.post("/api/auth/setup", json=_setup_body(token + "x")).status_code == 403
    )
    ok = client.post("/api/auth/setup", json=_setup_body(token))
    assert ok.status_code == 200
    assert "access_token" not in ok.json()
    assert not path.exists()
    assert client.post("/api/auth/setup", json=_setup_body(token)).status_code == 409


def test_setup_token_attempts_are_rate_limited(monkeypatch):
    monkeypatch.setenv("AMM_SETUP_TOKEN", "preseeded-token")
    client = TestClient(create_app())
    for _ in range(10):
        assert (
            client.post("/api/auth/setup", json=_setup_body("guess")).status_code == 403
        )
    assert (
        client.post("/api/auth/setup", json=_setup_body("preseeded-token")).status_code
        == 429
    )


def test_env_preseeds_the_setup_token(monkeypatch):
    monkeypatch.setenv("AMM_SETUP_TOKEN", "preseeded-token")
    client = TestClient(create_app())
    assert (
        client.post("/api/auth/setup", json=_setup_body("preseeded-token")).status_code
        == 200
    )


def test_every_api_route_waits_for_the_first_admin():
    client = TestClient(create_app())
    assert client.get("/api/auth/status").json()["setup_required"] is True
    assert client.get("/api/branding").status_code == 200
    assert client.get("/health").status_code == 200
    for method, path in [
        ("GET", "/api/settings"),
        ("GET", "/api/logs"),
        ("GET", "/api/wizard/status"),
        ("POST", "/api/wizard/step/3"),
        ("POST", "/api/wizard/execute"),
        ("GET", "/api/catalog"),
        ("POST", "/api/auth/login"),
        ("GET", "/api/system/info"),
        ("GET", "/api/homepage/status"),
    ]:
        assert client.request(method, path).status_code == 403, path
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(
            "/api/logs/ws", headers={"Origin": "http://testserver"}
        ) as ws:
            ws.receive_json()

    create_admin_session(client)
    assert client.get("/api/catalog").status_code == 200


def test_wizard_requires_an_admin_session_and_cannot_move_the_config_dir(
    isolated_auth, monkeypatch
):
    from api.routers import wizard as wizard_router
    from core.wizard import WizardEngine

    engine = WizardEngine(
        state_file=isolated_auth.config_dir / "wizard_state.json", cfg=isolated_auth
    )
    monkeypatch.setattr(wizard_router, "wizard_engine", engine)
    client = TestClient(create_app())
    headers = create_admin_session(client)
    anonymous = TestClient(create_app())
    assert anonymous.get("/api/wizard/status").status_code == 401
    assert (
        anonymous.post("/api/wizard/step/3", json={"config_dir": "/tmp/x"}).status_code
        == 401
    )

    assert (
        client.post(
            "/api/wizard/step/3", json={"config_dir": "/tmp/x"}, headers=headers
        ).status_code
        == 200
    )
    engine.apply_initial_settings()
    assert isolated_auth.config_dir != Path("/tmp/x")
    assert client.get("/api/wizard/step/3").json()["config_dir"] == str(
        isolated_auth.config_dir
    )

    outside = isolated_auth.config_dir.parent / "elsewhere.ovpn"
    outside.write_text("remote example 1194\n")
    rejected = client.post(
        "/api/wizard/step/6",
        headers=headers,
        json={"vpn_provider": "custom", "vpn_config_path": str(outside)},
    )
    assert rejected.status_code == 422


def test_browser_session_is_cookie_only():
    client = TestClient(create_app())
    create_admin_session(client)
    status = client.get("/api/auth/status").json()
    assert status["authenticated"] is True and "csrf_token" not in status
    login = client.post(
        "/api/auth/login", json={"username": "admin", "password": ADMIN_PASSWORD}
    )
    assert "access_token" not in login.json() and login.json()["csrf_token"]
    assert (
        "HttpOnly"
        in [
            c
            for c in login.headers.get_list("set-cookie")
            if c.startswith("amm_access=")
        ][0]
    )


def test_no_cors_grant_for_other_origins():
    client = TestClient(create_app())
    res = client.get("/api/auth/status", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in res.headers
    assert "access-control-allow-credentials" not in res.headers


def test_cookies_are_secure_over_https():
    client = TestClient(create_app(), base_url="https://testserver")
    res = client.post(
        "/api/auth/setup", json=_setup_body(auth_manager.ensure_setup_token())
    )
    cookies = res.headers.get_list("set-cookie")
    assert cookies and all("Secure" in cookie for cookie in cookies)


def test_logs_websocket_checks_origin_and_ignores_query_tokens():
    client = TestClient(create_app())
    create_admin_session(client)
    with client.websocket_connect(
        "/api/logs/ws", headers={"Origin": "http://testserver"}
    ):
        pass
    for headers in ({"Origin": "https://evil.example"}, {}):
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/api/logs/ws", headers=headers) as ws:
                ws.receive_json()
    token = client.cookies.get("amm_access")
    client.cookies.clear()
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(
            f"/api/logs/ws?token={token}", headers={"Origin": "http://testserver"}
        ) as ws:
            ws.receive_json()


def test_security_headers_and_csp_hash_match_index_html():
    client = TestClient(create_app())
    res = client.get("/health")
    assert res.headers["x-frame-options"] == "SAMEORIGIN"
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["referrer-policy"] == "same-origin"
    csp = res.headers["content-security-policy"]
    assert "frame-ancestors 'self'" in csp and "object-src 'none'" in csp
    for index in (
        ROOT / "frontend" / "index.html",
        ROOT / "frontend" / "dist" / "index.html",
    ):
        if not index.is_file():
            continue
        html = index.read_text(encoding="utf-8")
        body = re.search(r"<script>(.*?)</script>", html, re.S).group(1)
        digest = base64.b64encode(hashlib.sha256(body.encode()).digest()).decode()
        assert inline_script_hashes(html) == [f"'sha256-{digest}'"]
    served = ROOT / "frontend" / "dist" / "index.html"
    if not served.is_file():
        served = ROOT / "frontend" / "index.html"
    assert inline_script_hashes(served.read_text(encoding="utf-8"))[0] in csp
    # A header a route sets itself is kept.
    debug = client.get("/debug/not-a-token")
    assert debug.headers["x-frame-options"] == "SAMEORIGIN"


def test_api_docs_are_opt_in(monkeypatch):
    assert TestClient(create_app()).get("/openapi.json").status_code != 200
    monkeypatch.setenv("AMM_API_DOCS", "1")
    assert TestClient(create_app()).get("/openapi.json").status_code == 200


def test_unknown_username_still_costs_a_bcrypt_check(monkeypatch):
    auth_manager.create_admin("admin", ADMIN_PASSWORD)
    import bcrypt

    calls = []
    real = bcrypt.checkpw
    monkeypatch.setattr(bcrypt, "checkpw", lambda *args: calls.append(1) or real(*args))
    assert auth_manager.verify_password("nobody", ADMIN_PASSWORD) is False
    assert auth_manager.verify_password("admin", "wrong-password") is False
    assert auth_manager.verify_password("admin", ADMIN_PASSWORD) is True
    assert len(calls) == 3


def test_two_factor_lockout_is_per_client():
    auth_manager.create_admin("admin", ADMIN_PASSWORD)
    secret, enrollment = auth_manager.begin_two_factor()
    auth_manager.enable_two_factor(
        enrollment, two_factor.totp_code(secret, two_factor.current_counter())
    )
    for _ in range(10):
        assert auth_manager.verify_two_factor("000000", client="203.0.113.9") is False
    with pytest.raises(Exception) as locked:
        auth_manager.verify_two_factor("000000", client="203.0.113.9")
    assert getattr(locked.value, "status_code", None) == 429
    assert (
        auth_manager.verify_two_factor("000000", client="192.0.2.4") is False
    )  # not locked out


def test_operator_backup_recovery_still_reaches_the_backups_router(monkeypatch):
    client = TestClient(create_app())
    assert (
        client.get(
            "/api/backups", headers={"X-AIO-Recovery-Token": "x" * 40}
        ).status_code
        == 403
    )
    monkeypatch.setenv("AMM_BACKUP_RECOVERY_TOKEN", "r" * 40)
    assert (
        client.get(
            "/api/backups", headers={"X-AIO-Recovery-Token": "x" * 40}
        ).status_code
        == 401
    )
    assert (
        client.get(
            "/api/backups", headers={"X-AIO-Recovery-Token": "r" * 40}
        ).status_code
        == 200
    )
    assert (
        client.get(
            "/api/settings", headers={"X-AIO-Recovery-Token": "r" * 40}
        ).status_code
        == 403
    )
