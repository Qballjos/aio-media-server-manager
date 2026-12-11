from core import homepage_holyarrs as hh
from core.integrations.holyarrs import HolyarrsError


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
