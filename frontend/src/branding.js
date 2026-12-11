/** Shared appliance branding (title, accent, custom images). */

import { ref } from 'vue'
import { apiRequest, readJson } from './api.js'

const DEFAULT_TITLE = 'AIO Media Server Manager'
const DEFAULT_LOGO = '/logo-aio-media-manager.png'
export const DEFAULT_ACCENT = '#0a6cff'
const ACCENT_CACHE_KEY = 'amm-accent'

export const brandTitle = ref(DEFAULT_TITLE)
export const brandHeaderLogoOnly = ref(false)
export const brandHeaderUrl = ref(DEFAULT_LOGO)
export const brandLogoUrl = ref(DEFAULT_LOGO)
export const brandFaviconUrl = ref(DEFAULT_LOGO)
export const brandAccent = ref(DEFAULT_ACCENT)
export const brandLoginMessage = ref('')
export const brandSlots = ref({})

export const ACCENT_PRESETS = [
  ['#0a6cff', 'Blue'],
  ['#5aa2ff', 'Sky'],
  ['#f97316', 'Orange'],
  ['#f59e0b', 'Amber'],
  ['#ef4444', 'Red'],
  ['#ec4899', 'Pink'],
  ['#8b5cf6', 'Violet'],
  ['#06b6d4', 'Cyan'],
  ['#10b981', 'Emerald'],
]

const ICON_TYPE_BY_EXT = {
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.webp': 'image/webp',
  '.gif': 'image/gif',
  '.ico': 'image/x-icon',
}

function typeForIcon(href) {
  const path = String(href || '')
    .split('?')[0]
    .toLowerCase()
  const ext = Object.keys(ICON_TYPE_BY_EXT).find((item) => path.endsWith(item))
  return ICON_TYPE_BY_EXT[ext] || 'image/png'
}

function ensureLink(rel, attrs = {}) {
  if (typeof document === 'undefined') return null
  // Safari re-reads every icon link. Update them all so one stale href is not the one it keeps.
  let nodes = [...document.querySelectorAll(`link[rel="${rel}"]`)]
  if (!nodes.length) {
    const el = document.createElement('link')
    el.setAttribute('rel', rel)
    document.head.appendChild(el)
    nodes = [el]
  }
  nodes.forEach((el) => {
    Object.entries(attrs).forEach(([key, value]) => {
      if (value == null) el.removeAttribute(key)
      else el.setAttribute(key, value)
    })
  })
  return nodes[0]
}

function normalizeHex(value) {
  let text = String(value || '').trim()
  if (!text) return DEFAULT_ACCENT
  if (!text.startsWith('#')) text = `#${text}`
  if (!/^#[0-9a-fA-F]{6}$/.test(text)) return DEFAULT_ACCENT
  return text.toLowerCase()
}

function hexToRgb(hex) {
  const n = parseInt(hex.slice(1), 16)
  return {
    r: (n >> 16) & 255,
    g: (n >> 8) & 255,
    b: n & 255,
  }
}

function toHex(r, g, b) {
  return `#${[r, g, b]
    .map((v) =>
      Math.max(0, Math.min(255, Math.round(v)))
        .toString(16)
        .padStart(2, '0'),
    )
    .join('')}`
}

function mixChannel(from, to, amount) {
  return from + (to - from) * amount
}

function mixAccent(hex, target, amount) {
  const { r, g, b } = hexToRgb(hex)
  return toHex(mixChannel(r, target, amount), mixChannel(g, target, amount), mixChannel(b, target, amount))
}

function luminance(hex) {
  const channels = Object.values(hexToRgb(hex)).map((channel) => {
    const value = channel / 255
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4
  })
  return channels[0] * 0.2126 + channels[1] * 0.7152 + channels[2] * 0.0722
}

function readableAccent(hex, background, target) {
  const backgroundLuminance = luminance(background)
  // Adjust only functional colors; the saved accent still drives decorative glass and glow.
  for (let step = 0; step <= 100; step += 1) {
    const candidate = mixAccent(hex, target, step / 100)
    const value = luminance(candidate)
    if ((Math.max(value, backgroundLuminance) + 0.05) / (Math.min(value, backgroundLuminance) + 0.05) >= 4.5)
      return candidate
  }
  return target === 0 ? '#000000' : '#ffffff'
}

export function deriveAccent(hex) {
  const primary = normalizeHex(hex)
  const { r, g, b } = hexToRgb(primary)
  const hover = mixAccent(primary, 0, 0.18)
  const soft = mixAccent(primary, 255, 0.28)
  const button = readableAccent(primary, '#ffffff', 0)
  return {
    primary,
    hover,
    soft,
    button,
    buttonHover: mixAccent(button, 0, 0.18),
    textLight: readableAccent(primary, '#e2e8f0', 0),
    textDark: readableAccent(primary, '#475569', 255),
    rgb: `${r}, ${g}, ${b}`,
    gradient: `linear-gradient(135deg, ${hover} 0%, ${soft} 100%)`,
  }
}

export function applyAccentColor(hex) {
  const accent = deriveAccent(hex)
  brandAccent.value = accent.primary
  try {
    localStorage.setItem(ACCENT_CACHE_KEY, accent.primary)
  } catch (_) {
    // Storage can be unavailable (private mode, quota); this cache is optional.
  }

  if (typeof document === 'undefined') return accent.primary
  const root = document.documentElement
  root.style.setProperty('--color-primary', accent.primary)
  root.style.setProperty('--color-primary-hover', accent.hover)
  root.style.setProperty('--color-primary-soft', accent.soft)
  root.style.setProperty('--color-primary-button', accent.button)
  root.style.setProperty('--color-primary-button-hover', accent.buttonHover)
  root.style.setProperty('--color-primary-text-light', accent.textLight)
  root.style.setProperty('--color-primary-text-dark', accent.textDark)
  root.style.setProperty('--color-primary-rgb', accent.rgb)
  root.style.setProperty('--gradient-primary', accent.gradient)
  root.style.setProperty('--border-active', accent.primary)
  root.style.setProperty('--border-hover', `rgba(${accent.rgb}, 0.35)`)
  root.style.setProperty('--shadow-glow', `0 0 20px rgba(${accent.rgb}, 0.28)`)
  root.style.setProperty('--glow-orb', `rgba(${accent.rgb}, 0.18)`)
  return accent.primary
}

export function initAccentFromCache() {
  try {
    const cached = localStorage.getItem(ACCENT_CACHE_KEY)
    if (cached) applyAccentColor(cached)
  } catch (_) {
    // Storage can be unavailable (private mode, quota); this cache is optional.
  }
}

export function applyBranding(data) {
  const title = (data?.title || DEFAULT_TITLE).trim() || DEFAULT_TITLE
  // Each Settings slot has its own built-in placeholder; do not cascade a custom
  // header into logo/favicon (or vice versa) when that slot is still default.
  const header = data?.header_url || data?.slots?.header?.url || DEFAULT_LOGO
  const logo = data?.logo_url || data?.slots?.logo?.url || DEFAULT_LOGO
  const favicon = data?.favicon_url || data?.slots?.favicon?.url || DEFAULT_LOGO
  const accent = normalizeHex(data?.accent_color || DEFAULT_ACCENT)

  brandTitle.value = title
  brandHeaderUrl.value = header
  brandHeaderLogoOnly.value = data?.header_logo_only === true
  brandLogoUrl.value = logo
  brandFaviconUrl.value = favicon
  brandSlots.value = data?.slots || {}
  brandLoginMessage.value = String(data?.login_message || '').trim()
  applyAccentColor(accent)

  if (typeof document === 'undefined') return

  document.title = title
  const appleTitle = document.querySelector('meta[name="apple-mobile-web-app-title"]')
  if (appleTitle) appleTitle.setAttribute('content', title.slice(0, 12))

  // Safari ignores an icon URL with no image extension, and it drops the icon if the type is removed.
  // The version query makes a new upload show at once without telling Safari the response is uncacheable.
  const version = favicon.includes('?') ? favicon.slice(favicon.indexOf('?')) : ''
  const icon = data?.icon_url || '/api/branding/icon/favicon.png'
  const apple = data?.apple_touch_url || '/api/branding/icon/apple-touch-icon.png'
  const iconType = data?.icon_type || typeForIcon(icon)
  let pngLink = null
  document.querySelectorAll('link[rel="icon"]').forEach((el) => {
    const href = el.getAttribute('href') || ''
    if (href.startsWith('/favicon.ico')) {
      el.setAttribute('type', 'image/x-icon')
      el.setAttribute('href', `/favicon.ico${version}`)
      return
    }
    pngLink = el
    el.setAttribute('type', iconType)
    el.setAttribute('href', `${icon}${version}`)
  })
  if (!pngLink && document.head) {
    const el = document.createElement('link')
    el.setAttribute('rel', 'icon')
    el.setAttribute('type', iconType)
    el.setAttribute('href', `${icon}${version}`)
    document.head.appendChild(el)
  }
  ensureLink('apple-touch-icon', { type: typeForIcon(apple), href: `${apple}${version}` })
}

/** A square 512 px PNG of an uploaded icon (contained, centred), so every place that shows it gets a sharp image. */
export function squareIconPng(file, size = 512) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file)
    const img = new Image()
    img.onload = () => {
      URL.revokeObjectURL(url)
      const canvas = document.createElement('canvas')
      canvas.width = size
      canvas.height = size
      const ctx = canvas.getContext('2d')
      if (!ctx) return reject(new Error('Could not process the icon.'))
      const scale = Math.min(size / img.width, size / img.height)
      const w = img.width * scale
      const h = img.height * scale
      ctx.imageSmoothingQuality = 'high'
      ctx.drawImage(img, (size - w) / 2, (size - h) / 2, w, h)
      canvas.toBlob(
        (blob) => (blob ? resolve(blob) : reject(new Error('Could not process the icon.'))),
        'image/png',
      )
    }
    img.onerror = () => {
      URL.revokeObjectURL(url)
      reject(new Error('Could not read that image.'))
    }
    img.src = url
  })
}

export async function loadBranding() {
  try {
    const res = await apiRequest('/api/branding')
    if (!res.ok) return applyBranding(null)
    applyBranding(await readJson(res))
  } catch (_) {
    applyBranding(null)
  }
}
