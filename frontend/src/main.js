import { createApp } from 'vue'
import './style.css'
import './dashboard.css'
import './homeWidgets.css'
import './searchWidget.css'
import './cinema.css'
import App from './App.vue'
import { i18n, initLocale } from './i18n/index.js'
import { router } from './router'
import { initPwaInstall } from './pwaInstall.js'
import { initTheme } from './theme.js'
import { initStyle } from './uiStyle.js'
import { initWallpaper } from './background.js'
import { initGlass } from './glass.js'
import { initDisplaySize } from './displaySize.js'
import { initAccentFromCache, loadBranding } from './branding.js'

const localeReady = initLocale()
initTheme()
initStyle()
initGlass()
initDisplaySize()
initWallpaper()
initAccentFromCache()
initPwaInstall()
loadBranding()

if (typeof navigator !== 'undefined' && 'serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').catch(() => {})
  })
}

// A stored non-English language is loaded before the first render.
localeReady.finally(() => createApp(App).use(router).use(i18n).mount('#app'))
