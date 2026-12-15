"""Configuration backups: selection, SQLite snapshots, verify, restore, jobs, API."""

from __future__ import annotations

import json
import os
import sqlite3
import tarfile
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from core.backup_jobs import BackupJobs
from core.backup_manager import MANIFEST_NAME, BackupManager
from core.settings import Settings


def _settings(tmp_path: Path, **overrides) -> Settings:
    values = dict(
        config_dir=tmp_path / "config",
        install_dir=tmp_path / "config" / "apps",
        download_dir=tmp_path / "downloads",
        media_dir=tmp_path / "media",
        backup_dir=tmp_path / "backups",
        backup_retention=5,
    )
    values.update(overrides)
    cfg = Settings(**values)
    cfg.config_dir.mkdir(parents=True, exist_ok=True)
    return cfg


def _members(archive: str) -> list[str]:
    with tarfile.open(archive) as tar:
        return tar.getnames()


def _wal_db(path: Path, rows: int) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA wal_autocheckpoint=0")
    conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")
    conn.executemany(
        "INSERT INTO items (name) VALUES (?)", [(f"row{i}",) for i in range(rows)]
    )
    conn.commit()
    return conn


def test_backup_never_nests_backups_even_inside_config(tmp_path: Path):
    cfg = _settings(tmp_path, backup_dir=None)
    assert cfg.backup_dir == cfg.config_dir / "backups"
    (cfg.config_dir / "amm_config.json").write_text("{}", encoding="utf-8")
    manager = BackupManager(cfg)
    manager.create_backup(label="one")
    manager.create_backup(label="one")
    newest = manager.list_backups()[0]
    names = _members(newest["path"])
    assert not any(name.startswith("backups/") for name in names)
    assert len({row["name"] for row in manager.list_backups()}) == 2


def test_backup_keeps_large_databases_and_skips_caches(tmp_path: Path):
    cfg = _settings(tmp_path)
    root = cfg.config_dir
    big = root / "jellyfin" / "data" / "data" / "library.db"
    big.parent.mkdir(parents=True)
    with big.open("wb") as fh:
        fh.truncate(110 * 1024 * 1024)
    (root / "jellyfin" / "data" / "metadata" / "People").mkdir(parents=True)
    (root / "jellyfin" / "data" / "metadata" / "People" / "a.jpg").write_bytes(b"img")
    (root / "plex" / "config" / "Cache").mkdir(parents=True)
    (root / "plex" / "config" / "Cache" / "blob").write_bytes(b"x")
    (root / "sonarr" / "Backups").mkdir(parents=True)
    (root / "sonarr" / "Backups" / "old.zip").write_bytes(b"z")
    (root / "sonarr" / "config.xml").write_text("<Config/>", encoding="utf-8")
    (root / "sonarr" / "sonarr.db-wal").write_bytes(b"w")
    (root / "apps" / "sonarr").mkdir(parents=True)
    (root / "apps" / "sonarr" / "Sonarr.dll").write_bytes(b"bin")
    (root / "qbittorrent" / "BT_backup").mkdir(parents=True)
    (root / "qbittorrent" / "BT_backup" / "abc.torrent").write_bytes(b"t")

    info = BackupManager(cfg).create_backup()
    names = set(_members(info["path"]))
    assert "jellyfin/data/data/library.db" in names
    assert "sonarr/config.xml" in names
    assert "qbittorrent/BT_backup/abc.torrent" in names
    assert not any("metadata" in n or "Cache" in n or "Backups" in n for n in names)
    assert "sonarr/sonarr.db-wal" not in names
    assert not any(n.startswith("apps/") for n in names)
    assert MANIFEST_NAME in names
    assert {"jellyfin", "sonarr", "qbittorrent"}.issubset(set(info["sections"]))


def test_backup_skips_runtime_sockets_without_warning(tmp_path: Path):
    cfg = _settings(tmp_path)
    root = cfg.config_dir
    sock_dir = root / "qbittorrent" / "qBittorrent" / "config"
    sock_dir.mkdir(parents=True)
    (sock_dir / "qBittorrent.conf").write_text("[Preferences]\n", encoding="utf-8")
    # Named exclusion (qBittorrent runtime IPC).
    (sock_dir / "ipc-socket").write_bytes(b"")
    # Non-regular special file (FIFO) must also be skipped silently.
    fifo_path = sock_dir / "runtime.pipe"
    os.mkfifo(fifo_path)

    info = BackupManager(cfg).create_backup()

    names = set(_members(info["path"]))
    assert "qbittorrent/qBittorrent/config/qBittorrent.conf" in names
    assert "qbittorrent/qBittorrent/config/ipc-socket" not in names
    assert "qbittorrent/qBittorrent/config/runtime.pipe" not in names
    assert info.get("warnings") == []


def test_sqlite_snapshot_includes_uncheckpointed_wal(tmp_path: Path):
    cfg = _settings(tmp_path)
    db = cfg.config_dir / "sonarr" / "sonarr.db"
    conn = _wal_db(db, 50)
    try:
        assert Path(f"{db}-wal").stat().st_size > 0
        info = BackupManager(cfg).create_backup()
    finally:
        conn.close()

    other = _settings(tmp_path / "other", backup_dir=tmp_path / "backups")
    BackupManager(other).restore_backup(info["name"])
    restored = sqlite3.connect(other.config_dir / "sonarr" / "sonarr.db")
    try:
        assert restored.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 50
    finally:
        restored.close()


def test_restore_drops_stale_wal_and_supports_single_app(tmp_path: Path):
    cfg = _settings(tmp_path)
    root = cfg.config_dir
    (root / "sonarr").mkdir()
    (root / "radarr").mkdir()
    (root / "sonarr" / "config.xml").write_text("sonarr-v1", encoding="utf-8")
    (root / "radarr" / "config.xml").write_text("radarr-v1", encoding="utf-8")
    manager = BackupManager(cfg)
    info = manager.create_backup()

    (root / "sonarr" / "config.xml").write_text("sonarr-v2", encoding="utf-8")
    (root / "radarr" / "config.xml").write_text("radarr-v2", encoding="utf-8")
    (root / "sonarr" / "config.xml-wal").write_text("stale", encoding="utf-8")

    result = manager.restore_backup(info["name"], sections=["sonarr"])
    assert result["sections"] == ["sonarr"]
    assert (root / "sonarr" / "config.xml").read_text(encoding="utf-8") == "sonarr-v1"
    assert (root / "radarr" / "config.xml").read_text(encoding="utf-8") == "radarr-v2"
    assert not (root / "sonarr" / "config.xml-wal").exists()


def test_verify_detects_checksum_mismatch(tmp_path: Path):
    cfg = _settings(tmp_path)
    (cfg.config_dir / "amm_config.json").write_text("{}", encoding="utf-8")
    manager = BackupManager(cfg)
    info = manager.create_backup()
    assert manager.verify_backup(info["name"])["ok"] is True

    sidecar = Path(info["path"] + ".json")
    data = json.loads(sidecar.read_text(encoding="utf-8"))
    data["files"]["amm_config.json"]["sha256"] = "0" * 64
    sidecar.write_text(json.dumps(data), encoding="utf-8")
    result = manager.verify_backup(info["name"])
    assert result["ok"] is False
    assert result["mismatched"] == ["amm_config.json"]


def test_legacy_v1_archive_restores_without_nested_backups(tmp_path: Path):
    cfg = _settings(tmp_path)
    legacy = cfg.config_dir / "backups"
    legacy.mkdir(parents=True)
    staging = tmp_path / "v1"
    (staging / "sonarr").mkdir(parents=True)
    (staging / "sonarr" / "config.xml").write_text("old", encoding="utf-8")
    (staging / "backups").mkdir()
    (staging / "backups" / "amm-nested.tar.gz").write_bytes(b"nested")
    archive = legacy / "amm-20240101-000000-manual.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(staging / "sonarr" / "config.xml", arcname="sonarr/config.xml")
        tar.add(
            staging / "backups" / "amm-nested.tar.gz",
            arcname="backups/amm-nested.tar.gz",
        )

    manager = BackupManager(cfg)
    listed = {row["name"]: row for row in manager.list_backups()}
    assert listed[archive.name]["location"] == "legacy"
    assert listed[archive.name]["format"] == 1
    assert manager.verify_backup(archive.name)["ok"] is True
    manager.restore_backup(archive.name)
    assert (cfg.config_dir / "sonarr" / "config.xml").read_text(
        encoding="utf-8"
    ) == "old"
    assert not (cfg.config_dir / "backups" / "amm-nested.tar.gz").exists()


def test_invalid_backup_names_are_rejected(tmp_path: Path):
    manager = BackupManager(_settings(tmp_path))
    for name in ("../secret.key", "amm-x.tar.gz/../../etc", "notes.txt"):
        with pytest.raises(FileNotFoundError):
            manager.resolve_archive(name)


def test_update_snapshots_are_pruned_and_restorable(tmp_path: Path):
    cfg = _settings(tmp_path)
    (cfg.config_dir / "sonarr").mkdir()
    target = cfg.config_dir / "sonarr" / "config.xml"
    manager = BackupManager(cfg)
    snapshots = []
    for index in range(5):
        target.write_text(f"v{index}", encoding="utf-8")
        snapshots.append(manager.snapshot_application("sonarr"))
    remaining = sorted((cfg.backup_dir / "app-snapshots" / "sonarr").glob("*.tar.gz"))
    assert len(remaining) == 1
    target.write_text("broken", encoding="utf-8")
    manager.restore_application_snapshot(snapshots[-1])
    assert target.read_text(encoding="utf-8") == "v4"


@pytest.mark.asyncio
async def test_restore_job_makes_safety_backup_and_keeps_target(tmp_path: Path):
    cfg = _settings(tmp_path, backup_retention=2)
    config_file = cfg.config_dir / "amm_config.json"
    config_file.write_text(
        json.dumps({"backup_retention": 2, "timezone": "UTC"}), encoding="utf-8"
    )
    jobs = BackupJobs(cfg)
    jobs.start_backup("first")
    first = (await jobs.wait())["result"]["name"]
    jobs.start_backup("second")
    await jobs.wait()

    config_file.write_text(
        json.dumps({"backup_retention": 2, "timezone": "Europe/Amsterdam"}),
        encoding="utf-8",
    )
    jobs.start_restore(first)
    job = await jobs.wait()
    assert job["status"] == "done", job["error"]
    assert job["result"]["safety_backup"].startswith("amm-")
    assert json.loads(config_file.read_text(encoding="utf-8"))["timezone"] == "UTC"
    names = [row["name"] for row in jobs.manager.list_backups()]
    assert job["result"]["safety_backup"] in names
    assert len(names) == 2
    assert jobs.load_state()["last_name"]


def test_backup_schedule_due(tmp_path: Path):
    cfg = _settings(
        tmp_path, backup_schedule="daily", backup_time="03:30", timezone="UTC"
    )
    jobs = BackupJobs(cfg)
    assert jobs.due(now=datetime(2026, 9, 24, 3, 0)) is False
    assert jobs.due(now=datetime(2026, 9, 24, 3, 31)) is True
    setup_completed = datetime(2026, 9, 24, 15, 0, tzinfo=timezone.utc).timestamp()
    assert (
        jobs.due(now=datetime(2026, 9, 24, 15, 1), setup_completed_at=setup_completed)
        is False
    )
    assert (
        jobs.due(now=datetime(2026, 9, 25, 3, 30), setup_completed_at=setup_completed)
        is True
    )
    cfg.backup_schedule = "off"
    assert jobs.due(now=datetime(2026, 9, 24, 3, 31)) is False


def test_backup_api_download_upload_roundtrip(tmp_path: Path, monkeypatch):
    from api.app import create_app
    from api.routers import backups as backups_router
    from core.auth import auth_manager

    cfg = _settings(tmp_path)
    cfg.initialise()
    (cfg.config_dir / "sonarr").mkdir(exist_ok=True)
    (cfg.config_dir / "sonarr" / "config.xml").write_text("<Config/>", encoding="utf-8")
    monkeypatch.setattr(auth_manager, "_settings", cfg)
    jobs = BackupJobs(cfg)
    monkeypatch.setattr(backups_router, "backup_jobs", jobs)
    monkeypatch.setattr(backups_router, "manager", jobs.manager)
    auth_manager._rate._hits.clear()
    client = TestClient(create_app())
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
    headers = {
        "Authorization": f"Bearer {setup.cookies['amm_access']}",
        "X-CSRF-Token": setup.json()["csrf_token"],
    }

    info = jobs.manager.create_backup(label="api")
    download = client.get(f"/api/backups/{info['name']}/download", headers=headers)
    assert download.status_code == 200
    payload = download.content
    jobs.manager.delete_backup(info["name"])

    bad = client.post(
        "/api/backups/upload?filename=junk.tar.gz",
        content=b"not a tarball",
        headers={**headers, "Content-Type": "application/octet-stream"},
    )
    assert bad.status_code == 400

    uploaded = client.post(
        f"/api/backups/upload?filename={info['name']}",
        content=payload,
        headers={**headers, "Content-Type": "application/octet-stream"},
    )
    assert uploaded.status_code == 201, uploaded.text
    assert uploaded.json()["backup"]["name"] == info["name"]
    assert uploaded.json()["backup"]["format"] == 2

    details = client.get(f"/api/backups/{info['name']}", headers=headers)
    assert details.status_code == 200
    assert "sonarr" in details.json()["sections"]
    assert (
        client.get(
            "/api/backups/amm-missing.tar.gz/download", headers=headers
        ).status_code
        == 404
    )


def test_backup_list_reuses_sidecar_summary_until_it_changes(
    tmp_path: Path, monkeypatch
):
    import core.backup_manager as backup_manager

    cfg = _settings(tmp_path)
    (cfg.config_dir / "amm_config.json").write_text("{}", encoding="utf-8")
    manager = BackupManager(cfg)
    info = manager.create_backup(label="cached")
    reads: list[str] = []
    real_read = backup_manager._read_sidecar
    monkeypatch.setattr(
        backup_manager,
        "_read_sidecar",
        lambda path: reads.append(path.name) or real_read(path),
    )

    first = manager.list_backups()
    second = manager.list_backups()
    assert first == second and second[0]["label"] == "cached"
    assert reads == [Path(info["path"]).name]  # parsed once, then served from the cache

    sidecar = backup_manager._sidecar_path(Path(info["path"]))
    data = json.loads(sidecar.read_text(encoding="utf-8"))
    data["label"] = "renamed"
    sidecar.write_text(json.dumps(data), encoding="utf-8")
    os.utime(sidecar, ns=(1, 1))  # different mtime even on coarse filesystems
    assert manager.list_backups()[0]["label"] == "renamed"
    assert len(reads) == 2


def test_hashed_assets_are_cached_as_immutable(tmp_path: Path):
    from api.app import create_app

    client = TestClient(create_app())
    missing = client.get("/assets/does-not-exist-123.js")
    assert "immutable" not in missing.headers.get("cache-control", "")
    built = sorted(
        (Path(__file__).resolve().parents[1] / "frontend" / "dist" / "assets").glob(
            "*.js"
        )
    )
    if built:  # only when the frontend has been built, as the app serves dist then
        response = client.get(f"/assets/{built[0].name}")
        assert response.status_code == 200
        assert (
            response.headers["cache-control"] == "public, max-age=31536000, immutable"
        )


@pytest.fixture(autouse=True)
def events(monkeypatch):
    """Record restore and create calls in order. Stubbing restore keeps the global power-save state file untouched."""
    from core import power_hold

    log: list[str] = []

    async def restore_all():
        log.append("restore")
        return {}

    monkeypatch.setattr(power_hold, "restore_all", restore_all)
    return log


@pytest.fixture
def scheduled_jobs(tmp_path: Path, monkeypatch, events):
    from core import power_state

    cfg = _settings(
        tmp_path, backup_schedule="daily", backup_time="23:30", timezone="UTC"
    )
    jobs = BackupJobs(cfg)

    def create_backup(*args, **kwargs):
        events.append("create")
        return {"name": "fake-backup", "warnings": []}

    monkeypatch.setattr(jobs.manager, "create_backup", create_backup)
    monkeypatch.setattr("core.backup_jobs.pause_reason", lambda: None)
    monkeypatch.setattr("core.wizard.wizard_engine.completed_at", lambda: None)
    monkeypatch.setattr(power_state, "_quiet", False)
    return jobs, events


def _clock(monkeypatch, when: datetime) -> None:
    monkeypatch.setattr("core.update_schedule.local_now", lambda tz, *, now=None: when)


@pytest.mark.asyncio
async def test_scheduled_backup_defers_but_manual_runs(scheduled_jobs, monkeypatch):
    from core import power_state

    jobs, events = scheduled_jobs
    utc = ZoneInfo("UTC")
    jobs.state_file.parent.mkdir(parents=True, exist_ok=True)
    jobs.state_file.write_text(
        json.dumps(
            {"last_scheduled_at": datetime(2026, 12, 3, 23, 40, tzinfo=utc).timestamp()}
        )
    )

    _clock(monkeypatch, datetime(2026, 12, 4, 23, 45, tzinfo=utc))
    monkeypatch.setattr(power_state, "_quiet", True)
    assert await jobs.tick() == "paused"
    assert "create" not in events
    assert json.loads(jobs.state_file.read_text(encoding="utf-8"))["deferred"] is True

    jobs.start_backup("manual")
    await jobs.wait()
    assert events.count("create") == 1


@pytest.mark.asyncio
async def test_deferred_backup_runs_on_first_non_quiet_tick(
    scheduled_jobs, monkeypatch
):
    from core import power_state

    jobs, events = scheduled_jobs
    utc = ZoneInfo("UTC")
    jobs.state_file.parent.mkdir(parents=True, exist_ok=True)
    jobs.state_file.write_text(
        json.dumps(
            {"last_scheduled_at": datetime(2026, 12, 3, 23, 40, tzinfo=utc).timestamp()}
        )
    )

    _clock(monkeypatch, datetime(2026, 12, 4, 23, 45, tzinfo=utc))
    monkeypatch.setattr(power_state, "_quiet", True)
    assert await jobs.tick() == "paused"

    # Dec 5 07:30 is before that day's 23:30 slot, so only the deferred flag makes the backup due.
    _clock(monkeypatch, datetime(2026, 12, 5, 7, 30, tzinfo=utc))
    assert not jobs.due()
    monkeypatch.setattr(power_state, "_quiet", False)
    assert await jobs.tick() == "backed_up"
    assert events.count("create") == 1
    assert "deferred" not in json.loads(jobs.state_file.read_text(encoding="utf-8"))


@pytest.mark.asyncio
async def test_manual_backup_releases_held_apps_before_creating(scheduled_jobs):
    jobs, events = scheduled_jobs
    jobs.start_backup("manual")
    await jobs.wait()
    assert events == ["restore", "create"]


@pytest.mark.asyncio
async def test_scheduled_backup_waits_for_window_end_not_quiet_end(
    scheduled_jobs, monkeypatch
):
    from core import power_state

    jobs, events = scheduled_jobs
    utc = ZoneInfo("UTC")
    jobs.state_file.parent.mkdir(parents=True, exist_ok=True)
    jobs.state_file.write_text(
        json.dumps(
            {"last_scheduled_at": datetime(2026, 12, 3, 23, 40, tzinfo=utc).timestamp()}
        )
    )

    _clock(monkeypatch, datetime(2026, 12, 4, 23, 45, tzinfo=utc))
    power_state.set_quiet(True)
    power_state.set_window(True)
    assert await jobs.tick() == "paused"

    # Quiet ends but the window is still open: the deferred backup stays held.
    power_state.set_quiet(False)
    assert await jobs.tick() == "paused"
    assert "create" not in events

    power_state.set_window(False)
    _clock(monkeypatch, datetime(2026, 12, 5, 7, 30, tzinfo=utc))
    assert await jobs.tick() == "backed_up"
    assert events.count("create") == 1


def test_holyarrs_snapshot_skips_artwork_and_its_own_backups(tmp_path):
    manager = BackupManager(_settings(tmp_path))
    assert manager.is_excluded("holyarrs/artwork/a.jpg")
    assert manager.is_excluded("holyarrs/backups/old.tar.gz")
    assert not manager.is_excluded("holyarrs/holyarrs.db")
