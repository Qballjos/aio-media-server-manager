"""
core/integrations/engine.py — Automatic Integration Engine Orchestrator.

Wires download clients into *Arr and Prowlarr, plus Seerr, Bazarr, and optimization-tool configs.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable
from pathlib import Path

from applications.catalog import ApplicationCatalog
from core.crypto import mask_secret, secret_store
from core.install_jobs import set_wiring_progress
from core.integrations.arr_app import ArrAppClient
from core.integrations.bazarr import BazarrClient
from core.integrations.credentials import get_application_api_key
from core.integrations.hooks import (
    write_neutarr_config,
    write_recyclarr_config,
)
from core.recyclarr import recyclarr_targets, run_sync
from core.integrations.jellyfin import JellyfinClient
from core.integrations.local_auth import apply_shared_local_logins
from core.integrations.nzbget import NZBGetClient, nzbget_credentials
from core.integrations.plex import PlexClient
from core.integrations.prowlarr import PROWLARR_DOWNLOAD_CATEGORY, ProwlarrClient
from core.integrations.qbittorrent import (
    QBittorrentClient,
    apply_qbittorrent_webui_login,
    qbittorrent_credentials,
)
from core.integrations.radarr import RadarrClient
from core.integrations.sabnzbd import SABnzbdClient, read_sabnzbd_ini
from core.integrations.seerr import SeerrClient, seerr_admin_login
from core.integrations.sonarr import SonarrClient
from core.integrations.usenet import load_usenet_server
from core.vpn import vpn_manager
from core.profile import visual_preferences
from core.library_layout import (
    DOWNLOAD_CATEGORIES,
    LIBRARY_FOLDERS,
    arr_root_folders,
    jellyfin_libraries,
)
from core.settings import settings
from core.shared_credentials import shared_admin_credentials
from core.storage import StorageManager
from core.supervisor import ProcessSupervisor

logger = logging.getLogger(__name__)

WIRE_AFTER_INSTALL = frozenset(
    {
        "cleanuparr",
        "holyarrs",
        "sonarr",
        "radarr",
        "lidarr",
        "prowlarr",
        "flaresolverr",
        "sabnzbd",
        "nzbget",
        "qbittorrent",
        "jellyfin",
        "plex",
        "seerr",
        "bazarr",
    }
)

_STATUS_APPS = (
    "cleanuparr",
    "holyarrs",
    "sabnzbd",
    "nzbget",
    "qbittorrent",
    "sonarr",
    "radarr",
    "lidarr",
    "prowlarr",
    "jellyfin",
    "plex",
    "seerr",
    "bazarr",
    "recyclarr",
    "neutarr",
)


_starter_indexers_lock = threading.Lock()


# Seerr last: it names the Sonarr and Radarr that are read before it.
HOLYARRS_IMPORTS = ("sonarr", "radarr", "lidarr", "bazarr", "seerr")


class IntegrationEngine:
    def __init__(self, cfg=None):
        self._settings = cfg or settings
        self._catalog = ApplicationCatalog(app_settings=self._settings)

    def _is_app_running(self, name: str) -> bool:
        supervisor = ProcessSupervisor.get()
        return supervisor.status(name).value == "running"

    def _port(self, name: str, fallback: int) -> int:
        if self._catalog.has(name):
            return self._catalog.get(name).port
        return fallback

    def _installed(self, name: str) -> bool:
        return self._catalog.has(name) and self._catalog.get(name).is_installed()

    def _wizard_selections(self) -> dict[str, Any]:
        try:
            from core.wizard import wizard_engine

            return dict(wizard_engine._state.get("selections") or {})
        except Exception:
            return {}

    def _prowlarr_client_host(self, name: str) -> str:
        """Address Prowlarr uses for a download client.

        Prowlarr shares qBittorrent's network namespace. Usenet apps stay on the
        host, so OpenVPN isolation reaches them through the veth bridge.
        """
        if name == "qbittorrent" or not vpn_manager.uses_netns_isolation():
            return "127.0.0.1"
        from core.vpn import TORRENT_BRIDGE_HOST

        return TORRENT_BRIDGE_HOST

    def holyarrs_import_sources(self) -> list[dict[str, str]]:
        """The installed apps HolyArrs can import, with the address and key it needs."""
        sources = []
        for name in HOLYARRS_IMPORTS:
            if not self._installed(name):
                continue
            plugin = self._catalog.get(name)
            sources.append(
                {
                    "kind": name,
                    "name": plugin.manifest.display_name,
                    # HolyArrs shares Prowlarr's network.
                    "url": f"http://{self._prowlarr_client_host(name)}:{plugin.port}",
                    "key": get_application_api_key(name) or "",
                }
            )
        return sources

    def _downloaders_for_arr(self, *, sab_key: str | None) -> list[str]:
        """Register every installed, running downloader *Arr can talk to."""
        ready: list[str] = []
        if self._installed("sabnzbd") and self._is_app_running("sabnzbd") and sab_key:
            ready.append("sabnzbd")
        if self._installed("nzbget") and self._is_app_running("nzbget"):
            ready.append("nzbget")
        if self._installed("qbittorrent") and self._is_app_running("qbittorrent"):
            ready.append("qbittorrent")
        return ready

    def _chosen_apps(self, *names: str, selection_key: str = "") -> list[str]:
        selected = (
            self._wizard_selections().get(selection_key) if selection_key else None
        )
        if isinstance(selected, str):
            selected = [selected] if selected and selected != "none" else []
        chosen = [name for name in names if self._installed(name)]
        if selected is None:
            return chosen
        wanted = {str(item) for item in selected}
        return [name for name in chosen if name in wanted]

    def _skip_uninstalled(
        self, steps: list[dict[str, Any]], name: str, action: str
    ) -> bool:
        """Skip HTTP wiring until the app is installed *and* running."""
        return self._skip_unavailable(steps, name, action, require_running=True)

    def _skip_unavailable(
        self,
        steps: list[dict[str, Any]],
        name: str,
        action: str,
        *,
        require_running: bool = True,
    ) -> bool:
        if self._installed(name) and (
            not require_running or self._is_app_running(name)
        ):
            return False
        detail = "not installed" if not self._installed(name) else "not running"
        steps.append(
            {
                "target": name,
                "action": action,
                "status": "skipped",
                "detail": detail,
            }
        )
        return True

    def _schedule_starter_indexers(
        self, prowlarr_client: ProwlarrClient
    ) -> dict[str, Any]:
        """Run the starter-indexer step in one background thread.

        Each indexer costs up to a minute when its tracker does not answer through
        the VPN, and the wizard waits for every app's wiring before the next install,
        so this must never sit on the wiring's critical path.
        """
        if not _starter_indexers_lock.acquire(blocking=False):
            return _step(
                "prowlarr",
                "starter_indexers",
                True,
                "already running in the background",
            )

        def _run() -> None:
            try:
                result = self._starter_indexers_step(
                    prowlarr_client,
                    progress=lambda message: logger.info(
                        "Prowlarr indexers: %s", message
                    ),
                )
                logger.info("Prowlarr starter indexers: %s", result.get("detail"))
            except Exception:
                logger.warning("Prowlarr starter indexers failed", exc_info=True)
            finally:
                _starter_indexers_lock.release()

        threading.Thread(
            target=_run, name="prowlarr-starter-indexers", daemon=True
        ).start()
        return _step(
            "prowlarr",
            "starter_indexers",
            True,
            "running in the background; results in the log and under Prowlarr → Indexers",
        )

    def _starter_indexers_step(
        self,
        prowlarr_client: ProwlarrClient,
        *,
        progress: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        """Give Prowlarr its starter indexers once; names tried are remembered so removals stick."""
        from core.app_prefs import load_prefs, set_app_option

        options = (load_prefs(self._settings).get("options") or {}).get(
            "prowlarr"
        ) or {}
        if options.get("public_indexers_opt_in") is not True:
            return _step(
                "prowlarr",
                "starter_indexers",
                True,
                "Public indexers are disabled; explicit opt-in required",
            )
        tried = set(options.get("starter_indexers") or [])
        starter = prowlarr_client.add_starter_indexers(
            skip=tried, definitions_wait=0.0 if tried else 45.0, progress=progress
        )
        handled = starter["added"] + starter["disabled"]
        if handled:
            set_app_option(
                "prowlarr",
                "starter_indexers",
                sorted(tried | set(handled)),
                app_settings=self._settings,
            )
        tagged: list[str] = []
        if handled and self._installed("flaresolverr"):
            tagged = prowlarr_client.attach_flaresolverr(handled, progress=progress)
        # Seed defaults on the indexers AIO added, once each: installs from before this
        # change get them too, and a value the user clears later is not put back.
        options = (load_prefs(self._settings).get("options") or {}).get(
            "prowlarr"
        ) or {}
        seeded = set(options.get("seeded_indexers") or [])
        candidates = (tried | set(handled)) - seeded
        newly_seeded = (
            prowlarr_client.ensure_seed_settings(candidates) if candidates else []
        )
        if newly_seeded:
            set_app_option(
                "prowlarr",
                "seeded_indexers",
                sorted(seeded | set(newly_seeded)),
                app_settings=self._settings,
            )
        ok = bool(handled) or not starter["missing"]
        detail = (
            f"added={','.join(starter['added']) or '-'} disabled={','.join(starter['disabled']) or '-'} "
            f"missing={','.join(starter['missing']) or '-'} flaresolverr={','.join(tagged) or '-'} "
            f"seed_settings={','.join(newly_seeded) or '-'}"
        )
        return _step("prowlarr", "starter_indexers", ok, detail)

    def _claim_plex(self, client: PlexClient) -> list[dict[str, Any]]:
        """Use the claim code from the setup wizard, once."""
        code = secret_store.get_secret("plex_claim")
        if not code:
            return []
        steps = []
        if not client.token:
            result = client.claim(code)
            if result is None:
                return []
            detail = (
                "linked to your Plex account"
                if result
                else "code refused or expired; sign in from the Plex web page"
            )
            steps.append(_step("plex", "claim_server", result, detail))
        # Codes work once and expire after four minutes.
        secret_store.delete_secret("plex_claim")
        return steps

    def _wire_holyarrs(self, layout, *, sab_key: str | None) -> list[dict[str, Any]]:
        from core.integrations.holyarrs import HolyarrsClient, wire_holyarrs

        plugin = self._catalog.get("holyarrs")
        api = HolyarrsClient(port=plugin.port)

        def url(name: str, port: int) -> str:
            # HolyArrs shares Prowlarr's network, so the same addresses apply.
            host = (
                "127.0.0.1" if name == "prowlarr" else self._prowlarr_client_host(name)
            )
            return f"http://{host}:{self._port(name, port)}"

        downloaders: list[dict[str, Any]] = []
        for name in self._downloaders_for_arr(sab_key=sab_key):
            if name == "qbittorrent":
                user, secret = qbittorrent_credentials()
                entry = {"name": "qBittorrent", "url": url(name, 8081)}
                entry.update(username=user, secret=secret)
            elif name == "nzbget":
                user, secret = nzbget_credentials()
                entry = {"name": "NZBGet", "url": url(name, 6789)}
                entry.update(username=user, secret=secret)
            else:
                entry = {"name": "SABnzbd", "url": url(name, 8085), "secret": sab_key}
            if any(self._installed(app) for app in ("sonarr", "radarr", "lidarr")):
                # Left out, HolyArrs picks their categories and takes over each
                # other's downloads. Empty makes it use its own "holyarrs".
                entry.update(category_movies="", category_shows="", category_music="")
            downloaders.append({"kind": name, **entry})

        media_servers: list[dict[str, Any]] = []
        removed_servers: list[tuple[str, str]] = []
        for name, label, port in (
            ("jellyfin", "Jellyfin", 8096),
            ("plex", "Plex", 32400),
        ):
            if not self._installed(name):
                removed_servers.append((label, url(name, port)))
            if not (self._installed(name) and self._is_app_running(name)):
                continue
            token = (
                get_application_api_key(name)
                if name == "jellyfin"
                else PlexClient(
                    port=self._port(name, port),
                    config_dir=self._catalog.get(name).config_dir,
                ).token
            )
            if token:
                media_servers.append(
                    {
                        "kind": name,
                        "name": label,
                        "url": url(name, port),
                        "token": token,
                    }
                )

        prowlarr = None
        prowlarr_key = get_application_api_key("prowlarr")
        if (
            self._installed("prowlarr")
            and self._is_app_running("prowlarr")
            and prowlarr_key
        ):
            prowlarr = {
                "url": url("prowlarr", 9696),
                "key": prowlarr_key,
                "callback_url": f"http://127.0.0.1:{plugin.port}",
            }

        steps = wire_holyarrs(
            api,
            folders=[
                (str(layout.movies), "movie"),
                (str(layout.tv), "show"),
                (str(layout.anime), "show"),
                (str(layout.music), "music"),
            ],
            downloaders=downloaders,
            media_servers=media_servers,
            prowlarr=prowlarr,
            removed_servers=removed_servers,
            # The dashboard language, with English as the fallback everyone has.
            subtitle_languages=list(
                dict.fromkeys(filter(None, [visual_preferences()["locale"], "en"]))
            ),
        )
        # The key was accepted, so the owner exists: drop the login files.
        plugin.owner_ready_marker.touch()
        plugin.forget_login_files()
        failed = any(step["status"] == "failed" for step in steps)
        shared = shared_admin_credentials()
        if shared and self._installed("recyclarr"):
            try:
                made = api.make_recyclarr_keys(*shared, replace_unknown=True)
                if made:
                    steps.append(
                        _step("holyarrs", "connect_recyclarr", True, ", ".join(made))
                    )
            except Exception as exc:
                logger.warning("Could not connect Recyclarr to HolyArrs: %s", exc)
                steps.append(_step("holyarrs", "connect_recyclarr", False, str(exc)))
        if shared and not failed:
            try:
                if api.finish_setup(*shared):
                    steps.append(_step("holyarrs", "finish_setup", True, shared[0]))
            except Exception as exc:
                # Not fatal: the user can click through HolyArrs's setup screen.
                logger.warning("Could not finish HolyArrs setup: %s", exc)
        steps.append(
            _step(
                "holyarrs",
                "connect_applications",
                not failed,
                "some connections failed" if failed else "connections configured",
            )
        )
        return steps

    def get_wiring_status(self) -> dict[str, Any]:
        report: dict[str, Any] = {}
        for app_name in _STATUS_APPS:
            plugin = (
                self._catalog.get(app_name) if self._catalog.has(app_name) else None
            )
            installed = plugin.is_installed() if plugin else False
            running = self._is_app_running(app_name)
            key = get_application_api_key(app_name)
            port = plugin.port if plugin else 0
            report[app_name] = {
                "installed": installed,
                "running": running,
                "port": port,
                "has_api_key": bool(key),
                "api_key_masked": mask_secret(key) if key else None,
            }
        return report

    def run_full_wiring(self) -> dict[str, Any]:
        steps: list[dict[str, Any]] = []

        def _config_dir(name: str) -> Path:
            if self._catalog.has(name):
                return self._catalog.get(name).config_dir
            return self._settings.config_dir / name

        # Apps must have their AIO login before slow media/indexer setup starts.
        set_wiring_progress("Checking shared AIO logins")
        steps.extend(
            apply_shared_local_logins(
                installed=self._installed,
                port_for=self._port,
                api_key_for=get_application_api_key,
                config_dir_for=_config_dir,
            )
        )
        set_wiring_progress("Preparing media folders")
        layout = StorageManager(self._settings).create_standard_layout()
        steps.append(
            _step(
                "storage",
                "create_library_layout",
                True,
                f"libraries={','.join(LIBRARY_FOLDERS)}",
            )
        )

        qb_user, qb_pass = qbittorrent_credentials()
        nzb_user, nzb_pass = nzbget_credentials()
        sab_port = self._port("sabnzbd", 8085)
        nzb_port = self._port("nzbget", 6789)
        qb_port = self._port("qbittorrent", 8081)
        sonarr_port = self._port("sonarr", 8989)
        radarr_port = self._port("radarr", 7878)
        lidarr_port = self._port("lidarr", 8686)
        prowlarr_port = self._port("prowlarr", 9696)
        jelly_port = self._port("jellyfin", 8096)
        plex_port = self._port("plex", 32400)
        seerr_port = self._port("seerr", 5055)
        bazarr_port = self._port("bazarr", 6767)

        set_wiring_progress("Reading app connection settings")
        sab_cfg = (
            self._catalog.get("sabnzbd").config_dir
            if self._catalog.has("sabnzbd")
            else self._settings.config_dir / "sabnzbd"
        )
        sab_key = get_application_api_key("sabnzbd", sab_cfg)
        sonarr_key = get_application_api_key("sonarr")
        radarr_key = get_application_api_key("radarr")
        lidarr_key = get_application_api_key("lidarr")
        prowlarr_key = get_application_api_key("prowlarr")
        jellyfin_key = get_application_api_key("jellyfin")
        seerr_key = get_application_api_key("seerr")
        bazarr_key = get_application_api_key("bazarr")

        sonarr_url = f"http://127.0.0.1:{sonarr_port}"
        radarr_url = f"http://127.0.0.1:{radarr_port}"
        lidarr_url = f"http://127.0.0.1:{lidarr_port}"
        # Legacy OpenVPN netns mode: Prowlarr cannot use 127.0.0.1 for Arr apps.
        if vpn_manager.uses_netns_isolation():
            from core.vpn import TORRENT_BRIDGE_HOST

            bridge = TORRENT_BRIDGE_HOST
            sonarr_url = f"http://{bridge}:{sonarr_port}"
            radarr_url = f"http://{bridge}:{radarr_port}"
            lidarr_url = f"http://{bridge}:{lidarr_port}"

        if self._installed("prowlarr"):
            (layout.complete / PROWLARR_DOWNLOAD_CATEGORY).mkdir(
                parents=True, exist_ok=True
            )
            (layout.torrents / PROWLARR_DOWNLOAD_CATEGORY).mkdir(
                parents=True, exist_ok=True
            )

        if not self._skip_unavailable(
            steps, "sabnzbd", "configure_folders_and_categories"
        ):
            from core.integrations.sabnzbd import (
                ensure_sabnzbd_public_access,
                sabnzbd_work_dir,
            )

            set_wiring_progress("Configuring SABnzbd download folders and categories")
            sab_client = SABnzbdClient(port=sab_port, api_key=sab_key)
            sab_ok = sab_client.set_folders(
                str(layout.complete), str(sabnzbd_work_dir(layout))
            )
            for category in DOWNLOAD_CATEGORIES:
                sab_ok = (
                    sab_client.add_category(category.name, dir_path=category.library)
                    and sab_ok
                )
            if self._installed("prowlarr"):
                sab_ok = (
                    sab_client.add_category(
                        PROWLARR_DOWNLOAD_CATEGORY, dir_path=PROWLARR_DOWNLOAD_CATEGORY
                    )
                    and sab_ok
                )
            sab_client.remove_accidental_servers(sab_cfg)
            usenet = load_usenet_server()
            if usenet and usenet.get("host"):
                sab_ok = sab_client.add_news_server(**usenet) and sab_ok
            try:
                ensure_sabnzbd_public_access(sab_cfg, api_key=sab_key, port=sab_port)
            except Exception as exc:
                logger.debug("SABnzbd public-access sync failed: %s", exc)
            steps.append(
                _step(
                    "sabnzbd",
                    "configure_folders_and_categories",
                    sab_ok,
                    str(layout.complete),
                )
            )

        if not self._skip_unavailable(
            steps, "nzbget", "configure_folders_and_categories"
        ):
            set_wiring_progress("Configuring NZBGet download folders and categories")
            nzb = NZBGetClient(port=nzb_port)
            nzb_ok = nzb.set_download_dirs(str(layout.complete), str(layout.incomplete))
            for category in DOWNLOAD_CATEGORIES:
                nzb_ok = (
                    nzb.add_category(
                        category.name,
                        dest_dir=str(layout.complete_path(category.library)),
                    )
                    and nzb_ok
                )
            if self._installed("prowlarr"):
                nzb_ok = (
                    nzb.add_category(
                        PROWLARR_DOWNLOAD_CATEGORY,
                        dest_dir=str(layout.complete / PROWLARR_DOWNLOAD_CATEGORY),
                    )
                    and nzb_ok
                )
            usenet = load_usenet_server()
            if usenet and usenet.get("host"):
                nzb_ok = nzb.add_news_server(**usenet) and nzb_ok
            steps.append(
                _step(
                    "nzbget",
                    "configure_folders_and_categories",
                    nzb_ok,
                    str(layout.complete),
                )
            )

        if not self._skip_unavailable(
            steps, "qbittorrent", "configure_folders_and_categories"
        ):
            set_wiring_progress("Configuring qBittorrent login and download folders")
            qb_plugin = self._catalog.get("qbittorrent")
            login_ok = apply_qbittorrent_webui_login(qb_plugin.config_dir, qb_port)
            qb_user, qb_pass = qbittorrent_credentials()
            qb_client = QBittorrentClient(
                port=qb_port, username=qb_user, password=qb_pass
            )
            logged_in = qb_client.login() or qb_client.app_accessible()
            qb_ok = login_ok
            if logged_in:
                qb_ok = (
                    qb_client.set_download_paths(
                        str(layout.torrents), str(layout.incomplete)
                    )
                    and qb_ok
                )
                for category in DOWNLOAD_CATEGORIES:
                    qb_ok = (
                        qb_client.create_category(
                            category.name,
                            save_path=str(layout.torrent_path(category.library)),
                        )
                        and qb_ok
                    )
                if self._installed("prowlarr"):
                    qb_ok = (
                        qb_client.create_category(
                            PROWLARR_DOWNLOAD_CATEGORY,
                            save_path=str(layout.torrents / PROWLARR_DOWNLOAD_CATEGORY),
                        )
                        and qb_ok
                    )
            steps.append(
                _step(
                    "qbittorrent",
                    "configure_folders_and_categories",
                    qb_ok,
                    f"login={login_ok} paths={logged_in} user={qb_user}",
                )
            )

        sab_plugin = (
            self._catalog.get("sabnzbd") if self._catalog.has("sabnzbd") else None
        )
        sab_cfg = (
            sab_plugin.config_dir
            if sab_plugin
            else self._settings.config_dir / "sabnzbd"
        )
        sab_ini = read_sabnzbd_ini(sab_cfg)
        sab_key = (
            get_application_api_key("sabnzbd", sab_cfg)
            or sab_ini.get("api_key")
            or sab_key
        )
        sonarr_key = get_application_api_key("sonarr") or sonarr_key
        radarr_key = get_application_api_key("radarr") or radarr_key
        lidarr_key = get_application_api_key("lidarr") or lidarr_key
        qb_user, qb_pass = qbittorrent_credentials()
        shared = shared_admin_credentials()
        sab_user = sab_ini.get("username") or (shared[0] if shared else "")
        sab_pass = sab_ini.get("password") or (shared[1] if shared else "")
        sab_live = SABnzbdClient(port=sab_port, api_key=sab_key) if sab_key else None
        if sab_live:
            set_wiring_progress("Checking SABnzbd download categories")
            for category in DOWNLOAD_CATEGORIES:
                sab_live.add_category(category.name, dir_path=category.library)
            if self._installed("prowlarr"):
                sab_live.add_category(
                    PROWLARR_DOWNLOAD_CATEGORY, dir_path=PROWLARR_DOWNLOAD_CATEGORY
                )
        downloader_register = self._downloaders_for_arr(sab_key=sab_key)

        roots = arr_root_folders(layout)
        if not self._skip_uninstalled(steps, "sonarr", "wire_clients_and_storage"):
            set_wiring_progress(
                "Connecting Sonarr to download clients and media folders"
            )
            sonarr_client = SonarrClient(port=sonarr_port, api_key=sonarr_key)
            sonarr_root = all(
                sonarr_client.add_root_folder(str(path)) for path in roots["sonarr"]
            )
            sonarr_dl = _register_download_clients(
                downloader_register,
                add_sab=lambda: sonarr_client.add_sabnzbd_client(
                    port=sab_port,
                    api_key=sab_key or "",
                    category=_arr_sab_category(sab_live, "sonarr"),
                    username=sab_user,
                    password=sab_pass,
                ),
                add_nzb=lambda: sonarr_client.add_nzbget_client(
                    port=nzb_port,
                    username=nzb_user,
                    password=nzb_pass,
                    category="sonarr",
                ),
                add_qb=lambda: sonarr_client.add_qbittorrent_client(
                    port=qb_port, username=qb_user, password=qb_pass, category="sonarr"
                ),
            )
            sonarr_naming = sonarr_client.configure_naming_defaults()
            steps.append(
                _step(
                    "sonarr",
                    "wire_clients_and_storage",
                    sonarr_root and sonarr_dl,
                    f"roots={','.join(str(p) for p in roots['sonarr'])} clients={','.join(downloader_register) or 'none'} downloaders={sonarr_dl} naming={sonarr_naming}",
                )
            )

        if not self._skip_uninstalled(steps, "radarr", "wire_clients_and_storage"):
            set_wiring_progress(
                "Connecting Radarr to download clients and media folders"
            )
            radarr_client = RadarrClient(port=radarr_port, api_key=radarr_key)
            radarr_root = all(
                radarr_client.add_root_folder(str(path)) for path in roots["radarr"]
            )
            radarr_dl = _register_download_clients(
                downloader_register,
                add_sab=lambda: radarr_client.add_sabnzbd_client(
                    port=sab_port,
                    api_key=sab_key or "",
                    category=_arr_sab_category(sab_live, "radarr"),
                    username=sab_user,
                    password=sab_pass,
                ),
                add_nzb=lambda: radarr_client.add_nzbget_client(
                    port=nzb_port,
                    username=nzb_user,
                    password=nzb_pass,
                    category="radarr",
                ),
                add_qb=lambda: radarr_client.add_qbittorrent_client(
                    port=qb_port, username=qb_user, password=qb_pass, category="radarr"
                ),
            )
            radarr_naming = radarr_client.configure_naming_defaults()
            steps.append(
                _step(
                    "radarr",
                    "wire_clients_and_storage",
                    radarr_root and radarr_dl,
                    f"roots={','.join(str(p) for p in roots['radarr'])} clients={','.join(downloader_register) or 'none'} downloaders={radarr_dl} naming={radarr_naming}",
                )
            )

        if not self._skip_uninstalled(steps, "lidarr", "wire_clients_and_storage"):
            set_wiring_progress(
                "Connecting Lidarr to download clients and media folders"
            )
            lidarr_client = ArrAppClient(
                port=lidarr_port,
                api_key=lidarr_key,
                api_prefix="/api/v1",
                category_field="musicCategory",
                label="Lidarr",
            )
            lidarr_ok = _wire_arr_app(
                lidarr_client,
                roots["lidarr"],
                sab_port=sab_port,
                sab_key=sab_key or "",
                sab_username=sab_user,
                sab_password=sab_pass,
                nzb_port=nzb_port,
                nzb_username=nzb_user,
                nzb_password=nzb_pass,
                qb_port=qb_port,
                qb_username=qb_user,
                qb_password=qb_pass,
                category="lidarr",
                sab_category=_arr_sab_category(sab_live, "lidarr"),
                register=downloader_register,
            )
            steps.append(
                _step(
                    "lidarr", "wire_clients_and_storage", lidarr_ok, str(layout.music)
                )
            )

        if not self._skip_uninstalled(steps, "prowlarr", "sync_applications"):
            prowlarr_client = ProwlarrClient(port=prowlarr_port, api_key=prowlarr_key)
            syncs = []
            if self._installed("sonarr"):
                set_wiring_progress("Connecting Prowlarr to Sonarr")
                syncs.append(
                    prowlarr_client.sync_sonarr(
                        sonarr_url=sonarr_url, sonarr_api_key=sonarr_key or ""
                    )
                )
            if self._installed("radarr"):
                set_wiring_progress("Connecting Prowlarr to Radarr")
                syncs.append(
                    prowlarr_client.sync_radarr(
                        radarr_url=radarr_url, radarr_api_key=radarr_key or ""
                    )
                )
            if self._installed("lidarr"):
                set_wiring_progress("Connecting Prowlarr to Lidarr")
                syncs.append(
                    prowlarr_client.sync_lidarr(
                        lidarr_url=lidarr_url, lidarr_api_key=lidarr_key or ""
                    )
                )
            if self._installed("flaresolverr"):
                set_wiring_progress("Connecting Prowlarr to FlareSolverr")
                flare_port = self._port("flaresolverr", 8191)
                syncs.append(
                    prowlarr_client.add_flaresolverr(f"http://127.0.0.1:{flare_port}")
                )
            set_wiring_progress("Connecting Prowlarr to download clients")
            outside_host = self._prowlarr_client_host("sabnzbd")
            prowlarr_dl = _register_download_clients(
                downloader_register,
                add_sab=lambda: prowlarr_client.add_sabnzbd_client(
                    host=outside_host,
                    port=sab_port,
                    api_key=sab_key or "",
                    category=PROWLARR_DOWNLOAD_CATEGORY,
                    username=sab_user,
                    password=sab_pass,
                ),
                add_nzb=lambda: prowlarr_client.add_nzbget_client(
                    host=outside_host,
                    port=nzb_port,
                    username=nzb_user,
                    password=nzb_pass,
                    category=PROWLARR_DOWNLOAD_CATEGORY,
                ),
                add_qb=lambda: prowlarr_client.add_qbittorrent_client(
                    host=self._prowlarr_client_host("qbittorrent"),
                    port=qb_port,
                    username=qb_user,
                    password=qb_pass,
                    category=PROWLARR_DOWNLOAD_CATEGORY,
                ),
            )
            prowl_ok = (all(syncs) if syncs else True) and prowlarr_dl
            detail = "Prowlarr → Sonarr/Radarr/Lidarr/Flaresolverr"
            if downloader_register:
                detail += f" clients={','.join(downloader_register)}"
            steps.append(_step("prowlarr", "sync_applications", prowl_ok, detail))

        if not self._skip_uninstalled(
            steps, "jellyfin", "configure_libraries_and_transcode"
        ):
            set_wiring_progress("Configuring Jellyfin media libraries")
            jelly_client = JellyfinClient(port=jelly_port, api_key=jellyfin_key)
            jelly_ok = jelly_client.set_transcoding_temp_path(
                str(layout.transcode_jellyfin)
            )
            jelly_ok = jelly_client.ensure_jellyfin_ffmpeg() and jelly_ok
            for name, collection_type, path in jellyfin_libraries(layout):
                jelly_ok = (
                    jelly_client.add_media_library(name, collection_type, str(path))
                    and jelly_ok
                )
            steps.append(
                _step(
                    "jellyfin",
                    "configure_libraries_and_transcode",
                    jelly_ok,
                    str(layout.transcode_jellyfin),
                )
            )

        if not self._skip_uninstalled(
            steps, "plex", "configure_libraries_and_transcode"
        ):
            set_wiring_progress("Configuring Plex media libraries")
            plex_config = self._catalog.get("plex").config_dir
            plex_client = PlexClient(port=plex_port, config_dir=plex_config)
            steps.extend(self._claim_plex(plex_client))
            plex_ok = plex_client.set_transcoder_temp_directory(
                str(layout.transcode_plex)
            )
            plex_ok = plex_client.add_library("TV", "show", str(layout.tv)) and plex_ok
            plex_ok = (
                plex_client.add_library("Movies", "movie", str(layout.movies))
                and plex_ok
            )
            plex_ok = (
                plex_client.add_library("Anime", "show", str(layout.anime)) and plex_ok
            )
            plex_ok = (
                plex_client.add_library("Music", "artist", str(layout.music))
                and plex_ok
            )
            steps.append(
                _step(
                    "plex",
                    "configure_libraries_and_transcode",
                    plex_ok,
                    str(layout.transcode_plex),
                )
            )

        if not self._skip_uninstalled(steps, "seerr", "connect_media_services"):
            media_servers = self._chosen_apps(
                "jellyfin", "plex", selection_key="media_servers"
            )
            arr_apps = self._chosen_apps("sonarr", "radarr", selection_key="arr_apps")
            jelly_for_seerr = (
                jelly_port
                if "jellyfin" in media_servers and self._is_app_running("jellyfin")
                else None
            )
            plex_token = None
            if "plex" in media_servers:
                plex_token = PlexClient(
                    port=plex_port, config_dir=self._catalog.get("plex").config_dir
                ).token
            # Seerr's admin is created by the first media-server sign-in and the API key
            # only works after that, so the whole step runs on the signed-in session.
            set_wiring_progress("Signing in to Seerr with the AIO account")
            seerr_client = seerr_admin_login(
                seerr_port, jellyfin_port=jelly_for_seerr, plex_token=plex_token
            )
            signed_in = seerr_client is not None
            if seerr_client is None:
                seerr_client = SeerrClient(port=seerr_port, api_key=seerr_key)
            links: list[bool] = []
            if "sonarr" in arr_apps:
                set_wiring_progress("Connecting Seerr to Sonarr")
                links.append(
                    seerr_client.connect_sonarr(
                        port=sonarr_port,
                        api_key=sonarr_key or "",
                        root_folder=str(layout.tv),
                    )
                )
            if "radarr" in arr_apps:
                set_wiring_progress("Connecting Seerr to Radarr")
                links.append(
                    seerr_client.connect_radarr(
                        port=radarr_port,
                        api_key=radarr_key or "",
                        root_folder=str(layout.movies),
                    )
                )
            setup: list[bool] = []
            if signed_in:
                if seerr_client.media_server == "plex":
                    set_wiring_progress("Connecting Seerr to Plex")
                    links.append(seerr_client.connect_plex(port=plex_port))
                set_wiring_progress("Enabling media libraries in Seerr")
                setup.append(
                    seerr_client.enable_all_libraries(seerr_client.media_server)
                )
                set_wiring_progress("Finishing Seerr setup")
                setup.append(seerr_client.initialize())
            seerr_ok = signed_in and all(setup) and (any(links) if links else True)
            wired = []
            if "sonarr" in arr_apps:
                wired.append("Sonarr")
            if "radarr" in arr_apps:
                wired.append("Radarr")
            if signed_in:
                wired.append(seerr_client.media_server.title())
            detail = ("Seerr → " + "/".join(wired)) if wired else "Seerr"
            detail += (
                f" signed_in={signed_in} setup_complete={bool(setup) and all(setup)}"
            )
            steps.append(_step("seerr", "connect_media_services", seerr_ok, detail))
            if seerr_ok:
                # Members' request alerts arrive through Seerr's webhook; never fails the wiring.
                from core.member_notifications import ensure_seerr_webhook

                set_wiring_progress("Connecting Seerr request alerts")
                ensure_seerr_webhook()

        if not self._skip_unavailable(
            steps, "bazarr", "pair_libraries", require_running=False
        ):
            set_wiring_progress("Connecting Bazarr to media libraries")
            bazarr_cfg = (
                self._catalog.get("bazarr").config_dir
                if self._catalog.has("bazarr")
                else self._settings.config_dir / "bazarr"
            )
            bazarr_client = BazarrClient(port=bazarr_port, api_key=bazarr_key)
            baz_ok = bazarr_client.pair_libraries(
                sonarr_url=(
                    sonarr_url if (self._installed("sonarr") and sonarr_key) else ""
                ),
                sonarr_key=sonarr_key or "",
                radarr_url=(
                    radarr_url if (self._installed("radarr") and radarr_key) else ""
                ),
                radarr_key=radarr_key or "",
                config_dir=bazarr_cfg,
            )
            wired = []
            if self._installed("sonarr") and sonarr_key:
                wired.append("Sonarr")
            if self._installed("radarr") and radarr_key:
                wired.append("Radarr")
            steps.append(
                _step(
                    "bazarr",
                    "pair_libraries",
                    baz_ok,
                    (
                        "Bazarr ↔ " + "/".join(wired)
                        if wired
                        else "Sonarr/Radarr API keys missing"
                    ),
                )
            )

        try:
            neu_path = write_neutarr_config(
                (
                    self._catalog.get("neutarr").config_dir
                    if self._catalog.has("neutarr")
                    else self._settings.config_dir / "neutarr"
                ),
                sonarr_url=sonarr_url,
                sonarr_key=sonarr_key or "",
                radarr_url=radarr_url,
                radarr_key=radarr_key or "",
                lidarr_url=lidarr_url if self._installed("lidarr") else "",
                lidarr_key=lidarr_key or "",
            )
            steps.append(_step("neutarr", "write_starter_config", True, str(neu_path)))
        except Exception as exc:
            steps.append(_step("neutarr", "write_starter_config", False, str(exc)))

        if not self._skip_unavailable(steps, "holyarrs", "connect_applications"):
            set_wiring_progress("Connecting HolyArrs to downloads and media")
            try:
                steps.extend(self._wire_holyarrs(layout, sab_key=sab_key))
            except Exception as exc:
                steps.append(_step("holyarrs", "connect_applications", False, str(exc)))

        try:
            rec_path = write_recyclarr_config(
                (
                    self._catalog.get("recyclarr").config_dir
                    if self._catalog.has("recyclarr")
                    else self._settings.config_dir / "recyclarr"
                ),
                **recyclarr_targets(self._catalog),
            )
            steps.append(_step("recyclarr", "write_trash_config", True, str(rec_path)))
            rec_plugin = (
                self._catalog.get("recyclarr")
                if self._catalog.has("recyclarr")
                else None
            )
            if rec_plugin and rec_plugin.is_installed():
                set_wiring_progress("Syncing Recyclarr quality profiles")
                result = run_sync()
                log_tail = (result.get("log") or "").strip().splitlines()
                detail = result.get("detail") or ""
                if log_tail:
                    detail = f"{detail} {log_tail[-1]}".strip()
                steps.append(
                    _step(
                        "recyclarr", "sync_trash", bool(result.get("ok")), detail[:300]
                    )
                )
            else:
                steps.append(_step("recyclarr", "sync_trash", True, "not installed"))
        except Exception as exc:
            steps.append(_step("recyclarr", "write_trash_config", False, str(exc)))

        if not self._skip_unavailable(steps, "cleanuparr", "connect_applications"):
            from core.integrations.cleanuparr import wire_cleanuparr

            set_wiring_progress(
                "Connecting Cleanuparr to applications and download clients"
            )
            try:
                steps.extend(wire_cleanuparr(self._catalog))
                steps.append(
                    _step(
                        "cleanuparr",
                        "connect_applications",
                        True,
                        "AIO login and connections configured",
                    )
                )
            except Exception as exc:
                steps.append(
                    _step("cleanuparr", "connect_applications", False, str(exc))
                )

        # Last: adding indexers waits on Prowlarr's catalog download and tests each
        # indexer, so it must not hold up Seerr, Bazarr, or the shared logins.
        if self._installed("prowlarr") and self._is_app_running("prowlarr"):
            steps.append(
                self._schedule_starter_indexers(
                    ProwlarrClient(port=prowlarr_port, api_key=prowlarr_key)
                )
            )

        if self._installed("shelfmark"):
            try:
                from applications.shelfmark_mirrors import (
                    sync_shelfmark_audiobook_library_url,
                    sync_shelfmark_connections,
                    sync_shelfmark_download_clients,
                )

                set_wiring_progress(
                    "Connecting Shelfmark downloads and audiobook library"
                )
                shelf_cfg = _config_dir("shelfmark")
                sync_shelfmark_connections(shelf_cfg)
                dl_ok = sync_shelfmark_download_clients(shelf_cfg)
                lib_ok = sync_shelfmark_audiobook_library_url(shelf_cfg)
                steps.append(
                    _step(
                        "shelfmark",
                        "autofill_download_clients",
                        True,
                        f"download_clients={dl_ok} audiobook_library={lib_ok}",
                    )
                )
            except Exception as exc:
                steps.append(
                    _step("shelfmark", "autofill_download_clients", False, str(exc))
                )

        # Defaults run last, once every connection exists. A failure never fails wiring.
        try:
            from core.defaults.runner import run_defaults_phase

            set_wiring_progress("Applying recommended settings")
            steps.extend(
                run_defaults_phase(
                    config_dir=self._settings.config_dir,
                    installed=self._installed,
                    running=self._is_app_running,
                    port_for=self._port,
                    config_dir_for=_config_dir,
                    wizard_selections=self._wizard_selections(),
                )
            )
        except Exception as exc:
            steps.append(_step("defaults", "evaluate_rules", False, type(exc).__name__))

        return {
            "timestamp": time.time(),
            "status": "completed",
            "steps": steps,
            "layout": layout.as_dict(),
        }


def _arr_sab_category(client: SABnzbdClient | None, name: str) -> str:
    """Use the named SABnzbd category only when *Arr can see it; otherwise Default."""
    if client is not None and client.has_category(name):
        return name
    return ""


def _register_download_clients(
    register: list[str],
    *,
    add_sab,
    add_nzb,
    add_qb,
) -> bool:
    results: list[bool] = []
    if "sabnzbd" in register:
        results.append(bool(add_sab()))
    if "nzbget" in register:
        results.append(bool(add_nzb()))
    if "qbittorrent" in register:
        results.append(bool(add_qb()))
    return all(results) if results else True


def _wire_arr_app(
    client: ArrAppClient,
    roots,
    *,
    sab_port: int,
    sab_key: str,
    nzb_port: int,
    qb_port: int,
    category: str,
    sab_category: str | None = None,
    sab_username: str = "",
    sab_password: str = "",
    qb_username: str = "admin",
    qb_password: str = "adminadmin",
    nzb_username: str = "nzbget",
    nzb_password: str = "tegbzn6789",
    register: list[str] | None = None,
) -> bool:
    root_ok = all(client.add_root_folder(str(path)) for path in roots)
    dl_ok = _register_download_clients(
        register or [],
        add_sab=lambda: client.add_sabnzbd_client(
            port=sab_port,
            api_key=sab_key,
            category=sab_category if sab_category is not None else category,
            username=sab_username,
            password=sab_password,
        ),
        add_nzb=lambda: client.add_nzbget_client(
            port=nzb_port,
            username=nzb_username,
            password=nzb_password,
            category=category,
        ),
        add_qb=lambda: client.add_qbittorrent_client(
            port=qb_port, username=qb_username, password=qb_password, category=category
        ),
    )
    return root_ok and dl_ok


def _step(target: str, action: str, ok: bool, detail: str) -> dict[str, Any]:
    return {
        "target": target,
        "action": action,
        "status": "success" if ok else "warning",
        "detail": detail,
    }


integration_engine = IntegrationEngine()
