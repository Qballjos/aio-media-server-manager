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
    (tmp_path / "general.json").write_text(
        json.dumps({"keep": 1, "minimum_download_queue_size": 1})
    )
    facts = Facts(
        installed=frozenset({"neutarr"}),
        running=frozenset({"neutarr"}),
        config_dirs={"neutarr": tmp_path},
    )
    rule = next(r for r in build_rules() if r.id == "neutarr.queue_limit")
    assert rule.read(facts) == {"minimum_download_queue_size": 1}
    rule.apply(facts, rule.desired(facts))
    assert json.loads((tmp_path / "general.json").read_text()) == {
        "keep": 1,
        "minimum_download_queue_size": 5,
    }


def test_servarr_read_flags_missing_field(monkeypatch):
    class R:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {"logLevel": "info"}

    monkeypatch.setattr("core.integrations.arr_app.requests.get", lambda *a, **k: R())
    with pytest.raises(ConfigUnsupported):
        servarr_config_read(
            "http://x", {}, "mediamanagement", ["downloadPropersAndRepacks"]
        )


def test_servarr_apply_changes_only_requested_keys(monkeypatch):
    from core.integrations.arr_app import servarr_config_apply

    sent = {}

    class G:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {
                "logLevel": "debug",
                "authenticationMethod": "forms",
                "username": "aio",
            }

    class P:
        status_code = 202

    monkeypatch.setattr("core.integrations.arr_app.requests.get", lambda *a, **k: G())
    monkeypatch.setattr(
        "core.integrations.arr_app.requests.put",
        lambda u, json=None, **k: sent.update(json) or P(),
    )
    servarr_config_apply("http://x", {}, "host", {"logLevel": "info"})
    assert sent == {
        "logLevel": "info",
        "authenticationMethod": "forms",
        "username": "aio",
    }


def test_folder_name_rules_follow_primary_server():
    rules = {r.id: r for r in build_rules()}
    facts = lambda primary: Facts(  # noqa: E731
        installed=frozenset({"radarr", "plex", "jellyfin"}),
        running=frozenset({"radarr"}),
        primary_media_server=primary,
        ports={"radarr": 1},
    )
    plex, jelly = (
        rules["arr.folder_names.plex.radarr"],
        rules["arr.folder_names.jellyfin.radarr"],
    )
    assert plex.requires(facts("plex")) and not jelly.requires(facts("plex"))
    assert jelly.requires(facts("jellyfin")) and not plex.requires(facts("jellyfin"))
    assert plex.risk == "disruptive"
    assert plex.desired(facts("plex")) == {
        "movieFolderFormat": "{Movie CleanTitle} ({Release Year}) {tmdb-{TmdbId}}"
    }
    assert jelly.desired(facts("jellyfin"))["movieFolderFormat"].endswith(
        "[tmdbid-{TmdbId}]"
    )


def test_jellyfin_connection_created_from_schema_without_leaking_key(monkeypatch):
    from core.integrations import arr_app

    posted = {}

    class Resp:
        def __init__(self, data, status=200):
            self._d, self.status_code = data, status

        def raise_for_status(self):
            pass

        def json(self):
            return self._d

    schema = [
        {
            "implementation": "MediaBrowser",
            "onDownload": False,
            "fields": [{"name": "host"}, {"name": "port"}, {"name": "apiKey"}],
        }
    ]
    monkeypatch.setattr(arr_app.requests, "get", lambda *a, **k: Resp(schema))
    monkeypatch.setattr(
        arr_app.requests,
        "post",
        lambda u, json=None, **k: posted.update(json) or Resp({}, 201),
    )
    arr_app.servarr_notification_add(
        "http://x",
        {},
        implementation="MediaBrowser",
        name="Jellyfin (AMM)",
        fields={"host": "127.0.0.1", "port": 8096, "apiKey": "k"},
    )
    assert posted["name"] == "Jellyfin (AMM)" and posted["onDownload"] is True
    assert {f["name"]: f["value"] for f in posted["fields"]} == {
        "host": "127.0.0.1",
        "port": 8096,
        "apiKey": "k",
    }
    with pytest.raises(ConfigUnsupported):
        arr_app.servarr_notification_add(
            "http://x", {}, implementation="Nope", name="n", fields={}
        )
    with pytest.raises(ConfigUnsupported):
        arr_app.servarr_notification_add(
            "http://x", {}, implementation="MediaBrowser", name="n", fields={"bogus": 1}
        )


def test_jellyfin_connection_rule_requires_jellyfin():
    rule = next(r for r in build_rules() if r.id == "arr.connect.jellyfin.sonarr")
    base = dict(
        installed=frozenset({"sonarr", "jellyfin"}), ports={"sonarr": 1, "jellyfin": 2}
    )
    assert not rule.requires(Facts(running=frozenset({"sonarr"}), **base))
    assert rule.requires(Facts(running=frozenset({"sonarr", "jellyfin"}), **base))


def test_neutarr_upgrades_follow_recyclarr(tmp_path):
    (tmp_path / "sonarr.json").write_text(
        json.dumps({"hunt_upgrade_items": 1, "keep": 1})
    )
    rule = next(r for r in build_rules() if r.id == "neutarr.upgrades.sonarr")
    base = dict(
        running=frozenset({"neutarr", "sonarr"}), config_dirs={"neutarr": tmp_path}
    )
    without = Facts(installed=frozenset({"neutarr", "sonarr"}), **base)
    with_rec = Facts(installed=frozenset({"neutarr", "sonarr", "recyclarr"}), **base)
    assert rule.desired(without) == {"hunt_upgrade_items": 0}
    assert rule.desired(with_rec) == {"hunt_upgrade_items": 1}
    assert rule.fingerprint(without) != rule.fingerprint(with_rec)
    rule.apply(without, rule.desired(without))
    assert json.loads((tmp_path / "sonarr.json").read_text()) == {
        "hunt_upgrade_items": 0,
        "keep": 1,
    }


def test_sabnzbd_keeps_longer_operator_list(monkeypatch):
    from core.integrations.sabnzbd import SABnzbdClient

    store = {
        "unwanted_extensions": "exe, bat, zzz, com, cmd, scr, msi, vbs, ps1, sh, jar, lnk",
        "action_on_unwanted_extensions": "2",
    }
    monkeypatch.setattr(
        SABnzbdClient, "get_misc_config", lambda self, keys: {k: store[k] for k in keys}
    )
    monkeypatch.setattr(
        SABnzbdClient, "set_misc_config", lambda self, v: store.update(v)
    )
    rule = next(r for r in build_rules() if r.id == "sabnzbd.unwanted_extensions")
    facts = Facts(
        installed=frozenset({"sabnzbd"}),
        running=frozenset({"sabnzbd"}),
        ports={"sabnzbd": 1},
    )
    assert rule.read(facts) == rule.desired(facts)  # superset already matches
    store["unwanted_extensions"] = "zzz, exe"
    assert rule.read(facts) != rule.desired(facts)
    rule.apply(facts, rule.desired(facts))
    assert (
        "zzz" in store["unwanted_extensions"] and "jar" in store["unwanted_extensions"]
    )
    assert store["action_on_unwanted_extensions"] == 2


def _f(*apps, **kw):
    return Facts(
        installed=frozenset(apps),
        running=frozenset(apps),
        ports={a: 1 for a in apps},
        **kw,
    )


def _rule(rule_id):
    return next(r for r in build_rules() if r.id == rule_id)


def test_no_download_client_rule_writes_seeding():
    """Seeding goals live in Prowlarr; no rule may set share limits or seed time."""
    banned = ("max_ratio", "max_seeding", "share_limit", "seed", "ratio")
    for rule in build_rules():
        for key in rule.desired(
            _f(
                "sonarr",
                "radarr",
                "qbittorrent",
                "bazarr",
                "nzbget",
                "sabnzbd",
                "neutarr",
                "recyclarr",
            )
        ):
            assert not any(b in str(key).lower() for b in banned), (rule.id, key)


def test_rules_depend_on_the_apps_that_work_together():
    assert not _rule("qbittorrent.category_paths").requires(_f("qbittorrent"))
    assert _rule("qbittorrent.category_paths").requires(_f("qbittorrent", "sonarr"))
    assert not _rule("arr.download_handling.sonarr").requires(_f("sonarr"))
    assert _rule("arr.download_handling.sonarr").requires(_f("sonarr", "sabnzbd"))
    assert not _rule("bazarr.score.movies").requires(_f("bazarr", "sonarr"))
    assert _rule("bazarr.score.movies").requires(_f("bazarr", "radarr"))
    assert _rule("bazarr.score.series").requires(_f("bazarr", "sonarr"))
    assert not _rule("bazarr.upgrades").requires(_f("bazarr"))


def test_servarr_clients_read_and_apply(monkeypatch):
    from core.integrations import arr_app

    clients = [
        {"id": 1, "removeCompletedDownloads": True, "removeFailedDownloads": False},
        {"id": 2, "removeCompletedDownloads": True, "removeFailedDownloads": True},
    ]
    puts = []

    class R:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return clients

    monkeypatch.setattr(arr_app.requests, "get", lambda *a, **k: R())
    monkeypatch.setattr(
        arr_app.requests,
        "put",
        lambda u, json=None, **k: puts.append((u, json["removeFailedDownloads"]))
        or R(),
    )
    keys = ("removeCompletedDownloads", "removeFailedDownloads")
    assert arr_app.servarr_clients_read("http://x", {}, keys) == {
        "removeCompletedDownloads": True,
        "removeFailedDownloads": False,
    }
    arr_app.servarr_clients_apply("http://x", {}, {k: True for k in keys})
    assert puts == [("http://x/downloadclient/1", True)]  # client 2 already matched


def test_nzbget_read_flags_missing_option_and_writes_yes():
    from core.integrations.nzbget import NZBGetClient

    store = {"CrcCheck": "no", "ParQuick": "yes"}
    c = NZBGetClient.__new__(NZBGetClient)
    c._call = lambda m, p=None: (
        [{"Name": k, "Value": v} for k, v in store.items()]
        if m == "config"
        else store.__setitem__(p[0], p[1]) or True
    )
    assert c.read_config(["CrcCheck"]) == {"CrcCheck": "no"}
    with pytest.raises(ConfigUnsupported):
        c.read_config(["DirectRename"])
    c.write_config({"CrcCheck": "yes"})
    assert store["CrcCheck"] == "yes"


def test_bazarr_form_field_names(monkeypatch):
    from core.integrations import bazarr

    sent = {}

    class R:
        status_code = 204

    monkeypatch.setattr(
        bazarr.requests,
        "post",
        lambda u, headers=None, data=None, **k: sent.update(data) or R(),
    )
    bazarr.BazarrClient(api_key="k").write_settings(
        {"general.minimum_score": 90, "subsync.use_subsync": True}
    )
    assert sent == {
        "settings-general-minimum_score": "90",
        "settings-subsync-use_subsync": "true",
    }


def test_stock_profiles_removed_only_when_unused_and_synced(monkeypatch):
    from core.integrations import arr_app

    deleted = []

    class R:
        status_code = 200

        def __init__(self, data):
            self._d = data

        def raise_for_status(self):
            pass

        def json(self):
            return self._d

    profiles = [
        {"id": 1, "name": "Any"},
        {"id": 2, "name": "HD-1080p"},
        {"id": 3, "name": "WEB-1080p"},
    ]
    library = [{"qualityProfileId": 2}]

    def get(url, **kw):
        return R(profiles if url.endswith("/qualityprofile") else library)

    monkeypatch.setattr(arr_app.requests, "get", get)
    monkeypatch.setattr(
        arr_app.requests, "delete", lambda u, **k: deleted.append(u) or R(None)
    )
    found = arr_app.servarr_removable_stock_profiles("http://x", {}, "/series")
    assert [p["name"] for p in found] == ["Any"]  # HD-1080p is in use
    arr_app.servarr_delete_profiles("http://x", {}, found)
    assert deleted == ["http://x/qualityprofile/1"]
    profiles[:] = [{"id": 1, "name": "Any"}]  # Recyclarr has not synced yet
    with pytest.raises(RuntimeError):
        arr_app.servarr_removable_stock_profiles("http://x", {}, "/series")


def test_all_recyclarr_profiles_default_on():
    from core.recyclarr import PROFILE_OPTIONS, default_prefs

    assert all(item["default"] for item in PROFILE_OPTIONS)
    assert all(default_prefs()[item["id"]] for item in PROFILE_OPTIONS)


def test_sabnzbd_trash_rule_flags_missing_key_and_writes_no_seeding(monkeypatch):
    from core.integrations.sabnzbd import SABnzbdClient

    rule = _rule("sabnzbd.trash_basics")
    facts = _f("sabnzbd")
    assert rule.requires(facts)
    monkeypatch.setattr(
        SABnzbdClient,
        "get_misc_config",
        lambda self, keys: {k: "1" for k in keys[:-1]} | {keys[-1]: None},
    )
    with pytest.raises(ConfigUnsupported):
        rule.read(facts)
    monkeypatch.setattr(
        SABnzbdClient, "get_misc_config", lambda self, keys: {k: "1" for k in keys}
    )
    assert rule.read(facts)["no_dupes"] == 1
    assert not any("ratio" in k or "seed" in k for k in rule.desired(facts))


def test_servarr_library_rules_need_only_their_app():
    assert _rule("arr.rescan_always.lidarr").requires(_f("lidarr"))
    assert not _rule("arr.episode_title.sonarr").requires(_f("radarr"))


def test_plex_library_rules_depend_on_arr_apps(monkeypatch):
    from core.integrations.plex import PlexClient

    assert _rule("plex.library.scanning").requires(_f("plex"))
    assert not _rule("plex.library.arr_managed").requires(_f("plex"))
    assert _rule("plex.library.arr_managed").requires(_f("plex", "sonarr"))
    vals = {
        "FSEventLibraryUpdatesEnabled": "1",
        "FSEventLibraryPartialScanEnabled": "1",
        "ScheduledLibraryUpdatesEnabled": "0",
        "autoEmptyTrash": "1",
    }
    monkeypatch.setattr(
        PlexClient, "read_prefs", lambda self, keys: {k: vals[k] for k in keys}
    )
    facts = _f("plex")
    rule = _rule("plex.library.scanning")
    assert rule.read(facts) == rule.desired(facts)


def test_seerr_server_rule_reads_default_server_and_needs_recyclarr(monkeypatch):
    from core.defaults import catalog

    rule = _rule("seerr.arr_server.radarr")
    assert rule.requires(_f("seerr", "radarr", "recyclarr"))
    assert not rule.requires(_f("seerr", "radarr"))
    server = {
        "id": 0,
        "isDefault": True,
        "activeProfileId": 1,
        "activeProfileName": "Any",
    }
    monkeypatch.setattr(catalog, "_seerr_servers", lambda kind: (None, [server]))
    cur = rule.read(_f("seerr"))
    assert cur == {
        "activeProfileName": "Any",
        "syncEnabled": False,
        "preventSearch": False,
    }
    assert rule.desired(_f("seerr"))["activeProfileName"] == "HD Bluray + WEB"


def test_profile_cleanup_spares_profiles_seerr_uses(monkeypatch):
    from core.defaults import catalog
    from core.integrations import arr_app

    seen = {}
    monkeypatch.setattr(
        catalog, "_seerr_servers", lambda kind: (None, [{"activeProfileId": 1}])
    )
    monkeypatch.setattr(
        arr_app,
        "servarr_removable_stock_profiles",
        lambda base, headers, path, keep=frozenset(): seen.setdefault("keep", keep)
        and [],
    )
    monkeypatch.setattr(
        catalog,
        "servarr_removable_stock_profiles",
        arr_app.servarr_removable_stock_profiles,
    )
    monkeypatch.setattr(catalog, "get_application_api_key", lambda app: "k")
    facts = _f("sonarr", "recyclarr", "seerr")
    _rule("arr.quality_profiles.recyclarr_only.sonarr").read(facts)
    assert seen["keep"] == frozenset({1})
    monkeypatch.setattr(
        catalog,
        "_seerr_servers",
        lambda kind: (_ for _ in ()).throw(RuntimeError("down")),
    )
    with pytest.raises(RuntimeError):
        _rule("arr.quality_profiles.recyclarr_only.sonarr").read(facts)


def test_seerr_server_rule_keeps_non_stock_profile(monkeypatch):
    from core.defaults import catalog

    rule = _rule("seerr.arr_server.radarr")
    server = {
        "id": 0,
        "isDefault": True,
        "activeProfileName": "UHD Bluray + WEB",
        "syncEnabled": True,
    }
    monkeypatch.setattr(catalog, "_seerr_servers", lambda kind: (None, [server]))
    assert rule.read(_f("seerr")) == rule.desired(_f("seerr"))


def test_cleanuparr_rules_follow_installed_apps(monkeypatch):
    from core.integrations.cleanuparr import CleanuparrClient

    errored = _rule("cleanuparr.errored_downloads")
    assert errored.requires(_f("cleanuparr", "qbittorrent", "sonarr"))
    assert not errored.requires(_f("cleanuparr", "sabnzbd", "sonarr"))
    seeker = _rule("cleanuparr.seeker")
    assert seeker.desired(_f("cleanuparr", "sonarr")) == {
        "proactiveSearchEnabled": True,
        "instancesEnabled": True,
    }
    assert seeker.desired(_f("cleanuparr", "sonarr", "neutarr")) == {
        "proactiveSearchEnabled": False,
        "instancesEnabled": False,
    }

    store = {
        "configuration/seeker": {
            "proactiveSearchEnabled": False,
            "instances": [{"id": "a", "enabled": False}],
        }
    }

    def fake(self, method, path, data=None, **kw):
        if method == "PUT":
            store[path] = data
        return store[path]

    monkeypatch.setattr(CleanuparrClient, "request", fake)
    facts = _f("cleanuparr", "sonarr")
    seeker.apply(facts, seeker.desired(facts))
    assert store["configuration/seeker"]["instances"][0]["enabled"] is True


def test_grimmory_rules_create_libraries_and_skip_foreign_admin(monkeypatch):
    from core.integrations.grimmory import GrimmoryClient, GrimmoryLoginDiffers

    created = []
    libs = [{"id": 1, "paths": [{"path": "/elsewhere"}]}]
    monkeypatch.setattr(GrimmoryClient, "libraries", lambda self: libs)
    monkeypatch.setattr(
        GrimmoryClient, "create_library", lambda self, body: created.append(body)
    )
    monkeypatch.setattr(GrimmoryClient, "setup_completed", lambda self: True)
    monkeypatch.setattr(
        GrimmoryClient, "settings", lambda self: {"metadataDownloadOnBookdrop": True}
    )
    facts = _f("grimmory")

    rule = _rule("grimmory.library.books")
    assert rule.read(facts) == {"library_for_folder": False}
    rule.apply(facts, rule.desired(facts))
    body = created[0]
    assert body["watch"] is True and body["organizationMode"] == "BOOK_PER_FILE"
    assert body["metadataSource"] == "EMBEDDED" and body["paths"][0]["path"].endswith(
        "books"
    )
    assert _rule("grimmory.library.comics").desired(facts)["library_for_folder"] is True
    assert _rule("grimmory.admin").read(facts) == {"setup_completed": True}
    assert _rule("grimmory.bookdrop.metadata").read(facts) == {
        "metadataDownloadOnBookdrop": True
    }

    def refuse(self):
        raise GrimmoryLoginDiffers("no")

    monkeypatch.setattr(GrimmoryClient, "libraries", refuse)
    with pytest.raises(ConfigUnsupported):
        rule.read(facts)
