"""Top 10 films and series: ranking, status handling, media server links and the two routes."""

from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from api.routers import homepage as homepage_routes
from api.routers import media_discovery as discovery
from core import homepage_seerr as hs
import core.homepage_holyarrs as holy


def _row(media_type, media_id, status=None, title=None):
    row = {"mediaType": media_type, "id": media_id, "title": title or f"{media_type}-{media_id}", "releaseDate": "2024-05-01"}
    if status is not None:
        row["mediaInfo"] = {"status": status}
    if media_type == "tv":
        row["name"] = row.pop("title")
        row.pop("releaseDate")
        row["firstAirDate"] = "2024-05-01"
    return row


def _install(monkeypatch, pages):
    """Seerr stub: `pages` is a list of result lists served by page number."""
    plugin = SimpleNamespace(name="seerr", port=5055, config_dir="/nope")
    catalog = SimpleNamespace(get=lambda name: plugin)
    monkeypatch.setattr(hs.hp, "ApplicationCatalog", lambda: catalog)
    monkeypatch.setattr(hs.hp, "_running_names", lambda: {"seerr"})
    monkeypatch.setattr(hs.hp, "_source_ready", lambda *a, **k: True)
    monkeypatch.setattr(hs.hp, "get_application_api_key", lambda *a, **k: "key")
    monkeypatch.setattr(hs.hp, "_web_url", lambda *a: "http://seerr")
    calls = []

    def fetch(url, headers=None, params=None, **kwargs):
        calls.append(params)
        index = int(params["page"]) - 1
        results = pages[index] if index < len(pages) else []
        return {"results": results}, None

    monkeypatch.setattr(hs.hp, "_fetch_json", fetch)
    return calls


def test_top_ten_per_type_in_rank_order_with_every_status(monkeypatch):
    page1 = [_row("movie", i, status=5 if i == 2 else 1) for i in range(1, 8)]
    page1 += [_row("tv", 100 + i, status=4 if i == 0 else 2) for i in range(4)]
    page2 = [_row("movie", i, status=3) for i in range(8, 14)] + [_row("person", 9)]
    page2 += [_row("tv", 200 + i) for i in range(8)]
    calls = _install(monkeypatch, [page1, page2])

    top = hs.homepage_trending_top("h", links=False)

    assert [card["mediaId"] for card in top["movie"]] == list(range(1, 11))
    assert [card["mediaId"] for card in top["tv"]] == [100, 101, 102, 103, 200, 201, 202, 203, 204, 205]
    assert top["movie"][1]["status"] == "available"
    assert top["tv"][0]["status"] == "partial"
    assert all(card["mediaType"] == "movie" for card in top["movie"])
    assert all(params["timeWindow"] == "week" and params["mediaType"] == "all" for params in calls)


def test_walk_stops_at_five_pages(monkeypatch):
    pages = [[_row("movie", page * 100 + i) for i in range(1)] for page in range(1, 9)]
    calls = _install(monkeypatch, pages)

    top = hs.homepage_trending_top("h", links=False)

    assert len(calls) == 5
    assert len(top["movie"]) == 5
    assert top["tv"] == []


def test_links_only_for_titles_in_the_library_and_fail_soft(monkeypatch):
    rows = [
        _row("movie", 1, status=5, title="Here"),
        _row("movie", 2, status=1, title="Missing"),
        _row("movie", 3, status=5, title="Broken"),
        _row("tv", 4, status=4, title="Partly"),
    ]
    _install(monkeypatch, [rows])
    seen = []

    def play_link(row, host, scheme):
        seen.append(row["tmdb_id"])
        if row["tmdb_id"] == 3:
            raise RuntimeError("media server down")
        return f"http://jf/{row['tmdb_id']}", "jellyfin"

    monkeypatch.setattr(holy, "_play_link", play_link)

    top = hs.homepage_trending_top("h")

    assert sorted(seen) == [1, 3, 4]
    assert top["movie"][0]["play_url"] == "http://jf/1"
    assert top["movie"][0]["play_app"] == "jellyfin"
    assert "play_url" not in top["movie"][1]
    assert "play_url" not in top["movie"][2]
    assert top["tv"][0]["play_url"] == "http://jf/4"


def test_missing_seerr_gives_empty_lists(monkeypatch):
    monkeypatch.setattr(hs.hp, "ApplicationCatalog", lambda: SimpleNamespace(get=lambda n: None))
    monkeypatch.setattr(hs.hp, "_running_names", lambda: set())
    monkeypatch.setattr(hs.hp, "_source_ready", lambda *a, **k: False)

    assert hs.homepage_trending_top("h") == {"movie": [], "tv": []}


def _admin_app(monkeypatch, allowed):
    calls = []

    def authenticate(request):
        if not allowed:
            raise HTTPException(401, "Sign in required.")
        calls.append(request.url.path)

    monkeypatch.setattr(homepage_routes.auth_manager, "authenticate_request", authenticate)
    monkeypatch.setattr(
        homepage_routes,
        "homepage_trending_top",
        lambda host, scheme: {"movie": [{"mediaId": 1}], "tv": [{"mediaId": 2}]},
    )
    app = FastAPI()
    app.include_router(homepage_routes.router)
    return TestClient(app), calls


def test_admin_route_needs_sign_in_and_returns_both_lists(monkeypatch):
    client, _ = _admin_app(monkeypatch, allowed=False)
    assert client.get("/api/homepage/trending/top").status_code == 401

    client, calls = _admin_app(monkeypatch, allowed=True)
    response = client.get("/api/homepage/trending/top")
    assert response.status_code == 200
    assert response.json() == {"movie": [{"mediaId": 1}], "tv": [{"mediaId": 2}]}
    assert response.headers["Cache-Control"] == "private, no-store"
    assert calls == ["/api/homepage/trending/top"]


def test_member_route_marks_library_titles_and_keeps_them(monkeypatch):
    seen_links = []

    def top(host, scheme, *, links=True):
        seen_links.append(links)
        def card(media_type, media_id, status, title):
            return {"mediaType": media_type, "mediaId": media_id, "title": title, "status": status, "detail": "2024"}

        return {
            "movie": [card("movie", 1, "available", "Owned"), card("movie", 2, "missing", "New")],
            "tv": [card("tv", 3, "partial", "Partly")],
        }

    monkeypatch.setattr(discovery, "homepage_trending_top", top)
    monkeypatch.setattr(discovery.auth_manager, "authenticate_member_request", lambda request: None)
    monkeypatch.setattr(
        discovery,
        "_seerr_client",
        lambda: _FakeSeerr({("movie", 2): set()}),
    )
    monkeypatch.setattr(
        discovery,
        "_member_availability",
        lambda request, titles: {("movie", 1): {}, ("tv", 3): {1: {1, 2}}},
    )
    monkeypatch.setattr(discovery, "_season_complete", lambda count, episodes: True)
    monkeypatch.setattr(discovery, "_mark_trending_series", lambda row, episodes, requested: row.update(partiallyAvailable=True))
    app = FastAPI()
    app.include_router(discovery.router)
    client = TestClient(app)

    body = client.get("/api/media-discovery/trending/top").json()

    assert seen_links == [False]
    assert [row["mediaId"] for row in body["movie"]] == [1, 2]
    assert body["movie"][0]["available"] is True
    assert "available" not in body["movie"][1]
    assert body["tv"][0]["partiallyAvailable"] is True
    assert "play_url" not in body["movie"][0]


class _FakeSeerr:
    def __init__(self, coverage):
        self.coverage = coverage

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def trending_request_coverage(self, titles):
        return self.coverage


def test_member_route_flags_requested_titles_and_returns_no_admin_fields(monkeypatch):
    def top(host, scheme, *, links=True):
        return {
            "movie": [
                {
                    "mediaType": "movie",
                    "mediaId": 1,
                    "title": "Requested",
                    "status": "missing",
                    "detail": "2024",
                    "url": "http://seerr/movie/1",
                    "play_url": "http://jf/1",
                    "play_app": "jellyfin",
                    "can_request": True,
                },
                {"mediaType": "movie", "mediaId": 2, "title": "Free", "status": "missing", "detail": "2024"},
            ],
            "tv": [],
        }

    monkeypatch.setattr(discovery, "homepage_trending_top", top)
    monkeypatch.setattr(discovery.auth_manager, "authenticate_member_request", lambda request: None)
    monkeypatch.setattr(discovery, "_seerr_client", lambda: _FakeSeerr({("movie", 1): {0}}))
    monkeypatch.setattr(discovery, "_member_availability", lambda request, titles: {})
    app = FastAPI()
    app.include_router(discovery.router)

    body = TestClient(app).get("/api/media-discovery/trending/top").json()

    requested, free = body["movie"]
    assert requested["requestUnavailable"] is True
    assert "hideFromTrending" not in requested
    assert "available" not in requested
    assert "requestUnavailable" not in free
    for row in body["movie"]:
        assert not set(row) & {"url", "play_url", "play_app", "can_request", "hideFromTrending"}
