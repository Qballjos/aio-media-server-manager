"""
api/routers/integrations.py — Automatic Integration Engine API Endpoints.

Provides endpoints to inspect connectivity and trigger automatic inter-application wiring.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Request

from core.auth import auth_manager
from core.integrations.engine import integration_engine
from core.integrations.lifecycle import schedule_full_wiring

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/integrations", tags=["Integrations"])


def _ensure_authenticated(request: Request) -> None:
    if not auth_manager.setup_required():
        auth_manager.authenticate_request(request)


@router.get("/status", summary="Inspect application integration and wiring status")
async def get_integration_status(request: Request) -> dict[str, Any]:
    """
    Returns detected API keys, running statuses, and wiring readiness.
    """
    _ensure_authenticated(request)
    status_report = integration_engine.get_wiring_status()
    return {"integrations": status_report}


@router.post("/run", summary="Trigger automatic inter-application wiring")
async def run_integration_wiring(request: Request) -> dict[str, Any]:
    """
    Executes automatic category setup, download client registration, indexer synchronization,
    and media server linking.
    """
    _ensure_authenticated(request)
    return await schedule_full_wiring()


def _facts_kwargs() -> dict[str, Any]:
    eng = integration_engine
    return dict(
        installed=eng._installed,
        running=eng._is_app_running,
        port_for=eng._port,
        config_dir_for=lambda name: (
            eng._catalog.get(name).config_dir
            if eng._catalog.has(name)
            else eng._settings.config_dir / name
        ),
        wizard_selections=eng._wizard_selections(),
    )


@router.get("/recommendations", summary="Recommended settings waiting for review")
async def get_recommendations(request: Request) -> dict[str, Any]:
    _ensure_authenticated(request)
    from core.defaults.runner import list_recommendations

    return {"items": list_recommendations(integration_engine._settings.config_dir)}


async def _review_action(request: Request, rule_id: str, action: str) -> dict[str, Any]:
    import asyncio

    from fastapi import HTTPException

    from core.defaults import runner
    from core.defaults.review import NotPending

    _ensure_authenticated(request)
    config_dir = integration_engine._settings.config_dir
    try:
        if action == "apply":
            await asyncio.to_thread(
                runner.apply_recommendation, config_dir, rule_id, **_facts_kwargs()
            )
        else:
            await asyncio.to_thread(runner.dismiss_recommendation, config_dir, rule_id)
    except NotPending:
        raise HTTPException(status_code=404, detail="No such recommendation")
    except Exception as exc:
        logger.warning(
            "Recommendation %s %s failed: %s", rule_id, action, type(exc).__name__
        )
        raise HTTPException(status_code=502, detail="The app did not accept the change")
    return {"ok": True}


@router.post(
    "/recommendations/{rule_id}/apply", summary="Apply one recommended setting"
)
async def apply_recommendation(rule_id: str, request: Request) -> dict[str, Any]:
    return await _review_action(request, rule_id, "apply")


@router.post(
    "/recommendations/{rule_id}/dismiss", summary="Dismiss one recommended setting"
)
async def dismiss_recommendation(rule_id: str, request: Request) -> dict[str, Any]:
    return await _review_action(request, rule_id, "dismiss")


@router.post(
    "/verify", summary="Read back configuration and verify application connections"
)
async def verify(request: Request) -> dict[str, Any]:
    auth_manager.authenticate_request(request)
    import asyncio
    from core.integration_verify import verify_integrations

    return await asyncio.to_thread(verify_integrations)


@router.get("/public-indexers", summary="Public starter indexer opt-in")
async def get_indexer_choice(request: Request) -> dict[str, Any]:
    auth_manager.authenticate_request(request)
    from core.app_prefs import load_prefs
    from core.integrations.prowlarr import STARTER_INDEXERS

    options = (load_prefs().get("options") or {}).get("prowlarr") or {}
    return {
        "enabled": options.get("public_indexers_opt_in") is True,
        "indexers": list(STARTER_INDEXERS),
    }


from pydantic import BaseModel, StrictBool


class IndexerChoice(BaseModel):
    enabled: StrictBool


@router.put("/public-indexers", summary="Explicitly opt in to public starter indexers")
async def set_indexer_choice(body: IndexerChoice, request: Request) -> dict[str, Any]:
    auth_manager.authenticate_request(request)
    from core.app_prefs import set_app_option

    set_app_option("prowlarr", "public_indexers_opt_in", body.enabled)
    return await get_indexer_choice(request)
