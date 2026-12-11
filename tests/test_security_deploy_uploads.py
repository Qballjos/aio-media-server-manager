"""Uploads stop at their size cap while streaming instead of buffering the whole body."""

from __future__ import annotations

import io
import tarfile
from pathlib import Path

from fastapi.testclient import TestClient

from api.app import create_app
from api.routers import backups as backups_router
from api.routers import settings as settings_api
from core import settings as settings_mod
from core.auth import auth_manager
from core.backup_jobs import BackupJobs
from core.settings import Settings

_MIN_PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000a49444154789c63000100000500010d0a2db40000000049454e44ae426082"
)


def _client(
    tmp_path: Path, monkeypatch
) -> tuple[TestClient, dict[str, str], BackupJobs]:
    import core.branding as branding_mod

    cfg = Settings(
        config_dir=tmp_path / "config",
        install_dir=tmp_path / "config" / "apps",
        download_dir=tmp_path / "downloads",
        media_dir=tmp_path / "media",
        backup_dir=tmp_path / "backups",
    )
    cfg.initialise()
    monkeypatch.setattr(auth_manager, "_settings", cfg)
    monkeypatch.setattr(settings_api, "settings", cfg)
    monkeypatch.setattr(settings_mod, "settings", cfg)
    monkeypatch.setattr(branding_mod, "settings", cfg)
    jobs = BackupJobs(cfg)
    monkeypatch.setattr(backups_router, "backup_jobs", jobs)
    monkeypatch.setattr(backups_router, "manager", jobs.manager)
    auth_manager._rate._hits.clear()
    client = TestClient(create_app())
    body = {
        "username": "admin",
        "email": "admin@example.com",
        "password": "StrongPassword123!",
    }
    ensure_token = getattr(auth_manager, "ensure_setup_token", None)
    if ensure_token is not None:  # first-run setup token, when this build requires one
        body["setup_token"] = ensure_token()
    setup = client.post("/api/auth/setup", json=body)
    assert setup.status_code == 200
    # The session cookie stays on the client; older builds also return a bearer token.
    headers = {"X-CSRF-Token": setup.json()["csrf_token"]}
    if setup.json().get("access_token"):
        headers["Authorization"] = f"Bearer {setup.json()['access_token']}"
    return client, headers, jobs


def _chunks(total: int, size: int = 64):
    sent = 0
    while sent < total:
        step = min(size, total - sent)
        sent += step
        yield b"\x89PNG\r\n\x1a\n"[:step] if sent == step else b"x" * step


def _tarball() -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        info = tarfile.TarInfo("manifest.json")
        data = b"{}"
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def test_branding_upload_rejects_declared_oversize(tmp_path: Path, monkeypatch):
    import core.branding as branding_mod

    client, headers, _ = _client(tmp_path, monkeypatch)
    monkeypatch.setattr(branding_mod, "MAX_BYTES", 32)
    res = client.put("/api/branding/header", content=b"x" * 33, headers=headers)
    assert res.status_code == 413


def test_branding_upload_stops_streamed_body_at_cap(tmp_path: Path, monkeypatch):
    import core.branding as branding_mod

    client, headers, _ = _client(tmp_path, monkeypatch)
    monkeypatch.setattr(branding_mod, "MAX_BYTES", 128)
    # A generator body is sent chunked, without Content-Length.
    res = client.put("/api/branding/header", content=_chunks(1024), headers=headers)
    assert res.status_code == 413
    assert not any((tmp_path / "config").rglob("header.*"))


def test_branding_upload_under_cap_still_validates_and_saves(
    tmp_path: Path, monkeypatch
):
    client, headers, _ = _client(tmp_path, monkeypatch)
    assert (
        client.put(
            "/api/branding/header", content=b"not an image", headers=headers
        ).status_code
        == 422
    )
    ok = client.put("/api/branding/header", content=_MIN_PNG, headers=headers)
    assert ok.status_code == 200, ok.text
    assert ok.json()["slots"]["header"]["custom"] is True


def test_backup_upload_rejects_declared_oversize(tmp_path: Path, monkeypatch):
    client, headers, jobs = _client(tmp_path, monkeypatch)
    monkeypatch.setattr(backups_router, "_UPLOAD_LIMIT", 32)
    res = client.post("/api/backups/upload", content=b"x" * 33, headers=headers)
    assert res.status_code == 413
    assert list(jobs.manager.backup_root.iterdir()) == []


def test_backup_upload_stops_streamed_body_and_leaves_no_partial(
    tmp_path: Path, monkeypatch
):
    client, headers, jobs = _client(tmp_path, monkeypatch)
    monkeypatch.setattr(backups_router, "_UPLOAD_LIMIT", 128)
    res = client.post("/api/backups/upload", content=_chunks(1024), headers=headers)
    assert res.status_code == 413
    assert list(jobs.manager.backup_root.iterdir()) == []


def test_backup_upload_under_cap_is_renamed_into_place(tmp_path: Path, monkeypatch):
    client, headers, jobs = _client(tmp_path, monkeypatch)
    payload = _tarball()
    monkeypatch.setattr(backups_router, "_UPLOAD_LIMIT", len(payload))
    res = client.post(
        "/api/backups/upload?filename=amm-test.tar.gz", content=payload, headers=headers
    )
    assert res.status_code == 201, res.text
    names = sorted(p.name for p in jobs.manager.backup_root.iterdir())
    assert "amm-test.tar.gz" in names
    assert not [name for name in names if name.endswith(".partial")]
