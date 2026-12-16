/** The app's style: Liquid Glass (default) or Cinema; cached here, and on the profile for the administrator. */

import { ref } from 'vue'
import { forceTheme } from './theme.js'

const KEY = 'amm-style'
const normalize = (value) => (value === 'cinema' ? 'cinema' : 'glass')

export function getStylePreference() {
  try {
    return normalize(localStorage.getItem(KEY))
  } catch (_) {
    return 'glass'
  }
}

export const uiStyle = ref(getStylePreference())

export function applyStyle(value) {
  const style = normalize(value)
  uiStyle.value = style
  try {
    localStorage.setItem(KEY, style)
  } catch (_) {
    // Storage can be unavailable (private mode, quota); this cache is optional.
  }
  document.documentElement.setAttribute('data-style', style)
  forceTheme(style === 'cinema' ? 'dark' : null)
  return style
}

export function initStyle() {
  const style = getStylePreference()
  uiStyle.value = style
  document.documentElement.setAttribute('data-style', style)
  // The theme is still locked to the system for the first paint; unlocking it applies this.
  if (style === 'cinema') forceTheme('dark')
  return style
}
