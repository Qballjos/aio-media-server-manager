"""
api/routers/catalog.py — Application Catalog & Port Management Endpoints

Lists available applications, port allocations, dependencies, and triggers installs.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, status

from applications.catalog import ApplicationCatalog
from core.auth import auth_manager
from core.installer.arch import detect_system_arch
from core.integrations.lifecycle import finalize_application_install
from core.port_manager import PortManager
from core.settings import settings

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/catalog", tags=["Catalog"])

catalog = ApplicationCatalog(app_settings=settings)
port_manager = PortManager(app_settings=settings)


def _ensure_authenticated(request: Request) -> None:
    if not auth_manager.setup_required():
        auth_manager.authenticate_request(request)


@router.get("", summary="List application catalog")
async def list_catalog(request: Request) -> dict[str, Any]:
    """
    Returns the application catalog categorized by tier and category,
    including installation status, port, and architecture compatibility.
    """
    _ensure_authenticated(request)
    arch = detect_system_arch().value
    entries = catalog.entries()

    return {
        "host_architecture": arch,
        "applications": entries,
        "by_tier": catalog.by_tier(),
        "counts": catalog.counts(entries),
    }


@router.get("/ports", summary="List port allocations")
async def list_ports(request: Request) -> dict[str, Any]:
    """
    Returns active port allocations, collision checks, and suggested alternates.
    """
    _ensure_authenticated(request)
    for plugin in catalog.all_plugins():
        port_manager.register(plugin.name, plugin.port)
    allocations = []
    for plugin in catalog.all_plugins():
        alloc = port_manager.inspect(plugin.name, plugin.manifest.default_port)
        allocations.append(
            {
                "app_name": alloc.app_name,
                "port": alloc.port,
                "default_port": alloc.default_port,
                "in_use": alloc.in_use,
                "conflict": alloc.conflict,
                "suggested_port": alloc.suggested_port,
            }
        )

    return {
        "api_port": settings.api_port,
        "allocations": allocations,
    }


@router.get("/install-jobs", summary="Current installation and configuration activity")
async def install_jobs(request: Request) -> dict[str, Any]:
    from core.install_jobs import snapshot

    _ensure_authenticated(request)
    return {"jobs": snapshot()}


@router.get("/{name}/preflight", summary="Check installation prerequisites")
async def preflight(
    name: str, request: Request, operation: str = "install"
) -> dict[str, Any]:
    auth_manager.authenticate_request(request)
    from core.preflight import inspect_action

    try:
        plugin = catalog.get(name)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Unknown application") from exc
    if operation not in {"install", "update"}:
        raise HTTPException(status_code=422, detail="Invalid operation")
    return await asyncio.to_thread(
        inspect_action, plugin, settings, operation=operation, network=True
    )


@router.get("/{name}", summary="Get application details")
async def get_application_details(name: str, request: Request) -> dict[str, Any]:
    """
    Returns manifest and status details for a specific application.
    """
    _ensure_authenticated(request)
    try:
        plugin = catalog.get(name)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))

    if not plugin.supports_current_arch():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Application '{name}' is not available for this host architecture.",
        )

    return plugin.catalog_entry()


@router.post("/{name}/install", summary="Install an application")
async def install_application(
    name: str,
    request: Request,
    background_tasks: BackgroundTasks,
) -> dict[str, Any]:
    """
    Triggers installation of the application in the background.
    """
    _ensure_authenticated(request)
    try:
        plugin = catalog.get(name)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))

    from core.install_jobs import get_job, set_job

    job = get_job(name)
    if job and job["status"] in {"queued", "installing", "configuring", "updating"}:
        return {
            "status": job["status"],
            "message": job["message"]
            or f"Setup is already in progress for '{plugin.manifest.display_name}'.",
        }

    if plugin.is_installed():
        set_job(name, "already_installed")
        return {
            "status": "already_installed",
            "message": f"Application '{name}' is already installed.",
            "version": plugin.installed_metadata().get("version"),
        }

    if not plugin.supports_current_arch():
        arch = detect_system_arch().value
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Application '{name}' has no build for host architecture '{arch}'. "
                "Installs never fall back to another CPU architecture."
            ),
        )

    conflicts = catalog.installed_conflicts(name)
    if conflicts:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"{plugin.manifest.display_name} cannot run next to "
                f"{', '.join(conflicts)}: they manage the same library. Uninstall one first."
            ),
        )

    from core.diagnostics import diagnostics
    from core.maintenance import begin_install, end_install

    from core.preflight import require_action, PreflightError

    try:
        await asyncio.to_thread(require_action, plugin, settings)
    except PreflightError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    set_job(name, "queued", "Waiting to start installation")

    async def _do_install():
        set_job(name, "installing", "Preparing installation")
        begin_install()
        try:
            logger.info("Starting background install for '%s'...", name)
            await asyncio.to_thread(plugin.install)
            logger.info("Background install for '%s' completed successfully.", name)
            set_job(name, "configuring", "Starting application")
            try:
                report = await finalize_application_install(plugin)
            except Exception as err:
                logger.error(
                    "Post-install wiring failed for '%s': %s", name, err, exc_info=True
                )
                set_job(name, "failed", f"Automatic setup failed: {err}")
            else:
                if report.get("wiring_error"):
                    set_job(
                        name,
                        "failed",
                        f"Automatic setup failed: {report['wiring_error']}",
                    )
                else:
                    set_job(name, "started")
        except Exception as err:
            logger.error("Failed to install '%s': %s", name, err, exc_info=True)
            set_job(name, "failed", str(err))
            diagnostics.record_exception(err, source=f"install:{name}")
        finally:
            end_install()

    background_tasks.add_task(_do_install)

    return {
        "status": "installing",
        "message": f"Installation started for '{plugin.manifest.display_name}'.",
    }


@router.post(
    "/{name}/retry-setup", summary="Retry starting and connecting an installed app"
)
async def retry_setup(name: str, request: Request, background_tasks: BackgroundTasks):
    auth_manager.authenticate_request(request)
    from core.install_jobs import get_job, set_job
    from core.maintenance import action_conflict, begin_install, end_install

    try:
        plugin = catalog.get(name)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Unknown application") from exc
    if not plugin.is_installed():
        raise HTTPException(status_code=409, detail="Install this application first")
    if action_conflict("install"):
        raise HTTPException(
            status_code=409, detail="Wait for backup/update maintenance to finish"
        )
    previous = get_job(name) or {}
    if previous.get("status") in {"queued", "installing", "configuring", "updating"}:
        raise HTTPException(status_code=409, detail="Setup is already running")
    if previous.get("status") == "rollback_failed":
        raise HTTPException(
            status_code=409, detail="Resolve incomplete recovery before retrying setup"
        )
    set_job(name, "configuring", "Retrying application setup")

    async def work():
        begin_install()
        try:
            report = await finalize_application_install(plugin)
            if report.get("wiring_error"):
                raise RuntimeError(report["wiring_error"])
            set_job(name, "started", "Application setup completed")
        except Exception as exc:
            set_job(name, "failed", f"Automatic setup failed: {exc}")
        finally:
            end_install()

    background_tasks.add_task(work)
    return {"status": "configuring"}
