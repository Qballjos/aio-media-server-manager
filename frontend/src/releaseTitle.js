// Release names such as "[Erai-raws] Title - 01 [1080p]" read badly on a card. This keeps the title and the
// episode number, and drops the release-group brackets and the quality tags.
const BRACKETS = /\[[^\]]*\]|\{[^}]*\}/g
const QUALITY =
  /\b(2160p|1080p|720p|480p|4k|hdr10\+?|hevc|x26[45]|h\.?26[45]|av1|web[- ]?dl|web[- ]?rip|blu[- ]?ray|bdrip|hdtv|dvdrip|aac\d?(\.\d)?|ddp?\d?(\.\d)?|flac|multi|dual audio)\b/gi

/** The title to show for a release name. Falls back to the name itself when nothing is left. */
export function cleanReleaseTitle(name) {
  const raw = String(name ?? '').trim()
  const cleaned = raw
    .replace(BRACKETS, ' ')
    .replace(QUALITY, ' ')
    .replace(/\s+/g, ' ')
    .replace(/^[\s\-–—_.]+|[\s\-–—_.]+$/g, '')
  return cleaned || raw
}
