"""Saved secrets are never sent to a new host; logs and Jellyfin downloads are checked."""

import io
import logging
from unittest.mock import MagicMock

import pytest

from core import log_redactor, notifications
from core.crypto import SecretStore
from core.settings import Settings


@pytest.fixture
def notif(tmp_path, monkeypatch):
    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "d",
        media_dir=tmp_path / "m",
        install_dir=tmp_path / "a",
    )
    monkeypatch.setattr(notifications, "secret_store", SecretStore(cfg=cfg))
    monkeypatch.setattr(notifications, "settings", cfg)
    sent = []
    monkeypatch.setattr(
        notifications,
        "send_ntfy",
        lambda c, *a: sent.append((c["server"], c.get("token"))),
    )
    notifications.save_config(
        channels={
            "ntfy": {
                "enabled": True,
                "server": "https://ntfy.home.example",
                "topic": "alerts",
                "token": "tk_saved123",
            }
        }
    )
    return sent


def test_test_send_to_new_server_needs_the_token_again(notif):
    form = {"server": "https://evil.example", "topic": "alerts", "token": ""}
    with pytest.raises(ValueError, match="server changed"):
        notifications.send_test("ntfy", form)
    assert notif == []

    notifications.send_test("ntfy", {**form, "server": "https://ntfy.home.example/"})
    assert notif == [("https://ntfy.home.example", "tk_saved123")]

    notifications.send_test("ntfy", {**form, "token": "tk_typed456"})
    assert notif[-1] == ("https://evil.example", "tk_typed456")


def test_saving_a_new_server_needs_the_token_again(notif):
    with pytest.raises(ValueError, match="server changed"):
        notifications.save_config(
            channels={
                "ntfy": {
                    "enabled": True,
                    "server": "https://evil.example",
                    "topic": "alerts",
                    "token": None,
                }
            }
        )
    assert notifications.load_config()["ntfy"]["server"] == "https://ntfy.home.example"
    # Clearing the token, or typing it again, is fine.
    notifications.save_config(
        channels={
            "ntfy": {
                "enabled": True,
                "server": "https://other.example",
                "topic": "alerts",
                "token": "tk_new7890",
            }
        }
    )
    assert notifications.load_config()["ntfy"]["server"] == "https://other.example"
    notifications.save_config(
        channels={
            "ntfy": {
                "enabled": True,
                "server": "https://third.example",
                "topic": "alerts",
                "token": "",
            }
        }
    )
    assert notifications.public_config()["ntfy"]["token_saved"] is False


# --------------------------------------------------------------------------- log redaction

WG_KEY = "yAnz5TF+lXXJte14tji3zlMNq+hd2rYUIgJBgB3fBmk="
JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U"
CF_TUNNEL = (
    "eyJhIjoiMTIzNDU2Nzg5MGFiY2RlZiIsInQiOiJhYmNkLTEyMzQiLCJzIjoiWkdWbVlXVnNkQT09In0="
)


@pytest.mark.parametrize(
    "line,secret",
    [
        (f"PrivateKey = {WG_KEY}", WG_KEY),
        (f"PresharedKey={WG_KEY}", WG_KEY),
        (f'"private_key": "{WG_KEY}"', WG_KEY),
        (f"session {JWT} refreshed", JWT),
        (f"cloudflared tunnel run {CF_TUNNEL}", CF_TUNNEL),
    ],
)
def test_redactor_covers_wireguard_jwt_and_tunnel_tokens(monkeypatch, line, secret):
    monkeypatch.setattr(
        log_redactor.secret_store, "list_secrets", lambda mask=False: {}
    )
    redacted = log_redactor.redact_log_line(line)
    assert secret not in redacted
    assert secret[:12] not in redacted


def _logger(monkeypatch):
    monkeypatch.setattr(
        log_redactor.secret_store,
        "list_secrets",
        lambda mask=False: {"plex_token": "storedsecret123"},
    )
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(logging.Formatter("%(message)s"))
    handler.addFilter(log_redactor.RedactingFilter())
    logger = logging.getLogger("test.security.redaction")
    logger.handlers, logger.propagate = [handler], False
    logger.setLevel(logging.INFO)
    return logger, stream


def test_console_filter_redacts_messages_args_and_tracebacks(monkeypatch):
    logger, stream = _logger(monkeypatch)
    logger.info("wg config: PrivateKey = %s", WG_KEY)
    logger.info("token %s used, 100%% done", "storedsecret123")
    try:
        raise RuntimeError(f"bad tunnel {CF_TUNNEL}")
    except RuntimeError:
        logger.exception("Tunnel failed")
    out = stream.getvalue()
    assert WG_KEY not in out and "storedsecret123" not in out and CF_TUNNEL not in out
    assert "100% done" in out and "Traceback" in out and "RuntimeError" in out


def test_console_filter_keeps_first_run_setup_token(monkeypatch):
    import secrets

    logger, stream = _logger(monkeypatch)
    token = secrets.token_urlsafe(24)
    logger.warning("First-run setup token: %s", token)
    assert token in stream.getvalue()
    assert (
        log_redactor.redact_log_line(f"setup token: {token}") != f"setup token: {token}"
    )  # UI logs still scrub it


def test_console_filter_keeps_uvicorn_access_args_tuple(monkeypatch):
    _logger(monkeypatch)
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("1.2.3.4", "GET", "/api?apikey=abcdef123456", "1.1", 200),
        None,
    )
    assert log_redactor.RedactingFilter().filter(record)
    assert isinstance(record.args, tuple) and record.args[4] == 200
    assert "abcdef123456" not in record.args[2]


# --------------------------------------------------------------------------- Jellyfin checksum


def _response(text="", error=None):
    response = MagicMock()
    response.text = text
    response.raise_for_status = MagicMock(side_effect=error)
    return response


def test_jellyfin_checksum_used_when_published(monkeypatch):
    import requests

    from applications import jellyfin

    url = "https://repo.jellyfin.org/files/server/linux/latest-stable/amd64/jellyfin_12.1-amd64.tar.xz"
    monkeypatch.setattr(
        jellyfin.requests,
        "get",
        lambda u, timeout=30: _response(f"{'AB' * 32} *jellyfin_12.1-amd64.tar.xz"),
    )
    assert (
        jellyfin.jellyfin_archive_sha256(url, "jellyfin_12.1-amd64.tar.xz") == "ab" * 32
    )

    # latest-stable portable archives have no .sha256sum (404): install still proceeds.
    monkeypatch.setattr(
        jellyfin.requests,
        "get",
        lambda u, timeout=30: _response(error=requests.HTTPError("404")),
    )
    assert jellyfin.jellyfin_archive_sha256(url, "jellyfin_12.1-amd64.tar.xz") is None

    monkeypatch.setattr(
        jellyfin.requests,
        "get",
        lambda u, timeout=30: _response("<html>not found</html>"),
    )
    assert jellyfin.jellyfin_archive_sha256(url, "jellyfin_12.1-amd64.tar.xz") is None
