"""Settings → Power save: quiet-hours status for the dashboard."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request

from core.auth import auth_manager
from core.power_save import power_save

router = APIRouter(prefix="/api/power-save", tags=["Maintenance"])


def _ensure_admin(request: Request) -> None:
    if auth_manager.setup_required():
        raise HTTPException(status_code=400, detail="Setup required.")
    auth_manager.authenticate_request(request)


@router.get("/status", summary="Quiet-hours state and per-app holds")
async def power_save_status(request: Request) -> dict[str, Any]:
    _ensure_admin(request)
    return power_save.status()
