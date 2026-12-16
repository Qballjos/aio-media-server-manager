"""City of remote viewers: looked up once per address, only when switched on."""

from __future__ import annotations

import logging

import pytest
import requests

from core import viewer_location
from core.settings import settings


@pytest.fixture
def lookups(monkeypatch):
    calls: list[str] = []
    viewer_location._cache.clear()
    monkeypatch.setattr(settings, "viewer_location_lookup", True)

    def get(url, **kwargs):
        calls.append(url)
        body = {"success": True, "city": "Utrecht", "country": "Netherlands"}
        return type("Response", (), {"json": lambda self: body})()

    monkeypatch.setattr(viewer_location.requests, "get", get)
    return calls


def _row(location="remote", ip="8.8.8.8"):
    return {"location": location, "ip": ip, "place": ""}


def test_remote_row_gets_a_place_once(lookups):
    for _ in range(2):
        assert viewer_location.add_places([_row()])[0]["place"] == "Utrecht, Netherlands"
    assert lookups == ["https://ipwho.is/8.8.8.8"]


def test_failure_is_cached_and_place_stays_empty(lookups, monkeypatch):
    def fail(url, **kwargs):
        lookups.append(url)
        raise requests.Timeout

    monkeypatch.setattr(viewer_location.requests, "get", fail)
    for _ in range(2):
        assert viewer_location.add_places([_row()])[0]["place"] == ""
    assert len(lookups) == 1


def test_home_rows_and_disabled_setting_send_nothing(lookups, monkeypatch):
    viewer_location.add_places([_row("home", ""), _row("", "")])
    monkeypatch.setattr(settings, "viewer_location_lookup", False)
    viewer_location.add_places([_row()])
    assert lookups == []


def test_the_http_library_cannot_log_the_looked_up_address(caplog):
    log = logging.getLogger("urllib3.connectionpool")
    with caplog.at_level(logging.DEBUG, logger=log.name):
        log.debug('%s://%s:%s "%s %s %s" %s %s', "https", "ipwho.is", 443, "GET", "/8.8.8.8", "HTTP/1.1", 200, 0)
        log.debug("Starting new HTTP connection (1): %s:%s", "127.0.0.1", 8096)
    assert "8.8.8.8" not in caplog.text and "127.0.0.1" in caplog.text
