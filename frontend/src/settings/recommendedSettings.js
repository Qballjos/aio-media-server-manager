/** Plain-words text for each defaults rule. The backend returns rule ids and values only. */
const FAMILIES = [
  [
    'arr.quality_profiles.',
    {
      title: 'Remove unused built-in quality profiles',
      reason: "Recyclarr's profiles replace the built-in ones. Profiles that shows still use are kept.",
    },
  ],
  [
    'arr.mediamanagement.',
    {
      title: 'Hardlinks and file analysis',
      reason:
        'Hardlinks let a download seed and sit in your library without using space twice. File analysis reads video details for accurate quality checks.',
    },
  ],
  [
    'arr.download_handling.',
    {
      title: 'Import finished downloads automatically',
      reason: 'The app picks up finished downloads, imports them and searches again when a download fails.',
    },
  ],
  [
    'arr.clients.remove_finished.',
    {
      title: 'Clean up finished downloads',
      reason:
        'Finished and failed downloads are removed from your download client. Torrents stay until the seed goals set in Prowlarr are met.',
    },
  ],
  [
    'qbittorrent.category_paths',
    {
      title: 'Save downloads by category',
      reason:
        'Each app gets its own download folder, so imports stay fast and anonymous mode and extra trackers stay off.',
    },
  ],
  [
    'nzbget.checks_and_cleanup',
    {
      title: 'Safer checks and tidy downloads',
      reason:
        'Better error checks, quick par verification, renaming of obfuscated files and cleanup of archives after unpacking.',
    },
  ],
  [
    'bazarr.score.',
    {
      title: 'Minimum subtitle score',
      reason:
        'Subtitles that match the release poorly are skipped. A higher score avoids subtitles that never sync.',
    },
  ],
  [
    'bazarr.upgrades',
    {
      title: 'Upgrade subtitles later',
      reason: 'Bazarr replaces subtitles with better ones it finds in the following days.',
    },
  ],
  [
    'bazarr.subsync.',
    {
      title: 'Fix subtitle timing automatically',
      reason:
        'Bazarr re-times subtitles that score below the threshold, using the audio or an embedded track.',
    },
  ],
  [
    'neutarr.upgrades.',
    {
      title: 'Hunt upgrades only with Recyclarr',
      reason: 'Upgrade searches need quality scores from Recyclarr. Without it they only add noise.',
    },
  ],
  [
    'jellyfin.hwaccel',
    {
      title: 'Use your graphics hardware for transcoding',
      reason: 'A test encode on this server worked, so Jellyfin can transcode on the GPU instead of the CPU.',
    },
  ],
  [
    'plex.hwaccel',
    {
      title: 'Use your graphics hardware for transcoding',
      reason: 'A test encode on this server worked, so Plex can transcode on the GPU instead of the CPU.',
    },
  ],
  [
    'arr.connect.jellyfin.',
    {
      title: 'Refresh Jellyfin after imports',
      reason:
        'Jellyfin rescans an item as soon as the app adds, upgrades, renames or deletes it, without waiting for a scheduled scan. A connection with a key Jellyfin no longer accepts is repaired.',
    },
  ],
  [
    'arr.folder_names.',
    {
      title: 'Folder names with a database id',
      reason: 'Plex and Jellyfin match titles more reliably when the folder name holds the database id.',
      impact:
        'New folders use this format. Existing folders change only when you run Rename in the app, and your media server rescans them.',
    },
  ],
  [
    'arr.loglevel.info.',
    {
      title: 'Log level: Info',
      reason: 'Info keeps logs readable and small. Debug logging fills the disk and slows the app.',
    },
  ],
  [
    'arr.propers.do_not_prefer.',
    {
      title: 'Propers and Repacks: Do not prefer',
      reason: 'Recyclarr already scores repacks, so the app should not also prefer them.',
    },
  ],
  [
    'sabnzbd.unwanted_extensions',
    {
      title: 'Block executable downloads',
      reason: 'Media downloads never contain programs. Aborting them stops malware early.',
    },
  ],
  [
    'sabnzbd.trash_basics',
    {
      title: 'Safer SABnzbd post-processing',
      reason:
        'Follows the TRaSH guide: verified-only post-processing, aborting hopeless jobs and encrypted archives that no known password opens, so the Starr app tries another release, and tagging duplicates.',
    },
  ],
  [
    'plex.library.scanning',
    {
      title: 'Plex: scan on changes, tidy trash',
      reason:
        'Plex rescans when files change and empties the trash after scans, so new imports appear quickly. Periodic full scans are not needed.',
    },
  ],
  [
    'plex.library.arr_managed',
    {
      title: 'Plex: let Sonarr and Radarr delete files',
      reason:
        'Deleting through Plex bypasses your *arr apps. With them installed, media deletion in Plex stays off.',
    },
  ],
  [
    'plex.library.thumbnails',
    {
      title: 'Plex: skip video preview thumbnails',
      reason:
        'Preview thumbnails use a lot of CPU and disk for little benefit. TRaSH suggests never generating them.',
    },
  ],
  [
    'seerr.arr_server.',
    {
      title: 'Seerr: request into a Recyclarr profile',
      reason:
        "Servarr's built-in Any profile is removed once Recyclarr has synced. Seerr switches to a Recyclarr profile and turns on library scan and automatic search.",
    },
  ],
  [
    'cleanuparr.errored_downloads',
    {
      title: 'Cleanuparr: remove errored downloads',
      reason:
        'Downloads that qBittorrent reports as errored are removed after 3 strikes, so the *arr app can search again.',
    },
  ],
  [
    'cleanuparr.seeker',
    {
      title: 'Cleanuparr: search for missing items',
      reason:
        'The Seeker searches for missing and upgradable items on its own. It stays off when NeutArr is installed, because both would search.',
    },
  ],
  [
    'grimmory.admin',
    {
      title: 'Grimmory: create the administrator',
      reason:
        'Grimmory has no account yet. It gets the AIO administrator login so the other Grimmory defaults can be set.',
    },
  ],
  [
    'grimmory.library.',
    {
      title: 'Grimmory: add a library for imports',
      reason:
        'Books dropped in the bookdrop folder are imported into a library. This adds one for the managed folder, watched for changes and reading embedded metadata.',
    },
  ],
  [
    'grimmory.bookdrop.metadata',
    {
      title: 'Grimmory: fetch metadata for dropped books',
      reason:
        'Books arriving in the bookdrop folder, for example from Shelfmark, get cover and details looked up before you import them.',
    },
  ],
  [
    'arr.rescan_always.',
    {
      title: 'Rescan library folders after refresh',
      reason:
        'Always rescanning keeps the app in step with changes made outside it, such as subtitles from Bazarr.',
    },
  ],
  [
    'arr.episode_title.',
    {
      title: 'Require episode titles for season packs only',
      reason:
        'The Servarr wiki recommends this. Single episodes still import when the title is not yet known.',
    },
  ],
  [
    'neutarr.queue_limit',
    {
      title: 'Keep the download queue short',
      reason: 'NeutArr waits until the queue is small before it searches again.',
    },
  ],
  [
    'neutarr.sonarr.season_packs',
    { title: 'Search whole seasons', reason: 'Season packs need fewer searches than single episodes.' },
  ],
  [
    'neutarr.radarr.release_types',
    {
      title: 'Search digital and physical releases',
      reason: 'Digital releases usually appear first. Waiting for physical ones only is slow.',
    },
  ],
]
const APP_NAMES = {
  sonarr: 'Sonarr',
  radarr: 'Radarr',
  lidarr: 'Lidarr',
  prowlarr: 'Prowlarr',
  sabnzbd: 'SABnzbd',
  neutarr: 'NeutArr',
  jellyfin: 'Jellyfin',
  plex: 'Plex',
  bazarr: 'Bazarr',
  qbittorrent: 'qBittorrent',
  nzbget: 'NZBGet',
  seerr: 'Seerr',
  cleanuparr: 'Cleanuparr',
  grimmory: 'Grimmory',
}

export function describeRule(item) {
  const family = FAMILIES.find(([prefix]) => item.id.startsWith(prefix))
  const text = family ? family[1] : { title: item.id, reason: '' }
  return { ...text, app: APP_NAMES[item.target] || item.target }
}

export function formatValues(values) {
  if (!values || typeof values !== 'object') return '—'
  return Object.entries(values)
    .map(([key, value]) => `${key}: ${Array.isArray(value) ? value.join(', ') : value}`)
    .join('\n')
}
