/** Plain-words text for each defaults rule. The backend returns rule ids and values only. */
const FAMILIES = [
  ['neutarr.upgrades.', { title: 'Hunt upgrades only with Recyclarr', reason: 'Upgrade searches need quality scores from Recyclarr. Without it they only add noise.' }],
  ['jellyfin.hwaccel', { title: 'Use your graphics hardware for transcoding', reason: 'A test encode on this server worked, so Jellyfin can transcode on the GPU instead of the CPU.' }],
  ['plex.hwaccel', { title: 'Use your graphics hardware for transcoding', reason: 'A test encode on this server worked, so Plex can transcode on the GPU instead of the CPU.' }],
  ['arr.connect.jellyfin.', { title: 'Refresh Jellyfin after imports', reason: 'Jellyfin updates its library as soon as a new file arrives, without waiting for a scheduled scan.' }],
  ['arr.folder_names.', { title: 'Folder names with a database id', reason: 'Plex and Jellyfin match titles more reliably when the folder name holds the database id.', impact: 'New folders use this format. Existing folders change only when you run Rename in the app, and your media server rescans them.' }],
  ['arr.loglevel.info.', { title: 'Log level: Info', reason: 'Info keeps logs readable and small. Debug logging fills the disk and slows the app.' }],
  ['arr.propers.do_not_prefer.', { title: 'Propers and Repacks: Do not prefer', reason: 'Recyclarr already scores repacks, so the app should not also prefer them.' }],
  ['sabnzbd.unwanted_extensions', { title: 'Block executable downloads', reason: 'Media downloads never contain programs. Aborting them stops malware early.' }],
  ['neutarr.queue_limit', { title: 'Keep the download queue short', reason: 'NeutArr waits until the queue is small before it searches again.' }],
  ['neutarr.sonarr.season_packs', { title: 'Search whole seasons', reason: 'Season packs need fewer searches than single episodes.' }],
  ['neutarr.radarr.release_types', { title: 'Search digital and physical releases', reason: 'Digital releases usually appear first. Waiting for physical ones only is slow.' }],
]
const APP_NAMES = { sonarr: 'Sonarr', radarr: 'Radarr', lidarr: 'Lidarr', prowlarr: 'Prowlarr', sabnzbd: 'SABnzbd', neutarr: 'NeutArr', jellyfin: 'Jellyfin', plex: 'Plex' }

export function describeRule(item) {
  const family = FAMILIES.find(([prefix]) => item.id.startsWith(prefix))
  const text = family ? family[1] : { title: item.id, reason: '' }
  return { ...text, app: APP_NAMES[item.target] || item.target }
}

export function formatValues(values) {
  if (!values || typeof values !== 'object') return '—'
  return Object.entries(values).map(([key, value]) => `${key}: ${Array.isArray(value) ? value.join(', ') : value}`).join('\n')
}
