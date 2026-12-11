"""Root must not execute PUID-writable code, and children must not inherit manager secrets."""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from applications.catalog import ApplicationCatalog
from core.settings import Settings


@pytest.fixture
def as_root(tmp_path, monkeypatch):
    """Pretend to be the root manager on Linux; host tests cannot really drop privileges."""
    from core import process_identity

    config = Settings(config_dir=tmp_path / "config", PUID=99, PGID=100)
    monkeypatch.setattr(process_identity, "settings", config)
    monkeypatch.setattr(process_identity.sys, "platform", "linux")
    monkeypatch.setattr(process_identity.os, "geteuid", lambda: 0)
    monkeypatch.setattr(process_identity.os, "chown", lambda *a, **kw: None)
    return process_identity


def _assert_dropped(kwargs: dict) -> None:
    assert kwargs["user"] == 99
    assert kwargs["group"] == 100
    assert kwargs["extra_groups"] == []


def test_run_as_app_user_drops_privileges_and_scrubs_env(as_root, monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_x")
    monkeypatch.setenv("AMM_CLOUDFLARE_TUNNEL_TOKEN", "cf")
    with patch("core.process_identity.subprocess.run") as run:
        as_root.run_as_app_user(["/apps/x/venv/bin/python", "-V"], check=False)
    kwargs = run.call_args.kwargs
    _assert_dropped(kwargs)
    assert "GITHUB_TOKEN" not in kwargs["env"]
    assert "AMM_CLOUDFLARE_TUNNEL_TOKEN" not in kwargs["env"]
    assert Path(kwargs["env"]["HOME"]).name == "app-tools"


def test_unprivileged_manager_runs_helpers_unchanged(monkeypatch):
    from core import process_identity

    monkeypatch.setattr(process_identity.sys, "platform", "darwin")
    assert process_identity.app_user_spawn_options() == {}


def test_child_environment_allows_runtime_vars_but_not_secrets(monkeypatch):
    from core.process_identity import child_environment

    for key, value in {
        "AMM_SECRET_KEY": "s",
        "AMM_MEDIA_DIR": "/data/media",
        "GITHUB_TOKEN": "t",
        "SMTP_PASSWORD": "p",
        "SOME_API_KEY": "k",
        "PATH": "/usr/bin",
        "TZ": "Europe/Amsterdam",
        "NVIDIA_VISIBLE_DEVICES": "all",
        "PUID": "99",
        "LANG": "C.UTF-8",
    }.items():
        monkeypatch.setenv(key, value)
    env = child_environment({"PLEX_CLAIM": "claim-x", "PATH": "/opt/app:/usr/bin"})
    for dropped in (
        "AMM_SECRET_KEY",
        "AMM_MEDIA_DIR",
        "GITHUB_TOKEN",
        "SMTP_PASSWORD",
        "SOME_API_KEY",
    ):
        assert dropped not in env
    assert env["TZ"] == "Europe/Amsterdam"
    assert env["NVIDIA_VISIBLE_DEVICES"] == "all"
    assert env["PUID"] == "99"
    assert env["LANG"] == "C.UTF-8"
    assert env["PLEX_CLAIM"] == "claim-x"  # app overlay wins
    assert env["PATH"] == "/opt/app:/usr/bin"


def test_supervisor_children_do_not_inherit_manager_secrets(monkeypatch):
    from core import process_identity
    from core.supervisor import ProcessEntry, ProcessSpec, ProcessSupervisor

    monkeypatch.setenv("GITHUB_TOKEN", "ghp_secret")
    monkeypatch.setenv("AMM_BACKUP_RECOVERY_TOKEN", "recovery")
    monkeypatch.setattr(
        process_identity, "prepare_process_identity", lambda name, env: {}
    )
    captured: dict = {}

    async def fake_exec(*cmd, **kwargs):
        captured.update(kwargs)
        raise OSError("stop here")

    monkeypatch.setattr("core.supervisor.asyncio.create_subprocess_exec", fake_exec)
    supervisor = ProcessSupervisor.get()
    entry = ProcessEntry(
        spec=ProcessSpec(name="sonarr", cmd=["/bin/true"], env={"APP_ONLY": "1"})
    )
    with pytest.raises(RuntimeError):
        asyncio.run(supervisor._do_start(entry))
    env = captured["env"]
    assert "GITHUB_TOKEN" not in env
    assert "AMM_BACKUP_RECOVERY_TOKEN" not in env
    assert env["APP_ONLY"] == "1"


def _catalog(tmp_path: Path) -> ApplicationCatalog:
    return ApplicationCatalog(
        app_settings=Settings(
            config_dir=tmp_path / "config",
            install_dir=tmp_path / "apps",
            download_dir=tmp_path / "downloads",
            media_dir=tmp_path / "media",
        )
    )


def test_sabnzbd_venv_probes_run_as_app_user(as_root, tmp_path: Path):
    app = _catalog(tmp_path).get("sabnzbd")
    python = app.install_dir / "venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text("#!/bin/sh\n", encoding="utf-8")
    with patch(
        "core.process_identity.subprocess.run", return_value=MagicMock(returncode=1)
    ) as run:
        assert app._runtime_imports_ok(python) is False
    assert run.call_args.args[0][0] == str(python)
    _assert_dropped(run.call_args.kwargs)


def test_create_venv_and_pip_run_as_app_user(as_root, tmp_path: Path, monkeypatch):
    from applications import install_helpers

    owned: list[Path] = []
    monkeypatch.setattr(as_root, "own_for_app_user", lambda *paths: owned.extend(paths))
    with patch("core.process_identity.subprocess.run") as run:
        install_helpers.create_venv(tmp_path / "bazarr", python="/usr/bin/python3")
    assert owned == [tmp_path / "bazarr"]
    assert len(run.call_args_list) == 2
    for call in run.call_args_list:
        _assert_dropped(call.kwargs)


def test_shelfmark_pip_runs_as_app_user(as_root):
    from applications import shelfmark_mirrors

    with patch("core.process_identity.subprocess.run") as run:
        shelfmark_mirrors._run_checked(
            ["/apps/shelfmark/venv/bin/pip", "install", "x"], "pip"
        )
    _assert_dropped(run.call_args.kwargs)


def test_recyclarr_sync_runs_binary_as_app_user(as_root, tmp_path: Path, monkeypatch):
    import core.integrations  # noqa: F401  (import order used by the app; avoids a known cycle)
    from core import recyclarr

    catalog = _catalog(tmp_path)
    plugin = catalog.get("recyclarr")
    plugin.install_dir.mkdir(parents=True)
    (plugin.install_dir / "recyclarr").write_text("#!/bin/sh\n", encoding="utf-8")
    owned: list[Path] = []
    monkeypatch.setattr(
        recyclarr, "own_for_app_user", lambda *paths: owned.extend(paths)
    )
    monkeypatch.setattr(recyclarr, "ApplicationCatalog", lambda: catalog)
    monkeypatch.setattr(recyclarr, "get_application_api_key", lambda _name: "k")
    monkeypatch.setattr(recyclarr, "git_executable", lambda: "/usr/bin/git")
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_secret")
    completed = MagicMock(returncode=0, stdout="Completed", stderr="")
    with patch("core.recyclarr.subprocess.run", return_value=completed) as run:
        assert recyclarr.run_sync()["ok"] is True
    kwargs = run.call_args.kwargs
    _assert_dropped(kwargs)
    assert "GITHUB_TOKEN" not in kwargs["env"]
    assert kwargs["env"]["HOME"] == str(plugin.config_dir)
    assert plugin.config_dir in owned


def test_recyclarr_log_reader_ignores_symlinks(tmp_path: Path):
    import core.integrations  # noqa: F401
    from core import recyclarr

    secret = tmp_path / "secret.key"
    secret.write_text("manager-secret", encoding="utf-8")
    logs = tmp_path / "recyclarr" / "logs"
    logs.mkdir(parents=True)
    (logs / "sync.log").symlink_to(secret)
    assert recyclarr._recyclarr_log_files(tmp_path / "recyclarr") == ""
