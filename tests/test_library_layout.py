"""Canonical library folder layout."""

import platform
from pathlib import Path

import pytest

from core.integrations.sabnzbd import sabnzbd_work_dir
from core.library_layout import LIBRARY_FOLDERS, LibraryLayout
from core.settings import Settings
from core.storage import StorageManager, _fs_type_macos


@pytest.mark.skipif(platform.system() != "Darwin", reason="macOS statfs only")
def test_fs_type_macos_reads_type_name(tmp_path: Path):
    for _ in range(200):
        fs_type = _fs_type_macos(tmp_path)
    assert fs_type not in ("", "unknown")
    assert fs_type.isprintable()


def test_storage_creates_media_download_and_transcode_folders(tmp_path: Path):
    cfg = Settings(
        config_dir=tmp_path / "config",
        install_dir=tmp_path / "apps",
        download_dir=tmp_path / "downloads",
        media_dir=tmp_path / "media",
        cache_dir=tmp_path / "cache",
    )
    layout = StorageManager(cfg).create_standard_layout()
    assert layout.incomplete.is_dir()
    # SABnzbd lists every folder in its download_dir as an orphaned job.
    assert layout.incomplete_usenet.is_dir()
    assert layout.incomplete_usenet.parent == layout.incomplete
    assert layout.complete.is_dir()
    assert layout.transcode_jellyfin.is_dir()
    assert layout.transcode_plex.is_dir()
    assert layout.bookdrop.is_dir()
    for name in LIBRARY_FOLDERS:
        assert layout.media_path(name).is_dir()
        assert layout.complete_path(name).is_dir()
        assert layout.torrent_path(name).is_dir()


def test_sabnzbd_keeps_the_shared_folder_while_it_holds_its_jobs(tmp_path: Path):
    layout = LibraryLayout(tmp_path / "media", tmp_path / "dl", tmp_path / "cache")
    (layout.incomplete / "sonarr" / "Some.Torrent").mkdir(parents=True)
    assert sabnzbd_work_dir(layout) == layout.incomplete_usenet
    job = layout.incomplete / "Failed.Job" / "__ADMIN__"
    job.mkdir(parents=True)
    assert sabnzbd_work_dir(layout) == layout.incomplete
    job.rmdir()
    (layout.incomplete_usenet / "New.Job" / "__ADMIN__").mkdir(parents=True)
    assert sabnzbd_work_dir(layout) == layout.incomplete_usenet


def test_library_layout_paths_are_under_configured_roots(tmp_path: Path):
    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "dl",
        media_dir=tmp_path / "lib",
        cache_dir=tmp_path / "c",
    )
    layout = LibraryLayout.from_settings(cfg)
    payload = layout.as_dict()
    assert payload["libraries"]["anime"] == str(tmp_path / "lib" / "anime")
    assert payload["complete_categories"]["music"] == str(
        tmp_path / "dl" / "complete" / "music"
    )
    assert layout.bookdrop == tmp_path / "dl" / "complete" / "books"
    assert layout.bookdrop == layout.complete_path("books")
    assert layout.books == tmp_path / "lib" / "books"
    assert "audiobooks" not in payload["libraries"]
    assert payload["transcode_jellyfin"].endswith("transcode/jellyfin")


def test_jellyfin_libraries_include_books(tmp_path: Path):
    from core.library_layout import jellyfin_libraries

    layout = LibraryLayout(
        media_dir=tmp_path / "lib",
        download_dir=tmp_path / "dl",
        cache_dir=tmp_path / "c",
    )
    names = {row[0]: (row[1], row[2]) for row in jellyfin_libraries(layout)}
    assert names["Books"] == ("books", layout.books)
    assert "Audiobooks" not in names


def test_parallel_storage_checks_preserve_existing_files(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    marker = tmp_path / ".amm_write_test"
    marker.write_text("existing data")
    together = Barrier(2)
    touch = Path.touch

    def concurrent_touch(path, *args, **kwargs):
        result = touch(path, *args, **kwargs)
        if path == marker:
            together.wait(timeout=5)
        return result

    monkeypatch.setattr(Path, "touch", concurrent_touch)
    monkeypatch.setattr("core.storage._detect_fs_type", lambda path: "test")
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda _: StorageManager._inspect_path(tmp_path, "probe"), range(2)
            )
        )
    assert all(info.writable for info in results)
    assert marker.read_text() == "existing data"
    assert list(tmp_path.iterdir()) == [marker]
