/**
 * True when an OpenVPN profile has a bare `auth-user-pass` (OpenVPN would prompt for a login).
 * Mirrors core/vpn_config.openvpn_needs_credentials closely enough for a form hint; the
 * server decides for real.
 */
export function openvpnNeedsLogin(text) {
  let inline = ''
  let bare = false
  for (const raw of String(text || '').split('\n')) {
    const line = raw.trim()
    if (inline) {
      if (line.toLowerCase().startsWith(`</${inline}>`)) inline = ''
      continue
    }
    const tag = /^<([a-z0-9-]+)>$/i.exec(line)
    if (tag) {
      const name = tag[1].toLowerCase()
      if (name === 'auth-user-pass') return false
      if (name !== 'connection') inline = name
      continue
    }
    if (!line || line.startsWith('#') || line.startsWith(';')) continue
    const tokens = line.split(/\s+/)
    const comment = tokens.findIndex((tok, i) => i > 0 && (tok.startsWith('#') || tok.startsWith(';')))
    if (comment > 0) tokens.length = comment
    const directive = tokens[0]
      .replace(/^-+/, '')
      .replace(/^["']|["']$/g, '')
      .toLowerCase()
    if (directive !== 'auth-user-pass') continue
    if (tokens.length > 1) return false
    bare = true
  }
  return bare
}
