"""Isolated browser fixture: real manager routers; synthetic app/provider boundaries.

Never imported by main.py. Owns a TemporaryDirectory and starts no media processes.
"""
from __future__ import annotations

import argparse
import asyncio
from contextlib import nullcontext
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
from types import SimpleNamespace
from urllib.parse import urlsplit

from fastapi import Request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def build_app(root: Path, *, preview: bool = False):
    for name in ("config", "downloads", "media", "backups"):
        os.environ[f"AMM_{'DOWNLOAD' if name == 'downloads' else name.upper()}_DIR"] = str(root / name)
    os.environ["AMM_LOG_LEVEL"] = "ERROR"
    from fastapi import FastAPI
    from fastapi.staticfiles import StaticFiles
    import requests
    import applications.catalog as catalog_mod
    from applications.base import BaseApplication
    from applications.manifest import InstallMethod
    from core.settings import settings
    from core.supervisor import ProcessState, ProcessSupervisor
    from core.library_layout import LibraryLayout, arr_root_folders
    from core.crypto import secret_store
    from core.auth import auth_manager
    from core.install_jobs import clear_jobs
    from core.backup_jobs import backup_jobs
    from core.updater import ApplicationUpdater
    from core.wizard import WizardEngine
    from api.routers import auth, wizard, catalog, applications, integrations, homepage, backups, branding, media_discovery, notifications, settings as settings_router, streaming, updates

    state = {"wired": False, "source": False, "requested": False, "downloaded": False, "fail_update": False, "trending": False, "trending_detail_fail": False, "trending_statuses": False}
    process_states = {}

    class Supervisor:
        def status(self, name):
            return ProcessState.RUNNING if process_states.get(name) else ProcessState.STOPPED
        async def start(self, name, **_kwargs): process_states[name] = True
        async def stop(self, name): process_states[name] = False
        async def restart(self, name): process_states[name] = True
        def list_processes(self):
            return [{"name": name, "state": "running" if running else "stopped", "pid": 123, "started_at": time.monotonic(), "is_crash_loop": False, "recent_crashes": 0} for name, running in process_states.items()]
        def get_logs(self, name): return [f"{name}: fixture ready"]
        def reset_crash_loop(self, name): pass
    supervisor = Supervisor()
    ProcessSupervisor.get = classmethod(lambda cls: supervisor)

    class FixtureApp(BaseApplication):
        def install(self):
            self.pre_install()
            if state["fail_update"] and self.name == "sonarr":
                (self.config_dir / "preferences.json").write_text('{"quality":"broken"}')
                raise RuntimeError("Synthetic update failure")
            (self.install_dir / self.executable_name).write_text("synthetic application")
            self.metadata_path().write_text(json.dumps({"version": "1.0.0"}))
            (self.config_dir / "preferences.json").write_text('{"quality":"original"}')
            secret_store.save_secret(f"{self.name}_api_key", f"fixture-{self.name}-key-1234567890")
            return SimpleNamespace(version="1.0.0")
        def build_start_command(self, executable): return [str(executable)]
    classes = tuple(type("Fixture" + cls.__name__, (FixtureApp,), {"manifest": replace(cls.manifest, github_repo="", install_method=InstallMethod.GITHUB_RELEASE)}) for cls in catalog_mod.PLUGIN_CLASSES)
    catalog_mod.PLUGIN_CLASSES = classes
    for current in list(catalog_mod._LIVE_CATALOGS):
        current._classes = classes
        current.reload()
    ApplicationUpdater._wait_healthy = lambda self, plugin: True

    async def finalize(plugin):
        await asyncio.sleep(0.04)
        await supervisor.start(plugin.name)
        state["wired"] = True
        return {"wired": True, "healthy": True}
    catalog.finalize_application_install = finalize
    async def wire(**_kwargs):
        state["wired"] = True
        return {"status": "complete", "steps": []}
    integrations.schedule_full_wiring = wire

    def response(data, status=200):
        result = requests.Response()
        result.status_code = status
        result._content = json.dumps(data).encode()
        result.headers["Content-Type"] = "application/json"
        return result
    def provider_get(url, **kwargs):
        parsed = urlsplit(url)
        if parsed.hostname == "api.github.com":
            return response({"resources": {"core": {"remaining": 50, "reset": 9999999999}}})
        if parsed.hostname != "127.0.0.1":
            raise RuntimeError("External network is disabled in the browser fixture")
        current = next((p for p in catalog.catalog.all_plugins() if p.port == parsed.port), None)
        if not current:
            return response({}, 404)
        path = parsed.path
        roots = arr_root_folders(LibraryLayout.from_settings(settings))
        if path.endswith("/rootfolder"):
            return response([{"path": str(p)} for p in roots.get(current.name, [])] if state["wired"] else [])
        if path.endswith("/downloadclient"):
            qbit = catalog.catalog.get("qbittorrent")
            return response([{"enable": True, "implementation": "QBittorrent", "fields": [{"name": "host", "value": "127.0.0.1"}, {"name": "port", "value": qbit.port}, {"name": "tvCategory", "value": current.name}, {"name": "movieCategory", "value": current.name}]}] if state["wired"] else [])
        if path.endswith("/applications"):
            return response([{"implementation": name.title(), "syncLevel": "fullSync", "fields": [{"name": "baseUrl", "value": f"http://127.0.0.1:{catalog.catalog.get(name).port}"}]} for name in ("sonarr", "radarr") if catalog.catalog.get(name).is_installed()])
        if path.endswith("/indexer"):
            return response([{"enable": True, "name": "Synthetic private provider"}] if state["source"] else [])
        if "/settings/sonarr" in path or "/settings/radarr" in path:
            name = path.rsplit("/", 1)[-1]
            return response([{"hostname": "127.0.0.1", "port": catalog.catalog.get(name).port, "apiKey": "fixture-key", "isDefault": True}])
        return response({})
    requests.get = provider_get

    demo_posters = Path(__file__).resolve().parents[1] / "docs" / "assets" / "demo-posters"
    demo_media = [
        {"title": title, "detail": detail, "mediaType": kind, "mediaId": index, "poster": f"/_preview/posters/{slug}.svg"}
        for index, (title, detail, kind, slug) in enumerate(
            [("Orbit", "2026", "movie", "orbit"), ("The Last Light", "Season 1", "tv", "last-light"),
             ("Northbound", "2026", "movie", "northbound")], start=9201
        )
    ] if preview else []

    def snapshot(*args, **kwargs):
        apps = [{"name": p.name, "display_name": p.manifest.display_name, "category": p.manifest.category.value, "port": p.port, "state": "running", "state_label": "", "sick": False, "url": f"http://127.0.0.1:{p.port}"} for p in catalog.catalog.all_plugins() if p.is_installed()]
        item = {"title": "Synthetic Journey", "source": "jellyfin", "mediaType": "tv", "mediaId": 9001, "detail": "Test series", "url": "http://127.0.0.1:8096/web/", "poster": ""}
        trending = [{"title": "Trending Fixture", "source": "seerr", "mediaType": "movie", "mediaId": 9002, "detail": "2026", "status": "missing", "can_request": True, "poster": ""}] if state["trending"] else []
        recent = [item] if state["downloaded"] else []
        requests_list = []
        if state["trending_statuses"]:
            trending = [
                {"title": "Available Trending", "source": "seerr", "mediaType": "movie", "mediaId": 9101, "status": "available", "can_request": False, "poster": ""},
                {"title": "Requested Trending", "source": "seerr", "mediaType": "movie", "mediaId": 9102, "status": "requested", "can_request": False, "poster": ""},
                {"title": "Deleted Trending", "source": "seerr", "mediaType": "tv", "mediaId": 9104, "status": "deleted", "can_request": True, "poster": ""},
                {"title": "Missing Trending", "source": "seerr", "mediaType": "movie", "mediaId": 9103, "status": "missing", "can_request": True, "poster": ""},
            ]
        queue = [{"title": "Synthetic Journey", "source": "qbittorrent", "id": "fixture-download", "progress": 42, "size": 100, "downloaded": 42, "speed": 1000, "eta": 60, "state": "downloading", "moving": True}] if state["requested"] and not state["downloaded"] else []
        calendar = [{"title": "Calendar fixture", "when": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(), "detail": "S01E01", "milestones": ["series-premiere"], "kind": "episode", "source": "sonarr", "has_file": False, "url": "http://127.0.0.1:8989/series/fixture"}]
        if preview:
            recent = [{**media, "source": "jellyfin"} for media in demo_media]
            trending = [
                {**media, "source": "seerr", "status": status, "can_request": status == "missing"}
                for media, status in zip(demo_media, ("available", "requested", "missing"), strict=True)
            ]
            requests_list = [{**demo_media[1], "source": "seerr", "status": "requested"}]
            queue = [
                {"title": title, "source": source, "id": source, "progress": progress, "size": 2_000_000_000,
                 "downloaded": progress * 20_000_000, "speed": 16_000_000, "eta": 92, "state": "downloading", "moving": True}
                for title, source, progress in (("Orbit.2026.1080p", "sabnzbd", 68), ("The.Last.Light.S01E04", "qbittorrent", 34))
            ]
            calendar = [
                {**event, "title": media["title"], "source": "sonarr" if media["mediaType"] == "tv" else "radarr",
                 "kind": "episode" if media["mediaType"] == "tv" else "movie",
                 "when": (datetime.now(timezone.utc) + timedelta(days=index)).isoformat()}
                for index, media in enumerate(demo_media)
                for event in calendar
            ]
        return {"apps": apps, "calendar": calendar, "downloads": queue, "recent": recent, "requests": requests_list, "trending": trending, "widgets": [], "waiting": [], "seerr": {"available": True, "url": "http://127.0.0.1:5055"}, "partial": False}
    homepage.homepage_snapshot = snapshot
    # A plain coloured picture, so the header has a hue to take without any media server.
    backdrop = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='160' height='90'%3E%3Crect width='160' height='90' fill='%23a03020'/%3E%3C/svg%3E"
    homepage.admin_titles = lambda *_: [
        {"id": "fixture-1", "title": "Synthetic Premiere", "mediaType": "movie", "year": 2026, "tmdbId": 9001, "hasLogo": False,
         "backdropUrl": backdrop, "logoUrl": None, "playUrl": "http://127.0.0.1:8096/", "playProvider": "Jellyfin"},
    ]
    homepage.homepage_calendar = lambda *_: {"items": snapshot()["calendar"]}
    netflix = {"id": 8, "name": "Netflix"}
    videoland = {"id": 72, "name": "Videoland"}
    streaming._client = lambda: nullcontext(SimpleNamespace(
        watch_provider_regions=lambda: [{"iso_3166_1": code} for code in ("NL", "US")],
        watch_provider_catalog=lambda country: [netflix, videoland] if country == "NL" else [netflix],
    ))

    def trending_title(*args, **kwargs):
        if state["trending_detail_fail"]:
            return {"ok": False, "detail": "Synthetic title detail failure"}
        return {
            "ok": True, "title": "Trending Fixture", "overview": "Synthetic title overview", "year": "2026",
            "watchProviders": [{
                "iso_3166_1": "NL", "flatrate": [videoland],
                "link": "https://www.themoviedb.org/movie/9002/watch?locale=NL",
            }],
        }

    homepage.homepage_title = trending_title
    homepage.sync_seerr_external_links = lambda *a: None
    homepage.homepage_downloads = lambda: {"downloads": snapshot()["downloads"], "widgets": [], "pause": {"paused": False}}
    def homepage_status(*_args, **_kwargs):
        playing = [
            {**media, "source": source, "device": device, "user": user, "progress": progress, "minutes_left": 24,
             "device_name": device, "client": "Plex for TV" if source == "plex" else "Jellyfin Web", "year": "2026",
             "method": "transcode" if source == "jellyfin" else "direct_play", "hardware": True if source == "jellyfin" else None,
             "position_seconds": progress * 72, "duration_seconds": 7200, "location": "home" if source == "jellyfin" else "remote",
             "ip": "" if source == "jellyfin" else "8.8.8.8", "place": "" if source == "jellyfin" else "Utrecht, Netherlands"}
            for media, source, device, user, progress in zip(
                demo_media[:2], ("jellyfin", "plex"), ("Living room TV", "Tablet"), ("Alex", "Sam"), (56, 31), strict=False
            )
        ]
        return {"playing": playing, "server": None, "storage": [], "attention": []}

    homepage.homepage_status = homepage_status
    homepage.homepage_search = lambda host, q, provider, category="": {"query": q, "seerr": True, "provider": "seerr", "results": [{"title": "Synthetic Journey", "mediaType": "tv", "mediaId": 9001, "source": "seerr", "status": "missing", "can_request": True, "poster": ""}]}
    homepage.homepage_request_options = lambda *a, **kw: {"needsChoice": False, "servers": []}
    homepage._seerr_client = lambda: nullcontext(SimpleNamespace(admin_requestable_seasons=lambda _: [1, 2]))
    def request_title(payload):
        state["requested"] = True
        state["requested_seasons"] = payload.get("seasons")
        return {"ok": True, "detail": "Synthetic request submitted"}
    homepage.homepage_request = request_title

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.post("/_test/reset")
    async def reset():
        if backup_jobs._task is not None:
            await backup_jobs.wait()
        for path in root.iterdir():
            if path.is_dir(): shutil.rmtree(path)
            else: path.unlink()
        settings.initialise()
        state.update(wired=False, source=False, requested=False, downloaded=False, fail_update=False, trending=False, trending_detail_fail=False, trending_statuses=False, requested_seasons=None)
        process_states.clear(); clear_jobs()
        secret_store._fernet = None; secret_store._memory_data.clear()
        auth_manager._rate._hits.clear()
        wizard.wizard_engine = WizardEngine(cfg=settings)
        backup_jobs.job = None; backup_jobs._task = None
        return {"ok": True, "root": str(root)}

    @app.post("/_test/provider-ready")
    def provider_ready():
        state["source"] = True
        return {"ok": True}

    @app.post("/_test/trending")
    def trending_ready():
        state["trending"] = True
        return {"ok": True}

    @app.post("/_test/trending-detail-fail")
    def trending_detail_fail():
        state["trending_detail_fail"] = True
        return {"ok": True}

    @app.post("/_test/trending-statuses")
    def trending_statuses():
        state["trending_statuses"] = True
        return {"ok": True}

    @app.post("/_test/complete-download")
    def complete_download():
        if not state["requested"]:
            return {"ok": False}
        downloaded = settings.download_dir / "synthetic.txt"
        downloaded.parent.mkdir(parents=True, exist_ok=True)
        downloaded.write_text("synthetic media fixture")
        imported = settings.media_dir / "tv" / "Synthetic Journey" / "episode.txt"
        imported.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(downloaded, imported)
        state["downloaded"] = True
        return {"ok": True, "imported": imported.is_file()}

    @app.post("/_test/change-preferences")
    def change_preferences():
        (settings.config_dir / "sonarr" / "preferences.json").write_text('{"quality":"changed"}')
        return {"ok": True}

    @app.post("/_test/fail-update")
    def fail_update():
        state["fail_update"] = True
        return {"ok": True}

    @app.get("/_test/state")
    def fixture_state():
        preferences = settings.config_dir / "sonarr" / "preferences.json"
        try:
            preferences_data = json.loads(preferences.read_text()) if preferences.exists() else None
        except (OSError, json.JSONDecodeError):
            preferences_data = None
        return {**state, "preferences": preferences_data}

    @app.get("/health")
    def health(): return {"status": "ok", "version": "fixture", "git_sha": "fixture"}
    @app.get("/api/system/info")
    def system_info():
        info = {"platform": "isolated-test-fixture", "vpn": {"enabled": False}, "metrics": {}, "transcoding": {}, "public_app_hostnames": {}}
        return info
    @app.get("/api/vpn/status")
    def vpn_status(): return {"enabled": False}
    @app.get("/api/diagnostics")
    def diagnostics(): return {"errors": [], "share": {"active": False}}
    @app.get("/api/homepage/other")
    def other(): return {"items": []}
    @app.get("/api/homepage/recent")
    @app.get("/api/homepage/trending")
    def more(): return {"items": []}
    @app.get("/api/settings")
    def public_settings(request: Request):
        auth_manager.authenticate_request(request)
        return {**settings.as_serialisable_dict(), "updates": updates.scheduler.public_status(), "backups": backup_jobs.public_status(), "storage": {}, "homepage_keys": {}, "branding": branding.branding_mod.public_branding()}

    for module in (auth, wizard, catalog, applications, integrations, homepage, backups, branding, media_discovery, notifications, settings_router, streaming, updates):
        app.include_router(module.router)
    if preview:
        from core.profile import save_visual_preferences

        settings.initialise()
        auth_manager.create_admin("demo", "LocalPreview123!", "demo@example.test")
        wizard.wizard_engine.skip()
        for name in ("jellyfin", "plex", "seerr", "sonarr", "radarr", "prowlarr", "sabnzbd", "qbittorrent"):
            catalog.catalog.get(name).install()
            process_states[name] = True
        save_visual_preferences(homepage_grid={"desktop": [
            {"id": "greeting", "x": 0, "y": 0, "w": 5, "h": 1},
            {"id": "searchbar", "x": 5, "y": 0, "w": 7, "h": 1},
            {"id": "recent", "x": 0, "y": 1, "w": 8, "h": 3},
            {"id": "playing", "x": 8, "y": 1, "w": 4, "h": 3},
            {"id": "calendar", "x": 0, "y": 4, "w": 8, "h": 4},
            {"id": "downloads", "x": 8, "y": 4, "w": 4, "h": 4},
            {"id": "trending", "x": 0, "y": 8, "w": 6, "h": 3},
            {"id": "requests", "x": 6, "y": 8, "w": 6, "h": 3},
        ]})
        app.mount("/_preview/posters", StaticFiles(directory=demo_posters))

    app.mount("/", StaticFiles(directory=Path(__file__).resolve().parents[1] / "frontend" / "dist", html=True))
    # Same security layer as production, so browser journeys run under the real CSP,
    # frame/nosniff headers and the pre-setup API gate.
    from api.app import SecurityHeadersMiddleware, SetupGateMiddleware, content_security_policy

    app.add_middleware(SecurityHeadersMiddleware, csp=content_security_policy())
    app.add_middleware(SetupGateMiddleware)
    return app


if __name__ == "__main__":
    import uvicorn
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview", action="store_true", help="Start with a populated demo account")
    args = parser.parse_args()
    port = int(os.environ.get("AIO_E2E_PORT", "4173" if args.preview else "8765"))
    with tempfile.TemporaryDirectory(prefix="aio-browser-e2e-") as directory:
        uvicorn.run(build_app(Path(directory), preview=args.preview), host="127.0.0.1", port=port, log_level="info" if args.preview else "warning")
