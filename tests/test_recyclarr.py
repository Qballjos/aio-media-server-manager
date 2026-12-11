"""TRaSH Recyclarr config, prefs, and API."""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from api.app import create_app
from applications.catalog import ApplicationCatalog
from core.auth import auth_manager
from core.recyclarr import (
    MANAGED_MARK,
    default_prefs,
    ensure_git_path_setting,
    load_prefs,
    run_sync,
    save_yaml,
    write_recyclarr_config,
)
from core.settings import Settings


def _settings(tmp_path: Path) -> Settings:
    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "downloads",
        media_dir=tmp_path / "media",
        install_dir=tmp_path / "apps",
    )
    cfg.initialise()
    return cfg


def _auth_headers(client: TestClient) -> dict[str, str]:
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
    return {"Authorization": f"Bearer {setup.cookies['amm_access']}"}


def test_default_yaml_matches_trash_hd_templates(tmp_path: Path):
    path = write_recyclarr_config(
        tmp_path / "recyclarr",
        sonarr_url="http://127.0.0.1:8989",
        sonarr_key="sonarr-key",
        radarr_url="http://127.0.0.1:7878",
        radarr_key="radarr-key",
    )
    text = path.read_text(encoding="utf-8")
    assert MANAGED_MARK in text
    assert "  tv:" in text
    assert "  movies:" in text
    assert text.count("base_url: http://127.0.0.1:8989") == 1
    assert text.count("base_url: http://127.0.0.1:7878") == 1
    assert "  web-1080p:" not in text
    assert "  hd-bluray-web:" not in text
    assert "72dae194fc92bf828f32cde7744e51a1" in text
    assert "d1d67249d3890e49bc12e275d989a7e9" in text
    assert "20e0fc959f1f1704bed501f23bdae76f" in text
    assert "722b624f9af1e492284c4bc842153a38" in text
    assert "type: movie" in text
    assert "d1498e7d189fbe6c7110ceaabb7473e6" in text  # WEB-2160p is on by default
    assert "delete_old_custom_formats: true" in text
    assert "replace_existing_custom_formats" not in text
    assert text.count("custom_format_groups:") == 1  # only the older tv shows scores
    prefs = load_prefs(tmp_path / "recyclarr")
    assert prefs["sonarr_web_1080p"] is True
    assert prefs["sonarr_anime"] is True
    assert prefs["radarr_anime"] is True
    assert prefs["radarr_uhd"] is True
    assert prefs["user_edited"] is False


def test_radarr_anime_only_uses_anime_quality_sizes(tmp_path: Path):
    prefs = default_prefs()
    prefs.update({"radarr_hd": False, "radarr_uhd": False, "radarr_anime": True})
    path = write_recyclarr_config(
        tmp_path / "recyclarr",
        sonarr_url="http://127.0.0.1:8989",
        sonarr_key="s",
        radarr_url="http://127.0.0.1:7878",
        radarr_key="r",
        prefs=prefs,
        force=True,
    )
    text = path.read_text(encoding="utf-8")
    assert "722b624f9af1e492284c4bc842153a38" in text
    assert "d1d67249d3890e49bc12e275d989a7e9" not in text
    assert "type: anime" in text


def test_uhd_opt_in_and_jellyfin_naming(tmp_path: Path):
    prefs = default_prefs()
    prefs.update({"sonarr_web_2160p": True, "radarr_uhd": True, "naming": "jellyfin"})
    path = write_recyclarr_config(
        tmp_path / "recyclarr",
        sonarr_url="http://127.0.0.1:8989",
        sonarr_key="s",
        radarr_url="http://127.0.0.1:7878",
        radarr_key="r",
        prefs=prefs,
        force=True,
    )
    text = path.read_text(encoding="utf-8")
    assert "d1498e7d189fbe6c7110ceaabb7473e6" in text
    assert "64fb5f9858489bdac2af690e27c8f42f" in text
    assert text.count("base_url: http://127.0.0.1:8989") == 1
    assert text.count("base_url: http://127.0.0.1:7878") == 1
    assert "jellyfin-tvdb" in text
    assert "jellyfin-tmdb" in text


def test_user_edited_yaml_is_preserved(tmp_path: Path):
    root = tmp_path / "recyclarr"
    path = write_recyclarr_config(
        root,
        sonarr_url="http://127.0.0.1:8989",
        sonarr_key="old",
        radarr_url="http://127.0.0.1:7878",
        radarr_key="old",
    )
    save_yaml(
        root,
        "sonarr:\n  custom:\n    base_url: http://old\n    api_key: keepme\n    trash_id: abc\n",
    )
    write_recyclarr_config(
        root,
        sonarr_url="http://127.0.0.1:8989",
        sonarr_key="new-key",
        radarr_url="http://127.0.0.1:7878",
        radarr_key="r",
        force=False,
    )
    text = path.read_text(encoding="utf-8")
    assert "custom:" in text
    assert "api_key: keepme" in text
    assert "base_url: http://old" in text
    assert load_prefs(root)["manual_override"] is True
    assert load_prefs(root)["user_edited"] is True


def test_recyclarr_api_prefs_and_yaml(tmp_path: Path, monkeypatch):
    cfg = _settings(tmp_path)
    catalog = ApplicationCatalog(app_settings=cfg)
    monkeypatch.setattr("core.recyclarr.ApplicationCatalog", lambda: catalog)
    monkeypatch.setattr(
        "core.recyclarr.get_application_api_key", lambda _name: "test-key"
    )
    monkeypatch.setattr(auth_manager, "_settings", cfg)

    client = TestClient(create_app())
    headers = _auth_headers(client)

    patched = client.patch(
        "/api/recyclarr",
        json={"sonarr_web_2160p": True, "naming": "plex"},
        headers=headers,
    )
    assert patched.status_code == 200
    body = patched.json()
    assert "d1498e7d189fbe6c7110ceaabb7473e6" in body["yaml"]
    assert body["prefs"]["sonarr_web_2160p"] is True

    saved = client.put(
        "/api/recyclarr", json={"yaml": "sonarr:\n  hand-edit: true\n"}, headers=headers
    )
    assert saved.status_code == 200
    assert "hand-edit: true" in saved.json()["yaml"]
    assert saved.json()["user_edited"] is True

    assert client.post("/api/recyclarr/reset", headers=headers).status_code == 409
    assert (
        client.patch(
            "/api/recyclarr", json={"manual_override": False}, headers=headers
        ).status_code
        == 200
    )
    reset = client.post("/api/recyclarr/reset", headers=headers)
    assert reset.status_code == 200
    assert reset.json()["user_edited"] is False
    assert "72dae194fc92bf828f32cde7744e51a1" in reset.json()["yaml"]
    assert "  tv:" in reset.json()["yaml"]


def test_recyclarr_sync_runs_once(tmp_path: Path, monkeypatch):
    cfg = _settings(tmp_path)
    catalog = ApplicationCatalog(app_settings=cfg)
    plugin = catalog.get("recyclarr")
    plugin.install_dir.mkdir(parents=True, exist_ok=True)
    (plugin.install_dir / "recyclarr").write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setattr("core.recyclarr.ApplicationCatalog", lambda: catalog)
    monkeypatch.setattr("core.recyclarr.get_application_api_key", lambda _name: "k")
    monkeypatch.setattr("core.recyclarr.git_executable", lambda: "/usr/bin/git")
    monkeypatch.setattr(auth_manager, "_settings", cfg)

    completed = MagicMock(
        returncode=0,
        stdout="movies: Processing Radarr server movies\nmovies: Completed",
        stderr="",
    )
    with patch("core.recyclarr.subprocess.run", return_value=completed) as mock_run:
        client = TestClient(create_app())
        headers = _auth_headers(client)
        res = client.post("/api/recyclarr/sync", headers=headers)
    assert res.status_code == 200
    assert res.json()["ok"] is True
    assert mock_run.called
    argv = mock_run.call_args.args[0]
    assert "sync" in argv
    # Recyclarr 9 removed `sync --config`; it reads recyclarr.yml from RECYCLARR_CONFIG_DIR.
    assert "--config" not in argv
    assert "-c" not in argv
    assert (plugin.config_dir / "recyclarr.yml").is_file()
    assert "--log" in argv
    assert "--app-data" not in argv
    env = mock_run.call_args.kwargs["env"]
    assert env["RECYCLARR_CONFIG_DIR"] == str(plugin.config_dir)
    assert "RECYCLARR_APP_DATA" not in env
    assert env["PATH"].split(os.pathsep)[0] == "/usr/bin"
    assert (plugin.config_dir / "last-sync.json").is_file()
    assert 'git_path: "/usr/bin/git"' in (plugin.config_dir / "settings.yml").read_text(
        encoding="utf-8"
    )


def test_recyclarr_sync_explains_missing_git(tmp_path: Path, monkeypatch):
    cfg = _settings(tmp_path)
    catalog = ApplicationCatalog(app_settings=cfg)
    plugin = catalog.get("recyclarr")
    plugin.install_dir.mkdir(parents=True, exist_ok=True)
    (plugin.install_dir / "recyclarr").write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setattr("core.recyclarr.ApplicationCatalog", lambda: catalog)
    monkeypatch.setattr("core.recyclarr.get_application_api_key", lambda _name: "k")
    monkeypatch.setattr("core.recyclarr.git_executable", lambda: "/usr/bin/git")
    monkeypatch.setattr(auth_manager, "_settings", cfg)

    completed = MagicMock(
        returncode=1,
        stdout="",
        stderr="Failed to start a process with file path 'git'. No such file or directory",
    )
    with patch("core.recyclarr.subprocess.run", return_value=completed):
        client = TestClient(create_app())
        headers = _auth_headers(client)
        res = client.post("/api/recyclarr/sync", headers=headers)
    assert res.status_code == 400
    assert "git" in str(res.json()["detail"]).lower()


def test_sync_fails_before_launch_when_git_missing(tmp_path: Path, monkeypatch):
    cfg = _settings(tmp_path)
    catalog = ApplicationCatalog(app_settings=cfg)
    plugin = catalog.get("recyclarr")
    plugin.install_dir.mkdir(parents=True, exist_ok=True)
    (plugin.install_dir / "recyclarr").write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setattr("core.recyclarr.ApplicationCatalog", lambda: catalog)
    monkeypatch.setattr("core.recyclarr.get_application_api_key", lambda _name: "k")
    monkeypatch.setattr("core.recyclarr.git_executable", lambda: None)
    monkeypatch.setattr(auth_manager, "_settings", cfg)

    with patch("core.recyclarr.subprocess.run") as mock_run:
        client = TestClient(create_app())
        headers = _auth_headers(client)
        res = client.post("/api/recyclarr/sync", headers=headers)
    mock_run.assert_not_called()
    assert res.status_code == 400
    assert "git" in str(res.json()["detail"]).lower()


def test_ensure_git_path_setting_writes_and_updates(tmp_path: Path):
    root = tmp_path / "recyclarr"
    ensure_git_path_setting(root, "/usr/bin/git")
    text = (root / "settings.yml").read_text(encoding="utf-8")
    assert 'git_path: "/usr/bin/git"' in text
    ensure_git_path_setting(root, "/usr/local/bin/git")
    updated = (root / "settings.yml").read_text(encoding="utf-8")
    assert 'git_path: "/usr/local/bin/git"' in updated
    assert updated.count("git_path:") == 1


def test_failed_sync_names_recyclarrs_own_error(tmp_path: Path, monkeypatch):
    cfg = _settings(tmp_path)
    catalog = ApplicationCatalog(app_settings=cfg)
    plugin = catalog.get("recyclarr")
    plugin.install_dir.mkdir(parents=True, exist_ok=True)
    (plugin.install_dir / "recyclarr").write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setattr("core.recyclarr.ApplicationCatalog", lambda: catalog)
    monkeypatch.setattr("core.recyclarr.get_application_api_key", lambda _name: "k")
    monkeypatch.setattr("core.recyclarr.git_executable", lambda: "/usr/bin/git")
    output = (
        "[12:40:01 INF] Initializing provider: official (type: trash-guides)\n"
        "[12:40:02 WRN] All references failed to fetch (will proceed with existing files)\n"
        "[12:40:02 ERR] Git provider official failed initialization: fatal: unable to access the repository\n"
        "[12:40:02 ERR] Exiting due to fatal error: fatal: unable to access the repository\n"
    )
    completed = MagicMock(returncode=1, stdout=output, stderr="")
    with patch("core.recyclarr.subprocess.run", return_value=completed):
        result = run_sync()
    assert result["ok"] is False
    assert result["detail"] == (
        "Recyclarr exited 1: Git provider official failed initialization: fatal: unable to access the repository"
    )


def _sync_with_output(
    tmp_path: Path, monkeypatch, output: str, returncode: int = 0
) -> dict:
    catalog = ApplicationCatalog(app_settings=_settings(tmp_path))
    plugin = catalog.get("recyclarr")
    plugin.install_dir.mkdir(parents=True, exist_ok=True)
    (plugin.install_dir / "recyclarr").write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setattr("core.recyclarr.ApplicationCatalog", lambda: catalog)
    monkeypatch.setattr("core.recyclarr.get_application_api_key", lambda _name: "k")
    monkeypatch.setattr("core.recyclarr.git_executable", lambda: "/usr/bin/git")
    completed = MagicMock(returncode=returncode, stdout=output, stderr="")
    with patch("core.recyclarr.subprocess.run", return_value=completed):
        return run_sync()


def test_recyclarr_9_sync_without_changes_is_ok(tmp_path: Path, monkeypatch):
    output = (
        "[2026-12-02 09:35:35 INF] Instance movies finished with status Succeeded; changes: none\n"
        "[2026-12-02 09:35:35 INF] Instance tv finished with status Succeeded; changes: none\n"
    )
    result = _sync_with_output(tmp_path, monkeypatch, output)
    assert result["ok"] is True
    assert result["detail"] == "Sync finished."


def test_recyclarr_9_failed_instance_fails_despite_exit_0(tmp_path: Path, monkeypatch):
    output = (
        "[2026-12-02 09:35:35 INF] Instance movies finished with status Succeeded; changes: none\n"
        "[2026-12-02 09:35:35 INF] Instance tv finished with status Failed; changes: none\n"
        "[2026-12-02 09:35:35 ERR] [tv] The service rejected the API key (401). Check api_key in your configuration.\n"
    )
    result = _sync_with_output(tmp_path, monkeypatch, output)
    assert result["ok"] is False
    assert result["detail"] == (
        "Recyclarr could not sync tv: [tv] The service rejected the API key (401). "
        "Check api_key in your configuration."
    )


def _render(tmp_path: Path, **changes) -> str:
    path = write_recyclarr_config(
        tmp_path / "recyclarr",
        sonarr_url="http://127.0.0.1:8989",
        sonarr_key="s",
        radarr_url="http://127.0.0.1:7878",
        radarr_key="r",
        prefs={**default_prefs(), **changes},
        force=True,
    )
    return path.read_text(encoding="utf-8")


def _profile_block(text: str, marker: str) -> str:
    return text.split(marker, 1)[1].split("\n      - ", 1)[0]


def test_sonarr_web_profiles_accept_bluray_and_hdtv_by_default(tmp_path: Path):
    text = _render(tmp_path, sonarr_web_2160p=True)
    for marker, resolution in (
        ("72dae194fc92bf828f32cde7744e51a1", "1080p"),
        ("d1498e7d189fbe6c7110ceaabb7473e6", "2160p"),
    ):
        block = _profile_block(text, marker)
        for source in ("WEBDL", "WEBRip", "Bluray", "HDTV"):
            assert f"- {source}-{resolution}" in block
        assert f"until_quality: {resolution}" in block
    # An old saved switch cannot turn the sources off; they are part of the Web profiles.
    kept = _render(tmp_path, sonarr_web_2160p=True, sonarr_all_sources=False)
    assert "Bluray-2160p" in _profile_block(kept, "d1498e7d189fbe6c7110ceaabb7473e6")
    assert "sonarr_all_sources" not in default_prefs()


def test_older_tv_shows_profile_gets_720p_and_the_guide_scores(tmp_path: Path):
    text = _render(tmp_path)
    profile = text.split("- name: older tv shows", 1)[1].split(
        "    custom_formats:", 1
    )[0]
    for quality in (
        "WEBDL-1080p",
        "Bluray-1080p",
        "HDTV-1080p",
        "WEBDL-720p",
        "Bluray-720p",
        "HDTV-720p",
    ):
        assert f"- {quality}" in profile
    unwanted = text.split("# [Unwanted] Unwanted Formats", 1)[1].split(
        "\n        - trash_id:", 1
    )[0]
    # Naming a default group by hand stops its auto-sync, so the enabled guide profile is listed too.
    assert "- name: older tv shows" in unwanted
    assert "- trash_id: 72dae194fc92bf828f32cde7744e51a1" in unwanted
    assert (
        "- trash_id: d1498e7d189fbe6c7110ceaabb7473e6" in unwanted
    )  # WEB-2160p is on by default
    without = _render(tmp_path, sonarr_older_tv=False)
    assert "older tv shows" not in without and "custom_format_groups" not in without
