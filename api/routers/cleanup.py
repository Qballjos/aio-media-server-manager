"""Settings → Maintenance: scan, clean up leftovers and shrink app databases."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from api.routers.applications import catalog
from core import cleanup
from core.auth import auth_manager
from core.settings import settings

router = APIRouter(prefix="/api/cleanup", tags=["Maintenance"])

_LEFTOVER_KINDS = {"old_versions", "update_backups", "old_logs"}
_background: set[asyncio.Task] = set()


def _ensure_admin(request: Request) -> None:
    if auth_manager.setup_required():
        raise HTTPException(status_code=400, detail="Setup required.")
    auth_manager.authenticate_request(request)


class CleanupBody(BaseModel):
    leftovers: list[str] = Field(default_factory=list)
    shrink: list[str] = Field(default_factory=list)
    include_plex: bool = False


@router.get("", summary="What can be cleaned up or shrunk")
async def cleanup_scan(request: Request) -> dict[str, Any]:
    _ensure_admin(request)
    return await asyncio.to_thread(cleanup.scan, settings, catalog.all_plugins())


@router.get("/status", summary="Progress of the running cleanup")
async def cleanup_status(request: Request) -> dict[str, Any]:
    _ensure_admin(request)
    return cleanup.public_job()


@router.post("/run", summary="Clean up leftovers and shrink databases")
async def cleanup_run(body: CleanupBody, request: Request) -> dict[str, Any]:
    _ensure_admin(request)
    from core.maintenance import pause_reason

    if cleanup.is_running():
        raise HTTPException(status_code=409, detail="A cleanup is already running.")
    if pause_reason():
        raise HTTPException(
            status_code=409, detail=f"Wait until {pause_reason()} has finished."
        )
    unknown = set(body.leftovers) - _LEFTOVER_KINDS
    if unknown:
        raise HTTPException(
            status_code=422, detail=f"Unknown cleanup item: {sorted(unknown)[0]}"
        )
    if not body.leftovers and not body.shrink:
        raise HTTPException(status_code=422, detail="Choose something to clean up.")
    task = asyncio.create_task(
        cleanup.run(
            settings,
            catalog.all_plugins(),
            leftovers=body.leftovers,
            shrink=body.shrink,
            include_plex=body.include_plex,
        )
    )
    _background.add(task)
    task.add_done_callback(_background.discard)
    return {"status": "started"}
