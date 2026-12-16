"""The Cinema header: newest titles from the media server, for the administrator and for media accounts."""

from types import SimpleNamespace

import requests
from fastapi.testclient import TestClient

from core import cinema
from core.integrations import media_titles


def _reply(payload, status=200):
    return SimpleNamespace(status_code=status, json=lambda: payload)


def _jellyfin_row(ident, kind="Movie", backdrops=("b",), logo=True, tmdb="12"):
    return {
        "Id": ident,
        "Name": f"Title {ident}",
        "Type": kind,
        "ProductionYear": 2025,
        "BackdropImageTags": list(backdrops),
        "ImageTags": {"Logo": "l"} if logo else {},
        "ProviderIds": {"Tmdb": tmdb} if tmdb else {},
    }


def test_jellyfin_titles_skip_those_without_backdrop(monkeypatch):
    seen = {}

    def get(url, headers, params, **_):
        seen.update(params)
        return _reply(
            {
                "Items": [
                    _jellyfin_row("a"),
                    _jellyfin_row("b", backdrops=()),
                    _jellyfin_row("c", kind="Series", logo=False, tmdb=None),
                ]
            }
        )

    monkeypatch.setattr(media_titles.requests, "get", get)

    rows = media_titles.jellyfin_titles("http://127.0.0.1:8096", {}, None)

    assert rows == [
        {"id": "a", "title": "Title a", "mediaType": "movie", "year": 2025, "tmdbId": 12, "hasLogo": True},
        {"id": "c", "title": "Title c", "mediaType": "tv", "year": 2025, "tmdbId": None, "hasLogo": False},
    ]
    assert "UserId" not in seen
    media_titles.jellyfin_titles("http://127.0.0.1:8096", {}, "member")
    assert seen["UserId"] == "member"


def _plex_row(ident, added, art=True, kind="movie"):
    row = {
        "ratingKey": ident,
        "title": f"Title {ident}",
        "type": kind,
        "year": 2024,
        "addedAt": added,
        "Guid": [{"id": "imdb://tt1"}, {"id": "tmdb://99"}],
        "Image": [{"type": "clearLogo"}],
    }
    if art:
        row["art"] = f"/library/metadata/{ident}/art/1"
    return row


def test_plex_titles_merge_sections_by_added_date(monkeypatch):
    sections = {
        "1": [_plex_row("10", 300), _plex_row("11", 100), _plex_row("12", 500, art=False)],
        "2": [_plex_row("20", 400, kind="show"), _plex_row("21", 200, kind="show")],
    }

    def get(url, headers, params, **_):
        assert params["includeGuids"] == 1
        section = url.split("/sections/")[1].split("/")[0]
        return _reply({"MediaContainer": {"Metadata": sections[section]}})

    monkeypatch.setattr(media_titles.requests, "get", get)

    rows = media_titles.plex_titles("http://127.0.0.1:32400", {}, {"1", "2"}, limit=3)

    assert [row["id"] for row in rows] == ["20", "10", "21"]
    assert rows[0] == {"id": "20", "title": "Title 20", "mediaType": "tv", "year": 2024, "tmdbId": 99, "hasLogo": True}


def test_admin_titles_are_empty_when_the_media_server_is_down(monkeypatch):
    plugin = SimpleNamespace(port=8096, config_dir="/nowhere", name="jellyfin")
    monkeypatch.setattr(cinema.hp, "ApplicationCatalog", lambda: SimpleNamespace(has=lambda _: True, get=lambda _: plugin))
    monkeypatch.setattr(cinema.hp, "_running_names", lambda: {"jellyfin"})
    monkeypatch.setattr(cinema.hp, "get_application_api_key", lambda *_: "key")

    def down(*_, **__):
        raise requests.ConnectionError("asleep")

    monkeypatch.setattr(media_titles.requests, "get", down)

    assert cinema.admin_titles("nas", "http") == []


def test_admin_titles_carry_artwork_and_play_links(monkeypatch):
    plugin = SimpleNamespace(port=8096, config_dir="/nowhere", name="jellyfin")
    monkeypatch.setattr(cinema.hp, "ApplicationCatalog", lambda: SimpleNamespace(has=lambda _: True, get=lambda _: plugin))
    monkeypatch.setattr(cinema.hp, "_running_names", lambda: {"jellyfin"})
    monkeypatch.setattr(cinema.hp, "get_application_api_key", lambda *_: "key")
    monkeypatch.setattr(cinema.hp, "_web_url", lambda *_: "http://nas:8096")
    monkeypatch.setattr(media_titles.requests, "get", lambda *_, **__: _reply({"Items": [_jellyfin_row("a", logo=False)]}))

    (row,) = cinema.admin_titles("nas", "http")

    assert row["backdropUrl"] == "/api/homepage/art?source=jellyfin&item_id=a&image=Backdrop&fillWidth=1920&fillHeight=1080"
    assert row["logoUrl"] is None
    assert row["playUrl"] == "http://nas:8096/web/#/details?id=a"
    assert row["playProvider"] == "jellyfin"
    assert "hasLogo" not in row


def test_cinema_route_is_for_the_administrator_only(tmp_path, monkeypatch, signed_in):
    from api.app import create_app
    from api.routers import homepage
    from core.auth import auth_manager

    monkeypatch.setattr(homepage, "admin_titles", lambda *_: [{"id": "a"}])
    app = create_app()
    admin = TestClient(app)
    signed_in(admin)

    reply = admin.get("/api/homepage/cinema")
    assert reply.json() == {"items": [{"id": "a"}]}
    assert reply.headers["cache-control"] == "private, no-store"
    assert TestClient(app).get("/api/homepage/cinema").status_code == 401
    auth_manager.media_users.grant("jellyfin", "server-a", "42")
    member = auth_manager.issue_member_token("jellyfin", "server-a", "42")
    refused = TestClient(app).get("/api/homepage/cinema", headers={"Authorization": f"Bearer {member}"})
    assert refused.status_code == 403
