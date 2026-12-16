from types import SimpleNamespace

import pytest

from core import title_art


@pytest.fixture
def apps(monkeypatch):
    """Running apps and what they answer, keyed by the start of the path."""
    state = {"running": {"seerr", "sonarr", "radarr"}, "answers": {}, "calls": []}
    plugin = SimpleNamespace(port=1, config_dir=None, is_installed=lambda: True)

    def fetch(url, **kwargs):
        path = url.split(":1", 1)[1]
        state["calls"].append((path, kwargs.get("params")))
        answer = state["answers"].get(path)
        return (answer, None) if answer is not None else (None, "HTTP 500")

    catalog = SimpleNamespace(has=lambda _: True, get=lambda _: plugin)
    monkeypatch.setattr(title_art.hp, "ApplicationCatalog", lambda: catalog)
    monkeypatch.setattr(title_art.hp, "_running_names", lambda: state["running"])
    monkeypatch.setattr(title_art.hp, "_fetch_json", fetch)
    monkeypatch.setattr(title_art, "_arr_headers", lambda *_: {})
    title_art._cache.clear()
    return state


def _art(url):
    return {"images": [{"coverType": "poster", "remoteUrl": "https://x/p.jpg"},
                       {"coverType": "clearlogo", "url": "/local.png", "remoteUrl": url}]}


def test_film_logo_comes_from_radarr_and_is_cached(apps):
    apps["answers"]["/api/v3/movie/lookup/tmdb"] = _art("https://x/logo.png")

    assert title_art.title_logo("movie", 5) == "https://x/logo.png"
    assert title_art.title_logo("movie", 5) == "https://x/logo.png"
    assert apps["calls"] == [("/api/v3/movie/lookup/tmdb", {"tmdbId": 5})]


def test_series_logo_goes_through_the_tvdb_id(apps):
    apps["answers"]["/api/v1/tv/7"] = {"externalIds": {"tvdbId": 99}}
    apps["answers"]["/api/v3/series/lookup"] = [_art("https://x/series.png")]

    assert title_art.title_logo("tv", 7) == "https://x/series.png"
    assert apps["calls"][-1] == ("/api/v3/series/lookup", {"term": "tvdb:99"})


def test_only_https_addresses_leave_the_server(apps):
    apps["answers"]["/api/v3/movie/lookup/tmdb"] = _art("http://x/logo.png")

    assert title_art.title_logo("movie", 5) == ""


def test_a_stopped_or_failing_app_is_asked_again_later(apps):
    apps["running"] = set()
    assert title_art.title_logo("movie", 5) == ""
    apps["running"] = {"radarr"}
    assert title_art.title_logo("movie", 5) == ""  # HTTP 500
    apps["answers"]["/api/v3/movie/lookup/tmdb"] = _art("https://x/logo.png")

    assert title_art.title_logo("movie", 5) == "https://x/logo.png"
