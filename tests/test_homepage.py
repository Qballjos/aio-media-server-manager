"""Household homepage snapshot, search, and Seerr request helpers."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from datetime import date, datetime, timedelta, timezone
import threading

import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from core.auth import auth_manager
from core.homepage import (
    calendar_fetch_span,
    homepage_title,
    clear_homepage_snapshot_cache,
    collapse_recent_series,
    homepage_downloads,
    homepage_recent,
    clear_prowlarr_grab_cache,
    homepage_prowlarr_grab,
    homepage_request,
    homepage_request_options,
    homepage_search,
    homepage_snapshot,
    homepage_trending,
    month_calendar_span,
)
from core.settings import Settings


def _plugin(
    name: str,
    port: int,
    config_dir,
    *,
    daemon: bool = True,
    installed: bool = True,
    display: str | None = None,
    category: str = "automation",
):
    plugin = SimpleNamespace(
        name=name,
        port=port,
        config_dir=config_dir,
        manifest=SimpleNamespace(
            display_name=display or name.title(),
            daemon=daemon,
            category=SimpleNamespace(value=category),
        ),
    )
    plugin.is_installed = lambda: installed
    return plugin


class FakeCatalog:
    def __init__(self, plugins: list):
        self._plugins = {plugin.name: plugin for plugin in plugins}

    def all_plugins(self):
        return list(self._plugins.values())

    def has(self, name: str) -> bool:
        return name in self._plugins

    def get(self, name: str):
        return self._plugins[name]


@pytest.fixture(autouse=True)
def _clear_homepage_cache():
    clear_homepage_snapshot_cache()
    clear_prowlarr_grab_cache()
    yield
    clear_homepage_snapshot_cache()
    clear_prowlarr_grab_cache()


def test_calendar_fetch_span_covers_adjacent_months():
    start, end = calendar_fetch_span(date(2026, 9, 30))
    assert start == date(2026, 7, 27)
    assert start.weekday() == 0
    assert end == date(2026, 11, 1)
    assert end.weekday() == 6
    assert start < date(2026, 8, 1) <= date(2026, 10, 31) < end


def test_month_calendar_span_is_monday_to_sunday():
    start, end = month_calendar_span(date(2026, 9, 24))
    assert start == date(2026, 8, 31)
    assert start.weekday() == 0
    assert end == date(2026, 10, 4)
    assert end.weekday() == 6


def test_homepage_public_urls_use_subdomains(tmp_path, monkeypatch):
    from core.public_hostnames import save_hostnames
    from core.settings import settings as live_settings

    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "dl",
        media_dir=tmp_path / "media",
        public_app_base_domain="example.com",
    )
    save_hostnames({"sonarr": {"subdomain": "tv", "enabled": True}}, app_settings=cfg)
    monkeypatch.setattr("core.app_web_url.settings", cfg)
    monkeypatch.setattr("core.public_hostnames.settings", cfg)
    monkeypatch.setattr(live_settings, "public_app_base_domain", "example.com")
    monkeypatch.setattr(live_settings, "config_dir", cfg.config_dir)

    catalog = FakeCatalog([_plugin("sonarr", 8989, tmp_path)])
    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"sonarr"}),
        patch("core.homepage._process_states", return_value={}),
    ):
        snap = homepage_snapshot("media.example.com", force=True, scheme="https")
    assert snap["apps"][0]["url"] == "https://tv.example.com"


def test_homepage_snapshot_reuses_memory_cache(tmp_path):
    catalog = FakeCatalog([_plugin("sonarr", 8989, tmp_path)])
    calls = {"n": 0}

    def fake_fetch(*_args, **_kwargs):
        calls["n"] += 1
        return ([], None)

    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"sonarr"}),
        patch("core.homepage.get_application_api_key", return_value="k"),
        patch("core.homepage._fetch_json", side_effect=fake_fetch),
    ):
        first = homepage_snapshot("nas.local", force=True)
        second = homepage_snapshot("nas.local")
        forced = homepage_snapshot("nas.local", force=True)
        other_host = homepage_snapshot("other.local", force=True)
    assert first["calendar"] == second["calendar"]
    assert calls["n"] == 3
    assert forced["apps"][0]["url"].startswith("http://nas.local:")
    assert other_host["apps"][0]["url"].startswith("http://other.local:")


def test_homepage_cold_miss_returns_launcher_immediately(tmp_path, monkeypatch):
    catalog = FakeCatalog([_plugin("sonarr", 8989, tmp_path)])
    started = []
    real_thread = threading.Thread

    def fake_thread(*args, **kwargs):
        name = kwargs.get("name") or ""
        if str(name).startswith("homepage-refresh-"):
            started.append(kwargs.get("target"))
            return SimpleNamespace(start=lambda: None)
        return real_thread(*args, **kwargs)

    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"sonarr"}),
        patch("core.homepage.get_application_api_key", return_value="k"),
        patch("core.homepage._fetch_json", return_value=([], None)),
        patch("threading.Thread", side_effect=fake_thread),
    ):
        snap = homepage_snapshot("nas.local")
    assert snap["apps"]
    assert snap.get("partial") is True
    assert snap["calendar"] == []
    assert started


def test_homepage_stale_snapshot_returns_immediately(tmp_path, monkeypatch):
    catalog = FakeCatalog([_plugin("sonarr", 8989, tmp_path)])
    monkeypatch.setattr("core.homepage._CACHE_TTL", 0.0)
    started = []
    real_thread = threading.Thread

    def fake_thread(*args, **kwargs):
        name = kwargs.get("name") or ""
        if str(name).startswith("homepage-refresh-"):
            started.append(kwargs.get("target"))
            return SimpleNamespace(start=lambda: None)
        return real_thread(*args, **kwargs)

    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"sonarr"}),
        patch("core.homepage.get_application_api_key", return_value="k"),
        patch("core.homepage._fetch_json", return_value=([], None)),
        patch("threading.Thread", side_effect=fake_thread),
    ):
        homepage_snapshot("nas.local")
        stale = homepage_snapshot("nas.local")
        fresh = homepage_snapshot("nas.local", force=True)
    from core import homepage as homepage_mod

    # Old data says so, and the browser asks again at once instead of at its next poll.
    assert stale["stale"] is True
    assert "stale" not in fresh

    assert started == [homepage_mod._refresh_snapshot]


def test_homepage_hides_uninstalled_and_cli_apps(tmp_path):
    catalog = FakeCatalog(
        [
            _plugin("sonarr", 8989, tmp_path),
            _plugin("recyclarr", 19001, tmp_path, daemon=False),
            _plugin("flaresolverr", 8191, tmp_path, category="indexers"),
            _plugin("lidarr", 8686, tmp_path, installed=False),
        ]
    )
    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"sonarr"}),
        patch("core.homepage._get_json", return_value=None),
        patch("core.homepage.get_application_api_key", return_value=None),
    ):
        snap = homepage_snapshot("192.168.2.10", force=True)
    names = [item["name"] for item in snap["apps"]]
    assert names == ["sonarr"]
    assert snap["apps"][0]["url"] == "http://192.168.2.10:8989"
    assert snap["apps"][0]["running"] is True
    assert snap["apps"][0]["sick"] is False
    assert snap["apps"][0]["category"] == "automation"
    assert snap["calendar"] == []
    assert snap["downloads"] == []
    assert snap["recent"] == []
    assert snap["requests"] == []
    assert snap["trending"] == []
    assert snap["seerr"]["available"] is False
    notes = {
        (item["widget"], item["source"], item["state"]): item["detail"]
        for item in snap["widgets"]
    }
    assert notes[("calendar", "sonarr", "error")] == "running but no API key yet"
    assert notes[("calendar", "radarr", "skipped")] == "not installed"
    assert notes[("downloads", "sabnzbd", "skipped")] == "not installed"
    assert notes[("recent", "jellyfin", "skipped")] == "not installed"
    assert notes[("trending", "seerr", "skipped")] == "not installed"
    assert notes[("search", "seerr", "skipped")] == "not installed"


def test_homepage_launcher_groups_by_category(tmp_path):
    catalog = FakeCatalog(
        [
            _plugin("sonarr", 8989, tmp_path, category="automation"),
            _plugin("jellyfin", 8096, tmp_path, category="media"),
            _plugin("plex", 32400, tmp_path, category="media"),
            _plugin("seerr", 5055, tmp_path, category="requests"),
            _plugin("flaresolverr", 8191, tmp_path, category="indexers"),
        ]
    )
    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch(
            "core.homepage._running_names",
            return_value={"sonarr", "jellyfin", "seerr", "flaresolverr"},
        ),
        patch("core.homepage.get_application_api_key", return_value=None),
        patch("core.homepage._fetch_json", return_value=(None, "skipped")),
    ):
        snap = homepage_snapshot("nas.local")
    assert [item["name"] for item in snap["apps"]] == [
        "jellyfin",
        "plex",
        "seerr",
        "sonarr",
    ]
    assert [item["category"] for item in snap["apps"]] == [
        "media",
        "media",
        "requests",
        "automation",
    ]
    assert snap["apps"][1]["url"] == "http://nas.local:32400/web/index.html"


def test_homepage_launcher_marks_crash_loop_sick(tmp_path):
    catalog = FakeCatalog(
        [
            _plugin("sonarr", 8989, tmp_path),
            _plugin("radarr", 7878, tmp_path),
        ]
    )
    clear_homepage_snapshot_cache()
    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"radarr"}),
        patch(
            "core.homepage._process_states",
            return_value={
                "sonarr": {
                    "name": "sonarr",
                    "state": "crash_loop",
                    "is_crash_loop": True,
                },
                "radarr": {
                    "name": "radarr",
                    "state": "running",
                    "is_crash_loop": False,
                },
            },
        ),
        patch("core.homepage.get_application_api_key", return_value=None),
        patch("core.homepage._fetch_json", return_value=(None, "skipped")),
    ):
        snap = homepage_snapshot("crash-loop.local")
    by_name = {item["name"]: item for item in snap["apps"]}
    assert by_name["sonarr"]["running"] is False
    assert by_name["sonarr"]["sick"] is True
    assert by_name["radarr"]["running"] is True
    assert by_name["radarr"]["sick"] is False


def test_homepage_downloads_include_speed(tmp_path):
    catalog = FakeCatalog([_plugin("sabnzbd", 8085, tmp_path, category="downloading")])
    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"sabnzbd"}),
        patch("core.homepage.get_application_api_key", return_value="k"),
        patch(
            "core.homepage._fetch_json",
            return_value=(
                {
                    "queue": {
                        "kbpersec": "1500.0",
                        "slots": [
                            {
                                "filename": "Show.nzb",
                                "status": "Downloading",
                                "percentage": "42.2",
                                "kbpersec": "1500.0",
                                "timeleft": "0:12:04",
                            }
                        ],
                    }
                },
                None,
            ),
        ),
    ):
        data = homepage_downloads()
        snap = homepage_snapshot("nas.local", force=True)
    item = data["downloads"][0]
    assert item["title"] == "Show.nzb"
    assert item["progress"] == 42
    assert item["speed_bps"] == 1_500_000
    assert item["eta"] == "0:12:04"
    assert snap["downloads"][0]["speed_bps"] == 1_500_000


@pytest.mark.parametrize(
    ("season", "episode", "finale_type", "milestones"),
    [
        (1, 1, "series", ["series-premiere", "series-finale"]),
        (2, 1, None, ["season-premiere"]),
        (2, 8, "season", ["season-finale"]),
        (0, 1, None, []),
        (1, 2, None, []),
    ],
)
def test_homepage_calendar_from_sonarr(
    tmp_path, season, episode, finale_type, milestones
):
    catalog = FakeCatalog([_plugin("sonarr", 8989, tmp_path)])
    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"sonarr"}),
        patch("core.homepage.get_application_api_key", return_value="k"),
        patch(
            "core.homepage._fetch_json",
            return_value=(
                [
                    {
                        "title": "Pilot",
                        "seasonNumber": season,
                        "episodeNumber": episode,
                        "finaleType": finale_type,
                        "airDateUtc": "2026-09-24T20:00:00Z",
                        "hasFile": False,
                        "series": {
                            "title": "Example Show",
                            "titleSlug": "example-show",
                            "tvdbId": 10,
                        },
                    }
                ],
                None,
            ),
        ) as fetch,
    ):
        snap = homepage_snapshot("host.local", force=True)
    assert fetch.call_args.kwargs["params"]["end"].endswith("T23:59:59.999999Z")
    assert snap["calendar"][0]["title"] == "Example Show"
    assert f"S{season:02d}E{episode:02d}" in snap["calendar"][0]["detail"]
    assert snap["calendar"][0].get("milestones", []) == milestones
    assert "Pilot" in snap["calendar"][0]["detail"]
    assert snap["calendar"][0]["has_file"] is False
    assert snap["calendar"][0]["when"].startswith("2026-09-24T20:00:00")
    assert snap["calendar"][0]["source"] == "sonarr"
    assert snap["calendar"][0]["url"].endswith("/series/example-show")
    assert "play_url" not in snap["calendar"][0]
    sonarr_note = next(item for item in snap["widgets"] if item["source"] == "sonarr")
    assert sonarr_note["state"] == "ok"
    assert sonarr_note["count"] == 1


def test_homepage_calendar_opens_downloaded_title_on_jellyfin(tmp_path):
    catalog = FakeCatalog(
        [
            _plugin("sonarr", 8989, tmp_path),
            _plugin("radarr", 7878, tmp_path),
            _plugin("jellyfin", 8096, tmp_path, category="media"),
        ]
    )

    def fetch(url, **_kwargs):
        if ":8989" in url:
            return (
                [
                    {
                        "title": "Pilot",
                        "seasonNumber": 1,
                        "episodeNumber": 2,
                        "tvdbId": 99,
                        "airDateUtc": "2026-09-24T20:00:00Z",
                        "hasFile": True,
                        "series": {
                            "title": "Example Show",
                            "titleSlug": "example-show",
                            "tvdbId": 10,
                        },
                    }
                ],
                None,
            )
        if ":7878" in url:
            return (
                [
                    {
                        "title": "Dune",
                        "year": 2021,
                        "titleSlug": "dune-2021",
                        "tmdbId": 438631,
                        "hasFile": True,
                        "digitalRelease": f"{date.today().isoformat()}T00:00:00Z",
                    }
                ],
                None,
            )
        if "/Items" in url:
            return (
                {
                    "Items": [
                        {
                            "Id": "ep1",
                            "Type": "Episode",
                            "SeriesId": "show1",
                            "SeriesName": "Example Show",
                            "ParentIndexNumber": 1,
                            "IndexNumber": 2,
                            "ProviderIds": {"Tvdb": "99"},
                        },
                        {
                            "Id": "mov1",
                            "Type": "Movie",
                            "Name": "Dune",
                            "ProductionYear": 2021,
                            "ProviderIds": {"Tmdb": "438631"},
                        },
                    ]
                },
                None,
            )
        return (None, "unexpected")

    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch(
            "core.homepage._running_names",
            return_value={"sonarr", "radarr", "jellyfin"},
        ),
        patch("core.homepage.get_application_api_key", return_value="k"),
        patch("core.homepage._fetch_json", side_effect=fetch),
    ):
        snap = homepage_snapshot("host.local", force=True)
    by_source = {item["source"]: item for item in snap["calendar"]}
    episode = by_source["sonarr"]
    assert episode["url"].endswith("/series/example-show")
    assert episode["play_app"] == "jellyfin"
    assert "id=ep1" in episode["play_url"]
    assert "id=show1" in episode["series_play_url"]
    movie = by_source["radarr"]
    assert movie["url"].endswith("/movie/dune-2021")
    assert movie["play_app"] == "jellyfin"
    assert "id=mov1" in movie["play_url"]


def test_calendar_plex_guid_ids_skip_series_paths():
    from core.homepage import _plex_guid_ids

    assert _plex_guid_ids({"Guid": [{"id": "tvdb://99"}, {"id": "tmdb://5"}]}) == {
        "tvdb": 99,
        "tmdb": 5,
    }
    assert (
        _plex_guid_ids(
            {"guid": "plex://episode/abc", "Guid": [{"id": "tvdb://12/1/2"}]}
        )
        == {}
    )


def test_homepage_jellyfin_recent_has_poster_proxy(tmp_path):
    catalog = FakeCatalog([_plugin("jellyfin", 8096, tmp_path)])
    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"jellyfin"}),
        patch("core.homepage.get_application_api_key", return_value="k"),
        patch(
            "core.homepage._fetch_json",
            return_value=(
                {
                    "Items": [
                        {
                            "Id": "abc",
                            "Name": "Dune",
                            "Type": "Movie",
                            "ProductionYear": 2021,
                            "DateCreated": "2026-09-01",
                        }
                    ]
                },
                None,
            ),
        ),
    ):
        snap = homepage_snapshot("nas.local", force=True)
    assert snap["recent"][0]["title"] == "Dune"
    assert snap["recent"][0]["poster"].startswith("/api/homepage/art?source=jellyfin")
    assert "abc" in snap["recent"][0]["poster"]


def test_homepage_jellyfin_recent_skips_virtual_placeholder_episodes(tmp_path):
    catalog = FakeCatalog([_plugin("jellyfin", 8096, tmp_path)])
    rows = [
        {
            "Id": "v1",
            "Name": "Missing",
            "Type": "Episode",
            "SeriesName": "Bleach",
            "SeriesId": "s1",
            "LocationType": "Virtual",
            "DateCreated": "2026-12-05T10:00:48",
        },
        {
            "Id": "r1",
            "Name": "Real",
            "Type": "Movie",
            "ProductionYear": 2021,
            "DateCreated": "2026-09-01",
        },
    ]
    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"jellyfin"}),
        patch("core.homepage.get_application_api_key", return_value="k"),
        patch(
            "core.homepage._fetch_json", return_value=({"Items": rows}, None)
        ) as fetch,
    ):
        snap = homepage_snapshot("nas.local", force=True)
    assert [item["title"] for item in snap["recent"]] == ["Real"]
    assert any(
        c.kwargs.get("params", {}).get("IsMissing") == "false"
        for c in fetch.call_args_list
    )


def _episode(series: str, season: int, episode: int, when: str, **extra):
    item = {
        "source": "jellyfin",
        "title": series,
        "detail": f"S{season:02d}E{episode:02d}",
        "when": when,
        "poster": "/p",
        "url": f"http://nas/web/#/details?id=e{episode}",
        "_kind": "episode",
        "_series_id": series,
        "_season": season,
        "_episode": episode,
        "_season_id": "season-1",
    }
    item.update(extra)
    return item


def test_collapse_full_season_hides_member_episodes():
    when = "2026-09-30T20:00:00"
    rows = [_episode("Severance", 1, n, when) for n in range(1, 5)]
    rows.append(
        {
            "source": "jellyfin",
            "title": "Dune",
            "detail": "2021",
            "when": "2026-09-29T12:00:00",
            "poster": "/dune",
            "url": "http://nas/web/#/details?id=dune",
            "_kind": "movie",
        }
    )
    out = collapse_recent_series(rows)
    assert [item["title"] for item in out] == ["Severance", "Dune"]
    assert [item["mediaType"] for item in out] == ["tv", "movie"]
    assert [item["id"] for item in out] == [
        "Severance",
        "",
    ]  # the series id later title pages match on
    assert out[0]["detail"] == "Season 01"
    assert out[0]["url"].endswith("id=season-1")


def test_collapse_folds_a_partial_season_and_keeps_a_lone_episode():
    rows = [
        _episode("Show", 1, 4, "2026-09-30T20:00:00"),
        _episode("Show", 1, 5, "2026-09-30T20:01:00"),
        _episode("Other", 2, 1, "2026-09-29T18:00:00"),
        _episode("Show", 1, 6, "2026-09-20T10:00:00"),
    ]
    out = collapse_recent_series(rows)
    assert [(item["title"], item["detail"]) for item in out] == [
        ("Show", "Season 01 · 3 episodes"),
        ("Other", "S02E01"),
    ]
    assert (out[0]["seasonNumber"], out[0]["episodeFrom"], out[0]["episodeTo"]) == (
        1,
        4,
        6,
    )
    assert (out[1]["seasonNumber"], out[1]["episodeFrom"], out[1]["episodeTo"]) == (
        2,
        1,
        1,
    )
    assert out[0]["when"] == "2026-09-30T20:01:00"


def test_collapse_shows_one_tile_for_a_series_across_seasons():
    rows = [
        _episode(
            "Friends",
            3,
            n,
            f"2026-10-11T1{n % 10}:00:00",
            _series_id="friends",
            _season_id="s3",
        )
        for n in (1, 5, 9, 12, 19)
    ] + [
        _episode(
            "Friends",
            2,
            n,
            "2026-10-11T08:00:00",
            _series_id="friends",
            _season_id="s2",
        )
        for n in (20, 21, 22, 23, 24)
    ]
    rows.append(
        {
            "source": "jellyfin",
            "title": "Friends",
            "detail": "Season 04",
            "when": "2026-10-11T21:00:00",
            "poster": "/p",
            "url": "http://nas/web/#/details?id=s4",
            "_kind": "season",
            "_series_id": "friends",
            "_season": 4,
            "_season_id": "s4",
        }
    )
    out = collapse_recent_series(rows)
    assert len(out) == 1
    assert out[0]["detail"] == "3 seasons"
    assert out[0]["url"].endswith("id=friends")


def test_homepage_jellyfin_full_season_is_one_tile(tmp_path):
    catalog = FakeCatalog([_plugin("jellyfin", 8096, tmp_path)])
    items = [
        {
            "Id": f"e{n}",
            "Type": "Episode",
            "Name": f"Episode {n}",
            "SeriesName": "Severance",
            "SeriesId": "show1",
            "ParentId": "s1",
            "ParentIndexNumber": 1,
            "IndexNumber": n,
            "DateCreated": "2026-09-30T20:00:00",
        }
        for n in range(1, 5)
    ]
    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"jellyfin"}),
        patch("core.homepage.get_application_api_key", return_value="k"),
        patch("core.homepage._fetch_json", return_value=({"Items": items}, None)),
    ):
        snap = homepage_snapshot("nas.local", force=True)
    assert len(snap["recent"]) == 1
    assert snap["recent"][0]["title"] == "Severance"
    assert snap["recent"][0]["detail"] == "Season 01"


def test_homepage_jellyfin_whole_series_does_not_push_out_the_rest(tmp_path):
    catalog = FakeCatalog([_plugin("jellyfin", 8096, tmp_path)])
    friends = [
        {
            "Id": f"f{n}",
            "Type": "Episode",
            "SeriesName": "Friends",
            "SeriesId": "friends",
            "ParentIndexNumber": n // 24 + 1,
            "IndexNumber": n % 24 + 1,
            "DateCreated": "2026-10-22T12:14",
        }
        for n in range(240)
    ]
    older = [
        {
            "Id": "r1",
            "Type": "Episode",
            "SeriesName": "Reacher",
            "SeriesId": "reacher",
            "ParentIndexNumber": 3,
            "IndexNumber": 1,
            "DateCreated": "2026-10-16T23:06",
        },
        {
            "Id": "dune",
            "Type": "Movie",
            "Name": "Dune",
            "DateCreated": "2026-10-12T12:00",
        },
    ]
    library = friends + older

    def fake_fetch(url, **kwargs):
        start, limit = int(kwargs["params"]["StartIndex"]), int(
            kwargs["params"]["Limit"]
        )
        return {"Items": library[start : start + limit]}, None

    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"jellyfin"}),
        patch("core.homepage.get_application_api_key", return_value="k"),
        patch("core.homepage._fetch_json", side_effect=fake_fetch),
    ):
        snap = homepage_snapshot("nas.local", force=True)
    assert [item["title"] for item in snap["recent"]] == ["Friends", "Reacher", "Dune"]


def test_homepage_seerr_requests_row(tmp_path):
    catalog = FakeCatalog([_plugin("seerr", 5055, tmp_path)])

    def fake_fetch(url, **_kwargs):
        if "/request" in url and "/discover/" not in url:
            return (
                {
                    "results": [
                        {
                            "media": {"tmdbId": 42, "mediaType": "movie", "status": 2},
                            "requestedBy": {"displayName": "Qballjos"},
                        }
                    ]
                },
                None,
            )
        if "/discover/trending" in url:
            return ({"results": []}, None)
        if "/movie/42" in url:
            return ({"title": "Dune", "posterPath": "/x.jpg"}, None)
        return (None, "unexpected")

    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"seerr"}),
        patch("core.homepage.get_application_api_key", return_value="k"),
        patch("core.homepage._fetch_json", side_effect=fake_fetch),
    ):
        snap = homepage_snapshot("nas.local", force=True)
    assert snap["requests"][0]["title"] == "Dune"
    assert snap["requests"][0]["detail"] == "Qballjos"
    assert snap["requests"][0]["mediaType"] == "movie"
    assert snap["requests"][0]["status"] == "requested"
    assert snap["requests"][0]["poster"] == "https://image.tmdb.org/t/p/w185/x.jpg"


def test_homepage_seerr_requests_keep_unfinished(tmp_path):
    catalog = FakeCatalog([_plugin("seerr", 5055, tmp_path)])
    now = datetime.now(timezone.utc)
    old = (now - timedelta(days=40)).isoformat().replace("+00:00", "Z")
    fresh = (now - timedelta(days=2)).isoformat().replace("+00:00", "Z")

    def row(tmdb, media_status, updated, status=2):
        return {
            "status": status,
            "updatedAt": updated,
            "media": {"tmdbId": tmdb, "mediaType": "movie", "status": media_status},
        }

    def fake_fetch(url, **_kwargs):
        if "/request" in url and "/discover/" not in url:
            return (
                {
                    "results": [
                        row(1, 5, fresh, status=5),  # available, recent: keep
                        row(2, 5, old, status=5),  # available, old: drop
                        row(3, 4, old),  # partial, old: keep
                        row(4, 3, old),  # still downloading, old: keep
                        row(5, 1, old, status=3),  # declined, old: drop
                    ]
                },
                None,
            )
        if "/discover/trending" in url:
            return ({"results": []}, None)
        if "/movie/" in url:
            return ({"title": url.rsplit("/", 1)[-1]}, None)
        return (None, "unexpected")

    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"seerr"}),
        patch("core.homepage.get_application_api_key", return_value="k"),
        patch("core.homepage._fetch_json", side_effect=fake_fetch),
    ):
        snap = homepage_snapshot("nas.local", force=True)
    assert [item["mediaId"] for item in snap["requests"]] == [1, 3, 4]


def test_homepage_seerr_trending_row(tmp_path):
    catalog = FakeCatalog([_plugin("seerr", 5055, tmp_path)])

    def fake_fetch(url, **_kwargs):
        if "/discover/trending" in url:
            return (
                {
                    "results": [
                        {
                            "id": 99,
                            "mediaType": "movie",
                            "title": "Trending Hit",
                            "posterPath": "/t.jpg",
                            "backdropPath": "/wide.jpg",
                            "releaseDate": "2026-01-15",
                            "overview": "A court herbalist solves mysteries.",
                            "voteAverage": 8.2,
                            "voteCount": 400,
                            "mediaInfo": {"status": 1},
                        },
                        {
                            "id": 7,
                            "mediaType": "tv",
                            "name": "Hot Show",
                            "posterPath": "/s.jpg",
                            "firstAirDate": "2025-05-01",
                            "mediaInfo": {"status": 5},
                        },
                        {
                            "id": 13,
                            "mediaType": "movie",
                            "title": "Removed Title",
                            "mediaInfo": {"status": 7},
                        },
                        {"id": 3, "mediaType": "person", "name": "Someone"},
                    ]
                },
                None,
            )
        if "/request" in url:
            return ({"results": []}, None)
        return (None, "unexpected")

    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"seerr"}),
        patch("core.homepage.get_application_api_key", return_value="k"),
        patch("core.homepage._fetch_json", side_effect=fake_fetch),
    ):
        snap = homepage_snapshot("nas.local", force=True)
    assert len(snap["trending"]) == 3
    assert snap["trending"][0]["title"] == "Trending Hit"
    assert snap["trending"][0]["detail"] == "2026"
    assert snap["trending"][0]["can_request"] is True
    assert snap["trending"][0]["mediaId"] == 99
    assert snap["trending"][0]["overview"] == "A court herbalist solves mysteries."
    assert snap["trending"][0]["voteAverage"] == 8.2
    assert snap["trending"][0]["poster"] == "https://image.tmdb.org/t/p/w185/t.jpg"
    assert (
        snap["trending"][0]["backdrop"] == "https://image.tmdb.org/t/p/w1280/wide.jpg"
    )
    assert snap["trending"][1]["title"] == "Hot Show"
    assert snap["trending"][1]["backdrop"] == ""
    assert snap["trending"][1]["can_request"] is False
    assert snap["trending"][1]["status"] == "available"
    assert snap["trending"][2]["status"] == "deleted"
    assert snap["trending"][2]["can_request"] is True


def test_homepage_trending_fetches_the_asked_page(tmp_path):
    catalog = FakeCatalog([_plugin("seerr", 5055, tmp_path)])
    asked = []

    def fake_fetch(url, **kwargs):
        asked.append(kwargs["params"]["page"])
        return {
            "results": [
                {
                    "id": 42,
                    "mediaType": "movie",
                    "title": "Deep Cut",
                    "mediaInfo": {"status": 1},
                }
            ]
        }, None

    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"seerr"}),
        patch("core.homepage.get_application_api_key", return_value="k"),
        patch("core.homepage._fetch_json", side_effect=fake_fetch),
    ):
        out = homepage_trending("nas.local", 7)
    assert asked == ["7"]
    assert out["page"] == 7 and out["error"] is None
    assert [item["title"] for item in out["items"]] == ["Deep Cut"]

    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"seerr"}),
        patch("core.homepage.get_application_api_key", return_value="k"),
        patch("core.homepage._fetch_json", return_value=(None, "HTTP 500")),
    ):
        assert homepage_trending("nas.local", 8)["error"] == "HTTP 500"


def test_homepage_title_uses_seerr_overview_ratings_and_trailer(tmp_path):
    catalog = FakeCatalog([_plugin("seerr", 5055, tmp_path)])

    def fake_fetch(url, **_kwargs):
        if url.endswith("/ratingscombined"):
            return (
                {
                    "rt": {"criticsScore": 91, "audienceScore": 84},
                    "imdb": {
                        "criticsScore": 7.8,
                        "url": "https://www.imdb.com/title/tt1/",
                    },
                },
                None,
            )
        if url.endswith("/movie/99"):
            return (
                {
                    "title": "Trending Hit",
                    "overview": "A short  overview\nof the film.",
                    "releaseDate": "2026-01-15",
                    "posterPath": "/t.jpg",
                    "voteAverage": 7.43,
                    "voteCount": 1200,
                    "mediaInfo": {"status": 1},
                    "relatedVideos": [
                        {
                            "site": "YouTube",
                            "key": "teaser01abc",
                            "type": "Teaser",
                            "name": "Teaser",
                        },
                        {
                            "site": "YouTube",
                            "key": "clip0000001",
                            "type": "Clip",
                            "name": "Clip",
                        },
                        {
                            "site": "YouTube",
                            "key": "trailer0001",
                            "type": "Trailer",
                            "name": "Trailer",
                        },
                        {
                            "site": "YouTube",
                            "key": "official001",
                            "type": "Trailer",
                            "name": "Official Trailer",
                        },
                        {
                            "site": "Vimeo",
                            "key": "999",
                            "type": "Trailer",
                            "name": "Official Trailer",
                            "url": "https://vimeo.com/999",
                        },
                    ],
                },
                None,
            )
        return (None, "unexpected")

    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"seerr"}),
        patch("core.homepage.get_application_api_key", return_value="k"),
        patch("core.homepage._fetch_json", side_effect=fake_fetch),
    ):
        detail = homepage_title("nas.local", "http", "movie", 99)
    assert detail["ok"] is True
    assert detail["title"] == "Trending Hit"
    assert detail["overview"] == "A short overview of the film."
    assert detail["year"] == "2026"
    assert detail["voteAverage"] == 7.4
    assert detail["imdb"] == 7.8
    assert detail["rtCritics"] == 91
    assert detail["rtAudience"] == 84
    assert detail["trailer"] == "https://www.youtube.com/watch?v=official001"
    assert detail["poster"].endswith("/w342/t.jpg")
    assert detail["can_request"] is True
    assert detail["url"].endswith("/movie/99")


def test_homepage_title_reads_series_ratings_and_season_states(tmp_path):
    catalog = FakeCatalog([_plugin("seerr", 5055, tmp_path)])

    def fake_fetch(url, **_kwargs):
        if url.endswith("/ratings"):
            return ({"criticsScore": 85, "audienceScore": 86}, None)
        return (
            {
                "name": "Hot Show",
                "overview": "Weekly.",
                "firstAirDate": "2025-05-01",
                "voteAverage": 8,
                "voteCount": 10,
                "mediaInfo": {
                    "status": 4,
                    "seasons": [{"seasonNumber": 1, "status": 5}],
                    "requests": [
                        {"status": 1, "seasons": [{"seasonNumber": 2}]},
                        {"status": 2, "seasons": [{"seasonNumber": 3}]},
                        {"status": 3, "seasons": [{"seasonNumber": 4}]},
                        {"status": 1, "is4k": True, "seasons": [{"seasonNumber": 4}]},
                    ],
                },
                "seasons": [
                    {"seasonNumber": n, "airDate": f"202{n}-01-01", "episodeCount": 8}
                    for n in range(5)
                ],
                "inProduction": True,
                "lastAirDate": "2024-03-01",
                "genres": [{"id": 18, "name": "Drama"}],
                "backdropPath": "/b.jpg",
                "relatedVideos": [
                    {
                        "url": "https://www.youtube.com/watch?v=fromurl01",
                        "type": "Trailer",
                        "name": "Trailer",
                    }
                ],
            },
            None,
        )

    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"seerr"}),
        patch("core.homepage.get_application_api_key", return_value="k"),
        patch("core.homepage._fetch_json", side_effect=fake_fetch),
    ):
        detail = homepage_title("host.local", "http", "tv", 7)
    assert detail["imdb"] is None
    assert (detail["rtCritics"], detail["rtAudience"]) == (85, 86)
    assert detail["voteAverage"] == 8.0
    assert detail["trailer"] == "https://www.youtube.com/watch?v=fromurl01"
    assert detail["can_request"] is True
    assert detail["genres"] == ["Drama"]
    assert detail["backdrop"].endswith("/w1280/b.jpg")
    assert (detail["year"], detail["endYear"], detail["continuing"]) == ("2025", "2024", True)
    assert [(row["number"], row["state"]) for row in detail["seasons"]] == [
        (1, "library"),
        (2, "requested"),
        (3, "coming"),
        (4, ""),
    ]


def test_homepage_recent_pages_through_jellyfin_titles(tmp_path):
    catalog = FakeCatalog([_plugin("jellyfin", 8096, tmp_path)])
    asked = []

    def fake_fetch(url, **kwargs):
        asked.append(
            (kwargs["params"]["IncludeItemTypes"], kwargs["params"]["StartIndex"])
        )
        return {
            "Items": [
                {
                    "Type": "Series",
                    "Id": "show-1",
                    "Name": "Slow Horses",
                    "ProductionYear": 2022,
                    "DateCreated": "2026-10-22T09:00:00Z",
                },
                {
                    "Type": "Movie",
                    "Id": "movie-1",
                    "Name": "Brave",
                    "ProductionYear": 2012,
                    "DateCreated": "2026-10-21T09:00:00Z",
                },
            ]
        }, None

    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"jellyfin"}),
        patch("core.homepage.get_application_api_key", return_value="k"),
        patch("core.homepage._fetch_json", side_effect=fake_fetch),
    ):
        out = homepage_recent("nas.local", 3)
    assert asked == [("Series,Movie", "40")]
    assert out["page"] == 3 and out["error"] is None
    assert [
        (item["title"], item["id"], item["mediaType"], item["detail"])
        for item in out["items"]
    ] == [
        ("Slow Horses", "show-1", "tv", "2022"),
        ("Brave", "movie-1", "movie", "2012"),
    ]

    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value=set()),
    ):
        assert (
            homepage_recent("nas.local", 1)["items"] == []
        )  # Jellyfin stopped: the rail just ends


def test_homepage_widget_debug_http_error(tmp_path):
    catalog = FakeCatalog(
        [_plugin("sonarr", 8989, tmp_path), _plugin("radarr", 7878, tmp_path)]
    )
    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"sonarr", "radarr"}),
        patch("core.homepage.get_application_api_key", return_value="k"),
        patch("core.homepage._fetch_json", return_value=(None, "HTTP 401")),
    ):
        snap = homepage_snapshot("host.local", force=True)
    assert snap["calendar"] == []
    notes = {
        item["source"]: item for item in snap["widgets"] if item["widget"] == "calendar"
    }
    assert notes["sonarr"]["state"] == "error"
    assert notes["sonarr"]["detail"] == "HTTP 401"
    assert notes["radarr"]["detail"] == "HTTP 401"


def test_homepage_widget_debug_stopped_source(tmp_path):
    catalog = FakeCatalog([_plugin("jellyfin", 8096, tmp_path)])
    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value=set()),
        patch("core.homepage.get_application_api_key", return_value="k"),
    ):
        snap = homepage_snapshot("host.local", force=True)
    jelly = next(item for item in snap["widgets"] if item["source"] == "jellyfin")
    assert jelly["state"] == "skipped"
    assert jelly["detail"] == "stopped"


def test_homepage_search_requires_two_characters():
    assert homepage_search("host", "a")["results"] == []


def test_homepage_search_uses_seerr_when_running(tmp_path):
    catalog = FakeCatalog([_plugin("seerr", 5055, tmp_path)])
    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"seerr"}),
        patch("core.homepage.get_application_api_key", return_value="k"),
        patch(
            "core.homepage._fetch_json",
            return_value=(
                {
                    "results": [
                        {
                            "id": 42,
                            "mediaType": "movie",
                            "title": "Dune",
                            "releaseDate": "2021-01-01",
                            "posterPath": "/x.jpg",
                        },
                        {
                            "id": 7,
                            "mediaType": "tv",
                            "name": "Dune: Prophecy",
                            "mediaInfo": {"status": 5},
                        },
                        {"id": 9, "mediaType": "person", "name": "Denis Villeneuve"},
                    ]
                },
                None,
            ),
        ) as fetch,
    ):
        data = homepage_search("host", "dune part two")
    assert "query=dune%20part%20two" in fetch.call_args.args[0]
    assert data["seerr"] is True
    assert data["error"] is None
    assert len(data["results"]) == 2
    assert data["results"][0]["can_request"] is True
    assert data["results"][0]["status"] == "missing"
    assert data["results"][0]["mediaId"] == 42
    assert data["results"][0]["poster"] == "https://image.tmdb.org/t/p/w154/x.jpg"
    assert data["results"][1]["status"] == "available"
    assert data["results"][1]["can_request"] is False


def test_homepage_search_falls_back_when_seerr_rejects_key(tmp_path):
    catalog = FakeCatalog(
        [_plugin("seerr", 5055, tmp_path), _plugin("radarr", 7878, tmp_path)]
    )
    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"seerr", "radarr"}),
        patch("core.homepage.get_application_api_key", return_value="k"),
        patch("core.homepage._fetch_json", return_value=(None, "HTTP 401")),
        patch(
            "core.homepage._get_json",
            return_value=[
                {"tmdbId": 1, "id": 3, "hasFile": True, "title": "Dune", "year": 2021}
            ],
        ),
    ):
        data = homepage_search("host", "dune")
    assert data["seerr"] is False
    assert "401" in data["error"]
    assert data["results"][0]["status"] == "available"


def test_seerr_media_status_mapping():
    from core.homepage import seerr_media_status

    assert seerr_media_status({}) == "missing"
    assert seerr_media_status({"mediaInfo": {"status": 2}}) == "requested"
    assert seerr_media_status({"mediaInfo": {"status": 4}}) == "partial"
    assert seerr_media_status({"mediaInfo": {"status": 5}}) == "available"
    assert seerr_media_status({"mediaInfo": {"status": 7}}) == "deleted"
    assert seerr_media_status({"status": 2}) == "requested"
    assert seerr_media_status({"status": 5}) == "available"
    assert (
        seerr_media_status(
            {"mediaInfo": {"status": 1, "mediaAddedAt": "2026-10-11T22:17:21Z"}}
        )
        == "deleted"
    )
    assert (
        seerr_media_status({"mediaInfo": {"status": 1, "hasActiveRequest": True}})
        == "requested"
    )
    assert (
        seerr_media_status({"mediaInfo": {"status": 1, "requests": [{"status": 5}]}})
        == "requested"
    )
    assert seerr_media_status({"mediaInfo": {"status": 1}}) == "missing"


def test_homepage_search_prowlarr_hides_download_urls(tmp_path):
    catalog = FakeCatalog([_plugin("prowlarr", 9696, tmp_path)])
    release = {
        "guid": "abc",
        "indexerId": 3,
        "indexer": "Knaben",
        "title": "Some.Album.2024.FLAC",
        "size": 900_000_000,
        "protocol": "torrent",
        "seeders": 12,
        "downloadUrl": "magnet:?xt=urn:btih:secret",
    }
    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"prowlarr"}),
        patch("core.homepage._fetch_json", return_value=([release], None)),
    ):
        data = homepage_search("host", "album", "prowlarr")
    assert data["provider"] == "prowlarr"
    assert data["error"] is None
    assert data["results"][0]["title"] == "Some.Album.2024.FLAC"
    assert "Knaben" in data["results"][0]["detail"]
    assert "secret" not in str(data["results"])
    assert "downloadUrl" not in data["results"][0]
    token = data["results"][0]["token"]
    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"prowlarr"}),
        patch("core.homepage.requests.post") as posted,
    ):
        posted.return_value.status_code = 200
        posted.return_value.json.return_value = {}
        grabbed = homepage_prowlarr_grab(token)
    assert grabbed["ok"] is True
    sent = posted.call_args.kwargs["json"]
    assert sent["guid"] == "abc"
    assert sent["downloadUrl"].startswith("magnet:")


def test_homepage_prowlarr_grab_expired_token():
    assert homepage_prowlarr_grab("not-a-real-token")["ok"] is False


def test_request_options_when_a_movie_has_several_folders(tmp_path):
    catalog = FakeCatalog([_plugin("seerr", 5055, tmp_path)])

    def fake_fetch(url, **kwargs):
        if url.endswith("/service/radarr"):
            return (
                [
                    {
                        "id": 1,
                        "name": "Radarr",
                        "isDefault": True,
                        "activeProfileId": 6,
                        "activeDirectory": "/movies",
                    }
                ],
                None,
            )
        if url.endswith("/service/radarr/1"):
            return (
                {
                    "profiles": [
                        {"id": 6, "name": "HD-1080p"},
                        {"id": 7, "name": "Ultra-HD"},
                    ],
                    "tags": [{"id": 1, "label": "anime"}],
                    "rootFolders": [
                        {"id": 1, "path": "/movies"},
                        {"id": 2, "path": "/kids"},
                    ],
                },
                None,
            )
        return (None, "HTTP 404")

    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"seerr"}),
        patch("core.homepage.get_application_api_key", return_value="k"),
        patch("core.homepage._fetch_json", side_effect=fake_fetch),
    ):
        options = homepage_request_options("movie")
    assert options["needsChoice"] is True
    assert options["servers"][0]["folders"] == [{"path": "/movies"}, {"path": "/kids"}]
    assert options["servers"][0]["tags"] == [{"id": 1, "name": "anime"}]
    assert [profile["name"] for profile in options["servers"][0]["profiles"]] == [
        "HD-1080p",
        "Ultra-HD",
    ]


def test_request_options_skip_popup_for_one_folder_and_profile(tmp_path):
    catalog = FakeCatalog([_plugin("seerr", 5055, tmp_path)])

    def fake_fetch(url, **kwargs):
        if url.endswith("/service/radarr"):
            return (
                [
                    {
                        "id": 1,
                        "name": "Radarr",
                        "isDefault": True,
                        "activeProfileId": 6,
                        "activeDirectory": "/movies",
                    }
                ],
                None,
            )
        if url.endswith("/service/radarr/1"):
            return (
                {
                    "profiles": [{"id": 6, "name": "HD-1080p"}],
                    "rootFolders": [{"id": 1, "path": "/movies"}],
                },
                None,
            )
        return (None, "HTTP 404")

    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"seerr"}),
        patch("core.homepage.get_application_api_key", return_value="k"),
        patch("core.homepage._fetch_json", side_effect=fake_fetch),
    ):
        options = homepage_request_options("movie")
    assert options["needsChoice"] is False


def test_homepage_request_sends_chosen_folder_and_profile(tmp_path):
    catalog = FakeCatalog([_plugin("seerr", 5055, tmp_path)])
    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"seerr"}),
        patch("core.homepage.get_application_api_key", return_value="k"),
        patch("core.homepage.requests.post") as posted,
        patch("core.homepage.clear_homepage_snapshot_cache"),
    ):
        posted.return_value.status_code = 201
        posted.return_value.json.return_value = {}
        result = homepage_request(
            {
                "mediaType": "movie",
                "mediaId": 42,
                "serverId": 1,
                "profileId": 7,
                "rootFolder": "/kids",
            }
        )
    assert result["ok"] is True
    sent = posted.call_args.kwargs["json"]
    assert sent["profileId"] == 7
    assert sent["rootFolder"] == "/kids"
    assert sent["serverId"] == 1
    assert sent["mediaId"] == 42


def test_homepage_request_without_seerr(tmp_path):
    catalog = FakeCatalog([_plugin("sonarr", 8989, tmp_path)])
    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"sonarr"}),
    ):
        result = homepage_request({"mediaType": "movie", "mediaId": 1})
    assert result["ok"] is False


def test_homepage_api_requires_session(tmp_path, monkeypatch):
    test_settings = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "downloads",
        media_dir=tmp_path / "media",
        install_dir=tmp_path / "apps",
    )
    test_settings.initialise()
    monkeypatch.setattr(auth_manager, "_settings", test_settings)
    auth_manager._rate._hits.clear()
    client = TestClient(create_app())
    setup = client.post(
        "/api/auth/setup",
        json={
            "setup_token": auth_manager.ensure_setup_token(),
            "username": "admin",
            "email": "admin@example.com",
            "password": "StrongPassword123!",
        },
    )
    assert setup.status_code == 200
    client.cookies.clear()
    denied = client.get("/api/homepage")
    assert denied.status_code in (401, 403)

    token = setup.cookies["amm_access"]
    csrf = setup.json()["csrf_token"]
    with patch(
        "api.routers.homepage.homepage_snapshot",
        return_value={
            "apps": [],
            "calendar": [],
            "downloads": [],
            "recent": [],
            "seerr": {"available": False, "url": None},
        },
    ):
        ok = client.get(
            "/api/homepage",
            headers={"Authorization": f"Bearer {token}", "X-CSRF-Token": csrf},
        )
    assert ok.status_code == 200
    assert ok.json()["apps"] == []
    assert client.get("/api/homepage/calendar?start=2026-12-01").status_code in (
        401,
        403,
    )
    headers = {"Authorization": f"Bearer {token}"}
    query = "/api/homepage/calendar?start=2026-12-01"
    with patch(
        "api.routers.homepage.homepage_calendar", return_value={"items": [{}] * 401}
    ) as calendar:
        assert client.get(f"{query}&days=43", headers=headers).status_code == 422
        response = client.get(f"{query}&days=31", headers=headers)
        assert response.status_code == 200
        assert len(response.json()["items"]) == 401
        calendar.assert_called_once_with(
            "testserver", "http", date(2026, 12, 1), date(2026, 12, 31)
        )


def test_homepage_launcher_explains_why_apps_are_stopped(tmp_path, monkeypatch):
    from core.install_jobs import clear_jobs, set_job
    from core.settings import settings

    catalog = FakeCatalog(
        [
            _plugin("prowlarr", 9696, tmp_path, category="indexers"),
            _plugin("seerr", 5055, tmp_path, category="requests"),
            _plugin("sonarr", 8989, tmp_path),
            _plugin("radarr", 7878, tmp_path),
            _plugin("jellyfin", 8096, tmp_path, category="media"),
        ]
    )
    clear_jobs()
    set_job("seerr", "installing")
    set_job(
        "radarr", "configuring"
    )  # process already runs, post-install wiring still busy
    monkeypatch.setattr(settings, "vpn_enabled", True)
    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"radarr", "jellyfin"}),
        patch("core.homepage.vpn_manager.tunneled_apps_allowed", return_value=False),
        patch(
            "core.homepage.vpn_manager.status",
            return_value={"tunnel_up": False, "last_error": "handshake timed out"},
        ),
        patch("core.homepage.get_application_api_key", return_value=None),
        patch("core.homepage._fetch_json", return_value=(None, "skipped")),
    ):
        snap = homepage_snapshot("nas.local", force=True)
    clear_jobs()
    by_name = {
        item["name"]: (item["state"], item["state_label"]) for item in snap["apps"]
    }
    assert by_name["prowlarr"] == ("waiting_for_vpn", "Waiting for VPN")
    assert by_name["seerr"] == ("installing", "Installing…")
    assert by_name["sonarr"] == ("stopped", "Stopped")
    assert by_name["radarr"] == ("configuring", "Configuring…")
    assert by_name["jellyfin"] == ("running", "")
    assert snap["vpn"] == {
        "enabled": True,
        "tunnel_up": False,
        "waiting": ["prowlarr"],
        "last_error": "handshake timed out",
    }


def test_stale_snapshot_still_reports_live_launcher_state(tmp_path, monkeypatch):
    """A visitor who arrives after setup finished must not see tiles frozen in Configuring…"""
    from core.install_jobs import clear_jobs, set_job

    catalog = FakeCatalog([_plugin("seerr", 5055, tmp_path, category="requests")])
    monkeypatch.setattr("core.homepage._CACHE_TTL", 0.0)
    real_thread = threading.Thread

    def fake_thread(*args, **kwargs):
        if str(kwargs.get("name") or "").startswith("homepage-refresh-"):
            return SimpleNamespace(start=lambda: None)
        return real_thread(*args, **kwargs)

    clear_jobs()
    set_job("seerr", "configuring")
    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"seerr"}),
        patch("core.homepage.get_application_api_key", return_value=None),
        patch("core.homepage._fetch_json", return_value=(None, "skipped")),
        patch("threading.Thread", side_effect=fake_thread),
    ):
        first = homepage_snapshot("nas.local", force=True)
        assert first["apps"][0]["state"] == "configuring"
        set_job("seerr", "started")
        later = homepage_snapshot("nas.local")  # cache entry is stale now
    clear_jobs()
    assert later["apps"][0]["state"] == "running"
    assert later["apps"][0]["state_label"] == ""


def test_a_failing_source_keeps_the_last_good_items():
    from core.homepage import _keep_last_good

    fresh = {
        "recent": [],
        "trending": [],
        "requests": [],
        "calendar": [],
        "widgets": [
            {
                "widget": "recent",
                "source": "jellyfin",
                "state": "error",
                "detail": "timed out",
            },
            {
                "widget": "trending",
                "source": "seerr",
                "state": "error",
                "detail": "timed out",
            },
            {
                "widget": "requests",
                "source": "seerr",
                "state": "empty",
                "detail": "no requests",
            },
        ],
    }
    previous = {
        "recent": [{"title": "Friends"}],
        "trending": [],
        "requests": [{"title": "Old"}],
    }
    waiting = _keep_last_good(fresh, previous)
    assert fresh["recent"] == [
        {"title": "Friends"}
    ]  # kept instead of "Nothing recently added"
    assert waiting == [
        "trending"
    ]  # failed and nothing to fall back on: show it as loading
    assert fresh["requests"] == []  # really empty stays empty


def test_radarr_calendar_uses_earliest_home_release():
    from core.homepage import _parse_radarr_calendar

    rows = [
        {"title": "Cinema Only", "inCinemas": "2026-09-20T00:00:00Z"},
        {"title": "Physical Only", "physicalRelease": "2026-09-21T00:00:00Z"},
        {
            "title": "Digital",
            "inCinemas": "2026-08-01T00:00:00Z",
            "digitalRelease": "2026-09-24T00:00:00Z",
        },
    ]
    items = _parse_radarr_calendar(rows)
    assert [(item["title"], item["when"]) for item in items] == [
        ("Physical Only", "2026-09-21T00:00:00Z"),
        ("Digital", "2026-09-24T00:00:00Z"),
    ]
    both = _parse_radarr_calendar(
        [
            {
                "title": "Both",
                "digitalRelease": "2026-10-05T00:00:00Z",
                "physicalRelease": "2026-10-01T00:00:00Z",
            }
        ]
    )
    assert both[0]["when"] == "2026-10-01T00:00:00Z"


def test_collapse_sends_season_numbers_for_translation():
    rows = [_episode("Show", 0, n, f"2026-09-30T20:0{n}:00") for n in (1, 2)]
    out = collapse_recent_series(rows)
    assert out[0]["detail"] == "Specials · 2 episodes"
    assert (out[0]["seasonNumber"], out[0]["episodeCount"]) == (0, 2)

    rows = [
        _episode("Show", 1, 1, "2026-09-30T20:00:00"),
        _episode("Show", 2, 1, "2026-09-30T21:00:00"),
    ]
    assert collapse_recent_series(rows)[0]["seasonCount"] == 2


def test_seerr_details_fall_back_to_english_for_untranslated_titles():
    import core.homepage as homepage

    calls = []

    def fake_fetch(url, *, headers=None, params=None, timeout=None):
        calls.append(params)
        if params == {"language": "en"}:
            return {"name": "Devils' Crest"}, None
        return {
            "name": "デモンズ・クレスト",
            "originalName": "デモンズ・クレスト",
            "originalLanguage": "ja",
        }, None

    with patch.object(homepage, "_fetch_json", fake_fetch):
        assert (
            homepage.seerr_catalog_details("http://seerr/api/v1", {}, "tv", 1)["title"]
            == "Devils' Crest"
        )
    assert calls == [None, {"language": "en"}]


def test_seerr_details_keep_translated_titles_without_extra_request():
    import core.homepage as homepage

    calls = []

    def fake_fetch(url, *, headers=None, params=None, timeout=None):
        calls.append(params)
        return {
            "title": "Dune",
            "originalTitle": "Dune",
            "originalLanguage": "en",
        }, None

    with patch.object(homepage, "_fetch_json", fake_fetch):
        assert (
            homepage.seerr_catalog_details("http://seerr/api/v1", {}, "movie", 1)[
                "title"
            ]
            == "Dune"
        )
    assert calls == [None]


@pytest.fixture(autouse=True)
def _clear_seerr_details_cache():
    import core.homepage_seerr as homepage_seerr

    homepage_seerr._DETAILS_CACHE.clear()
    yield
    homepage_seerr._DETAILS_CACHE.clear()


def test_seerr_media_details_cache_keeps_titled_results_only(monkeypatch):
    import core.homepage_seerr as homepage_seerr

    calls = []

    def fake_details(base_url, headers, media_type, tmdb_id):
        calls.append(tmdb_id)
        return {"title": "Dune"} if tmdb_id == 1 else {}

    monkeypatch.setattr(homepage_seerr, "seerr_catalog_details", fake_details)
    plugin = SimpleNamespace(port=5055)

    for _ in range(2):
        assert homepage_seerr._seerr_media_details(plugin, {}, "movie", 1) == {
            "title": "Dune"
        }
    assert calls == [1]

    for _ in range(2):
        assert homepage_seerr._seerr_media_details(plugin, {}, "movie", 2) == {}
    assert calls == [1, 2, 2]


def _holyarrs_calendar_client(rows_by_from, calls, fail=False):
    """Fake HolyArrs client: rows_by_from maps a window's from date to its dates."""

    def request(method, path, data=None, timeout=0):
        calls.append(path)
        if fail:
            from core.integrations.holyarrs import HolyarrsError

            raise HolyarrsError("HolyArrs could not GET calendar.")
        start = path.split("from=")[1].split("&")[0]
        return {"dates": rows_by_from.get(start, [])}

    return SimpleNamespace(request=request)


def test_homepage_calendar_uses_holyarrs_when_arrs_absent(tmp_path):
    from core.homepage_agenda import homepage_calendar

    catalog = FakeCatalog([_plugin("holyarrs", 6262, tmp_path)])
    calls: list[str] = []
    row = {
        "title_id": 9,
        "name": "Sheriff Country",
        "year": 2025,
        "kind": "episode",
        "date": "2026-12-12T01:00:00Z",
        "season": 2,
        "episode": 7,
        "episode_name": "Stand Your Ground",
        "tmdb": "253391",
        "state": "better_wanted",
    }
    movie = {
        "title_id": 12,
        "name": "Example Movie",
        "year": 2026,
        "kind": "movie",
        "date": "2027-01-05T00:00:00Z",
        "tmdb": "555",
        "state": "wanted",
    }
    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"holyarrs"}),
        patch(
            "core.homepage_agenda.HolyarrsClient",
            return_value=_holyarrs_calendar_client(
                {"2026-12-01": [row], "2027-01-01": [movie]}, calls
            ),
        ),
    ):
        # 40 days crosses the 31-day window, so two requests go out.
        snap = homepage_calendar(
            "host.local", "http", date(2026, 12, 1), date(2027, 1, 9)
        )
    assert calls == [
        "calendar?from=2026-12-01&to=2026-12-31",
        "calendar?from=2027-01-01&to=2027-01-09",
    ]
    episode, film = snap["items"][0], snap["items"][1]
    assert episode["source"] == "holyarrs"
    assert episode["kind"] == "episode"
    assert episode["title"] == "Sheriff Country"
    assert episode["detail"] == "S02E07 Stand Your Ground"
    assert episode["has_file"] is True
    assert episode["when"] == "2026-12-12T01:00:00Z"
    assert episode["url"] == "http://host.local:6262/library/9"
    assert film["kind"] == "movie"
    assert film["has_file"] is False
    assert film["url"] == "http://host.local:6262/library/12"
    note = next(item for item in snap["widgets"] if item["source"] == "holyarrs")
    assert note["state"] == "ok"
    assert note["count"] == 2


def test_homepage_calendar_holyarrs_failure_does_not_break(tmp_path):
    from core.homepage_agenda import homepage_calendar

    catalog = FakeCatalog([_plugin("holyarrs", 6262, tmp_path)])
    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"holyarrs"}),
        patch(
            "core.homepage_agenda.HolyarrsClient",
            return_value=_holyarrs_calendar_client({}, [], fail=True),
        ),
    ):
        snap = homepage_calendar("host.local", "http", date(2026, 12, 1), date(2026, 12, 7))
    assert snap["items"] == []
    note = next(item for item in snap["widgets"] if item["source"] == "holyarrs")
    assert note["state"] == "error"


def test_homepage_calendar_ignores_holyarrs_when_sonarr_installed(tmp_path):
    from core.homepage_agenda import homepage_calendar

    catalog = FakeCatalog(
        [_plugin("holyarrs", 6262, tmp_path), _plugin("sonarr", 8989, tmp_path)]
    )
    calls: list[str] = []
    with (
        patch("core.homepage.ApplicationCatalog", return_value=catalog),
        patch("core.homepage._running_names", return_value={"holyarrs", "sonarr"}),
        patch("core.homepage.get_application_api_key", return_value="k"),
        patch("core.homepage._fetch_json", return_value=([], None)),
        patch(
            "core.homepage_agenda.HolyarrsClient",
            return_value=_holyarrs_calendar_client({}, calls),
        ),
    ):
        snap = homepage_calendar("host.local", "http", date(2026, 12, 1), date(2026, 12, 7))
    assert calls == []
    assert not any(item["source"] == "holyarrs" for item in snap["widgets"])


def test_prowlarr_search_filters_category_and_keeps_links_out(monkeypatch):
    from types import SimpleNamespace

    from core import homepage_lookup

    seen = {}
    release = {
        "title": "Ubuntu 26.04 1080p",
        "guid": "g1",
        "protocol": "torrent",
        "size": 10,
        "seeders": "7",
        "age": 3,
        "indexer": "Example",
        "downloadUrl": "http://x/download?apikey=secret",
        "magnetUrl": "magnet:?xt=secret",
    }

    def fetch(_url, **kwargs):
        seen.update(kwargs["params"])
        return [release], None

    monkeypatch.setattr(homepage_lookup.hp, "_fetch_json", fetch)
    monkeypatch.setattr(homepage_lookup, "_arr_headers", lambda *_: {})
    plugin = SimpleNamespace(port=1, config_dir=None, is_installed=lambda: True)
    catalog = SimpleNamespace(has=lambda _: True, get=lambda _: plugin)

    result = homepage_lookup._prowlarr_search(catalog, {"prowlarr"}, "ubuntu", "games")

    assert seen["categories"] == [1000, 4050]
    assert seen["limit"] == 100
    item = result["results"][0]
    assert (item["size"], item["seeders"], item["age"]) == (10, 7, 3)
    assert "secret" not in str(result)

    seen.clear()
    homepage_lookup._prowlarr_search(catalog, {"prowlarr"}, "ubuntu", "nonsense")
    assert "categories" not in seen
