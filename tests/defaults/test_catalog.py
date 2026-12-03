import json

import pytest

from core.defaults.catalog import build_rules
from core.defaults.facts import Facts
from core.integrations.arr_app import ConfigUnsupported, servarr_config_read


def test_rule_ids_unique_and_stable():
    ids = [r.id for r in build_rules()]
    assert len(ids) == len(set(ids))
    assert "sabnzbd.unwanted_extensions" in ids and "neutarr.queue_limit" in ids


def test_propers_rule_needs_recyclarr():
    rule = next(r for r in build_rules() if r.id == "arr.propers.do_not_prefer.sonarr")
    base = dict(running=frozenset({"sonarr", "recyclarr"}), ports={"sonarr": 1})
    assert not rule.requires(Facts(installed=frozenset({"sonarr"}), **base))
    assert rule.requires(Facts(installed=frozenset({"sonarr", "recyclarr"}), **base))


def test_neutarr_rule_round_trip_keeps_other_keys(tmp_path):
    (tmp_path / "general.json").write_text(json.dumps({"keep": 1, "minimum_download_queue_size": 1}))
    facts = Facts(installed=frozenset({"neutarr"}), running=frozenset({"neutarr"}), config_dirs={"neutarr": tmp_path})
    rule = next(r for r in build_rules() if r.id == "neutarr.queue_limit")
    assert rule.read(facts) == {"minimum_download_queue_size": 1}
    rule.apply(facts, rule.desired(facts))
    assert json.loads((tmp_path / "general.json").read_text()) == {"keep": 1, "minimum_download_queue_size": 5}


def test_servarr_read_flags_missing_field(monkeypatch):
    class R:
        status_code = 200
        def raise_for_status(self): pass
        def json(self): return {"logLevel": "info"}

    monkeypatch.setattr("core.integrations.arr_app.requests.get", lambda *a, **k: R())
    with pytest.raises(ConfigUnsupported):
        servarr_config_read("http://x", {}, "mediamanagement", ["downloadPropersAndRepacks"])


def test_servarr_apply_changes_only_requested_keys(monkeypatch):
    from core.integrations.arr_app import servarr_config_apply

    sent = {}

    class G:
        status_code = 200
        def raise_for_status(self): pass
        def json(self): return {"logLevel": "debug", "authenticationMethod": "forms", "username": "aio"}

    class P:
        status_code = 202

    monkeypatch.setattr("core.integrations.arr_app.requests.get", lambda *a, **k: G())
    monkeypatch.setattr("core.integrations.arr_app.requests.put", lambda u, json=None, **k: sent.update(json) or P())
    servarr_config_apply("http://x", {}, "host", {"logLevel": "info"})
    assert sent == {"logLevel": "info", "authenticationMethod": "forms", "username": "aio"}


def test_folder_name_rules_follow_primary_server():
    rules = {r.id: r for r in build_rules()}
    facts = lambda primary: Facts(  # noqa: E731
        installed=frozenset({"radarr", "plex", "jellyfin"}), running=frozenset({"radarr"}),
        primary_media_server=primary, ports={"radarr": 1},
    )
    plex, jelly = rules["arr.folder_names.plex.radarr"], rules["arr.folder_names.jellyfin.radarr"]
    assert plex.requires(facts("plex")) and not jelly.requires(facts("plex"))
    assert jelly.requires(facts("jellyfin")) and not plex.requires(facts("jellyfin"))
    assert plex.risk == "disruptive"
    assert plex.desired(facts("plex")) == {"movieFolderFormat": "{Movie CleanTitle} ({Release Year}) {tmdb-{TmdbId}}"}
    assert jelly.desired(facts("jellyfin"))["movieFolderFormat"].endswith("[tmdbid-{TmdbId}]")


def test_jellyfin_connection_created_from_schema_without_leaking_key(monkeypatch):
    from core.integrations import arr_app

    posted = {}

    class Resp:
        def __init__(self, data, status=200): self._d, self.status_code = data, status
        def raise_for_status(self): pass
        def json(self): return self._d

    schema = [{"implementation": "MediaBrowser", "onDownload": False, "fields": [{"name": "host"}, {"name": "port"}, {"name": "apiKey"}]}]
    monkeypatch.setattr(arr_app.requests, "get", lambda *a, **k: Resp(schema))
    monkeypatch.setattr(arr_app.requests, "post", lambda u, json=None, **k: posted.update(json) or Resp({}, 201))
    arr_app.servarr_notification_add(
        "http://x", {}, implementation="MediaBrowser", name="Jellyfin (AMM)",
        fields={"host": "127.0.0.1", "port": 8096, "apiKey": "k"},
    )
    assert posted["name"] == "Jellyfin (AMM)" and posted["onDownload"] is True
    assert {f["name"]: f["value"] for f in posted["fields"]} == {"host": "127.0.0.1", "port": 8096, "apiKey": "k"}
    with pytest.raises(ConfigUnsupported):
        arr_app.servarr_notification_add("http://x", {}, implementation="Nope", name="n", fields={})
    with pytest.raises(ConfigUnsupported):
        arr_app.servarr_notification_add("http://x", {}, implementation="MediaBrowser", name="n", fields={"bogus": 1})


def test_jellyfin_connection_rule_requires_jellyfin():
    rule = next(r for r in build_rules() if r.id == "arr.connect.jellyfin.sonarr")
    base = dict(installed=frozenset({"sonarr", "jellyfin"}), ports={"sonarr": 1, "jellyfin": 2})
    assert not rule.requires(Facts(running=frozenset({"sonarr"}), **base))
    assert rule.requires(Facts(running=frozenset({"sonarr", "jellyfin"}), **base))


def test_neutarr_upgrades_follow_recyclarr(tmp_path):
    (tmp_path / "sonarr.json").write_text(json.dumps({"hunt_upgrade_items": 1, "keep": 1}))
    rule = next(r for r in build_rules() if r.id == "neutarr.upgrades.sonarr")
    base = dict(running=frozenset({"neutarr", "sonarr"}), config_dirs={"neutarr": tmp_path})
    without = Facts(installed=frozenset({"neutarr", "sonarr"}), **base)
    with_rec = Facts(installed=frozenset({"neutarr", "sonarr", "recyclarr"}), **base)
    assert rule.desired(without) == {"hunt_upgrade_items": 0}
    assert rule.desired(with_rec) == {"hunt_upgrade_items": 1}
    assert rule.fingerprint(without) != rule.fingerprint(with_rec)
    rule.apply(without, rule.desired(without))
    assert json.loads((tmp_path / "sonarr.json").read_text()) == {"hunt_upgrade_items": 0, "keep": 1}


def test_sabnzbd_keeps_longer_operator_list(monkeypatch):
    from core.integrations.sabnzbd import SABnzbdClient

    store = {"unwanted_extensions": "exe, bat, zzz, com, cmd, scr, msi, vbs, ps1, sh, jar, lnk", "action_on_unwanted_extensions": "2"}
    monkeypatch.setattr(SABnzbdClient, "get_misc_config", lambda self, keys: {k: store[k] for k in keys})
    monkeypatch.setattr(SABnzbdClient, "set_misc_config", lambda self, v: store.update(v))
    rule = next(r for r in build_rules() if r.id == "sabnzbd.unwanted_extensions")
    facts = Facts(installed=frozenset({"sabnzbd"}), running=frozenset({"sabnzbd"}), ports={"sabnzbd": 1})
    assert rule.read(facts) == rule.desired(facts)  # superset already matches
    store["unwanted_extensions"] = "zzz, exe"
    assert rule.read(facts) != rule.desired(facts)
    rule.apply(facts, rule.desired(facts))
    assert "zzz" in store["unwanted_extensions"] and "jar" in store["unwanted_extensions"]
    assert store["action_on_unwanted_extensions"] == 2
