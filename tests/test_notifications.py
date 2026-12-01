"""Settings → Notifications: validation, secrets, the test endpoint and the change watcher."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

import core.notifications as notifications
from api.app import create_app
from core.auth import auth_manager
from core.crypto import SecretStore
from core.settings import Settings
from core import settings as settings_mod

WEBHOOK = "https://discord.com/api/webhooks/123456/abcDEF_-xyz"


def _client(tmp_path: Path, monkeypatch) -> TestClient:
    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "downloads",
        media_dir=tmp_path / "media",
        install_dir=tmp_path / "apps",
    )
    cfg.initialise()
    monkeypatch.setattr(auth_manager, "_settings", cfg)
    monkeypatch.setattr(settings_mod, "settings", cfg)
    monkeypatch.setattr(notifications, "settings", cfg)
    monkeypatch.setattr(notifications, "secret_store", SecretStore(cfg=cfg))
    auth_manager._rate._hits.clear()
    return TestClient(create_app())


def _headers(client: TestClient) -> dict[str, str]:
    setup = client.post(
        "/api/auth/setup",
        json={"username": "admin", "email": "admin@example.com", "password": "StrongPassword123!"},
    )
    assert setup.status_code == 200
    return {"Authorization": f"Bearer {setup.json()['access_token']}"}


def test_settings_keep_secrets_out_of_responses_and_validate(tmp_path: Path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    assert client.get("/api/notifications").status_code == 401
    headers = _headers(client)

    body = client.get("/api/notifications", headers=headers).json()
    assert body["discord"]["enabled"] is False and body["discord"]["webhook_saved"] is False
    assert body["discord"]["events"] == list(notifications.EVENTS) and body["discord"]["min_level"] == "all"
    assert set(body["events"]) == set(notifications.EVENTS)

    # Only Discord webhooks are accepted (no requests to other hosts).
    bad = client.put("/api/notifications", json={"discord": {"enabled": True, "webhook_url": "http://192.168.1.5/hook"}}, headers=headers)
    assert bad.status_code == 422
    # E-mail needs a server and recipients before it can be switched on.
    assert client.put("/api/notifications", json={"email": {"enabled": True}}, headers=headers).status_code == 422
    assert client.put(
        "/api/notifications",
        json={"email": {"enabled": True, "host": "smtp.example.com", "recipients": "me@example.com, not-an-address"}},
        headers=headers,
    ).status_code == 422

    saved = client.put(
        "/api/notifications",
        json={
            "discord": {"enabled": True, "webhook_url": WEBHOOK},
            "email": {
                "enabled": True,
                "host": "smtp.example.com",
                "port": 465,
                "security": "ssl",
                "username": "me@example.com",
                "password": "s3cret",
                "recipients": "me@example.com; you@example.com",
            },
            "events": {"disk": False},
        },
        headers=headers,
    )
    assert saved.status_code == 200, saved.text
    data = saved.json()
    assert data["discord"]["webhook_saved"] and data["email"]["password_saved"]
    assert data["email"]["recipients"] == ["me@example.com", "you@example.com"]
    assert data["events"]["disk"] is False and data["events"]["apps"] is True
    assert WEBHOOK not in saved.text and "s3cret" not in saved.text

    # Saving again without secrets keeps them; an empty string removes them.
    again = client.put("/api/notifications", json={"discord": {"enabled": False}, "email": {"password": ""}}, headers=headers).json()
    assert again["discord"]["webhook_saved"] is True
    assert again["email"]["password_saved"] is False


def test_test_endpoint_reports_send_errors(tmp_path: Path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _headers(client)
    res = client.post("/api/notifications/test", json={"channel": "discord"}, headers=headers)
    assert res.status_code == 422 and "Discord webhook" in res.json()["detail"]

    sent = {}
    client.put("/api/notifications", json={"discord": {"enabled": True, "webhook_url": WEBHOOK}}, headers=headers)

    class _Res:
        status_code = 204

    def fake_post(url, json, timeout, allow_redirects):
        sent.update(url=url, payload=json)
        return _Res()

    monkeypatch.setattr(notifications.requests, "post", fake_post)
    assert client.post("/api/notifications/test", json={"channel": "discord"}, headers=headers).status_code == 200
    assert sent["url"] == WEBHOOK and sent["payload"]["embeds"][0]["title"] == "Test notification"


def test_watcher_reports_changes_once_and_recoveries():
    watcher = notifications.Watcher(notified_updates=["Sonarr 4.1"])
    base = {"sick_apps": {}, "vpn_up": True, "tunnel_up": None, "updates": ["Sonarr 4.1"], "full_disks": {"media": 50.0}}
    assert watcher.messages(base) == []

    sick = dict(base, sick_apps={"sonarr": "crash_loop"})
    msgs = watcher.messages(sick)
    assert [(m[0], m[1]) for m in msgs] == [("apps", "sonarr keeps crashing")]
    assert watcher.messages(sick) == []  # not repeated
    assert [m[1] for m in watcher.messages(base)] == ["sonarr is running again"]

    # The VPN must be down for two checks before it is reported, and once only.
    down = dict(base, vpn_up=False)
    assert watcher.messages(down) == []
    assert [m[1] for m in watcher.messages(down)] == ["VPN is down"]
    assert watcher.messages(down) == []
    assert [m[1] for m in watcher.messages(base)] == ["VPN is back"]

    # New updates once; a disk over 90% once until it drops below 85%.
    more = dict(base, updates=["Radarr 6.5", "Sonarr 4.1"], full_disks={"media": 93.0})
    titles = [m[1] for m in watcher.messages(more)]
    assert titles == ["Updates available", "media storage is 93% full"]
    assert watcher.messages(more) == []
    assert watcher.messages(dict(more, full_disks={"media": 87.0})) == []
    watcher.messages(dict(more, full_disks={"media": 80.0}))
    assert [m[1] for m in watcher.messages(dict(more, full_disks={"media": 95.0}))] == ["media storage is 95% full"]


def test_notify_skips_switched_off_events_and_never_raises(tmp_path: Path, monkeypatch):
    cfg = Settings(config_dir=tmp_path / "config", download_dir=tmp_path / "d", media_dir=tmp_path / "m", install_dir=tmp_path / "a")
    cfg.initialise()
    monkeypatch.setattr(notifications, "settings", cfg)
    store = SecretStore(cfg=cfg)
    monkeypatch.setattr(notifications, "secret_store", store)
    notifications.save_config(discord_enabled=True, webhook_url=WEBHOOK, email={}, smtp_password=None, events={"disk": False})

    calls = []
    monkeypatch.setattr(notifications, "send_discord", lambda *a: calls.append(a) or (_ for _ in ()).throw(RuntimeError("down")))
    assert notifications.notify("disk", "x", "y") == []
    assert calls == []
    assert notifications.notify("apps", "x", "y") == ["Discord: down"]


def _cfg(tmp_path: Path, monkeypatch):
    cfg = Settings(config_dir=tmp_path / "config", download_dir=tmp_path / "d", media_dir=tmp_path / "m", install_dir=tmp_path / "a")
    cfg.initialise()
    monkeypatch.setattr(notifications, "settings", cfg)
    monkeypatch.setattr(notifications, "secret_store", SecretStore(cfg=cfg))
    return cfg


def test_watcher_missing_disk_resources_and_self_stopped_app():
    watcher = notifications.Watcher()
    base = {"running_apps": ["sonarr"], "stopped_apps": [], "missing_disks": [], "cpu_percent": 10.0}
    assert watcher.messages(base) == []

    # Running → stopped on its own is reported once; it recovers when it runs again.
    stopped = dict(base, running_apps=[], stopped_apps=["sonarr"])
    assert [m[1] for m in watcher.messages(stopped)] == ["sonarr stopped unexpectedly"]
    assert watcher.messages(stopped) == []
    assert [m[1] for m in watcher.messages(base)] == ["sonarr is running again"]
    # An app already stopped when watching starts is not reported.
    assert notifications.Watcher().messages(stopped) == []

    missing = dict(base, missing_disks=["Media"])
    assert [m[1] for m in watcher.messages(missing)] == ["Media storage is missing — is the share mounted?"]
    assert watcher.messages(missing) == []
    assert [m[3] for m in watcher.messages(base)] == ["ok"]

    hot = dict(base, cpu_percent=97.0)
    assert all(watcher.messages(hot) == [] for _ in range(notifications.RESOURCE_CHECKS - 1))
    assert [m[0] for m in watcher.messages(hot)] == ["resources"]
    assert watcher.messages(hot) == []
    assert [m[1] for m in watcher.messages(base)] == ["CPU is back to normal"]

    # Backups: stale once, then up to date again; down delay follows down_checks.
    assert [m[0] for m in watcher.messages(dict(base, backup_stale_days=7, backup_age_days=8.0))] == ["backup_stale"]
    assert [m[3] for m in watcher.messages(dict(base, backup_stale_days=7, backup_age_days=0.1))] == ["ok"]
    assert [m[1] for m in watcher.messages(dict(base, vpn_up=False, down_checks=1))] == ["VPN is down"]


def test_routing_per_channel_quiet_hours_and_digest(tmp_path: Path, monkeypatch):
    _cfg(tmp_path, monkeypatch)
    sent: list[tuple[str, str, str]] = []
    monkeypatch.setattr(notifications, "send_discord", lambda s, b, lvl, url: sent.append(("discord", s, lvl)))
    monkeypatch.setattr(notifications, "send_ntfy", lambda c, s, b, lvl, e: sent.append(("ntfy", s, lvl)))
    notifications.save_config(
        channels={
            "discord": {"enabled": True, "webhook_url": WEBHOOK, "events": ["apps"], "min_level": "problems"},
            "ntfy": {"enabled": True, "topic": "my-appliance"},
        },
    )
    notifications.notify("disk", "Disk full", "x", "problem")
    notifications.notify("apps", "Updates", "x", "info")
    notifications.notify("apps", "sonarr crashed", "x", "problem")
    assert sent == [("ntfy", "Disk full", "problem"), ("ntfy", "Updates", "info"), ("discord", "sonarr crashed", "problem"), ("ntfy", "sonarr crashed", "problem")]

    # Quiet hours: problems still go out, the rest waits and is sent once they end.
    sent.clear()
    notifications.save_config(quiet_hours={"enabled": True, "start": "22:00", "end": "07:00"})
    night = notifications.datetime(2026, 12, 1, 23, 30, tzinfo=notifications.timezone.utc)
    monkeypatch.setattr(notifications, "_local_now", lambda now=None: now or night)
    notifications.notify("apps", "sonarr is running again", "x", "ok")
    notifications.notify("vpn", "VPN is down", "x", "problem")
    assert sent == [("ntfy", "VPN is down", "problem")]  # Discord only takes apps
    assert notifications.digest_tick(night) is False
    sent.clear()
    assert notifications.digest_tick(night.replace(hour=7, minute=5)) is True
    assert sent == [("discord", "While quiet hours were on: 1 message", "info"), ("ntfy", "While quiet hours were on: 1 message", "info")]

    # Daily digest: info waits until the digest time, once per day.
    sent.clear()
    notifications.save_config(quiet_hours={"enabled": False, "start": "22:00", "end": "07:00"}, digest="daily", digest_time="08:00")
    morning = night.replace(day=2, hour=7, minute=0)
    assert notifications.digest_tick(morning) is False  # first run only starts the clock
    notifications.notify("updates", "Updates available", "x", "info")
    assert sent == []
    assert notifications.digest_tick(morning.replace(hour=8, minute=1)) is True
    assert sent == [("ntfy", "Notification digest: 1 message", "info")]  # Discord does not take updates
    assert notifications.digest_tick(morning.replace(hour=9)) is False


def test_new_channel_secrets_and_test_with_unsaved_values(tmp_path: Path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _headers(client)
    hook = "https://hooks.example.com/notify?token=abc123"
    assert client.put("/api/notifications", json={"webhook": {"enabled": True, "url": "ftp://x"}}, headers=headers).status_code == 422
    saved = client.put(
        "/api/notifications",
        json={"webhook": {"enabled": True, "url": hook}, "telegram": {"chat_id": "123456789"}, "down_checks": 3, "digest": "weekly"},
        headers=headers,
    )
    assert saved.status_code == 200, saved.text
    data = saved.json()
    assert data["webhook"]["url_saved"] is True and "abc123" not in saved.text
    assert data["telegram"]["bot_token_saved"] is False and data["down_checks"] == 3 and data["digest"] == "weekly"

    posted = {}

    class _Res:
        status_code = 200

    def fake_post(url, timeout, allow_redirects, **kwargs):
        posted.update(url=url, **kwargs)
        return _Res()

    monkeypatch.setattr(notifications.requests, "post", fake_post)
    # Unsaved values are used; a blank secret falls back to the saved one.
    res = client.post("/api/notifications/test", json={"channel": "webhook", "settings": {"url": ""}}, headers=headers)
    assert res.status_code == 200 and posted["url"] == hook and posted["json"]["event"] == "test"
    res = client.post(
        "/api/notifications/test",
        json={"channel": "ntfy", "settings": {"server": "http://ntfy.lan:8080/", "topic": "alerts", "token": ""}},
        headers=headers,
    )
    assert res.status_code == 200 and posted["url"] == "http://ntfy.lan:8080" and posted["json"]["topic"] == "alerts"
    assert client.get("/api/notifications", headers=headers).json()["ntfy"]["enabled"] is False  # the test saved nothing

    def failing_post(url, **_kwargs):
        raise notifications.requests.ConnectionError(f"cannot reach {url}")

    monkeypatch.setattr(notifications.requests, "post", failing_post)
    res = client.post("/api/notifications/test", json={"channel": "telegram", "settings": {"bot_token": "123456:" + "A" * 35, "chat_id": "42"}}, headers=headers)
    assert res.status_code == 422 and "AAAA" not in res.text
