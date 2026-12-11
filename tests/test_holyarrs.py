from pathlib import Path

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


def test_refuses_to_start_unclaimed_without_a_login(plugin, monkeypatch):
    monkeypatch.setattr(holyarrs, "shared_admin_credentials", lambda: None)

    with pytest.raises(RuntimeError, match="shared admin login"):
        plugin.start_command()


def test_cannot_sit_next_to_the_apps_it_replaces(tmp_path):
    catalog = ApplicationCatalog(app_settings=_cfg(tmp_path))
    _installed(catalog, "sonarr")
    _installed(catalog, "prowlarr")

    assert catalog.installed_conflicts("holyarrs") == ["Sonarr"]
    assert catalog.installed_conflicts("radarr") == []
    _installed(catalog, "holyarrs")
    assert "HolyArrs" in catalog.installed_conflicts("radarr")
    assert catalog.installed_conflicts("prowlarr") == []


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


def test_wiring_error_does_not_leak_the_response():
    with pytest.raises(HolyarrsError) as err:
        _wire(_Upstream(status=401))

    assert "secret" not in str(err.value)
