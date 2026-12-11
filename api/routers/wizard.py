"""api/routers/wizard.py — Guided 12-Step Setup Wizard API Endpoints."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status

from core.auth import auth_manager
from core.cloudflare_tunnel import cloudflare_tunnel
from core.integrations.lifecycle import bring_up_vpn
from core.settings import settings
from core.wizard import wizard_engine

logger = logging.getLogger(__name__)


def _require_admin(request: Request) -> None:
    """The wizard runs after the first admin exists; every route needs that admin's session."""
    if auth_manager.setup_required():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required."
        )
    auth_manager.authenticate_request(request)


def _refuse_when_completed() -> None:
    if wizard_engine.is_completed():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Setup wizard already completed.",
        )


router = APIRouter(
    prefix="/api/wizard", tags=["Wizard"], dependencies=[Depends(_require_admin)]
)


@router.get("/status", summary="Get wizard completion status and current step")
async def get_wizard_status() -> dict[str, Any]:
    return await asyncio.to_thread(wizard_engine.get_status)


@router.get(
    "/step/{step_id}", summary="Get configuration schema and data for a wizard step"
)
async def get_wizard_step(step_id: int) -> dict[str, Any]:
    if step_id < 1 or step_id > 12:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Step ID must be between 1 and 12",
        )
    return await asyncio.to_thread(wizard_engine.get_step_data, step_id)


@router.post("/step/{step_id}", summary="Submit selections for a wizard step")
async def submit_wizard_step(step_id: int, request: Request) -> dict[str, Any]:
    if step_id < 1 or step_id > 12:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Step ID must be between 1 and 12",
        )
    _refuse_when_completed()
    try:
        data = await request.json()
        if not isinstance(data, dict):
            data = {}
    except Exception:
        data = {}
    try:
        return await asyncio.to_thread(
            wizard_engine.update_step_selections, step_id, data
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc


@router.post("/skip", summary="Skip remaining wizard steps and open the dashboard")
async def skip_wizard() -> dict[str, Any]:
    return await asyncio.to_thread(wizard_engine.skip)


@router.post("/execute", summary="Execute wizard installation and automatic wiring")
async def execute_wizard(background_tasks: BackgroundTasks) -> dict[str, Any]:
    _refuse_when_completed()
    result = await wizard_engine.execute_installation()
    if settings.cloudflare_tunnel_enabled:
        # Remote access first, so the dashboard is reachable while apps install.
        background_tasks.add_task(cloudflare_tunnel.start)
    if settings.vpn_enabled:
        # The wizard only saved the VPN switch; bring the tunnel up now so
        # qBittorrent/Prowlarr can start as soon as their installs finish.
        background_tasks.add_task(bring_up_vpn)
    return result
