"""Home download queues from SABnzbd, NZBGet and qBittorrent."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Any

from core.homepage_arrs import add_download_posters
from core.homepage_shared import _TIMEOUT, _finish_source, hp, logger
from core.integrations.nzbget import NZBGetClient


def homepage_downloads() -> dict[str, Any]:
    """Live download queues and speeds — not served from the Home snapshot cache."""
    catalog = hp.ApplicationCatalog()
    running = hp._running_names()
    items, notes = _collect_download_queues(catalog, running)
    from core.downloads_pause import pause_state

    return {"downloads": items[:40], "widgets": notes, "pause": pause_state()}


def _collect_download_queues(
    catalog: hp.ApplicationCatalog,
    running: set[str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    sab_notes: list[dict[str, Any]] = []
    nzb_notes: list[dict[str, Any]] = []
    qbit_notes: list[dict[str, Any]] = []
    items: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        fut_sab = pool.submit(_collect_sabnzbd_queue, catalog, running, sab_notes)
        fut_nzb = pool.submit(_collect_nzbget_queue, catalog, running, nzb_notes)
        fut_qbit = pool.submit(_collect_qbittorrent_queue, catalog, running, qbit_notes)
        items.extend(fut_sab.result())
        items.extend(fut_nzb.result())
        items.extend(fut_qbit.result())
    add_download_posters(items, running)
    return items, sab_notes + nzb_notes + qbit_notes


def _collect_sabnzbd_queue(
    catalog: hp.ApplicationCatalog,
    running: set[str],
    notes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not hp._source_ready(
        catalog, running, "sabnzbd", "downloads", notes, need_key=True
    ):
        return []
    plugin = catalog.get("sabnzbd")
    key = hp.get_application_api_key("sabnzbd", plugin.config_dir) or ""
    data, error = hp._fetch_json(
        f"http://127.0.0.1:{plugin.port}/api",
        params={"mode": "queue", "output": "json", "apikey": key},
    )
    queue = data.get("queue") if isinstance(data, dict) else None
    slots = queue.get("slots") if isinstance(queue, dict) else None
    overall = _speed_bps(
        queue.get("kbpersec") if isinstance(queue, dict) else None, unit="kb"
    )
    items: list[dict[str, Any]] = []
    if isinstance(slots, list):
        for row in slots:
            if not isinstance(row, dict):
                continue
            status = str(row.get("status") or "")
            speed = _speed_bps(row.get("kbpersec"), unit="kb")
            if speed <= 0 and status.lower() in {"downloading", "grabbing", "fetching"}:
                speed = overall
            items.append(
                {
                    "source": "sabnzbd",
                    "download_id": str(row.get("nzo_id") or ""),
                    "title": row.get("filename") or row.get("name") or "Download",
                    "status": status,
                    "progress": _pct(row.get("percentage")),
                    "speed_bps": speed,
                    "eta": str(row.get("timeleft") or "").strip(),
                }
            )
    payload_error = None if isinstance(data, dict) else "unexpected queue payload"
    return _finish_source(
        notes,
        "downloads",
        "sabnzbd",
        items,
        error or payload_error,
        "queue is empty",
    )


def _collect_nzbget_queue(
    catalog: hp.ApplicationCatalog,
    running: set[str],
    notes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not hp._source_ready(catalog, running, "nzbget", "downloads", notes):
        return []
    plugin = catalog.get("nzbget")
    client = NZBGetClient(port=plugin.port)
    try:
        groups = client._call("listgroups")
        error = None
    except Exception as exc:
        logger.debug("NZBGet queue failed: %s", exc)
        groups = None
        error = str(exc)[:180]
    overall = 0
    if groups:
        try:
            status_row = client._call("status")
        except Exception:
            status_row = None
        if isinstance(status_row, dict):
            overall = _speed_bps(status_row.get("DownloadRate"))
    items: list[dict[str, Any]] = []
    if isinstance(groups, list):
        for row in groups:
            if not isinstance(row, dict):
                continue
            remaining = float(row.get("RemainingSizeMB") or 0)
            total = float(row.get("FileSizeMB") or 0) or 1.0
            status = str(row.get("Status") or "")
            speed = overall if "DOWNLOAD" in status.upper() else 0
            items.append(
                {
                    "source": "nzbget",
                    "download_id": str(row.get("NZBID") or ""),
                    "arr_id": next(
                        (p.get("Value") for p in row.get("Parameters") or [] if p.get("Name") == "drone"), ""
                    ),
                    "title": row.get("NZBName") or "Download",
                    "status": status,
                    "progress": max(
                        0, min(100, int(round(100 * (1.0 - remaining / total))))
                    ),
                    "speed_bps": speed,
                    "eta": "",
                }
            )
    elif groups is None and not error:
        error = "could not read NZBGet queue"
    return _finish_source(notes, "downloads", "nzbget", items, error, "queue is empty")


def _collect_qbittorrent_queue(
    catalog: hp.ApplicationCatalog,
    running: set[str],
    notes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not hp._source_ready(catalog, running, "qbittorrent", "downloads", notes):
        return []
    plugin = catalog.get("qbittorrent")
    client = hp.QBittorrentClient(port=plugin.port)
    if not (client.app_accessible() or client.login()):
        return _finish_source(
            notes,
            "downloads",
            "qbittorrent",
            [],
            "WebUI login failed",
            "queue is empty",
        )
    try:
        resp = client.session.get(f"{client.base_url}/torrents/info", timeout=_TIMEOUT)
        if resp.status_code != 200:
            return _finish_source(
                notes,
                "downloads",
                "qbittorrent",
                [],
                f"HTTP {resp.status_code}",
                "queue is empty",
            )
        rows = resp.json()
    except Exception as exc:
        logger.debug("qBittorrent torrents failed: %s", exc)
        return _finish_source(
            notes, "downloads", "qbittorrent", [], str(exc)[:180], "queue is empty"
        )
    items: list[dict[str, Any]] = []
    if isinstance(rows, list):
        for row in rows:
            if not isinstance(row, dict):
                continue
            if float(row.get("progress") or 0) >= 1:
                continue  # finished; qBittorrent 5 calls it stoppedUP, 4 called it pausedUP
            state = str(row.get("state") or "")
            items.append(
                {
                    "source": "qbittorrent",
                    "download_id": str(row.get("hash") or ""),
                    "title": row.get("name") or "Torrent",
                    "status": _QBIT_STATUS.get(state, state),
                    "progress": int(round(float(row.get("progress") or 0) * 100)),
                    "speed_bps": _speed_bps(row.get("dlspeed")),
                    "eta": _eta_from_seconds(row.get("eta")),
                }
            )
    error = None if isinstance(rows, list) else "unexpected torrents payload"
    return _finish_source(
        notes, "downloads", "qbittorrent", items, error, "no active torrents"
    )


_QBIT_STATUS = {
    "downloading": "Downloading",
    "forcedDL": "Downloading",
    "metaDL": "Fetching metadata",
    "forcedMetaDL": "Fetching metadata",
    "stalledDL": "Stalled",
    "queuedDL": "Queued",
    "checkingDL": "Checking",
    "checkingResumeData": "Checking",
    "allocating": "Allocating",
    "pausedDL": "Paused",
    "stoppedDL": "Paused",
    "moving": "Moving",
    "missingFiles": "Missing files",
    "error": "Error",
}


def _pct(value: Any) -> int:
    try:
        return max(0, min(100, int(round(float(value)))))
    except (TypeError, ValueError):
        return 0


def _speed_bps(value: Any, *, unit: str = "bytes") -> int:
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return 0
    if amount <= 0:
        return 0
    if unit == "kb":
        amount *= 1000
    return int(round(amount))


def _eta_from_seconds(value: Any) -> str:
    try:
        secs = int(value)
    except (TypeError, ValueError):
        return ""
    if secs < 0 or secs > 7 * 24 * 3600:
        return ""
    hours, rem = divmod(secs, 3600)
    minutes, seconds = divmod(rem, 60)
    if hours:
        return f"{hours}h {minutes:02d}m"
    if minutes:
        return f"{minutes}m {seconds:02d}s"
    return f"{seconds}s"
