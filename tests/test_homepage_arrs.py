from unittest.mock import patch

from core import homepage_arrs as ha

WEB = {"sonarr": "http://h:8989", "radarr": "http://h:7878", "seerr": "http://h:5055"}


def _ep(series_id, title, season, number, date, **extra):
    return {"date": date, "series": {"id": series_id, "title": title, "titleSlug": title.lower(), "tmdbId": series_id,
            "images": [{"coverType": "fanart", "remoteUrl": "https://x/f.jpg"}, {"coverType": "poster", "remoteUrl": "https://x/p.jpg"}]},
            "episode": {"seasonNumber": season, "episodeNumber": number}, **extra}


def test_new_is_one_card_per_title(monkeypatch):
    def get(name, path, params=None):
        if name == "sonarr":
            return {"records": [_ep(1, "Percy", 3, 8, "2026-12-11T09:09:00Z"), _ep(1, "Percy", 3, 7, "2026-12-11T09:08:00Z"),
                                _ep(1, "Percy", 3, 8, "2026-12-11T08:38:00Z"), _ep(2, "Nocturne", 1, 2, "2026-12-11T06:04:00Z")]}
        return {"records": [{"date": "2026-12-10T10:00:00Z", "movie": {"id": 9, "title": "Wildwood", "year": 2026, "titleSlug": "wildwood", "images": []}}]}

    monkeypatch.setattr(ha, "_get", get)
    out, done = ha.arrs_new(WEB)

    assert done is False
    assert [row["name"] for row in out] == ["Percy", "Nocturne", "Wildwood"]
    assert out[0]["line"] == "Season 3 · episodes 7 and 8"
    assert out[0]["backdrop"] == "/api/homepage/arrs/art?app=sonarr&id=1&file=fanart-360.jpg" and out[0]["open_url"] == "http://h:8989/series/percy"
    assert out[2]["line"] == "Movie · 2026" and out[2]["open_app"] == "radarr"


def test_soon_keeps_every_release_of_a_busy_day(monkeypatch):
    day = ha.date.today().isoformat()
    rows = [{"airDateUtc": f"{day}T{10 + n}:00:00Z", "seasonNumber": 1, "episodeNumber": 1, "title": "t", "hasFile": False,
             "series": {"id": n, "title": f"S{n}", "titleSlug": f"s{n}", "network": "TV", "images": []}} for n in range(1, 6)]
    monkeypatch.setattr(ha, "_get", lambda name, path, params=None: rows if name == "sonarr" else [])

    out, total = ha.arrs_soon(WEB)

    assert total == 5 and [row["name"] for row in out] == ["S1", "S2", "S3", "S4", "S5"]
    assert out[0]["timed"] is True


def test_soon_groups_episodes_of_one_series(monkeypatch):
    day = ha.date.today().isoformat()
    series = {"id": 1, "title": "Aare", "titleSlug": "aare", "images": []}
    rows = [{"airDateUtc": f"{day}T10:00:00Z", "seasonNumber": 1, "episodeNumber": n, "title": "t", "hasFile": True, "series": series} for n in (1, 2, 3)]
    monkeypatch.setattr(ha, "_get", lambda name, path, params=None: rows if name == "sonarr" else [])

    out, total = ha.arrs_soon(WEB)

    assert total == 3 and len(out) == 1 and out[0]["episode_name"] == "3 episodes" and out[0]["state"] == "in_library"


def test_queue_is_one_row_per_title_and_flags_a_failed_import(monkeypatch):
    def get(name, path, params=None):
        if name == "radarr":
            return {"records": []}
        series = {"id": 1, "title": "Percy", "titleSlug": "percy", "tmdbId": 5, "images": []}
        return {"records": [
            {"series": series, "size": 100, "sizeleft": 40, "timeleft": "00:10:00"},
            {"series": series, "size": 100, "sizeleft": 0, "trackedDownloadState": "importFailed",
             "statusMessages": [{"messages": ["No files found"]}]}]}

    monkeypatch.setattr(ha, "_get", get)
    out = ha.arrs_queue(WEB)

    assert len(out) == 1 and out[0]["progress"] == 0.8 and out[0]["eta"] == "00:10:00"
    assert out[0]["problem"] == "No files found"


def test_soon_page_asks_calendar_for_its_own_two_weeks(monkeypatch):
    asked = []
    monkeypatch.setattr(ha, "arrs_calendar", lambda web, start, end: asked.append((start, end)) or [])

    ha.arrs_soon(WEB, 2)

    start = ha.date.today() + ha.timedelta(days=28)
    assert asked == [(start, start + ha.timedelta(days=13))]


def test_new_page_past_the_end_is_done(monkeypatch):
    monkeypatch.setattr(ha, "_get", lambda name, path, params=None: {"records": []})

    assert ha.arrs_new(WEB, 9) == ([], True)


def _req(rid, status, tmdb, media_status=3):
    return {"id": rid, "status": status, "requestedBy": {"displayName": "Anne"},
            "media": {"mediaType": "movie", "tmdbId": tmdb, "status": media_status}}


def test_asks_first_page_leads_with_what_waits_for_you(monkeypatch):
    def seerr(path, params):
        if params["filter"] == "pending":
            return {"results": [_req(9, 1, 30)]}
        return {"results": [_req(1, 2, 10), _req(9, 1, 30), _req(2, 3, 20), _req(3, 2, 10), _req(4, 5, 40, 5)]}

    monkeypatch.setattr(ha, "_seerr_get", seerr)
    monkeypatch.setattr(ha, "_ask_details", lambda kind, tmdb: {"title": f"T{tmdb}", "release": "2000-01-01"})

    out, waiting, done = ha.arrs_asks(WEB, [], 1)

    assert [(a["id"], a["state"]) for a in out] == [(9, "asked"), (1, "approved"), (4, "available")]
    assert waiting == 1 and done is False


def test_asks_page_past_the_end_is_done(monkeypatch):
    monkeypatch.setattr(ha, "_seerr_get", lambda path, params: {"results": []})

    assert ha.arrs_asks(WEB, [], 4) == ([], 0, True)


def test_covers_are_the_small_copies_served_by_home():
    art = ha._art([{"coverType": "poster"}, {"coverType": "fanart"}], "sonarr", 83)

    assert art == {
        "poster": "/api/homepage/arrs/art?app=sonarr&id=83&file=poster-250.jpg",
        "fanart": "/api/homepage/arrs/art?app=sonarr&id=83&file=fanart-360.jpg",
        "hero": "/api/homepage/arrs/art?app=sonarr&id=83&file=fanart.jpg",
    }
    assert ha._art([{"coverType": "poster"}], "radarr", None) == {}


def test_banner_only_for_series_and_hero_follows_fanart():
    series = ha._art([{"coverType": "banner"}, {"coverType": "clearlogo"}], "sonarr", 5)
    movie = ha._art([{"coverType": "fanart"}, {"coverType": "poster"}], "radarr", 6)

    assert series == {"clearlogo": "/api/homepage/arrs/art?app=sonarr&id=5&file=clearlogo.png",
                      "banner": "/api/homepage/arrs/art?app=sonarr&id=5&file=banner.jpg"}
    assert "banner" not in movie and movie["hero"] == "/api/homepage/arrs/art?app=radarr&id=6&file=fanart.jpg"


def test_art_fetches_the_banner_and_hero_files(monkeypatch):
    calls = []

    class Plugin:
        port = 8989
        config_dir = None

        def is_installed(self):
            return True

    def fetch(url, headers=None, params=None):
        calls.append(url)
        return b"img", "image/jpeg", None

    monkeypatch.setattr(ha.ApplicationCatalog, "get", lambda self, name: Plugin())
    monkeypatch.setattr(ha.hp, "_fetch_bytes", fetch)

    assert ha.arrs_art("sonarr", 1, "banner.jpg") == (b"img", "image/jpeg")
    assert ha.arrs_art("radarr", 1, "fanart.jpg") == (b"img", "image/jpeg")
    assert calls == ["http://127.0.0.1:8989/api/v3/mediacover/1/banner.jpg",
                     "http://127.0.0.1:8989/api/v3/mediacover/1/fanart.jpg"]


def test_new_rows_carry_banner_and_hero_empty_when_absent(monkeypatch):
    def get(name, path, params=None):
        if name == "sonarr":
            return {"records": [{"date": "2026-12-11T09:00:00Z", "series": {"id": 1, "title": "Percy", "titleSlug": "percy",
                    "images": [{"coverType": "banner"}, {"coverType": "fanart"}]},
                    "episode": {"seasonNumber": 1, "episodeNumber": 1}},
                    {"date": "2026-12-10T09:00:00Z", "series": {"id": 2, "title": "Nocturne", "titleSlug": "nocturne", "images": []},
                    "episode": {"seasonNumber": 1, "episodeNumber": 2}}]}
        return {"records": []}

    monkeypatch.setattr(ha, "_get", get)
    out, _done = ha.arrs_new(WEB)

    assert out[0]["banner"] == "/api/homepage/arrs/art?app=sonarr&id=1&file=banner.jpg"
    assert out[0]["hero"] == "/api/homepage/arrs/art?app=sonarr&id=1&file=fanart.jpg"
    assert out[1]["banner"] == "" and out[1]["hero"] == ""


def test_calendar_rows_carry_banner_and_hero(monkeypatch):
    day = ha.date.today().isoformat()
    series = {"id": 1, "title": "Aare", "titleSlug": "aare", "images": [{"coverType": "banner"}, {"coverType": "fanart"}]}
    rows = [{"airDateUtc": f"{day}T10:00:00Z", "seasonNumber": 1, "episodeNumber": 1, "title": "t", "hasFile": False, "series": series}]
    monkeypatch.setattr(ha, "_get", lambda name, path, params=None: rows if name == "sonarr" else [])

    out, _total = ha.arrs_soon(WEB)

    assert out[0]["banner"].endswith("file=banner.jpg") and out[0]["hero"].endswith("file=fanart.jpg")
    assert out[0]["image"].endswith("file=fanart-360.jpg")


def test_art_only_passes_known_apps_and_files():
    assert ha.arrs_art("seerr", 1, "poster-250.jpg") == (None, "")
    assert ha.arrs_art("sonarr", 1, "../../config.xml") == (None, "")


def _sonarr_ep(n, day="2026-12-20", season=2, finale=None):
    return {
        "airDateUtc": f"{day}T20:00:00Z", "seasonNumber": season, "episodeNumber": n, "title": f"E{n}",
        "finaleType": finale, "hasFile": False,
        "series": {"id": 1, "title": "Show", "titleSlug": "show",
                   "seasons": [{"seasonNumber": 2, "statistics": {"totalEpisodeCount": 4}}]},
    }


def test_agenda_groups_episodes_and_marks_premiere_break_and_finale(monkeypatch):
    def fake(app, path, params=None):
        return [_sonarr_ep(1), _sonarr_ep(2), _sonarr_ep(3), _sonarr_ep(4, finale="midseason")] if app == "sonarr" else []

    monkeypatch.setattr(ha, "_get", fake)
    (item,) = ha.arrs_calendar({}, ha.date(2026, 12, 20), ha.date(2026, 12, 27))
    assert item["episodes"] == [1, 2, 3, 4]
    assert item["whole_season"] is True
    assert item["milestones"] == ["season-premiere", "midseason-finale"]


def test_agenda_partial_season_is_a_range_not_the_whole_season(monkeypatch):
    monkeypatch.setattr(ha, "_get", lambda app, path, params=None: [_sonarr_ep(5), _sonarr_ep(6, finale="season")] if app == "sonarr" else [])
    (item,) = ha.arrs_calendar({}, ha.date(2026, 12, 20), ha.date(2026, 12, 27))
    assert item["whole_season"] is False
    assert item["episodes"] == [5, 6]
    assert item["milestones"] == ["season-finale"]


def test_download_rows_get_the_poster_of_their_sonarr_or_radarr_title():
    images = [{"coverType": "poster"}]
    queues = {
        "sonarr": {"records": [{"downloadId": "ABC123", "series": {"id": 3, "images": images}}]},
        "radarr": {"records": [{"downloadId": "drone-9", "movie": {"id": 7, "images": images}}]},
    }
    items = [{"download_id": "abc123"}, {"download_id": "42", "arr_id": "drone-9"}, {"download_id": "other"}]
    ha._QUEUE_POSTERS.clear()
    with patch.object(ha, "_get", side_effect=lambda name, *_args: queues[name]):
        ha.add_download_posters(items, {"sonarr", "radarr"})
    assert "app=sonarr&id=3" in items[0]["poster"]
    assert "app=radarr&id=7" in items[1]["poster"]
    assert "poster" not in items[2]
    assert "arr_id" not in items[1]


def test_download_rows_survive_an_unreachable_arr():
    ha._QUEUE_POSTERS.clear()
    items = [{"download_id": "abc"}]
    with patch.object(ha, "_get", side_effect=RuntimeError("down")):
        ha.add_download_posters(items, {"sonarr"})
    assert items == [{"download_id": "abc"}]
