"""The Cinema header: newest titles from the media server, for the administrator and for media accounts."""

from types import SimpleNamespace

import pytest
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
    assert row["thumbUrl"] == "/api/homepage/art?source=jellyfin&item_id=a&image=Backdrop&fillWidth=256&fillHeight=144"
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


ITEM = "a" * 32


def _member_server(monkeypatch, provider, *, visible=True):
    """A media server as one member sees it; records every call."""
    from core.integrations import member_library

    calls = []
    monkeypatch.setattr(
        member_library, "ApplicationCatalog", lambda: SimpleNamespace(get=lambda _: SimpleNamespace(port=8096))
    )

    def get(url, headers=None, params=None, **_):
        path = url.split("8096", 1)[1]
        calls.append((path, headers, params or {}))
        if "/Images/" in path or "/art" in path or "/clearLogo" in path or path.startswith("/photo/"):
            return SimpleNamespace(
                status_code=200,
                headers={"Content-Type": "image/jpeg"},
                iter_content=lambda chunk_size: [b"picture"],
                close=lambda: None,
            )
        if path == "/System/Info/Public":
            return _reply({"Id": "server"})
        if path == "/identity":
            return SimpleNamespace(status_code=200, text='<MediaContainer machineIdentifier="server" />')
        if path == "/library/sections":
            return _reply({"MediaContainer": {"Directory": [{"key": "1", "type": "movie"}]}})
        if provider == "jellyfin":
            return _reply({"Items": [_jellyfin_row(ITEM)] if visible else []})
        if path.startswith("/library/metadata/"):
            row = _plex_row("10", 1) | {"librarySectionID": 1 if visible else 2}
            return _reply({"MediaContainer": {"Metadata": [row]}})
        return _reply({"MediaContainer": {"Metadata": [_plex_row("10", 1)]}})

    monkeypatch.setattr(member_library.requests, "get", get)
    return calls


@pytest.mark.parametrize("provider", ["jellyfin", "plex"])
def test_member_titles_use_the_member_token_and_user(monkeypatch, provider):
    from core.integrations import member_library

    calls = _member_server(monkeypatch, provider)

    rows = member_library.cinema_for_member(provider, "server", "member", "viewer-token")

    assert [row["title"] for row in rows] == ["Title " + (ITEM if provider == "jellyfin" else "10")]
    for path, headers, params in calls:
        if path != "/identity":
            assert "viewer-token" in " ".join(headers.values()), path
    if provider == "jellyfin":
        assert any(params.get("UserId") == "member" for _, _, params in calls)


@pytest.mark.parametrize("provider", ["jellyfin", "plex"])
@pytest.mark.parametrize("kind", ["backdrop", "logo"])
def test_member_is_refused_art_outside_their_libraries(monkeypatch, provider, kind):
    from fastapi import HTTPException

    from core.integrations import member_library

    calls = _member_server(monkeypatch, provider, visible=False)
    item = ITEM if provider == "jellyfin" else "10"

    with pytest.raises(HTTPException) as refused:
        member_library.art_for_member(provider, "server", "member", "viewer-token", item, kind)

    assert refused.value.status_code == 404
    assert not any("/Images/" in path or path.endswith(("/art/1", "/clearLogo")) for path, _, _ in calls)


@pytest.mark.parametrize(
    ("provider", "kind", "expected"),
    [
        ("jellyfin", "backdrop", f"/Items/{ITEM}/Images/Backdrop"),
        ("jellyfin", "logo", f"/Items/{ITEM}/Images/Logo"),
        ("plex", "backdrop", "/library/metadata/10/art/1"),
        ("plex", "logo", "/library/metadata/10/clearLogo"),
    ],
)
def test_member_art_reads_the_asked_picture(monkeypatch, provider, kind, expected):
    from core.integrations import member_library

    calls = _member_server(monkeypatch, provider)
    item = ITEM if provider == "jellyfin" else "10"

    assert member_library.art_for_member(provider, "server", "member", "viewer-token", item, kind)[0] == b"picture"
    assert calls[-1][0] == expected


def test_member_routes_are_private_and_bound_to_the_account(tmp_path, monkeypatch, signed_in):
    from api.app import create_app
    from api.routers import media_discovery
    from core.auth import auth_manager

    signed_in(TestClient(create_app()))
    auth_manager.media_users.grant("jellyfin", "server-a", "42")
    token = auth_manager.issue_member_token("jellyfin", "server-a", "42")
    monkeypatch.setattr(auth_manager, "member_library_token", lambda request: (auth_manager.authenticate_member_request(request), "viewer-token")[1])
    seen = []
    monkeypatch.setattr(
        media_discovery,
        "cinema_for_member",
        lambda *args: seen.append(args) or [{"id": ITEM, "title": "A", "mediaType": "movie", "year": 2025, "tmdbId": 1, "hasLogo": False}],
    )
    monkeypatch.setattr(media_discovery, "art_for_member", lambda *args: (b"picture", "image/jpeg"))
    member = TestClient(create_app(), headers={"Authorization": f"Bearer {token}"})

    reply = member.get("/api/media-discovery/cinema")
    (row,) = reply.json()["items"]

    assert seen == [("jellyfin", "server-a", "42", "viewer-token")]
    assert row["backdropUrl"] == f"/api/media-discovery/cinema/art/{ITEM}/backdrop"
    assert row["logoUrl"] is None and "hasLogo" not in row
    assert row["thumbUrl"] == f"/api/media-discovery/cinema/art/{ITEM}/thumb"
    assert row["playUrl"].endswith(f"/web/#/details?id={ITEM}")
    assert reply.headers["cache-control"] == "private, no-store"
    art = member.get(f"/api/media-discovery/cinema/art/{ITEM}/backdrop")
    assert art.content == b"picture"
    # The spec: cached privately, and never reused for another session.
    assert art.headers["cache-control"] == "private, max-age=3600"
    assert art.headers["vary"] == "Cookie, Authorization"
    assert member.get(f"/api/media-discovery/cinema/art/{ITEM}/thumb").status_code == 200
    assert art.headers["x-content-type-options"] == "nosniff"
    assert member.get(f"/api/media-discovery/cinema/art/{ITEM}/banner").status_code == 422
    assert TestClient(create_app()).get("/api/media-discovery/cinema").status_code == 401


@pytest.mark.parametrize("provider", ["jellyfin", "plex"])
def test_member_thumbnail_is_resized_by_the_server(monkeypatch, provider):
    from core.integrations import member_library

    calls = _member_server(monkeypatch, provider)
    item = ITEM if provider == "jellyfin" else "10"

    member_library.art_for_member(provider, "server", "member", "viewer-token", item, "thumb")

    path, headers, params = calls[-1]
    assert "viewer-token" in " ".join(headers.values())
    if provider == "jellyfin":
        assert path == f"/Items/{ITEM}/Images/Backdrop" and params["MaxWidth"] == 256
    else:
        assert path == "/photo/:/transcode"
        assert params["url"] == "/library/metadata/10/art/1" and params["width"] == 256


def test_plex_thumbnail_for_the_administrator_is_resized(monkeypatch):
    from core import homepage_media

    plugin = SimpleNamespace(port=32400, config_dir="/nowhere", name="plex")
    monkeypatch.setattr(homepage_media.hp, "ApplicationCatalog", lambda: SimpleNamespace(has=lambda _: True, get=lambda _: plugin))
    monkeypatch.setattr(homepage_media.hp, "_running_names", lambda: {"plex"})
    monkeypatch.setattr(
        homepage_media, "PlexClient", lambda **_: SimpleNamespace(base_url="http://127.0.0.1:32400", _headers=lambda: {})
    )
    calls = []
    monkeypatch.setattr(
        homepage_media.hp,
        "_fetch_bytes",
        lambda url, headers=None, params=None: calls.append((url, params)) or (b"picture", "image/jpeg", ""),
    )

    homepage_media.homepage_art("plex", "10", "Backdrop", 256, 144)
    homepage_media.homepage_art("plex", "10", "Backdrop", 1920, 1080)

    assert calls[0][0] == "http://127.0.0.1:32400/photo/:/transcode"
    assert calls[0][1]["url"] == "/library/metadata/10/art"
    assert calls[1][0] == "http://127.0.0.1:32400/library/metadata/10/art"


def test_admin_titles_come_from_plex_when_jellyfin_has_none(monkeypatch):
    monkeypatch.setattr(
        cinema.hp,
        "ApplicationCatalog",
        lambda: SimpleNamespace(has=lambda _: True, get=lambda name: SimpleNamespace(name=name)),
    )
    monkeypatch.setattr(cinema.hp, "_running_names", lambda: {"jellyfin", "plex"})
    plex = [{"id": "10", "title": "A", "mediaType": "movie", "year": 2025, "tmdbId": 1, "hasLogo": False}]
    monkeypatch.setattr(cinema, "_plex", lambda *_: [dict(row) for row in plex])
    for answer in ([], None):

        def jellyfin(*_, answer=answer):
            if answer is None:
                raise requests.ConnectionError("starting")
            return answer

        monkeypatch.setattr(cinema, "_jellyfin", jellyfin)
        (row,) = cinema.admin_titles("nas", "http")
        assert row["playProvider"] == "plex"
