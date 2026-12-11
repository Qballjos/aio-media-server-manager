import base64

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from core import member_notifications as members
from core import notifications, web_push
from core.crypto import SecretStore
from core.media_users import MediaUsers
from core.settings import Settings

ALICE = ("jellyfin", "srv", "alice")
BOB = ("jellyfin", "srv", "bob")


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
def env(tmp_path, monkeypatch):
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
    monkeypatch.setattr(
        web_push, "_resolve", lambda host, port: ["93.184.216.34"]
    )  # no real DNS
    monkeypatch.setattr(notifications, "settings", cfg)
    users = MediaUsers(cfg.config_dir)
    for owner in (ALICE, BOB):
        users.grant(*owner)
    monkeypatch.setattr(members, "_media_users", lambda: users)
    sent = []

    class Response:
        status_code = 201

    monkeypatch.setattr(
        web_push.requests, "post", lambda url, **_: sent.append(url) or Response()
    )
    return sent


def test_web_push_is_isolated_per_owner(env):
    keys = _keys()
    web_push.subscribe(
        {"endpoint": "https://push.example/admin", "keys": keys}, "Admin"
    )
    web_push.subscribe(
        {"endpoint": "https://push.example/alice", "keys": keys}, "Alice", owner=ALICE
    )
    web_push.subscribe(
        {"endpoint": "https://push.example/shared", "keys": keys}, "Shared"
    )
    web_push.subscribe(
        {"endpoint": "https://push.example/shared", "keys": keys}, "Shared", owner=ALICE
    )

    notifications.send_webpush("Disk full", "body", "problem")
    assert sorted(env) == ["https://push.example/admin", "https://push.example/shared"]

    env.clear()
    assert (
        members.notify_member(ALICE, "request_available", "Dune", "Ready", "/#/home")
        == []
    )
    assert sorted(env) == ["https://push.example/alice", "https://push.example/shared"]

    env.clear()
    members.notify_member(
        BOB, "request_available", "Dune", "Ready"
    )  # no devices: nothing, no error
    assert env == []

    # A member cannot remove the admin's (or another member's) device, only their own ownership.
    web_push.unsubscribe(
        web_push.subscription_id("https://push.example/admin"), owner=ALICE
    )
    web_push.unsubscribe("https://push.example/shared", owner=ALICE)
    assert [d["label"] for d in web_push.list_subscriptions()] == ["Admin", "Shared"]
    assert [d["id"] for d in web_push.list_subscriptions(ALICE)] == [
        web_push.subscription_id("https://push.example/alice")
    ]


def test_member_prefs_respect_admin_allow_list(env):
    notifications.save_member_channels({"ntfy": False, "email": False})
    state = members.state(ALICE)
    assert set(state["channels"]) == {"webpush"}
    with pytest.raises(ValueError):
        members.update(ALICE, {"ntfy": {"enabled": True, "topic": "alice-alerts"}})
    with pytest.raises(ValueError):
        members.send_test(ALICE, "ntfy")

    notifications.save_member_channels({"ntfy": True})
    with pytest.raises(ValueError):
        members.update(ALICE, {"ntfy": {"enabled": True, "topic": "bad topic!"}})
    state = members.update(
        ALICE,
        {
            "ntfy": {"enabled": True, "topic": "alice-alerts"},
            "prefs": {"request_declined": False},
        },
    )
    assert state["channels"]["ntfy"] == {
        "available": True,
        "enabled": True,
        "topic": "alice-alerts",
        "server": "https://ntfy.sh",
    }
    assert state["prefs"]["request_declined"] is False
    assert members.state(BOB)["channels"]["ntfy"]["enabled"] is False

    # Admin settings saves keep the member allow-list.
    notifications.save_config(channels={})
    assert notifications.load_config()["members"]["channels"]["ntfy"] is True


def test_seerr_webhook_requires_shared_secret(env, monkeypatch, setup_complete):
    from api.app import app

    handled = []
    monkeypatch.setattr(members, "handle_seerr_webhook", handled.append)
    client = TestClient(app)
    path = "/api/me/notifications/seerr-webhook"
    body = {"notification_type": "MEDIA_AVAILABLE", "request_id": "7"}

    assert client.post(path, json=body).status_code == 401  # no secret yet, no header
    secret = members._webhook_secret()
    assert (
        client.post(
            path, json=body, headers={"Authorization": "Bearer wrong"}
        ).status_code
        == 401
    )
    assert (
        client.post(path, json=body, headers={"Authorization": secret}).status_code
        == 401
    )
    assert handled == []
    assert (
        client.post(
            path, json=body, headers={"Authorization": f"Bearer {secret}"}
        ).status_code
        == 200
    )
    assert handled == [body]
