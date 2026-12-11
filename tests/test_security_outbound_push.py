"""Web Push endpoints chosen by media members must not reach LAN hosts or leak delivery details."""

import base64
import socket

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from core import member_notifications as members
from core import notifications, web_push
from core.auth import RateLimiter
from core.crypto import SecretStore
from core.media_users import MediaUsers
from core.settings import Settings

ALICE = ("jellyfin", "srv", "alice")
PUBLIC = "93.184.216.34"


def _keys():
    key = ec.generate_private_key(ec.SECP256R1())
    public = key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    b64 = (
        lambda data: base64.urlsafe_b64encode(data).rstrip(b"=").decode()
    )  # noqa: E731
    return {"p256dh": b64(public), "auth": b64(b"0123456789abcdef")}


@pytest.fixture
def dns(tmp_path, monkeypatch):
    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "d",
        media_dir=tmp_path / "m",
        install_dir=tmp_path / "a",
    )
    store = SecretStore(cfg=cfg)
    for module in (web_push, notifications, members):
        monkeypatch.setattr(module, "secret_store", store)
    monkeypatch.setattr(web_push, "settings", cfg)
    monkeypatch.setattr(notifications, "settings", cfg)
    users = MediaUsers(cfg.config_dir)
    users.grant(*ALICE)
    monkeypatch.setattr(members, "_media_users", lambda: users)
    table = {"push.example": [PUBLIC]}

    def resolve(host, port):
        if host not in table:
            raise socket.gaierror("no such host")
        return table[host]

    monkeypatch.setattr(web_push, "_resolve", resolve)
    return table


@pytest.mark.parametrize(
    "address",
    [
        "10.0.0.5",
        "192.168.1.10",
        "172.16.0.1",
        "127.0.0.1",
        "169.254.169.254",
        "100.64.0.1",
        "0.0.0.0",
        "224.0.0.1",
        "240.0.0.1",
        "::1",
        "fe80::1",
        "fc00::1",
        "::ffff:192.168.1.10",
        "::ffff:127.0.0.1",
        "64:ff9b::a00:1",
        "2002:c0a8:0101::1",
        "ff02::1",
        "::",
    ],
)
def test_rejects_non_public_addresses(dns, address):
    dns["push.example"] = [address]
    with pytest.raises(ValueError, match="public https"):
        web_push.check_endpoint("https://push.example/a")


def test_rejects_when_any_address_is_private(dns):
    dns["push.example"] = [PUBLIC, "10.0.0.5"]
    with pytest.raises(ValueError):
        web_push.check_endpoint("https://push.example/a")


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://push.example:8080/a",
        "https://user:pw@push.example/a",
        "https://unknown.example/a",
        "http://push.example/a",
    ],
)
def test_rejects_odd_ports_credentials_and_unresolvable(dns, endpoint):
    with pytest.raises(ValueError):
        web_push.check_endpoint(endpoint)


def test_accepts_public_push_service(dns):
    web_push.check_endpoint("https://push.example/a")
    web_push.check_endpoint("https://push.example:443/a")


def test_subscribe_rejects_lan_endpoint(dns):
    dns["push.example"] = ["192.168.1.1"]
    with pytest.raises(ValueError):
        web_push.subscribe(
            {"endpoint": "https://push.example/a", "keys": _keys()},
            "Phone",
            owner=ALICE,
        )
    assert web_push.list_subscriptions(ALICE) == []


def test_send_rechecks_dns_and_member_sees_generic_error(dns, monkeypatch):
    web_push.subscribe(
        {"endpoint": "https://push.example/a", "keys": _keys()}, "Phone", owner=ALICE
    )
    posted = []
    monkeypatch.setattr(web_push.requests, "post", lambda url, **_: posted.append(url))
    dns["push.example"] = ["10.0.0.7"]  # rebinding after subscribing

    with pytest.raises(ValueError) as caught:
        members.send_test(ALICE, "webpush")
    assert str(caught.value) == "Push delivery failed."
    assert posted == []


def test_member_sees_no_http_status(dns, monkeypatch):
    web_push.subscribe(
        {"endpoint": "https://push.example/a", "keys": _keys()}, "Phone", owner=ALICE
    )

    class Response:
        status_code = 502

    monkeypatch.setattr(web_push.requests, "post", lambda url, **_: Response())
    with pytest.raises(ValueError) as caught:
        members.send_test(ALICE, "webpush")
    assert (
        "502" not in str(caught.value) and str(caught.value) == "Push delivery failed."
    )


def test_member_test_sends_are_rate_limited(monkeypatch):
    from api.app import app
    from api.routers import member_notifications as router
    from core.auth import auth_manager

    monkeypatch.setattr(
        auth_manager, "setup_required", lambda: False
    )  # past first-run setup
    monkeypatch.setattr(router, "_member", lambda request: ALICE)
    monkeypatch.setattr(
        router, "_test_limiter", RateLimiter(window_seconds=600, max_attempts=5)
    )
    monkeypatch.setattr(router.members, "send_test", lambda owner, channel: None)
    client = TestClient(app)
    codes = [
        client.post(
            "/api/me/notifications/test", json={"channel": "webpush"}
        ).status_code
        for _ in range(6)
    ]
    assert codes == [200] * 5 + [429]
