"""Shared Home helpers: app URLs, JSON fetches and per-source widget notes."""

from __future__ import annotations

import importlib
import logging
from datetime import datetime
from typing import Any, Optional

import requests

from core.app_web_url import app_web_ui_url
from core.supervisor import ProcessSupervisor

# Same logger name as before the split, so log output is unchanged.
logger = logging.getLogger("core.homepage")


class _Facade:
    """Look names up on ``core.homepage`` at call time.

    Callers and tests patch helpers such as ``core.homepage._fetch_json`` on the public
    module; resolving them through it keeps those patches effective after the split.
    """

    def __getattr__(self, name: str) -> Any:
        return getattr(importlib.import_module("core.homepage"), name)


hp = _Facade()

_TIMEOUT = 2.0
_SICK_STATES = frozenset({"crash_loop", "failed", "rollback_failed"})


def _running_names() -> set[str]:
    try:
        supervisor = ProcessSupervisor.get()
        return {
            item["name"]
            for item in supervisor.list_processes()
            if item.get("state") == "running"
        }
    except Exception:
        return set()


def _process_states() -> dict[str, dict[str, Any]]:
    try:
        supervisor = ProcessSupervisor.get()
        return {item["name"]: item for item in supervisor.list_processes()}
    except Exception:
        return {}


def _web_url(app_name: str, port: int, host: str, scheme: str = "http") -> str:
    return app_web_ui_url(
        app_name=app_name,
        port=port,
        hostname=host,
        scheme=scheme,
    )


def _port(catalog: hp.ApplicationCatalog, name: str, fallback: int) -> int:
    if catalog.has(name):
        return catalog.get(name).port
    return fallback


def _arr_headers(name: str, config_dir) -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    key = hp.get_application_api_key(name, config_dir)
    if key:
        headers["X-Api-Key"] = key
    return headers


def _note(
    notes: list[dict[str, Any]],
    widget: str,
    source: str,
    state: str,
    detail: str,
    *,
    count: int = 0,
) -> None:
    notes.append(
        {
            "widget": widget,
            "source": source,
            "state": state,
            "detail": detail,
            "count": count,
        }
    )


def _source_ready(
    catalog: hp.ApplicationCatalog,
    running: set[str],
    name: str,
    widget: str,
    notes: list[dict[str, Any]],
    *,
    need_key: bool = False,
) -> bool:
    if not catalog.has(name) or not catalog.get(name).is_installed():
        _note(notes, widget, name, "skipped", "not installed")
        return False
    if name not in running:
        _note(notes, widget, name, "skipped", "stopped")
        return False
    if need_key and not hp.get_application_api_key(name, catalog.get(name).config_dir):
        _note(notes, widget, name, "error", "running but no API key yet")
        return False
    return True


def _iso_when(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    return text


def _when_sort_key(item: dict[str, Any]) -> float:
    text = str(item.get("when") or "").strip()
    if not text:
        return 0.0
    if text.isdigit() and len(text) >= 9:
        try:
            return float(text)
        except ValueError:
            return 0.0
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _get_json(
    url: str,
    *,
    headers: Optional[dict[str, str]] = None,
    params: Optional[dict[str, Any]] = None,
) -> Any:
    data, _error = hp._fetch_json(url, headers=headers, params=params)
    return data


def _fetch_json(
    url: str,
    *,
    headers: Optional[dict[str, str]] = None,
    params: Optional[dict[str, Any]] = None,
    timeout: float | None = None,
) -> tuple[Any, str | None]:
    try:
        resp = requests.get(
            url, headers=headers or {}, params=params, timeout=timeout or _TIMEOUT
        )
        if resp.status_code == 200:
            return resp.json(), None
        return None, f"HTTP {resp.status_code}"
    except requests.Timeout:
        return None, f"timed out after {int(timeout or _TIMEOUT)}s"
    except Exception as exc:
        logger.debug("Homepage GET %s failed: %s", url, exc)
        return None, str(exc)[:180]


def _fetch_bytes(
    url: str,
    *,
    headers: Optional[dict[str, str]] = None,
    params: Optional[dict[str, Any]] = None,
) -> tuple[bytes | None, str, str | None]:
    try:
        resp = requests.get(url, headers=headers or {}, params=params, timeout=_TIMEOUT)
        if resp.status_code != 200 or not resp.content:
            return None, "", f"HTTP {resp.status_code}"
        ctype = (resp.headers.get("Content-Type") or "image/jpeg").split(";")[0].strip()
        return resp.content, ctype or "image/jpeg", None
    except Exception as exc:
        logger.debug("Homepage image GET %s failed: %s", url, exc)
        return None, "", str(exc)[:180]


def _finish_source(
    notes: list[dict[str, Any]],
    widget: str,
    source: str,
    items: list[dict[str, Any]],
    error: str | None,
    empty_detail: str,
) -> list[dict[str, Any]]:
    if error:
        _note(notes, widget, source, "error", error)
        return []
    if not items:
        _note(notes, widget, source, "empty", empty_detail)
        return []
    _note(notes, widget, source, "ok", f"{len(items)} item(s)", count=len(items))
    return items


def _app_web(catalog: hp.ApplicationCatalog, name: str, host: str, scheme: str) -> str:
    if not catalog.has(name):
        return ""
    return hp._web_url(name, catalog.get(name).port, host, scheme)


def _as_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _format_bytes(raw: Any) -> str:
    try:
        size = float(raw)
    except (TypeError, ValueError):
        return ""
    if size >= 1_073_741_824:
        return f"{size / 1_073_741_824:.1f} GB"
    if size >= 1_048_576:
        return f"{size / 1_048_576:.0f} MB"
    return ""


def _http_error_detail(resp: requests.Response, name: str) -> str:
    message = ""
    try:
        payload = resp.json()
    except Exception:
        payload = None
    if isinstance(payload, dict):
        message = str(payload.get("message") or payload.get("error") or "").strip()
    elif isinstance(payload, list) and payload:
        message = str(payload[0]).strip()
    if message:
        return message[:300]
    return f"{name} returned HTTP {resp.status_code}."
