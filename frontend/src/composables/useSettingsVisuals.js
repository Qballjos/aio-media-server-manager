import { computed, ref } from 'vue'
import { apiError, apiRequest as defaultApiRequest, readJson as defaultReadJson } from '../api.js'
import { t } from '../i18n/index.js'
import { THEME_OPTIONS, getThemePreference } from '../theme.js'
import { WALLPAPER_OPTIONS, getWallpaperPreference, getWallpaperImage } from '../background.js'
import { THEMES } from '../themes.js'
import {
  saveThemeToProfile,
  saveWallpaperToProfile,
  uploadWallpaperToProfile,
  removeWallpaperFromProfile,
  saveGlassToProfile,
} from '../visualsProfile.js'
import { DEFAULT_ACCENT, applyBranding, squareIconPng } from '../branding.js'

/** Settings → Language and appearance: theme, wallpaper, accent and branding state. The sign-in message is saved through branding too. */
export function useSettingsVisuals({
  form,
  saving,
  error,
  notice,
  apiRequest = defaultApiRequest,
  readJson = defaultReadJson,
}) {
  const branding = ref({
    title: 'AIO Media Server Manager',
    accent_color: DEFAULT_ACCENT,
    default_accent: DEFAULT_ACCENT,
    accent_custom: false,
    slots: {},
  })
  const brandUploading = ref('')
  const themePreference = ref(getThemePreference())
  const wallpaperPreference = ref(getWallpaperPreference())
  const wallpaperImage = ref(getWallpaperImage())
  const wallpaperBusy = ref(false)

  function chooseTheme(pref) {
    error.value = ''
    saveThemeToProfile(pref)
      .then(() => {
        themePreference.value = getThemePreference()
        notice.value = t('Theme set to {theme}.', {
          theme: t(
            THEME_OPTIONS.find(([value]) => value === themePreference.value)?.[1] || themePreference.value,
          ),
        })
      })
      .catch((err) => {
        error.value = err?.message || t('Could not save theme.')
      })
  }

  function chooseWallpaper(pref) {
    error.value = ''
    saveWallpaperToProfile(pref)
      .then(() => {
        wallpaperPreference.value = getWallpaperPreference()
        wallpaperImage.value = getWallpaperImage()
        notice.value =
          wallpaperPreference.value === 'personal'
            ? t('Using your own image.')
            : t('Background set to {background}.', {
                background: t(
                  WALLPAPER_OPTIONS.find(([value]) => value === wallpaperPreference.value)?.[1] ||
                    wallpaperPreference.value,
                ),
              })
      })
      .catch((err) => {
        error.value = err?.message || t('Could not save background.')
      })
  }

  const themeBusy = ref('')
  const themesExpanded = ref(false)
  const activeTheme = computed(
    () => THEMES.find((theme) => theme.wallpaper === wallpaperPreference.value)?.id || '',
  )
  async function applyTheme(theme) {
    error.value = ''
    themeBusy.value = theme.id
    try {
      await saveThemeToProfile(theme.mode)
      await saveWallpaperToProfile(theme.wallpaper)
      await saveAccentColor(theme.accent)
      await saveGlassToProfile(theme.glass).catch(() => {})
      themePreference.value = getThemePreference()
      wallpaperPreference.value = getWallpaperPreference()
      wallpaperImage.value = getWallpaperImage()
      notice.value = t('Theme set to {theme}.', { theme: t(theme.name) })
    } catch (err) {
      error.value = err?.message || t('Could not apply the theme.')
    } finally {
      themePreference.value = getThemePreference()
      wallpaperPreference.value = getWallpaperPreference()
      wallpaperImage.value = getWallpaperImage()
      themeBusy.value = ''
    }
  }

  const customArt = computed(() =>
    wallpaperImage.value
      ? { background: `url("${wallpaperImage.value}") center / cover no-repeat` }
      : undefined,
  )

  async function onWallpaperFileChange(event) {
    const input = event?.target
    const file = input?.files?.[0]
    if (!file) return
    wallpaperBusy.value = true
    error.value = ''
    try {
      await uploadWallpaperToProfile(file)
      wallpaperPreference.value = getWallpaperPreference()
      wallpaperImage.value = getWallpaperImage()
      notice.value = t('Personal background saved to your profile.')
    } catch (err) {
      error.value = err?.message || t('Could not save background image.')
    } finally {
      wallpaperBusy.value = false
      if (input) input.value = ''
    }
  }

  function removeWallpaperImage() {
    error.value = ''
    removeWallpaperFromProfile()
      .then(() => {
        wallpaperImage.value = ''
        wallpaperPreference.value = getWallpaperPreference()
        notice.value = t('Personal background image removed.')
      })
      .catch((err) => {
        error.value = err?.message || t('Could not remove background image.')
      })
  }

  function applyBrandingPayload(data) {
    const payload = data || {}
    branding.value = {
      title: payload.title || 'AIO Media Server Manager',
      accent_color: payload.accent_color || DEFAULT_ACCENT,
      default_accent: payload.default_accent || DEFAULT_ACCENT,
      accent_custom: !!payload.accent_custom,
      slots: payload.slots || {},
    }
    form.value.brand_title = branding.value.title
    form.value.header_logo_only = payload.header_logo_only === true
    form.value.accent_color = branding.value.accent_color
    form.value.login_message = payload.login_message || ''
    applyBranding(payload)
  }

  function normalizeAccentInput(value) {
    let text = String(value || '').trim()
    if (!text) return DEFAULT_ACCENT
    if (!text.startsWith('#')) text = `#${text}`
    return text.toLowerCase()
  }

  async function saveLoginMessage() {
    saving.value = true
    error.value = ''
    notice.value = ''
    try {
      const res = await apiRequest('/api/branding', {
        method: 'PATCH',
        body: JSON.stringify({ login_message: form.value.login_message || '' }),
      })
      const data = await readJson(res)
      if (!res.ok) {
        error.value = apiError(data, t('Could not save login message.'))
        return
      }
      applyBrandingPayload(data)
      notice.value = form.value.login_message.trim() ? t('Login message saved.') : t('Login message cleared.')
    } catch (err) {
      error.value = err.message || t('Could not save login message.')
    } finally {
      saving.value = false
    }
  }

  async function saveBrandTitle() {
    saving.value = true
    error.value = ''
    notice.value = ''
    try {
      const res = await apiRequest('/api/branding', {
        method: 'PATCH',
        body: JSON.stringify({
          title: form.value.brand_title,
          header_logo_only: form.value.header_logo_only,
        }),
      })
      const data = await readJson(res)
      if (!res.ok) {
        error.value = apiError(data, t('Could not save title.'))
        return
      }
      applyBrandingPayload(data)
      notice.value = t('Brand title saved.')
    } catch (err) {
      error.value = err.message || t('Could not save title.')
    } finally {
      saving.value = false
    }
  }

  async function saveAccentColor(next) {
    const raw = String(next != null ? next : form.value.accent_color || '').trim()
    const reset = !raw || raw.toLowerCase() === 'default'
    let accent = DEFAULT_ACCENT
    if (!reset) {
      accent = normalizeAccentInput(raw)
      if (!/^#[0-9a-f]{6}$/.test(accent)) {
        error.value = t('Accent must be a hex color like #f97316.')
        return
      }
    }
    form.value.accent_color = accent
    saving.value = true
    error.value = ''
    notice.value = ''
    try {
      const res = await apiRequest('/api/branding', {
        method: 'PATCH',
        body: JSON.stringify({ accent_color: reset ? 'default' : accent }),
      })
      const data = await readJson(res)
      if (!res.ok) {
        error.value = apiError(data, t('Could not save accent color.'))
        return
      }
      applyBrandingPayload(data)
      notice.value = reset ? t('Accent color reset to default.') : t('Accent color saved.')
    } catch (err) {
      error.value = err.message || t('Could not save accent color.')
    } finally {
      saving.value = false
    }
  }

  function resetAccentColor() {
    return saveAccentColor('default')
  }

  async function uploadBrandSlot(slot, event) {
    const file = event?.target?.files?.[0]
    if (!file) return
    brandUploading.value = slot
    error.value = ''
    notice.value = ''
    try {
      // The favicon is also the iPhone home-screen and installed-app icon: store it as a sharp 512 px PNG.
      const body = slot === 'favicon' ? await squareIconPng(file).catch(() => file) : file
      const res = await apiRequest(`/api/branding/${slot}`, {
        method: 'PUT',
        headers: { 'Content-Type': body.type || 'application/octet-stream' },
        body,
      })
      const data = await readJson(res)
      if (!res.ok) {
        error.value = apiError(data, t('Could not upload image.'))
        return
      }
      applyBrandingPayload(data)
      notice.value = t('{image} updated.', { image: t(branding.value.slots?.[slot]?.label || 'Image') })
    } catch (err) {
      error.value = err.message || t('Could not upload image.')
    } finally {
      brandUploading.value = ''
      if (event?.target) event.target.value = ''
    }
  }

  async function resetBrandSlot(slot) {
    brandUploading.value = slot
    error.value = ''
    notice.value = ''
    try {
      const res = await apiRequest(`/api/branding/${slot}`, { method: 'DELETE' })
      const data = await readJson(res)
      if (!res.ok) {
        error.value = apiError(data, t('Could not reset image.'))
        return
      }
      applyBrandingPayload(data)
      notice.value = t('{image} reset to default.', { image: t(data.slots?.[slot]?.label || 'Image') })
    } catch (err) {
      error.value = err.message || t('Could not reset image.')
    } finally {
      brandUploading.value = ''
    }
  }

  return {
    branding,
    brandUploading,
    themePreference,
    wallpaperPreference,
    wallpaperImage,
    wallpaperBusy,
    themeBusy,
    themesExpanded,
    activeTheme,
    customArt,
    chooseTheme,
    chooseWallpaper,
    applyTheme,
    onWallpaperFileChange,
    removeWallpaperImage,
    applyBrandingPayload,
    saveLoginMessage,
    saveBrandTitle,
    saveAccentColor,
    resetAccentColor,
    uploadBrandSlot,
    resetBrandSlot,
  }
}
