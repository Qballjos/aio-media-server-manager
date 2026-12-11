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
                {"name": "Soon", "kind": "episode", "date": "2026-12-12T01:00:00Z", "timed": True,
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
