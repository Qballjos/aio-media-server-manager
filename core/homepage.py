"""Household homepage snapshot: launcher plus widgets from installed app APIs.

This is the public entry point. The work lives in the ``core.homepage_*`` modules and is
re-exported here, so callers and tests keep importing and patching ``core.homepage``.
Helpers that tests patch are looked up through this module at call time (see
``core.homepage_shared.hp``).
"""

from __future__ import annotations

import requests

from applications.catalog import ApplicationCatalog
from core.crypto import secret_store
from core.integrations.credentials import get_application_api_key
from core.integrations.qbittorrent import QBittorrentClient
from core.settings import settings
from core.vpn import vpn_manager
from core.homepage_agenda import (
    _arr_item_url,
    _collect_play_index,
    _collect_radarr_calendar,
    _collect_sonarr_calendar,
    _details_url,
    _empty_play_index,
    _jellyfin_play_index,
    _link_calendar,
    _match_play,
    _parse_radarr_calendar,
    _parse_sonarr_calendar,
    _plex_guid_ids,
    _plex_play_index,
    _plex_rows,
    _preferred_player,
    _provider_int,
    _remember_episode,
    _shift_month,
    calendar_fetch_span,
    homepage_calendar,
    month_calendar_span,
)
from core.homepage_cache import (
    _CACHE_TTL,
    _SnapshotEntry,
    _WIDGET_LISTS,
    _build_and_store,
    _build_homepage_snapshot,
    _cache_guard,
    _cache_ident,
    _cached_copy,
    _host_build_locks,
    _keep_last_good,
    _lock_for,
    _refresh_snapshot,
    _schedule_refresh,
    _snapshots,
    _with_live_launcher,
    clear_homepage_snapshot_cache,
    homepage_snapshot,
)
from core.homepage_launcher import (
    _LAUNCHER_CATEGORY_ORDER,
    _LAUNCHER_SKIP,
    _STATE_LABELS,
    _launcher_apps,
    _launcher_shell,
    _launcher_state,
    _vpn_block,
)
from core.homepage_lookup import (
    _GRAB_TTL,
    _PROWLARR_SEARCH_TIMEOUT,
    _cached_release,
    _grab_guard,
    _grab_releases,
    _prowlarr_detail,
    _prowlarr_search,
    _radarr_lookup,
    _radarr_status,
    _remember_release,
    _seerr_search,
    _sonarr_lookup,
    _sonarr_status,
    clear_prowlarr_grab_cache,
    homepage_prowlarr_grab,
    homepage_search,
)
from core.homepage_media import (
    _JELLYFIN_RECENT_MAX,
    _JELLYFIN_RECENT_PAGE,
    _JELLYFIN_TITLES_PAGE,
    _RECENT_FIELDS,
    _collect_jellyfin_recent,
    _collect_jellyfin_titles,
    _collect_plex_recent,
    _episode_numbers,
    _is_full_season_add,
    _jellyfin_recent_row,
    _public_recent,
    _relink,
    _season_label,
    _series_tile,
    collapse_recent_series,
    homepage_art,
    homepage_recent,
    homepage_resume,
)
from core.homepage_queues import (
    _QBIT_STATUS,
    _collect_download_queues,
    _collect_nzbget_queue,
    _collect_qbittorrent_queue,
    _collect_sabnzbd_queue,
    _eta_from_seconds,
    _pct,
    _speed_bps,
    homepage_downloads,
)
from core.homepage_seerr import (
    _REQUEST_DONE_DAYS,
    _SEERR_MEDIA_STATUS,
    _YOUTUBE_ID,
    _collect_seerr_requests,
    _collect_seerr_trending,
    _named_options,
    _request_needs_choice,
    _score_10,
    _score_percent,
    _seerr_media_details,
    _seerr_request_cards,
    _seerr_request_visible,
    _seerr_trailer,
    _seerr_trending_cards,
    _youtube_id,
    homepage_request,
    homepage_request_options,
    homepage_title,
    homepage_trending,
    homepage_trending_top,
    seerr_catalog_details,
    seerr_media_status,
)
from core.homepage_shared import (
    _SICK_STATES,
    _TIMEOUT,
    _app_web,
    _arr_headers,
    _as_int,
    _fetch_bytes,
    _fetch_json,
    _finish_source,
    _format_bytes,
    _get_json,
    _http_error_detail,
    _iso_when,
    _note,
    _port,
    _process_states,
    _running_names,
    _source_ready,
    _web_url,
    _when_sort_key,
    logger,
)
