import asyncio
import os
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from applications import holyarrs
from applications.catalog import ApplicationCatalog
from core.crypto import SecretStore
from core.integrations.holyarrs import HolyarrsClient, HolyarrsError, wire_holyarrs
from core.settings import Settings
from core.vpn import VpnManager
from core.wizard import WizardEngine


def _cfg(tmp_path: Path) -> Settings:
    return Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "downloads",
        media_dir=tmp_path / "media",
        install_dir=tmp_path / "apps",
    )


def _installed(catalog: ApplicationCatalog, name: str):
    plugin = catalog.get(name)
    plugin.install_dir.mkdir(parents=True, exist_ok=True)
    plugin.metadata_path().write_text("{}")
    return plugin


@pytest.fixture
def plugin(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path)
    monkeypatch.setattr(holyarrs, "secret_store", SecretStore(cfg=cfg))
    monkeypatch.setattr(
        holyarrs, "shared_admin_credentials", lambda: ("boss", "long-password-1")
    )
    app = ApplicationCatalog(app_settings=cfg).get("holyarrs")
    app.install_dir.mkdir(parents=True)
    (app.install_dir / "holyarrs").write_text("")
    return app


def test_start_gives_holyarrs_an_owner_and_keeps_it_out_of_the_command(plugin):
    command = plugin.start_command()

    assert command[1:] == ["-config", str(plugin.config_dir), "-addr", ":6262"]
    env = plugin.extra_env()
    assert env["HOLYARRS_OWNER_NAME"] == "boss"
    assert "long-password-1" not in " ".join([*command, *env.values()])
    assert plugin.password_file.read_text().strip() == "long-password-1"
    assert plugin.password_file.stat().st_mode & 0o777 == 0o600
    key = plugin.api_key_file.read_text().strip()
    assert key.startswith("hak_") and len(key) == 47
    plugin.start_command()
    assert plugin.api_key_file.read_text().strip() == key


def test_start_command_goes_through_the_vpn(plugin, monkeypatch):
    monkeypatch.setattr(
        holyarrs.vpn_manager,
        "wrap_isolated_command",
        lambda command: ["via-vpn", *command],
    )

    assert plugin.start_command()[0] == "via-vpn"


def test_login_files_are_gone_once_the_owner_exists(plugin):
    plugin.start_command()
    plugin.owner_ready_marker.touch()

    plugin.start_command()

    assert not plugin.password_file.exists()
    assert not plugin.api_key_file.exists()
    env = plugin.extra_env()
    assert not [name for name in env if "OWNER" in name or "API_KEY" in name]


def test_vpn_preparation_keeps_the_holyarrs_config_private(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path)
    cfg.vpn_enabled = True
    manager = VpnManager(cfg)
    monkeypatch.setattr(manager, "uses_uid_isolation", lambda: True)
    for name in ("_ensure_vpn_app_user", "_chown_tree", "_strip_posix_acls"):
        monkeypatch.setattr(manager, name, lambda *a, **k: None)
    monkeypatch.setattr(manager, "_prepare_shared_download_tree", lambda *a, **k: None)
    monkeypatch.setattr(manager, "_vpn_uid_can_write", lambda *a, **k: True)
    config_dir = ApplicationCatalog(app_settings=cfg).get("holyarrs").config_dir
    config_dir.mkdir(parents=True)
    key = config_dir / "holyarrs.key"
    key.write_text("k")

    manager.prepare_tunneled_app("holyarrs")

    assert key.stat().st_mode & 0o777 == 0o600


def test_vpn_preparation_lets_holyarrs_write_the_library(tmp_path):
    cfg = _cfg(tmp_path)
    show = cfg.media_dir / "tv" / "Show"
    show.mkdir(parents=True)
    show.chmod(0o755)
    episode = show / "episode.mkv"
    episode.write_text("x")
    episode.chmod(0o644)
    outside = tmp_path / "outside"
    outside.mkdir(mode=0o700)
    (show / "link").symlink_to(outside)

    VpnManager(cfg)._prepare_library_folders(gid=os.getgid())

    assert show.stat().st_mode & 0o2070 == 0o2070
    assert (cfg.media_dir / "movies").stat().st_mode & 0o070 == 0o070
    assert episode.stat().st_mode & 0o777 == 0o644
    assert outside.stat().st_mode & 0o777 == 0o700


def test_refuses_to_start_unclaimed_without_a_login(plugin, monkeypatch):
    monkeypatch.setattr(holyarrs, "shared_admin_credentials", lambda: None)

    with pytest.raises(RuntimeError, match="shared admin login"):
        plugin.start_command()


def test_cannot_sit_next_to_the_apps_it_replaces(tmp_path):
    catalog = ApplicationCatalog(app_settings=_cfg(tmp_path))
    _installed(catalog, "sonarr")
    _installed(catalog, "prowlarr")

    # HolyArrs imports from the apps it replaces, so they do not block it.
    assert catalog.installed_conflicts("holyarrs") == []
    assert catalog.installed_conflicts("radarr") == []
    _installed(catalog, "holyarrs")
    assert "HolyArrs" in catalog.installed_conflicts("radarr")
    assert catalog.installed_conflicts("prowlarr") == []


def test_catalog_marks_competing_apps_as_not_installable(tmp_path):
    catalog = ApplicationCatalog(app_settings=_cfg(tmp_path))
    before = catalog.counts()
    _installed(catalog, "holyarrs")

    rows = {row["name"]: row for row in catalog.entries()}

    for name in ("sonarr", "radarr", "lidarr", "bazarr", "seerr", "cleanuparr"):
        assert rows[name]["blocked_by"] == ["HolyArrs"]
    assert rows["prowlarr"]["blocked_by"] == []
    assert rows["holyarrs"]["blocked_by"] == []
    assert catalog.counts()["available"] < before["available"] - 1


def test_wizard_drops_replaced_apps_when_holyarrs_is_chosen(tmp_path):
    engine = WizardEngine(state_file=tmp_path / "state.json", cfg=_cfg(tmp_path))
    engine.update_step_selections(7, {"arr_apps": ["prowlarr", "sonarr", "holyarrs"]})

    assert engine._state["selections"]["arr_apps"] == ["prowlarr", "holyarrs"]
    assert engine.get_step_data(9)["options"][0]["replaced"] is True
    assert engine.get_step_data(9)["selected"] == "none"
    engine.update_step_selections(10, {"recommended_preview": ["bazarr"]})
    targets = set(engine._target_apps())
    assert {"prowlarr", "holyarrs"} <= targets
    assert not targets & {"sonarr", "radarr", "seerr", "bazarr"}


class _Response:
    def __init__(self, body, status=200):
        self.body, self.status, self.content = body, status, b"x"

    def raise_for_status(self):
        if self.status >= 400:
            import requests

            raise requests.HTTPError("secret-in-error-body")

    def json(self):
        return self.body


class _Upstream:
    def __init__(self, existing=None, status=200):
        self.existing, self.status, self.posts = existing or {}, status, []

    def request(self, method, url, json=None, headers=None, **kwargs):
        assert headers == {"X-Api-Key": "hak_test"}
        path = url.split("/api/v1/")[1]
        if method == "POST":
            self.posts.append((path, json))
        return _Response(self.existing.get(path, {}), self.status)


def _wire(upstream):
    return wire_holyarrs(
        HolyarrsClient(api_key="hak_test", http=upstream),
        folders=[("/media/movies", "movie")],
        downloaders=[{"kind": "qbittorrent", "name": "qBittorrent", "url": "u"}],
        media_servers=[{"kind": "jellyfin", "name": "Jellyfin", "url": "u"}],
        prowlarr={"url": "p", "key": "k", "callback_url": "c"},
    )


def test_wiring_adds_everything_to_an_empty_install():
    upstream = _Upstream()

    steps = _wire(upstream)

    assert [path for path, _ in upstream.posts] == [
        "library-folders",
        "downloaders",
        "media-servers",
        "bridges",
    ]
    assert upstream.posts[1][1]["allow_local_network"] is True
    assert upstream.posts[3][1]["new_keys"] is True
    assert {step["status"] for step in steps} == {"success"}


def test_wiring_leaves_existing_entries_alone():
    upstream = _Upstream(
        {
            "library-folders": {"library_folders": [{"path": "/media/movies"}]},
            "downloaders": {"downloaders": [{"kind": "qbittorrent"}]},
            "media-servers": {"media_servers": [{"kind": "jellyfin"}]},
            "bridges": {"bridges": [{"kind": "prowlarr"}]},
        }
    )

    assert _wire(upstream) == []
    assert upstream.posts == []


class _SetupUpstream:
    def __init__(self, setup_open):
        self.setup_open, self.calls = setup_open, []

    def request(self, method, url, json=None, headers=None, **kwargs):
        # HolyArrs prefers an API key over the session, so none may be sent.
        assert "X-Api-Key" not in headers
        path = url.split("/api/v1/")[1]
        self.calls.append((method, path, headers))
        body = {"auth/state": {"setup_open": self.setup_open}}
        body["auth/me"] = {"csrf": "token"}
        return _Response(body.get(path, {}))


def test_finish_setup_signs_in_and_closes_the_setup_screen():
    upstream = _SetupUpstream(setup_open=True)

    assert HolyarrsClient(api_key="hak_test", http=upstream).finish_setup("boss", "pw")

    done = next(call for call in upstream.calls if call[1] == "auth/setup/done")
    assert done[2] == {"X-CSRF-Token": "token"}
    assert upstream.calls[-1][1] == "auth/logout"


def test_finish_setup_does_nothing_when_already_done():
    upstream = _SetupUpstream(setup_open=False)

    client = HolyarrsClient(api_key="hak_test", http=upstream)

    assert client.finish_setup("boss", "pw") is False
    assert [path for _, path, _ in upstream.calls] == ["auth/state"]


class _Configured:
    """A HolyArrs with entries; `fresh` decides whether anything was chosen yet."""

    def __init__(self, fresh):
        self.changes = []
        self.bodies = {
            "library-folders": {"library_folders": [{"path": "/media/movies"}]},
            "downloaders": {
                "downloaders": [
                    {"id": 2, "kind": "sabnzbd", "name": "S", "category": "holyarrs"}
                ]
            },
            "downloaders/2/categories": {
                "listed": True,
                "categories": ["tv"] if fresh else ["tv", "holyarrs"],
            },
            "media-servers": {
                "media_servers": [
                    {"id": 1, "kind": "jellyfin", "name": "Jellyfin", "url": "gone"},
                    {"id": 3, "kind": "plex", "name": "Plex", "url": "p"},
                ]
            },
            "media-servers/3/libraries": {
                "libraries": [{"key": "a", "on": not fresh}, {"key": "b", "on": False}]
            },
            "settings/subtitles": {"languages": [] if fresh else [{"language": "de"}]},
            "bridges": {"bridges": [{"kind": "prowlarr"}]},
        }

    def request(self, method, url, json=None, headers=None, **kwargs):
        path = url.split("/api/v1/")[1]
        if method != "GET":
            self.changes.append((method, path, json))
        return _Response(self.bodies.get(path, {}))


def _complete(upstream, removed):
    return wire_holyarrs(
        HolyarrsClient(api_key="hak_test", http=upstream),
        folders=[],
        downloaders=[],
        media_servers=[{"kind": "plex", "name": "Plex", "url": "p"}],
        prowlarr=None,
        removed_servers=removed,
        subtitle_languages=["nl", "en"],
    )


def test_wiring_completes_the_rest_of_the_setup():
    upstream = _Configured(fresh=True)

    steps = _complete(upstream, [("Jellyfin", "gone")])

    changes = {(method, path): body for method, path, body in upstream.changes}
    assert changes["POST", "downloaders/2/category"] == {"name": "holyarrs"}
    assert ("DELETE", "media-servers/1") in changes
    assert changes["PUT", "media-servers/3/libraries"]["keys"] == ["a", "b"]
    languages = changes["PUT", "settings/subtitles"]["languages"]
    assert [row["language"] for row in languages] == ["nl", "en"]
    assert {step["status"] for step in steps} == {"success"}


def test_wiring_keeps_what_the_user_chose():
    upstream = _Configured(fresh=False)

    # A Jellyfin the user added at another address is not ours to remove.
    assert _complete(upstream, [("Jellyfin", "http://127.0.0.1:8096")]) == []
    assert upstream.changes == []


def test_wiring_error_does_not_leak_the_response():
    with pytest.raises(HolyarrsError) as err:
        _wire(_Upstream(status=401))

    assert "secret" not in str(err.value)


@pytest.mark.parametrize("old_app, own", [("sonarr", True), (None, False)])
def test_downloaders_keep_their_own_category_next_to_the_old_apps(
    monkeypatch, old_app, own
):
    from core.integrations import engine, holyarrs

    sent = {}
    monkeypatch.setattr(holyarrs, "HolyarrsClient", MagicMock())
    monkeypatch.setattr(
        holyarrs, "wire_holyarrs", lambda api, **kw: sent.update(kw) or []
    )
    monkeypatch.setattr(engine, "shared_admin_credentials", lambda: None)
    monkeypatch.setattr(engine, "get_application_api_key", lambda name: None)
    wiring = MagicMock()
    wiring._downloaders_for_arr.return_value = ["sabnzbd"]
    wiring._installed.side_effect = lambda name: name == old_app
    wiring._port.return_value = 8085
    wiring._prowlarr_client_host.return_value = "127.0.0.1"

    engine.IntegrationEngine._wire_holyarrs(wiring, MagicMock(), sab_key="k")

    assert (sent["downloaders"][0].get("category_movies") == "") is own


@pytest.mark.parametrize(
    "installed, moves, state, pending, removable",
    [
        # Nothing imported: nothing to remove.
        (("radarr", "sonarr", "cleanuparr"), [], "", {"radarr", "sonarr"}, set()),
        (("radarr",), [("undone", ["radarr"])], "", {"radarr"}, set()),
        (("radarr",), [("failed", ["radarr"])], "failed", {"radarr"}, set()),
        (("radarr",), [("running", ["radarr"])], "running", set(), set()),
        # Only what was imported can go; the rest can still be imported.
        (
            ("radarr", "sonarr", "cleanuparr"),
            [("done", ["radarr"])],
            "",
            {"sonarr"},
            {"radarr"},
        ),
        (
            ("radarr", "sonarr", "cleanuparr"),
            [("done", ["sonarr"]), ("done", ["radarr"])],
            "",
            set(),
            {"radarr", "sonarr", "cleanuparr"},
        ),
        ((), [("done", ["radarr"])], "", set(), set()),
    ],
)
def test_only_imported_apps_can_be_removed(
    tmp_path, monkeypatch, installed, moves, state, pending, removable
):
    from api.routers import catalog as router

    catalog = ApplicationCatalog(app_settings=_cfg(tmp_path))
    for name in ("holyarrs", *installed):
        _installed(catalog, name)
    monkeypatch.setattr(router, "catalog", catalog)
    monkeypatch.setattr(router.auth_manager, "authenticate_request", lambda r: None)

    def answer(self, method, path, data=None, timeout=0):
        if path == "migrate/moves":
            return {"moves": [{"id": i, "state": m[0]} for i, m in enumerate(moves)]}
        return {"move": {"report": {"apps": moves[int(path.rsplit("/", 1)[1])][1]}}}

    monkeypatch.setattr(router.HolyarrsClient, "request", answer)

    found = router.holyarrs_import_state(MagicMock())

    assert found["state"] == state
    assert {app["name"] for app in found["pending"]} == pending
    assert {app["name"] for app in found["removable"]} == removable


class _ImportUpstream:
    def __init__(self):
        self.sent = []

    def request(self, method, url, json=None, headers=None, **kwargs):
        path = url.split("/api/v1/")[1]
        self.sent.append((method, path, json))
        if path == "migrate/read":
            if json["kind"] == "seerr":
                linked = [{"snapshot": {"id": 3}, "replaced": [1]}]
                return _Response(
                    {"snapshot": {"id": 2}, "counts": {}, "linked": linked}
                )
            return _Response({"snapshot": {"id": 1}, "counts": {"titles": 7}})
        if path == "migrate/plan":
            return _Response({"check_id": "c1", "state": "running"})
        if path == "migrate/checks/c1":
            return _Response({"state": "done", "plan_hash": "abc"})
        return _Response({})


def test_import_reads_plans_and_starts(monkeypatch):
    monkeypatch.setattr("core.integrations.holyarrs.time.sleep", lambda s: None)
    upstream = _ImportUpstream()
    client = HolyarrsClient(api_key="hak_test", http=upstream)
    sources = [
        {"kind": kind, "name": kind, "url": f"http://{kind}", "key": "k"}
        for kind in ("sonarr", "seerr")
    ]

    ids, found = client.read_apps(sources)
    choices = {"snapshots": ids, "no_formats": False}
    client.start_import(choices, client.plan_import(choices))

    # The second read replaced the first one.
    assert ids == [2, 3]
    assert found[0] == {"name": "sonarr", "titles": 7}
    assert upstream.sent[-1] == (
        "POST",
        "migrate/moves",
        {**choices, "plan_hash": "abc"},
    )


def test_recyclarr_stays_usable_next_to_holyarrs(tmp_path):
    catalog = ApplicationCatalog(app_settings=_cfg(tmp_path))
    _installed(catalog, "holyarrs")

    assert catalog.installed_conflicts("recyclarr") == []


def test_recyclarr_follows_sonarr_until_it_is_gone(tmp_path, monkeypatch):
    from core import recyclarr

    keys = {"holyarrs_sonarr_key": "holy-s", "holyarrs_radarr_key": "holy-r"}
    monkeypatch.setattr(recyclarr.secret_store, "get_secret", keys.get)
    monkeypatch.setattr(recyclarr, "get_application_api_key", lambda n: f"own-{n}")
    catalog = ApplicationCatalog(app_settings=_cfg(tmp_path))
    _installed(catalog, "holyarrs")
    _installed(catalog, "sonarr")

    targets = recyclarr.recyclarr_targets(catalog)

    assert targets["sonarr_url"] == "http://127.0.0.1:8989"
    assert targets["sonarr_key"] == "own-sonarr"
    assert targets["radarr_url"] == "http://127.0.0.1:6262/radarr"
    assert targets["radarr_key"] == "holy-r"

    keys.clear()
    assert recyclarr.recyclarr_targets(catalog)["radarr_url"].endswith(":7878")


def test_hand_written_recyclarr_file_only_gets_the_new_address(tmp_path):
    from core import recyclarr

    recyclarr.save_yaml(
        tmp_path,
        "sonarr:\n  tv:\n    base_url: http://old:8989\n    api_key: one\n"
        "radarr:\n  movies:\n    base_url: http://old:7878\n    api_key: two\n"
        "    quality_profiles: [{name: Mine}]\n",
    )

    recyclarr.write_recyclarr_config(
        tmp_path,
        sonarr_url="http://127.0.0.1:8989",
        sonarr_key="three",
        radarr_url="http://127.0.0.1:6262/radarr",
        radarr_key="holy",
    )

    text = (tmp_path / "recyclarr.yml").read_text()
    assert "base_url: http://old:8989\n    api_key: one" in text
    assert "base_url: http://127.0.0.1:6262/radarr\n    api_key: holy" in text
    assert "name: Mine" in text


class _KeyUpstream:
    def __init__(self, keyed=()):
        self.calls = []
        self.keyed = keyed

    def request(self, method, url, json=None, headers=None, **kwargs):
        path = url.split("/api/v1/")[1]
        self.calls.append((method, path))
        if path == "settings/old-app-api" and method == "GET":
            sides = [
                {"side": s, "key": {"hint": "…" + f"new-{s}"[-4:]}} for s in self.keyed
            ]
            return _Response({"enabled": False, "sides": sides})
        if path.startswith("settings/old-app-api/keys/"):
            return _Response({"key": f"new-{path.rsplit('/', 1)[1]}"})
        return _Response({"csrf": "token"})


def test_recyclarr_keys_are_made_once(monkeypatch):
    from core.integrations import holyarrs

    stored = {}
    monkeypatch.setattr(holyarrs.secret_store, "get_secret", stored.get)
    monkeypatch.setattr(holyarrs.secret_store, "save_secret", stored.__setitem__)
    upstream = _KeyUpstream()
    client = HolyarrsClient(api_key="hak_test", http=upstream)

    assert client.make_recyclarr_keys("boss", "pw") == ["sonarr", "radarr"]
    assert stored["holyarrs_radarr_key"] == "new-radarr"
    assert ("PUT", "settings/old-app-api") in upstream.calls

    upstream.keyed = ("sonarr", "radarr")
    assert client.make_recyclarr_keys("boss", "pw") == []


def test_recyclarr_leaves_a_key_someone_else_made(monkeypatch):
    from core.integrations import holyarrs

    monkeypatch.setattr(holyarrs.secret_store, "get_secret", lambda n: None)
    upstream = _KeyUpstream(keyed=("sonarr",))
    client = HolyarrsClient(api_key="hak_test", http=upstream)

    with pytest.raises(HolyarrsError, match="did not make"):
        client.make_recyclarr_keys("boss", "pw")

    assert not any("keys/sonarr" in path for _, path in upstream.calls)
    assert upstream.calls[-1] == ("POST", "auth/logout")


def test_fresh_setup_replaces_a_key_it_does_not_know(monkeypatch):
    from core.integrations import holyarrs

    stored = {}
    monkeypatch.setattr(holyarrs.secret_store, "get_secret", stored.get)
    monkeypatch.setattr(holyarrs.secret_store, "save_secret", stored.__setitem__)
    upstream = _KeyUpstream(keyed=("sonarr",))
    client = HolyarrsClient(api_key="hak_test", http=upstream)

    made = client.make_recyclarr_keys("boss", "pw", replace_unknown=True)

    assert made == ["sonarr", "radarr"]
    assert stored["holyarrs_sonarr_key"] == "new-sonarr"


class _ArrUpstream:
    """The Sonarr/Radarr API, as the old app and HolyArrs both answer it."""

    def __init__(self, profiles, titles):
        self.profiles, self.titles, self.edits = profiles, titles, []

    def request(self, method, url, json=None, **kwargs):
        if url.endswith("/qualityprofile"):
            return _Response([{"id": i, "name": n} for i, n in self.profiles.items()])
        if method == "PUT":
            self.edits.append(json)
            return _Response([])
        return _Response(self.titles)


def test_titles_get_their_profile_back_by_name():
    from core.integrations.holyarrs_move import set_title_profiles, title_profiles

    old = _ArrUpstream(
        {4: "HD Bluray + WEB", 5: "Gone"},
        [
            {"id": 1, "tmdbId": 100, "qualityProfileId": 4},
            {"id": 2, "tmdbId": 200, "qualityProfileId": 5},
        ],
    )
    new = _ArrUpstream(
        {1: "Standard", 9: "hd bluray + web"},
        [
            {"id": 31, "tmdbId": 100, "qualityProfileId": 1},
            {"id": 32, "tmdbId": 200, "qualityProfileId": 1},
        ],
    )

    wanted = title_profiles("radarr", "http://old", "k", http=old)
    moved = set_title_profiles("radarr", "http://new", "k", wanted, http=new)

    # A profile HolyArrs does not have leaves the title as it is.
    assert moved == 1
    assert new.edits == [{"movieIds": [31], "qualityProfileId": 9}]


@pytest.mark.parametrize("recyclarr", [True, False])
def test_removing_old_apps_syncs_recyclarr_afterwards(tmp_path, monkeypatch, recyclarr):
    from core.integrations import holyarrs_move

    catalog = ApplicationCatalog(app_settings=_cfg(tmp_path))
    for name in ("holyarrs", "radarr", *(["recyclarr"] if recyclarr else [])):
        _installed(catalog, name)
    done = []

    async def uninstall(plugin, **kwargs):
        done.append(f"remove {plugin.name}")

    monkeypatch.setattr(holyarrs_move, "uninstall_application", uninstall)
    monkeypatch.setattr(holyarrs_move, "shared_admin_credentials", lambda: None)
    monkeypatch.setattr(holyarrs_move.secret_store, "get_secret", lambda n, d=None: "k")
    monkeypatch.setattr(
        holyarrs_move,
        "title_profiles",
        lambda *a: done.append("read") or {100: "Mine"},
    )
    monkeypatch.setattr(
        holyarrs_move, "run_sync", lambda: done.append("sync") or {"ok": True}
    )
    monkeypatch.setattr(
        holyarrs_move, "set_title_profiles", lambda *a: done.append("assign") or 1
    )

    result = asyncio.run(
        holyarrs_move.remove_old_apps(catalog, MagicMock(), ["radarr"])
    )

    expected = ["read", "remove radarr", "sync", "assign"]
    assert done == (expected if recyclarr else ["remove radarr"])
    assert result["titles_moved"] == (1 if recyclarr else 0)
    assert result["warning"] == ""


def test_nothing_is_removed_when_the_profiles_cannot_be_read(tmp_path, monkeypatch):
    from core.integrations import holyarrs_move

    catalog = ApplicationCatalog(app_settings=_cfg(tmp_path))
    for name in ("holyarrs", "radarr", "recyclarr"):
        _installed(catalog, name)
    removed = []

    async def uninstall(plugin, **kwargs):
        removed.append(plugin.name)

    def unreachable(*args):
        raise ValueError

    monkeypatch.setattr(holyarrs_move, "uninstall_application", uninstall)
    monkeypatch.setattr(holyarrs_move, "shared_admin_credentials", lambda: None)
    monkeypatch.setattr(holyarrs_move.secret_store, "get_secret", lambda n, d=None: "k")
    monkeypatch.setattr(holyarrs_move, "title_profiles", unreachable)

    with pytest.raises(HolyarrsError, match="Nothing was removed"):
        asyncio.run(holyarrs_move.remove_old_apps(catalog, MagicMock(), ["radarr"]))

    assert removed == []


def test_a_replaced_recyclarr_key_is_noticed(monkeypatch):
    from core.integrations import holyarrs

    monkeypatch.setattr(holyarrs.secret_store, "get_secret", lambda n: "old-key")
    upstream = _KeyUpstream(keyed=("sonarr", "radarr"))

    with pytest.raises(HolyarrsError, match="did not make"):
        HolyarrsClient(api_key="hak_test", http=upstream).make_recyclarr_keys("a", "b")


def test_many_titles_are_edited_in_batches():
    from core.integrations.holyarrs_move import set_title_profiles

    titles = [{"id": i, "tmdbId": i, "qualityProfileId": 1} for i in range(1, 702)]
    new = _ArrUpstream({1: "Standard", 9: "Mine"}, titles)
    wanted = {("tmdbId", row["tmdbId"]): "Mine" for row in titles}

    assert set_title_profiles("radarr", "http://new", "k", wanted, http=new) == 701
    assert [len(edit["movieIds"]) for edit in new.edits] == [500, 201]
