"""Public hostname map + Cloudflare Tunnel publish from the Settings UI."""

from __future__ import annotations

import logging
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field

from core.auth import auth_manager
from core.cloudflare_access import access_status, apply_access, load_access_state
from core.cloudflare_api import (
    CloudflareApiError,
    api_token_configured,
    decode_tunnel_token,
    publish_hostnames,
    set_api_token,
    verify_api_access,
)
from core.cloudflare_api import planned_routes
from core.homepage import clear_homepage_snapshot_cache
from core.public_hostnames import (
    ACCESS_GATE_APPS,
    PublicHostnameError,
    load_hostnames,
    save_hostnames,
)
from core.cloudflare_tunnel import cloudflare_tunnel
from core.settings import settings

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/cloudflare/hostnames", tags=["Cloudflare Hostnames"])


def _sync_after_hostname_change() -> None:
    """Refresh apps that depend on public hostname settings."""
    try:
        from applications.shelfmark_mirrors import sync_shelfmark_audiobook_library_url

        sync_shelfmark_audiobook_library_url(settings.config_dir / "shelfmark")
    except Exception as exc:
        logger.debug(
            "Shelfmark library URL sync after hostname change failed (%s: %s)",
            type(exc).__name__,
            exc,
        )
    try:
        from core.integrations.sabnzbd import ensure_sabnzbd_public_access

        ensure_sabnzbd_public_access(settings.config_dir / "sabnzbd")
    except Exception as exc:
        logger.debug(
            "SABnzbd public access sync after hostname change failed (%s: %s)",
            type(exc).__name__,
            exc,
        )


async def _apply_access_for_published(
    result: dict[str, Any], host_map: dict[str, Any] | None
) -> dict[str, Any]:
    """Put Cloudflare Access on every exposed gated app, including NeutArr.

    Publishing the subdomain is what makes the hostname public. Access follows
    that same step when a login method already exists in Zero Trust. A missing
    login method leaves the tunnel publish in place and says why Access did not.
    """
    published = {str(row.get("name") or "") for row in result.get("published") or []}
    removed = {str(name) for name in result.get("removed") or []}
    stored_apps = load_access_state().get("apps") or {}
    touched = published | removed | {str(name) for name in stored_apps}
    if not touched & set(ACCESS_GATE_APPS):
        return result
    try:
        access = await apply_access(hostnames=host_map)
    except CloudflareApiError as exc:
        result["access_error"] = str(exc)
        result["warning"] = (
            "Published hostnames are reachable from the internet. Cloudflare Access was not updated: "
            + str(exc)
        )
        return result
    applied = access.get("applied") or []
    result["access"] = {"applied": applied, "removed": access.get("removed") or []}
    if applied:
        result["warning"] = (
            "Cloudflare Access covers the exposed *Arr apps, download clients, Seerr, and NeutArr. "
            "DNS CNAMEs for disabled apps are left in place."
        )
    return result


def _ensure_authenticated(request: Request) -> None:
    if not auth_manager.setup_required():
        auth_manager.authenticate_request(request)


class HostnameEntry(BaseModel):
    subdomain: str = Field(min_length=1, max_length=63)
    enabled: bool = True


class HostnamesPut(BaseModel):
    hostnames: dict[str, HostnameEntry]
    public_app_base_domain: Optional[str] = None
    cloudflare_api_token: Optional[str] = None


class PublishBody(BaseModel):
    hostnames: Optional[dict[str, HostnameEntry]] = None
    public_app_base_domain: Optional[str] = None


class AccessBody(BaseModel):
    emails: Optional[str | list[str]] = None
    hostnames: Optional[dict[str, HostnameEntry]] = None
    public_app_base_domain: Optional[str] = None


def _entries_as_dict(
    raw: dict[str, HostnameEntry] | None,
) -> dict[str, dict[str, Any]] | None:
    if raw is None:
        return None
    return {
        name: {"subdomain": row.subdomain, "enabled": row.enabled}
        for name, row in raw.items()
    }


@router.get("")
async def list_hostnames(request: Request) -> dict[str, Any]:
    _ensure_authenticated(request)
    tunnel_ids: dict[str, str] = {}
    tunnel_decode_error = ""
    try:
        tunnel_ids = decode_tunnel_token()
    except CloudflareApiError:
        tunnel_decode_error = (
            "Save a valid Cloudflare Tunnel connector token to load tunnel details."
        )
    tunnel_status = cloudflare_tunnel.status()
    return {
        "public_app_base_domain": settings.public_app_base_domain,
        "api_token_configured": api_token_configured(),
        "tunnel_account_id": tunnel_ids.get("account_id", ""),
        "tunnel_id": tunnel_ids.get("tunnel_id", ""),
        "tunnel_decode_error": tunnel_decode_error,
        "tunnel_token_present": bool(tunnel_status.get("token_present")),
        "tunnel_connected": bool(tunnel_status.get("connected")),
        "tunnel_enabled": bool(tunnel_status.get("enabled")),
        "routes": planned_routes(),
        "stored": load_hostnames(),
    }


@router.put("")
async def put_hostnames(request: Request, body: HostnamesPut) -> dict[str, Any]:
    _ensure_authenticated(request)
    if body.public_app_base_domain is not None:
        domain = body.public_app_base_domain.strip().strip(".").lower()
        if domain and ("://" in domain or "/" in domain):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="public_app_base_domain is a DNS zone only (e.g. example.com), not a URL.",
            )
        settings.public_app_base_domain = domain
        settings.save()
    if body.cloudflare_api_token is not None:
        try:
            # Empty string clears; omit field to keep. A value that is not a token never replaces the saved one.
            set_api_token(body.cloudflare_api_token)
        except CloudflareApiError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
            ) from exc
    try:
        saved = save_hostnames(_entries_as_dict(body.hostnames) or {})
    except PublicHostnameError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    clear_homepage_snapshot_cache()
    _sync_after_hostname_change()
    return {
        "ok": True,
        "public_app_base_domain": settings.public_app_base_domain,
        "api_token_configured": api_token_configured(),
        "routes": planned_routes(hostnames=saved),
        "stored": saved,
    }


@router.post("/publish")
async def publish(request: Request, body: PublishBody | None = None) -> dict[str, Any]:
    _ensure_authenticated(request)
    body = body or PublishBody()
    if body.public_app_base_domain is not None:
        domain = body.public_app_base_domain.strip().strip(".").lower()
        if domain and ("://" in domain or "/" in domain):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="public_app_base_domain is a DNS zone only (e.g. example.com), not a URL.",
            )
        settings.public_app_base_domain = domain
        settings.save()
    host_map = _entries_as_dict(body.hostnames)
    if host_map is not None:
        try:
            host_map = save_hostnames(host_map)
        except PublicHostnameError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
            ) from exc
    try:
        result = await publish_hostnames(hostnames=host_map)
    except CloudflareApiError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    result = await _apply_access_for_published(result, host_map)
    clear_homepage_snapshot_cache()
    _sync_after_hostname_change()
    return result


def _apply_base_domain(value: Optional[str]) -> None:
    if value is None:
        return
    domain = value.strip().strip(".").lower()
    if domain and ("://" in domain or "/" in domain):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="public_app_base_domain is a DNS zone only (e.g. example.com), not a URL.",
        )
    settings.public_app_base_domain = domain
    settings.save()


@router.get("/access")
async def get_access(request: Request) -> dict[str, Any]:
    _ensure_authenticated(request)
    return await access_status()


@router.post("/access")
async def post_access(
    request: Request, body: AccessBody | None = None
) -> dict[str, Any]:
    _ensure_authenticated(request)
    body = body or AccessBody()
    _apply_base_domain(body.public_app_base_domain)
    host_map = _entries_as_dict(body.hostnames)
    if host_map is not None:
        try:
            host_map = save_hostnames(host_map)
        except PublicHostnameError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
            ) from exc
    try:
        result = await apply_access(emails=body.emails, hostnames=host_map)
    except CloudflareApiError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    clear_homepage_snapshot_cache()
    return result


@router.post("/verify")
async def verify(request: Request) -> dict[str, Any]:
    _ensure_authenticated(request)
    try:
        return await verify_api_access()
    except CloudflareApiError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
