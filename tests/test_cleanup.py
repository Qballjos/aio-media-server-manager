import sqlite3
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch


from core import cleanup


def _plugin(tmp_path, name="sonarr"):
    config = tmp_path / "config" / name
    install = tmp_path / "apps" / name
    config.mkdir(parents=True)
    install.mkdir(parents=True)
    plugin = MagicMock()
    plugin.name = name
    plugin.config_dir = config
    plugin.install_dir = install
    plugin.manifest = SimpleNamespace(display_name=name.title())
    plugin.is_installed.return_value = True
    plugin.start_command.return_value = ["x"]
    plugin.working_directory.return_value = install
    plugin.extra_env.return_value = {}
    return plugin


def _bloated_db(path):
    conn = sqlite3.connect(path)
    conn.execute("create table t (v text)")
    conn.executemany("insert into t values (?)", [("x" * 2000,)] * 500)
    conn.commit()
    conn.execute("delete from t")
    conn.commit()
    conn.close()


def _settings(tmp_path):
    return SimpleNamespace(
        config_dir=tmp_path / "config", backup_dir=None, cleanup_after_update=False
    )


def test_database_files_ignores_backups_and_non_sqlite(tmp_path):
    plugin = _plugin(tmp_path)
    _bloated_db(plugin.config_dir / "sonarr.db")
    (plugin.config_dir / "Backups").mkdir()
    _bloated_db(plugin.config_dir / "Backups" / "old.db")
    (plugin.config_dir / "fake.db").write_text("not sqlite")
    assert [p.name for p in cleanup.database_files(plugin)] == ["sonarr.db"]


def test_vacuum_shrinks_a_database(tmp_path):
    db = tmp_path / "a.db"
    _bloated_db(db)
    result = cleanup._vacuum(db)
    assert result["ok"] and result["after"] < result["before"]


def test_vacuum_refuses_a_corrupt_database(tmp_path):
    db = tmp_path / "a.db"
    _bloated_db(db)
    data = bytearray(db.read_bytes())
    data[4096:4200] = b"\xff" * 104
    db.write_bytes(bytes(data))
    result = cleanup._vacuum(db)
    assert not result["ok"] and result["after"] == result["before"]


def test_leftover_installs_and_old_logs_are_removed(tmp_path):
    plugin = _plugin(tmp_path)
    old = plugin.install_dir.parent / ".sonarr.pre-update"
    old.mkdir()
    (old / "bin").write_text("x" * 100)
    logs = tmp_path / "config" / "logs"
    logs.mkdir()
    stale, fresh = logs / "old.log", logs / "new.log"
    stale.write_text("a")
    fresh.write_text("b")
    long_ago = time.time() - 40 * 86400
    import os

    os.utime(stale, (long_ago, long_ago))
    settings = _settings(tmp_path)
    import asyncio

    asyncio.run(
        cleanup.run(
            settings, [plugin], leftovers=["old_versions", "old_logs"], shrink=[]
        )
    )
    assert not old.exists() and not stale.exists() and fresh.exists()
    assert cleanup.public_job()["state"] == "done"


def test_shrink_stops_backs_up_and_restarts_a_running_app(tmp_path):
    plugin = _plugin(tmp_path)
    _bloated_db(plugin.config_dir / "sonarr.db")
    supervisor = MagicMock()
    supervisor.status.return_value = SimpleNamespace(value="running")
    supervisor.stop = AsyncMock()
    supervisor.start = AsyncMock()
    backups = MagicMock()
    with (
        patch("core.cleanup.ProcessSupervisor.get", return_value=supervisor),
        patch("core.cleanup.BackupManager", return_value=backups),
    ):
        import asyncio

        asyncio.run(
            cleanup.run(_settings(tmp_path), [plugin], leftovers=[], shrink=["sonarr"])
        )
    supervisor.stop.assert_awaited_once()
    supervisor.start.assert_awaited_once()
    backups.snapshot_application.assert_called_once_with("sonarr")
    assert cleanup.public_job()["results"][0]["ok"]


def test_plex_is_skipped_without_opt_in(tmp_path):
    plugin = _plugin(tmp_path, "plex")
    _bloated_db(plugin.config_dir / "plex.db")
    supervisor = MagicMock()
    supervisor.status.return_value = SimpleNamespace(value="stopped")
    with (
        patch("core.cleanup.ProcessSupervisor.get", return_value=supervisor),
        patch("core.cleanup.BackupManager"),
    ):
        import asyncio

        asyncio.run(
            cleanup.run(_settings(tmp_path), [plugin], leftovers=[], shrink=["plex"])
        )
        assert cleanup.public_job()["results"] == []
        asyncio.run(
            cleanup.run(
                _settings(tmp_path),
                [plugin],
                leftovers=[],
                shrink=["plex"],
                include_plex=True,
            )
        )
        assert cleanup.public_job()["results"][0]["ok"]
