"""Root-side file handling in PUID-owned app trees, uninstall roots, PUID/PGID and Grimmory DB."""

from __future__ import annotations

import logging
import os
import stat
from pathlib import Path

import pytest

from applications.catalog import ApplicationCatalog
from applications.install_helpers import write_runner
from core import storage
from core.settings import Settings
from core.storage import chmod_nofollow, write_text_nofollow
from core.uninstall import UninstallError, uninstall_application


@pytest.fixture
def secret(tmp_path: Path) -> Path:
    path = tmp_path / "secret.key"
    path.write_text("manager-secret\n", encoding="utf-8")
    path.chmod(0o600)
    return path


def test_safe_chown_never_follows_symlinks(tmp_path: Path, secret: Path, monkeypatch):
    calls: list[tuple] = []
    monkeypatch.setattr(storage.os, "chown", lambda *a, **kw: calls.append((a, kw)))
    link = tmp_path / "sabnzbd.ini"
    link.symlink_to(secret)
    storage._safe_chown(link, 4242, 4242)
    assert calls == []

    regular = tmp_path / "regular"
    regular.write_text("x", encoding="utf-8")
    storage._safe_chown(regular, 4242, 4242)
    assert calls == [((regular, 4242, 4242), {"follow_symlinks": False})]


def test_safe_chown_skips_hardlinked_files(tmp_path: Path, secret: Path, monkeypatch):
    calls: list[tuple] = []
    monkeypatch.setattr(storage.os, "chown", lambda *a, **kw: calls.append(a))
    hardlink = tmp_path / "planted"
    os.link(secret, hardlink)
    storage._safe_chown(hardlink, 4242, 4242)
    assert calls == []


def test_chmod_nofollow_leaves_symlink_target_alone(tmp_path: Path, secret: Path):
    link = tmp_path / "link"
    link.symlink_to(secret)
    assert chmod_nofollow(link, 0o666) is False
    assert stat.S_IMODE(secret.stat().st_mode) == 0o600
    regular = tmp_path / "file"
    regular.write_text("x", encoding="utf-8")
    assert chmod_nofollow(regular, 0o640) is True
    assert stat.S_IMODE(regular.stat().st_mode) == 0o640


def test_write_text_nofollow_replaces_symlink(tmp_path: Path, secret: Path):
    link = tmp_path / "config.xml"
    link.symlink_to(secret)
    write_text_nofollow(link, "new\n")
    assert secret.read_text(encoding="utf-8") == "manager-secret\n"
    assert not link.is_symlink()
    assert link.read_text(encoding="utf-8") == "new\n"


def test_write_runner_does_not_write_through_symlink(tmp_path: Path, secret: Path):
    runner = tmp_path / "run-grimmory"
    runner.symlink_to(secret)
    result = write_runner(runner, ["#!/bin/sh", "exit 0"])
    assert secret.read_text(encoding="utf-8") == "manager-secret\n"
    assert stat.S_IMODE(secret.stat().st_mode) == 0o600
    assert result == runner and not runner.is_symlink()
    assert os.access(runner, os.X_OK)


def _catalog(tmp_path: Path) -> ApplicationCatalog:
    return ApplicationCatalog(
        app_settings=Settings(
            config_dir=tmp_path / "config",
            install_dir=tmp_path / "apps",
            download_dir=tmp_path / "downloads",
            media_dir=tmp_path / "media",
            backup_dir=tmp_path / "backups",
        )
    )


def test_sabnzbd_own_config_ignores_symlinked_ini(
    tmp_path: Path, secret: Path, monkeypatch
):
    calls: list[tuple] = []
    monkeypatch.setattr(storage.os, "chown", lambda *a, **kw: calls.append(a))
    app = _catalog(tmp_path).get("sabnzbd")
    app.config_dir.mkdir(parents=True)
    (app.config_dir / "sabnzbd.ini").symlink_to(secret)
    app._own_config()
    assert stat.S_IMODE(secret.stat().st_mode) == 0o600
    assert all(
        Path(call[0]) != secret and Path(call[0]).name != "sabnzbd.ini"
        for call in calls
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("root", ["media", "downloads", "backups"])
async def test_uninstall_refuses_targets_that_contain_library_roots(
    tmp_path: Path, root: str
):
    catalog = _catalog(tmp_path)
    (tmp_path / root).mkdir(parents=True, exist_ok=True)
    plugin = catalog.get("sonarr")
    plugin.data_dir = tmp_path  # contains media, downloads and backups
    with pytest.raises(UninstallError, match="contains"):
        await uninstall_application(
            plugin, remove_data=True, app_settings=catalog._settings
        )
    assert (tmp_path / root).is_dir()


@pytest.mark.parametrize("name", ["PUID", "PGID"])
def test_zero_id_from_environment_falls_back(monkeypatch, caplog, name: str):
    monkeypatch.setenv(name, "0")
    with caplog.at_level(logging.WARNING, logger="core.settings"):
        cfg = Settings()
    assert getattr(cfg, name.lower()) == 1000
    assert f"{name}=0 is not allowed" in caplog.text


def test_zero_id_from_persisted_file_is_ignored(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("PUID", raising=False)
    monkeypatch.delenv("AMM_PUID", raising=False)
    cfg = Settings(config_dir=tmp_path, PUID=99)
    cfg.config_file.write_text('{"puid": 0}', encoding="utf-8")
    cfg._load_persisted()
    assert cfg.puid == 1000


def test_grimmory_database_password_is_random_and_stable(tmp_path: Path, monkeypatch):
    from applications import community
    from core import crypto

    store = crypto.SecretStore(cfg=Settings(config_dir=tmp_path / "config"))
    monkeypatch.setattr(crypto, "secret_store", store)
    first = community.grimmory_database_password()
    assert first != "grimmory" and len(first) == 48
    int(first, 16)
    assert community.grimmory_database_password() == first
    assert community.GRIMMORY_DB_SECRET in store.list_secrets()

    app = _catalog(tmp_path).get("grimmory")
    app.install_dir.mkdir(parents=True)
    app.post_install()
    runner = (app.install_dir / "run-grimmory").read_text(encoding="utf-8")
    assert "IDENTIFIED BY 'grimmory'" not in runner
    assert first not in runner
    assert "ALTER USER 'grimmory'@'127.0.0.1'" in runner


def test_own_tree_skips_sockets(monkeypatch):
    import shutil
    import socket
    import tempfile

    from core import process_identity

    # AF_UNIX paths are length-limited; pytest's tmp_path is too long on macOS.
    short_root = Path(tempfile.mkdtemp(dir="/tmp"))
    app_dir = short_root / "g"
    app_dir.mkdir()
    sock_path = app_dir / "m.sock"
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        server.bind(str(sock_path))
    except OSError:
        server.close()
        import pytest

        pytest.skip("unix socket path not bindable here")
    chowned = []
    monkeypatch.setattr(
        process_identity.os, "chown", lambda p, *a, **k: chowned.append(str(p))
    )
    try:
        process_identity._own_tree(app_dir, 4242, 4242)
    finally:
        server.close()
        shutil.rmtree(short_root, ignore_errors=True)
    assert str(sock_path) not in chowned
    assert str(app_dir) in chowned
