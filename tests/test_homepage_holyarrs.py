import threading
import time

import pytest
from fastapi import HTTPException

from core import homepage_holyarrs as hh
from core.integrations.holyarrs import HolyarrsError


@pytest.fixture(autouse=True)
def fresh_link_cache():
    hh._LINKS.clear()
    yield
    hh._LINKS.clear()


class _Plugin:
    port = 6262

    def __init__(self, installed=True):
        self._installed = installed

    def is_installed(self):
        return self._installed


class _Catalog:
    def __init__(self, installed=True):
        self.plugin = _Plugin(installed)

    def get(self, name):
        return self.plugin


class _Api:
    def __init__(self, port=6262):
        self.api_key = "hak_x"

    def request(self, method, path, data=None, timeout=0):
        if path == "home":
            return {"arrived": [], "new_seasons": [
                {"name": "Rings", "line": "Season 3 · out now", "href": "/library/1?season=3",
                 "poster": "/api/v1/artwork/abc", "backdrop": "https://x/b.jpg", "logo": "https://x/l.png"}]}
        if path.startswith("calendar"):
            return {"dates": [
                {"name": "Later", "kind": "episode", "date": "2026-12-14T01:00:00Z", "poster": "/etc/passwd"},
                {"name": "Soon", "kind": "episode", "date": "2026-12-12T01:00:00Z", "timed": True, "state": "not_out_yet",
                 "still": "https://x/s.jpg", "poster": "/api/v1/artwork/def"}]}
        if path.startswith("asks"):
            return {"asks": [
                {"id": 1, "name": "A", "state": "asked", "asked_by": {"name": "Anne"},
                 "poster": "https://image.tmdb.org/t/p/w500/a.jpg"},
                {"id": 4, "name": "A", "state": "asked", "asked_by": {"name": "Tim"}},
                {"id": 2, "name": "B", "state": "turned_down"},
                {"id": 3, "name": "C", "state": "approved", "download": {"progress": 0.5, "eta": 60}}]}
        raise HolyarrsError(path)


def test_feed_shapes_each_widget(monkeypatch):
    monkeypatch.setattr(hh, "ApplicationCatalog", _Catalog)
    monkeypatch.setattr(hh, "HolyarrsClient", _Api)

    out = hh.homepage_holyarrs()

    assert out["available"] is True
    assert out["new"][0]["line"] == "Season 3 · out now"
    assert out["new"][0]["poster"] == "/api/homepage/holyarrs/art?path=/api/v1/artwork/abc"
    assert [row["name"] for row in out["soon"]] == ["Soon", "Later"]
    assert out["soon"][0]["image"] == "https://x/s.jpg"
    assert out["soon"][0]["href"] == "/calendar"
    assert out["soon"][1]["poster"] == ""
    assert [row["name"] for row in out["asks"]] == ["A", "C"]
    assert out["waiting"] == 1
    assert out["asks"][0]["poster"] == "https://image.tmdb.org/t/p/w500/a.jpg"
    assert out["asks"][1]["progress"] == 0.5


def test_feed_is_empty_without_holyarrs(monkeypatch):
    monkeypatch.setattr(hh, "ApplicationCatalog", lambda: _Catalog(False))

    assert hh.homepage_holyarrs()["available"] is False
    assert hh.holyarrs_art("/api/v1/artwork/abc") == (None, "")


def test_art_only_fetches_holyarrs_artwork(monkeypatch):
    monkeypatch.setattr(hh, "ApplicationCatalog", _Catalog)

    assert hh.holyarrs_art("/api/v1/settings") == (None, "")
    assert hh.holyarrs_art("/api/v1/artwork/../settings") == (None, "")


def test_only_tmdb_links_pass_straight_through():
    assert hh._poster("https://evil.example/x.jpg") == ""
    assert hh._poster("https://image.tmdb.org/t/p/w500/x.jpg").startswith("https://image.tmdb.org/")


def test_ready_title_opens_in_jellyfin_by_tmdb(monkeypatch):
    class _Jf:
        port = 8096
        config_dir = "x"

    class _Cat:
        def get(self, name):
            return _Jf()

        def has(self, name):
            return True

    monkeypatch.setattr(hh, "ApplicationCatalog", _Cat)
    monkeypatch.setattr(hh, "_preferred_player", lambda c, r: "jellyfin")
    monkeypatch.setattr(hh, "_app_web", lambda c, n, h, s: "http://nas:8096")
    monkeypatch.setattr(hh.hp, "_running_names", lambda: {"jellyfin"})
    monkeypatch.setattr(hh.hp, "get_application_api_key", lambda *a: "k")
    monkeypatch.setattr(hh.hp, "_fetch_json", lambda *a, **k: ({"Items": [
        {"Id": "wrong", "Name": "Dune", "ProductionYear": 1984, "ProviderIds": {"Tmdb": "1"}},
        {"Id": "right", "Name": "Dune", "ProductionYear": 2021, "ProviderIds": {"Tmdb": "2"}}]}, None))

    assert hh._play_link({"name": "Dune", "tmdb_id": 2}, "nas", "http") == (
        "http://nas:8096/web/#/details?id=right", "jellyfin")
    # Without a TMDB id the name and year decide.
    assert hh._play_link({"name": "Dune", "year": 2021}, "nas", "http")[0].endswith("id=right")
    # Not found in the library: open the media server itself.
    assert hh._play_link({"name": "Dune", "tmdb_id": 9}, "nas", "http") == ("http://nas:8096", "jellyfin")


def test_ready_title_opens_in_plex_by_name_and_year(monkeypatch):
    class _Px:
        port = 32400
        config_dir = "x"

    class _Cat:
        def get(self, name):
            return _Px()

    class _Resp:
        def __init__(self, data):
            self.data = data

        def json(self):
            return self.data

    def fake_get(url, **kw):
        if url.endswith("/identity"):
            return _Resp({"MediaContainer": {"machineIdentifier": "abc"}})
        return _Resp({"MediaContainer": {"Hub": [{"Metadata": [
            {"type": "movie", "title": "Dune", "year": 1984, "ratingKey": "1"},
            {"type": "movie", "title": "Dune", "year": 2021, "ratingKey": "2"}]}]}})

    monkeypatch.setattr(hh, "ApplicationCatalog", _Cat)
    monkeypatch.setattr(hh, "_preferred_player", lambda c, r: "plex")
    monkeypatch.setattr(hh, "_app_web", lambda c, n, h, s: "http://nas:32400")
    monkeypatch.setattr(hh.hp, "_running_names", lambda: {"plex"})
    monkeypatch.setattr(hh.requests, "get", fake_get)
    monkeypatch.setattr(hh.PlexClient, "__init__", lambda self, **k: setattr(self, "base_url", "http://p") or None)
    monkeypatch.setattr(hh.PlexClient, "_headers", lambda self: {})

    url, app = hh._play_link({"name": "Dune", "year": 2021}, "nas", "http")

    assert app == "plex"
    assert url == "http://nas:32400/web/index.html#!/server/abc/details?key=%2Flibrary%2Fmetadata%2F2"
    # Not in Plex: open Plex itself.
    assert hh._play_link({"name": "Other"}, "nas", "http") == ("http://nas:32400", "plex")



class _Paged(_Api):
    """HolyArrs with several pages of each list; every request is recorded in `calls`."""

    calls: list[str] = []

    def request(self, method, path, data=None, timeout=0):
        _Paged.calls.append(path)
        if path == "home":
            return {"arrived": [{"name": f"Show {n}", "line": "x", "href": f"/library/{n}"} for n in range(15)]}
        if path.startswith("calendar"):
            return {"dates": [{"name": "Later", "kind": "episode", "date": "2026-12-20T01:00:00Z"}]}
        if path.startswith("asks"):
            limit = int(path.split("limit=")[1])
            return {"asks": [{"id": n, "name": f"Ask {n}", "state": "asked", "asked_by": {"name": "A"}} for n in range(limit)]}
        raise HolyarrsError(path)


@pytest.fixture
def paged(monkeypatch):
    _Paged.calls = []
    monkeypatch.setattr(hh, "ApplicationCatalog", _Catalog)
    monkeypatch.setattr(hh, "HolyarrsClient", _Paged)
    monkeypatch.setattr(hh, "_link_context", lambda host, scheme: hh._LinkContext(_Catalog(), "jellyfin", "https://web", host, scheme))
    monkeypatch.setattr(hh, "_play_link", lambda row, host, scheme, ctx=None: ("https://play/" + str(row.get("name")), "jellyfin"))
    return _Paged


def test_new_pages_slice_the_same_list(paged):
    first = hh.homepage_holyarrs_page("new", 1)
    second = hh.homepage_holyarrs_page("new", 2)
    third = hh.homepage_holyarrs_page("new", 3)

    assert [row["name"] for row in first["items"]] == [f"Show {n}" for n in range(12)]
    assert first["done"] is False
    assert [row["name"] for row in second["items"]] == ["Show 12", "Show 13", "Show 14"]
    assert second["done"] is False
    assert third == {"items": [], "done": True}


def test_soon_page_moves_the_window_two_weeks_on(paged):
    from datetime import date, timedelta

    start = date.today() + timedelta(days=hh._SOON_DAYS)
    end = start + timedelta(days=hh._SOON_DAYS)

    hh.homepage_holyarrs_page("soon", 2)

    assert f"calendar?from={start}&to={end}" in paged.calls


def test_asks_page_slices_and_fetches_enough_rows(paged):
    page = hh.homepage_holyarrs_page("asks", 2)

    assert [row["name"] for row in page["items"]] == [f"Ask {n}" for n in range(8, 16)]
    assert paged.calls == ["asks?limit=80"]
    assert page["done"] is False


def test_play_links_only_for_available_rows_in_the_slice(monkeypatch):
    class _Ready(_Paged):
        def request(self, method, path, data=None, timeout=0):
            if path.startswith("asks"):
                return {"asks": [{"id": 1, "name": "Ready", "state": "available"}, {"id": 2, "name": "Wait", "state": "asked"}]}
            return super().request(method, path, data, timeout)

    linked = []
    monkeypatch.setattr(hh, "ApplicationCatalog", _Catalog)
    monkeypatch.setattr(hh, "HolyarrsClient", _Ready)
    monkeypatch.setattr(hh, "_link_context", lambda host, scheme: hh._LinkContext(_Catalog(), "jellyfin", "https://web", host, scheme))
    monkeypatch.setattr(hh, "_play_link", lambda row, host, scheme, ctx=None: (linked.append(row["name"]) or "https://play", "jellyfin"))

    page = hh.homepage_holyarrs_page("asks", 1)

    assert linked == ["Ready"]
    assert page["items"][0]["play_url"] == "https://play"
    assert "play_url" not in page["items"][1]
    assert page["done"] is True


def test_paged_feed_is_empty_without_holyarrs(monkeypatch):
    monkeypatch.setattr(hh, "ApplicationCatalog", lambda: _Catalog(False))

    assert hh.homepage_holyarrs_page("new", 2) == {"items": [], "done": True}


def test_snapshot_still_shows_page_one(paged):
    out = hh.homepage_holyarrs()

    assert len(out["new"]) == 12
    assert [row["name"] for row in out["asks"]][:2] == ["Ask 0", "Ask 1"]
    assert len(out["asks"]) == hh._ASKS_MAX


def test_holyarrs_page_route_needs_an_admin_and_returns_pages(monkeypatch, setup_complete):
    from fastapi.testclient import TestClient

    from api.app import create_app
    from core.auth import auth_manager

    def fake_auth(request):
        if request.headers.get("Authorization") != "Bearer ok":
            raise HTTPException(401, "no")

    monkeypatch.setattr(auth_manager, "authenticate_request", fake_auth)
    monkeypatch.setattr(
        "api.routers.homepage.homepage_holyarrs_page",
        lambda kind, page, host, scheme: {"items": [{"name": kind, "page": page}], "done": False},
    )
    client = TestClient(create_app())

    denied = client.get("/api/homepage/holyarrs/soon?page=2")
    ok = client.get("/api/homepage/holyarrs/soon?page=2", headers={"Authorization": "Bearer ok"})
    bad_kind = client.get("/api/homepage/holyarrs/other", headers={"Authorization": "Bearer ok"})

    assert denied.status_code == 401
    assert ok.json() == {"items": [{"name": "soon", "page": 2}], "done": False}
    assert bad_kind.status_code == 422


def test_holyarrs_page_route_reports_holyarrs_outage(monkeypatch, setup_complete):
    from fastapi.testclient import TestClient

    from api.app import create_app
    from core.auth import auth_manager

    monkeypatch.setattr(auth_manager, "authenticate_request", lambda request: None)

    def down(kind, page, host, scheme):
        raise HolyarrsError("down")

    monkeypatch.setattr("api.routers.homepage.homepage_holyarrs_page", down)
    client = TestClient(create_app())

    assert client.get("/api/homepage/holyarrs/new?page=2").status_code == 502


class _Px:
    port = 32400
    config_dir = "x"


class _PlexCat:
    def get(self, name):
        return _Px()

    def has(self, name):
        return True


class _Resp:
    def __init__(self, data):
        self.data = data

    def json(self):
        return self.data


@pytest.fixture
def plex(monkeypatch):
    """Plex as the player, with every request to it counted in `calls`."""
    calls = []

    def fake_get(url, **kw):
        calls.append(url.rsplit("/", 1)[-1].split("?")[0])
        if url.endswith("/identity"):
            return _Resp({"MediaContainer": {"machineIdentifier": "abc"}})
        return _Resp({"MediaContainer": {"Hub": [{"Metadata": [
            {"type": "movie", "title": "Dune", "year": 2021, "ratingKey": "2"}]}]}})

    monkeypatch.setattr(hh, "ApplicationCatalog", _PlexCat)
    monkeypatch.setattr(hh, "_preferred_player", lambda c, r: "plex")
    monkeypatch.setattr(hh, "_app_web", lambda c, n, h, s: "http://nas:32400")
    monkeypatch.setattr(hh.hp, "_running_names", lambda: {"plex"})
    monkeypatch.setattr(hh.requests, "get", fake_get)
    monkeypatch.setattr(hh.PlexClient, "__init__", lambda self, **k: setattr(self, "base_url", "http://p") or None)
    monkeypatch.setattr(hh.PlexClient, "_headers", lambda self: {})
    return calls


ROWS = [{"name": "Dune", "year": 2021}, {"name": "Other"}, {"name": "Third"}]


def test_plex_identity_is_asked_once_per_request(plex):
    links = hh._play_links(ROWS, "nas", "http")

    assert plex.count("identity") == 1
    assert plex.count("search") == 3
    assert links[0] == ("http://nas:32400/web/index.html#!/server/abc/details?key=%2Flibrary%2Fmetadata%2F2", "plex")
    assert links[1] == ("http://nas:32400", "plex")


def test_cached_links_are_not_looked_up_again(plex):
    hh._play_links(ROWS, "nas", "http")
    plex.clear()

    again = hh._play_links(ROWS, "nas", "http")

    assert plex == []
    assert again[0][1] == "plex"


def test_found_links_live_longer_than_misses(monkeypatch):
    lookups = []

    def fake_play_link(row, host, scheme, ctx=None):
        lookups.append(row["name"])
        return ("https://found", "jellyfin") if row["name"] == "Hit" else ("https://web", "jellyfin")

    monkeypatch.setattr(hh, "_link_context", lambda host, scheme: hh._LinkContext(_Catalog(), "jellyfin", "https://web", host, scheme))
    monkeypatch.setattr(hh, "_play_link", fake_play_link)
    rows = [{"name": "Hit"}, {"name": "Miss"}]
    hh._play_links(rows, "nas", "http")
    # Age both entries past the miss TTL but not the found TTL.
    aged = time.monotonic() - (hh._LINK_TTL_MISSING + 5)
    for key, (_stamp, link, found) in list(hh._LINKS.items()):
        hh._LINKS[key] = (aged, link, found)
    lookups.clear()

    hh._play_links(rows, "nas", "http")

    assert lookups == ["Miss"]


def test_slow_plex_does_not_hold_the_page_past_the_budget(monkeypatch, plex):
    release = threading.Event()
    real_get = hh.requests.get

    def slow_search(url, **kw):
        if url.endswith("/hubs/search"):
            release.wait(5)
        return real_get(url, **kw)

    monkeypatch.setattr(hh, "_LINK_BUDGET", 0.2)
    monkeypatch.setattr(hh.requests, "get", slow_search)
    try:
        started = time.monotonic()
        links = hh._play_links(ROWS, "nas", "http")
        elapsed = time.monotonic() - started

        assert elapsed < 1.0
        assert links == [("", "")] * 3
    finally:
        release.set()

    # The lookups finish in the background and fill the cache for the next poll.
    deadline = time.monotonic() + 5
    while len(hh._LINKS) < 3 and time.monotonic() < deadline:
        time.sleep(0.02)
    assert hh._play_links(ROWS, "nas", "http")[0][1] == "plex"

