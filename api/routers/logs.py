"""
api/routers/logs.py — Centralized Log Viewer & Live Log Streaming

Provides REST query, error filtering, log downloading, and WebSocket live log streaming
with automatic secret and credential redaction.
"""

from __future__ import annotations

import logging
from typing import Any, Optional
from urllib.parse import urlsplit

from fastapi import (
    APIRouter,
    HTTPException,
    Query,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
    status,
)

from core.auth import COOKIE_ACCESS, auth_manager
from core.log_redactor import redact_log_line
from core.supervisor import ProcessSupervisor

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/logs", tags=["Logs"])


def _ensure_authenticated(request: Request) -> None:
    if auth_manager.setup_required():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required."
        )
    auth_manager.authenticate_request(request)


def _same_origin(websocket: WebSocket) -> bool:
    """Browsers always send Origin on WebSocket upgrades; refuse cross-site pages riding the cookie."""
    origin = websocket.headers.get("origin", "")
    host = websocket.headers.get("host", "")
    if not origin or not host:
        return False
    parsed = urlsplit(origin)
    return parsed.scheme in ("http", "https") and parsed.netloc.lower() == host.lower()


def _authenticate_ws(websocket: WebSocket) -> bool:
    if auth_manager.setup_required() or not _same_origin(websocket):
        return False
    auth_token = websocket.cookies.get(COOKIE_ACCESS)
    if not auth_token:
        return False
    try:
        payload = auth_manager.decode_token(auth_token)
    except HTTPException:
        return False
    return bool(payload.get("sub"))


@router.get("", summary="Query centralized logs")
async def get_logs(
    request: Request,
    app: Optional[str] = Query(None, description="Filter logs by application name"),
    search: Optional[str] = Query(None, description="Case-insensitive text search"),
    level: Optional[str] = Query(
        None, description="Filter by level: error, warning, info, debug"
    ),
    limit: int = Query(200, ge=1, le=2000, description="Max lines to return"),
) -> dict[str, Any]:
    """
    Returns recent in-memory ring buffer log entries across all applications or a specific one,
    scrubbed of secrets and credentials.
    """
    _ensure_authenticated(request)
    supervisor = ProcessSupervisor.get()

    entries = supervisor.list_processes()
    all_lines: list[dict[str, Any]] = []

    for entry_info in entries:
        app_name = entry_info["name"]
        if app and app != app_name:
            continue
        raw_lines = supervisor.get_logs(app_name)
        for line in raw_lines:
            all_lines.append({"app": app_name, "raw": line})

    # Filter by search string
    if search:
        s = search.lower()
        all_lines = [item for item in all_lines if s in item["raw"].lower()]

    # Filter by level
    if level:
        lvl = level.lower()
        if lvl == "error":
            all_lines = [
                item
                for item in all_lines
                if any(
                    w in item["raw"].lower()
                    for w in ("error", "fatal", "exception", "critical", "fail")
                )
            ]
        elif lvl == "warning":
            all_lines = [
                item
                for item in all_lines
                if any(
                    w in item["raw"].lower()
                    for w in ("warn", "warning", "error", "fatal", "exception")
                )
            ]

    # Limit
    sliced = all_lines[-limit:] if len(all_lines) > limit else all_lines

    # Redact secrets
    scrubbed = [
        {
            "app": item["app"],
            "line": redact_log_line(item["raw"]),
        }
        for item in sliced
    ]

    return {
        "total": len(scrubbed),
        "app": app,
        "logs": scrubbed,
    }


@router.get("/download", summary="Download logs as plain text file")
async def download_logs(
    request: Request,
    app: Optional[str] = Query(None, description="Filter logs by application name"),
) -> Response:
    """
    Exports recent application logs as an attachment with secrets scrubbed.
    """
    _ensure_authenticated(request)
    supervisor = ProcessSupervisor.get()
    entries = supervisor.list_processes()

    output_lines: list[str] = []
    for entry_info in entries:
        app_name = entry_info["name"]
        if app and app != app_name:
            continue
        raw_lines = supervisor.get_logs(app_name)
        for line in raw_lines:
            output_lines.append(f"[{app_name}] {redact_log_line(line)}")

    content = "\n".join(output_lines)
    filename = f"{app if app else 'aio-media-manager'}-logs.txt"

    return Response(
        content=content,
        media_type="text/plain",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.websocket("/ws")
@router.websocket("/ws/{app_name}")
async def websocket_logs(
    websocket: WebSocket,
    app_name: Optional[str] = None,
) -> None:
    """
    WebSocket endpoint streaming live logs from ProcessSupervisor in real-time.
    """
    if not _authenticate_ws(websocket):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await websocket.accept()
    supervisor = ProcessSupervisor.get()
    q = supervisor.subscribe_logs(app_name=app_name)

    try:
        while True:
            # Wait for next log event or client message
            event = await q.get()
            event_data = {
                "app": event["app"],
                "stream": event["stream"],
                "line": redact_log_line(event["line"]),
                "timestamp": event.get("timestamp"),
            }
            await websocket.send_json(event_data)
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.debug("WebSocket live logs error: %s", exc)
    finally:
        supervisor.unsubscribe_logs(q)
