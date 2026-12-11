"""FastAPI application factory: routers, proxy headers, and lifecycle hooks."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles

from api.routers import applications as applications_router
from api.routers import auth as auth_router
from api.routers import tv as tv_router
from api.routers import homey as homey_router
from api.routers import backups as backups_router
from api.routers import branding as branding_router
from api.routers import catalog as catalog_router
from api.routers import downloads as downloads_router
from api.routers import diagnostics as diagnostics_router
from api.routers import health as health_router
from api.routers import homepage as homepage_router
from api.routers import integrations as integrations_router
from api.routers import logs as logs_router
from api.routers import media_discovery as media_discovery_router
from api.routers import streaming as streaming_router
from api.routers import media_login as media_login_router
from api.routers import media_users as media_users_router
from api.routers import member_notifications as member_notifications_router
from api.routers import notifications as notifications_router
from api.routers import web_push as web_push_router
from api.routers import recyclarr as recyclarr_router
from api.routers import settings as settings_router
from api.routers import support as support_router
from api.routers import system as system_router
from api.routers import cleanup as cleanup_router
from api.routers import power_save as power_save_router
from api.routers import updates as updates_router
from api.routers import usenet as usenet_router
from api.routers import wizard as wizard_router
from api.routers import vpn as vpn_router
from api.routers import cloudflare_hostnames as cloudflare_hostnames_router
from api.routers import cloudflare_tunnel as cloudflare_tunnel_router
from core import branding as branding_mod
from core.auth import auth_manager
from core.settings import settings
from core.version import app_version

logger = logging.getLogger(__name__)

_APP_DESCRIPTION = """
## AIO Media Server Manager API

Manages the lifecycle of your self-hosted media stack without relying on
individual Docker containers for each application.

### Quick links
- **[Health](/health)** — Service health check
- **[Auth](/api/auth/status)** — Session status and setup
- **[Homepage](/api/homepage)** — Household launcher and widgets
- **[Catalog](/api/catalog)** — Available applications and ports
- **[Applications](/api/applications)** — Process status and lifecycle
- **[System info](/api/system/info)** — Paths, permissions, system status
"""


_FRONTEND = Path(__file__).resolve().parent.parent / "frontend"

# Before the first admin exists, only what the setup screen needs to render and submit.
_PRE_SETUP_ROUTES = {
    ("GET", "/api/auth/status"),
    ("HEAD", "/api/auth/status"),
    ("POST", "/api/auth/setup"),
}


def _pre_setup_allowed(
    method: str, path: str, headers: list[tuple[bytes, bytes]] = ()
) -> bool:
    if (method, path) in _PRE_SETUP_ROUTES:
        return True
    if method in ("GET", "HEAD") and (
        path == "/api/branding" or path.startswith("/api/branding/")
    ):
        return True
    # Operator backup recovery (docs/security-operations.md); the backups router verifies the token.
    return (
        (path == "/api/backups" or path.startswith("/api/backups/"))
        and len(os.environ.get("AMM_BACKUP_RECOVERY_TOKEN", "")) >= 32
        and any(name.lower() == b"x-aio-recovery-token" for name, _ in headers)
    )


class SetupGateMiddleware:
    """Close every /api route (HTTP and WebSocket) until the first admin account exists."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        path = scope.get("path") or "/"
        root = (scope.get("root_path") or "").rstrip("/")
        if root and path.startswith(root + "/"):
            path = path[len(root) :]
        method = (
            "WEBSOCKET"
            if scope["type"] == "websocket"
            else scope.get("method", "GET").upper()
        )
        if not (path == "/api" or path.startswith("/api/")) or _pre_setup_allowed(
            method, path, scope.get("headers") or []
        ):
            await self.app(scope, receive, send)
            return
        if not await asyncio.to_thread(auth_manager.setup_required):
            await self.app(scope, receive, send)
            return
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        body = json.dumps(
            {"detail": "Create the administrator account first."}
        ).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 403,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})


def inline_script_hashes(html: str) -> list[str]:
    """CSP sources for each inline <script> (the theme bootstrap in index.html)."""
    hashes = []
    for match in re.finditer(
        r"<script(?P<attrs>[^>]*)>(?P<body>.*?)</script>", html, re.S | re.I
    ):
        if "src=" in match["attrs"].lower():
            continue
        digest = base64.b64encode(
            hashlib.sha256(match["body"].encode("utf-8")).digest()
        ).decode("ascii")
        hashes.append(f"'sha256-{digest}'")
    return hashes


def content_security_policy() -> str:
    index = _FRONTEND / "dist" / "index.html"
    if not index.is_file():
        index = _FRONTEND / "index.html"
    try:
        scripts = inline_script_hashes(index.read_text(encoding="utf-8"))
    except OSError:
        scripts = []
    return "; ".join(
        [
            "default-src 'self'",
            "script-src " + " ".join(["'self'", *scripts]),
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
            "font-src 'self' data: https://fonts.gstatic.com",
            "img-src 'self' data: blob: https:",
            "connect-src 'self' ws: wss: data: blob:",
            "frame-src https://www.youtube-nocookie.com https://www.youtube.com",
            "worker-src 'self'",
            "frame-ancestors 'self'",
            "object-src 'none'",
            "base-uri 'self'",
        ]
    )


class SecurityHeadersMiddleware:
    """Default security headers on every response, and Secure cookies over HTTPS."""

    def __init__(self, app, csp: str) -> None:
        self.app = app
        self.defaults = [
            (b"content-security-policy", csp.encode()),
            (b"x-frame-options", b"SAMEORIGIN"),
            (b"x-content-type-options", b"nosniff"),
            (b"referrer-policy", b"same-origin"),
        ]

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        https = scope.get("scheme") == "https"

        async def send_with_headers(message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers") or [])
                present = {name.lower() for name, _ in headers}
                headers.extend(item for item in self.defaults if item[0] not in present)
                if https:
                    headers = [
                        (
                            (name, value + b"; Secure")
                            if name.lower() == b"set-cookie"
                            and b"secure" not in value.lower()
                            else (name, value)
                        )
                        for name, value in headers
                    ]
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_headers)


def create_app() -> FastAPI:
    """Construct and return the FastAPI application."""

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        logger.info(
            "FastAPI application starting on %s:%d",
            settings.api_host,
            settings.api_port,
        )
        from core.diagnostics import diagnostics

        diagnostics.install_logging_hook()
        try:
            setup_token = await asyncio.to_thread(auth_manager.ensure_setup_token)
        except OSError as exc:
            setup_token = ""
            logger.error("Could not write the first-run setup token: %s", exc)
        if setup_token:
            # Intentional: the only secret written to the log. It is single-use and dies with setup.
            logger.warning(
                "First-run setup token: %s  (enter it on the setup screen to create the admin account)",
                setup_token,
            )
        # uvicorn serves nothing until lifespan yields; boot apps in the background so the
        # dashboard is reachable while the VPN handshakes and apps come up.
        boot = asyncio.create_task(_boot_apps(), name="aio-boot")
        yield
        if not boot.done():
            boot.cancel()
        try:
            from core import power_hold

            await asyncio.wait_for(power_hold.restore_for_shutdown(), 5)
        except Exception as exc:  # the supervisor and startup repair cover a miss
            logger.warning(
                "Power save restore at teardown failed: %s", type(exc).__name__
            )
        logger.info("FastAPI application shutting down.")

    async def _boot_apps() -> None:
        started_all: list = []
        try:
            started_all = await _boot_apps_in_order()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("App boot failed; start apps from the dashboard.")
        from core.integrations.lifecycle import vpn_isolation_loop
        from core.update_schedule import scheduler_loop

        from core.downloads_pause import resume_when_due_loop
        from core.notifications import notifications_loop

        from core import power_hold
        from core.power_save import power_save_loop

        async def _power_save_boot() -> None:
            try:
                await power_hold.repair_on_startup()
            except Exception as exc:
                logger.warning(
                    "Power save startup repair failed: %s", type(exc).__name__
                )
            await power_save_loop()

        asyncio.create_task(_power_save_boot())
        asyncio.create_task(vpn_isolation_loop())
        asyncio.create_task(scheduler_loop())
        asyncio.create_task(resume_when_due_loop())
        asyncio.create_task(notifications_loop())
        if settings.cloudflare_tunnel_enabled:
            from core.integrations.lifecycle import start_cloudflare_tunnel_last

            asyncio.create_task(start_cloudflare_tunnel_last(started_all))

    async def _boot_apps_in_order() -> list:
        # Boot order: the VPN, then FlareSolverr, qBittorrent, SABnzbd, then the rest, Cloudflare last.
        from core.app_prefs import autostart_for
        from applications.catalog import ApplicationCatalog
        from core.supervisor import ProcessSupervisor
        from core.vpn import VPN_TUNNELED_APPS, VpnIsolationError, vpn_manager

        if settings.vpn_enabled:
            result = await asyncio.to_thread(vpn_manager.start)
            if result.get("status") == "error" or not result.get("tunnel_up"):
                logger.warning(
                    "VPN did not come up; qBittorrent, Prowlarr, and FlareSolverr wait for the tunnel. %s",
                    result.get("detail") or result.get("status"),
                )
                from core.integrations.lifecycle import enforce_vpn_isolation

                await enforce_vpn_isolation()

        supervisor = ProcessSupervisor.get()
        boot_catalog = ApplicationCatalog()
        from core.integrations.lifecycle import (
            _LISTEN_BEFORE_ARR,
            _wait_listeners,
            boot_autostart_order,
            hold_for_tunnel,
        )

        pending = []
        held: list[str] = []
        for plugin in boot_catalog.all_plugins():
            if not plugin.manifest.daemon or not plugin.is_installed():
                continue
            if not plugin.supports_current_arch():
                logger.info(
                    "Autostart skipped for '%s': no build for this CPU architecture.",
                    plugin.name,
                )
                continue
            if not autostart_for(plugin.name, default=True):
                continue
            if plugin.name in VPN_TUNNELED_APPS:
                try:
                    await asyncio.to_thread(
                        vpn_manager.assert_can_start_tunneled_app, plugin.name
                    )
                except VpnIsolationError:
                    held.append(plugin.name)
                    continue
            pending.append(plugin)
        if held:
            logger.warning("%s will start once the VPN tunnel is up.", ", ".join(held))
            hold_for_tunnel(held)
        by_name = {plugin.name: plugin for plugin in pending}
        ordered = [
            by_name[name]
            for name in boot_autostart_order([plugin.name for plugin in pending])
        ]
        started = False
        started_all: list = []
        phase = 0
        started_phase: list = []
        for plugin in ordered:
            if plugin.name in _LISTEN_BEFORE_ARR:
                plugin_phase = 0
            elif plugin.name == "prowlarr":
                plugin_phase = 1
            else:
                plugin_phase = 2
            if plugin_phase > phase and started_phase:
                await _wait_listeners(started_phase)
                started_phase = []
            phase = plugin_phase
            try:
                await supervisor.start(
                    name=plugin.name,
                    cmd=plugin.start_command(),
                    cwd=plugin.working_directory(),
                    env=plugin.extra_env(),
                    log_dir=settings.config_dir / "logs",
                )
                started = True
                started_all.append(plugin)
                if plugin_phase < 2:
                    started_phase.append(plugin)
            except Exception as err:
                logger.warning("Autostart skipped for %s: %s", plugin.name, err)
        if started:
            from core.integrations.lifecycle import schedule_full_wiring

            asyncio.create_task(schedule_full_wiring(wait_for_apps=True))
        return started_all

    api_docs = os.environ.get("AMM_API_DOCS", "").strip().lower() in (
        "1",
        "true",
        "yes",
    )
    app = FastAPI(
        title="AIO Media Server Manager",
        description=_APP_DESCRIPTION,
        version=app_version(),
        # API docs reveal every route; publish them only when explicitly enabled.
        docs_url="/docs" if api_docs else None,
        redoc_url="/redoc" if api_docs else None,
        openapi_url="/openapi.json" if api_docs else None,
        root_path=settings.root_path or "",
        lifespan=lifespan,
    )

    # Added before ProxyHeadersMiddleware so they run inside it and see the forwarded scheme.
    app.add_middleware(SecurityHeadersMiddleware, csp=content_security_policy())
    app.add_middleware(SetupGateMiddleware)

    trusted = [
        item.strip() for item in settings.trusted_proxies.split(",") if item.strip()
    ]
    if settings.cloudflare_tunnel_enabled and "127.0.0.1" not in trusted:
        trusted.append("127.0.0.1")
    if trusted:
        from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

        hosts = "*" if "*" in trusted else trusted
        app.add_middleware(ProxyHeadersMiddleware, trusted_hosts=hosts)

    # No CORS middleware: the dashboard is same-origin (Vite dev proxies /api), and
    # TV/Homey clients are not browsers.

    # ------------------------------------------------------------------
    # Routers
    # ------------------------------------------------------------------
    app.include_router(health_router.router)
    app.include_router(homepage_router.router)
    app.include_router(downloads_router.router)
    app.include_router(auth_router.router)
    app.include_router(tv_router.router)
    app.include_router(homey_router.router)
    app.include_router(catalog_router.router)
    app.include_router(applications_router.router)
    app.include_router(recyclarr_router.router)
    app.include_router(integrations_router.router)
    app.include_router(logs_router.router)
    app.include_router(cleanup_router.router)
    app.include_router(power_save_router.router)
    app.include_router(system_router.router)
    app.include_router(settings_router.router)
    app.include_router(support_router.router)
    app.include_router(media_users_router.router)
    app.include_router(media_login_router.router)
    app.include_router(media_discovery_router.router)
    app.include_router(streaming_router.router)
    app.include_router(branding_router.router)
    app.include_router(updates_router.router)
    app.include_router(usenet_router.router)
    app.include_router(wizard_router.router)
    app.include_router(backups_router.router)
    app.include_router(vpn_router.router)
    app.include_router(cloudflare_tunnel_router.router)
    app.include_router(cloudflare_hostnames_router.router)
    app.include_router(diagnostics_router.router)
    app.include_router(notifications_router.router)
    app.include_router(web_push_router.router)
    app.include_router(member_notifications_router.router)

    @app.middleware("http")
    async def _no_cache_spa_shell(request, call_next):
        """Keep index.html fresh so browsers pick up new hashed JS after updates."""
        response = await call_next(request)
        path = request.url.path or "/"
        content_type = response.headers.get("content-type", "")
        # sw.js and the manifest have fixed names, so a cache (or a CDN in front) would keep old copies.
        if (
            path == "/"
            or path.endswith(".html")
            or path in ("/sw.js", "/manifest.json")
            or "text/html" in content_type
        ):
            response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
            response.headers["Pragma"] = "no-cache"
        elif path.startswith("/assets/") and response.status_code == 200:
            # Vite puts a content hash in every asset name, so a file never changes under its name.
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response

    @app.get("/favicon.ico", include_in_schema=False)
    async def favicon_ico():
        # Safari requests this before it trusts a <link rel="icon">, and it will not follow a redirect.
        payload = branding_mod.favicon_ico()
        if payload is None:
            raise HTTPException(status_code=404, detail="Favicon is not available.")
        body, media_type = payload
        return Response(
            content=body,
            media_type=media_type,
            headers={"Cache-Control": "public, max-age=3600"},
        )

    # Mount frontend dist if built
    frontend_dist = _FRONTEND / "dist"
    if frontend_dist.is_dir():
        app.mount(
            "/", StaticFiles(directory=str(frontend_dist), html=True), name="frontend"
        )

    return app


# Module-level singleton used by uvicorn
app = create_app()
