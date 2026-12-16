/** Text for the Now playing card. */

/** i18n key for how the stream is served. */
export function playBadge(row) {
  if (row.method === 'transcode') {
    if (row.hardware === true) return 'Transcode · hardware'
    if (row.hardware === false) return 'Transcode · software'
    return 'Transcoding'
  }
  return row.method === 'direct_stream' ? 'Direct stream' : 'Direct play'
}

/** 5:17 or 2:08:42 */
export function clock(seconds) {
  const total = Math.max(0, Math.round(Number(seconds) || 0))
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const s = String(total % 60).padStart(2, '0')
  return h ? `${h}:${String(m).padStart(2, '0')}:${s}` : `${m}:${s}`
}

/** 2h 14m, or 24m */
export function runtime(seconds) {
  const minutes = Math.round((Number(seconds) || 0) / 60)
  if (!minutes) return ''
  const h = Math.floor(minutes / 60)
  return h ? `${h}h ${minutes % 60}m` : `${minutes}m`
}

export function locationText(row, t) {
  if (row.location === 'home') return t('At home')
  if (row.location !== 'remote') return ''
  return [row.place || t('Remote'), row.ip].filter(Boolean).join(' · ')
}

/** The backdrop, or the poster when that one failed to load. */
export function artwork(row, missing) {
  return [row.backdrop, row.poster].find((url) => url && !missing[url]) || ''
}

/** Episode, year and runtime; a track has none of the first two, so it shows artist and album. */
export function facts(row) {
  const about = [row.episode, row.episode_title, row.year].filter(Boolean)
  return [...(about.length ? about : [row.detail]), runtime(row.duration_seconds)]
    .filter(Boolean)
    .join(' · ')
}
