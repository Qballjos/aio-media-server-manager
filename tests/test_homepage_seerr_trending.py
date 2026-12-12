from types import SimpleNamespace

from core import homepage_seerr as hs


def test_trending_cards_carry_poster_and_backdrop(monkeypatch):
    monkeypatch.setattr(hs.hp, "_web_url", lambda *args: "http://h:5055")
    plugin = SimpleNamespace(name="seerr", port=5055)
    rows = [
        {"mediaType": "movie", "id": 1, "title": "A", "posterPath": "/p.jpg", "backdropPath": "/b.jpg"},
        {"mediaType": "tv", "id": 2, "name": "B", "posterPath": "/q.jpg", "backdropPath": None},
    ]

    cards = hs._seerr_trending_cards(plugin, rows, "h")

    assert cards[0]["backdrop"] == "https://image.tmdb.org/t/p/w1280/b.jpg"
    assert cards[0]["poster"] == "https://image.tmdb.org/t/p/w185/p.jpg"
    assert cards[1]["backdrop"] == ""
