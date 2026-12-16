<script setup>
import { inject, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import AppearancePreview from './AppearancePreview.vue'
import StylePicker from './StylePicker.vue'
import { uiStyle } from '../uiStyle.js'
import LanguageSelect from '../LanguageSelect.vue'
import { THEME_OPTIONS } from '../theme.js'
import { wallpaperCss } from '../background.js'
import { GLASS_DEFAULTS, GLASS_RANGES, applyGlass, glass } from '../glass.js'
import { THEMES } from '../themes.js'
import { DISPLAY_SIZES, displaySize, setDisplaySize } from '../displaySize.js'
import { saveGlassToProfile, saveStyleToProfile } from '../visualsProfile.js'
import { ACCENT_PRESETS } from '../branding.js'

const { t } = useI18n()
const { form, saving, error, visuals } = inject('settings')
const {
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
  saveBrandTitle,
  saveAccentColor,
  resetAccentColor,
  uploadBrandSlot,
  resetBrandSlot,
} = visuals
const wallpaperFileInput = ref(null)
/** The card art: the night version with a diagonal slice of the day version; the dots are accent, night panel, day panel, warning. */
function themeArt(theme, tone) {
  return { background: wallpaperCss(theme.wallpaper, tone === 'day' ? 'light' : 'dark') }
}
function themeDots(theme) {
  return [theme.accent, '#121628', '#ffffff', '#f59e0b']
}

// Sliders: transparency is shown the way people think of it (more = clearer), stored as alpha.
const GLASS_SLIDERS = [
  {
    key: 'alpha',
    label: 'Transparency',
    hint: 'How much of the wallpaper shows through the glass controls.',
    min: 1 - GLASS_RANGES.alpha[1],
    max: 1 - GLASS_RANGES.alpha[0],
    step: 0.01,
    get: () => 1 - glass.value.alpha,
    set: (v) => ({ alpha: 1 - v }),
    fmt: (v) => `${Math.round(v * 100)}%`,
  },
  {
    key: 'blur',
    label: 'Blur',
    hint: 'How soft the wallpaper is behind the glass.',
    min: GLASS_RANGES.blur[0],
    max: GLASS_RANGES.blur[1],
    step: 1,
    get: () => glass.value.blur,
    set: (v) => ({ blur: v }),
    fmt: (v) => `${Math.round(v)} px`,
  },
  {
    key: 'depth',
    label: 'Depth',
    hint: 'Parallax and shadow strength; 0 keeps the wallpaper still.',
    min: GLASS_RANGES.depth[0],
    max: GLASS_RANGES.depth[1],
    step: 0.05,
    get: () => glass.value.depth,
    set: (v) => ({ depth: v }),
    fmt: (v) => `${Number(v).toFixed(2)}×`,
  },
  {
    key: 'wallpaperBlur',
    label: 'Wallpaper blur',
    hint: 'How much a photo wallpaper is softened; 0 shows it sharp. Drawn wallpapers stay crisp.',
    min: GLASS_RANGES.wallpaperBlur[0],
    max: GLASS_RANGES.wallpaperBlur[1],
    step: 1,
    get: () => glass.value.wallpaperBlur,
    set: (v) => ({ wallpaperBlur: v }),
    fmt: (v) => `${Math.round(v)} px`,
  },
]
function chooseStyle(style) {
  saveStyleToProfile(style).catch(() => {
    error.value = t('Could not save visual preferences.')
  })
}

let glassTimer = 0
function tuneGlass(row, value) {
  chooseGlass(row.set(Number(value)))
}
function chooseGlass(values) {
  applyGlass(values)
  clearTimeout(glassTimer)
  // The browser applies and remembers the values at once; the profile write is best-effort.
  glassTimer = setTimeout(
    () =>
      saveGlassToProfile(glass.value).catch(() => {
        error.value = t('Could not save visual preferences.')
      }),
    500,
  )
}
function resetGlass() {
  clearTimeout(glassTimer)
  saveGlassToProfile(GLASS_DEFAULTS).catch(() => {})
}
</script>

<template>
  <StylePicker @change="chooseStyle" />
  <AppearancePreview v-if="uiStyle !== 'cinema'" @select-glass="chooseGlass" />
  <div v-if="uiStyle !== 'cinema'" class="glass-card settings-card">
    <div class="settings-card-head">
      <span class="accent-badge">{{ $t('THEME') }}</span>
      <h3>{{ $t('Color mode') }}</h3>
      <p>
        {{
          $t(
            'Dark, light, or follow the system preference. Saved on your profile for every browser on this appliance.',
          )
        }}
      </p>
    </div>
    <div class="theme-picker" role="group" :aria-label="$t('Color theme')">
      <button
        v-for="item in THEME_OPTIONS"
        :key="item[0]"
        type="button"
        class="theme-option"
        :class="{ 'is-active': themePreference === item[0] }"
        :aria-pressed="themePreference === item[0]"
        @click="chooseTheme(item[0])"
      >
        {{ $t(item[1]) }}
      </button>
    </div>
  </div>
  <div class="glass-card settings-card">
    <div class="settings-card-head">
      <span class="accent-badge">{{ $t('LANGUAGE') }}</span>
      <h3>{{ $t('Language') }}</h3>
      <p>
        {{
          $t(
            'Choose French, German, English or Dutch. Saved on your profile for every browser on this appliance.',
          )
        }}
      </p>
    </div>
    <LanguageSelect persist />
  </div>
  <div v-if="uiStyle !== 'cinema'" class="glass-card settings-card">
    <div class="settings-card-head">
      <span class="accent-badge">{{ $t('THEMES') }}</span>
      <h3>{{ $t('Themes') }}</h3>
      <p>
        {{
          $t(
            'A wallpaper, day or night, an accent colour and the glass tuning in one go — or make your own: upload an image and set the accent below. Everything can be fine-tuned afterwards.',
          )
        }}
      </p>
    </div>
    <div
      class="theme-gallery"
      :class="{ 'is-expanded': themesExpanded }"
      role="group"
      :aria-label="$t('Themes')"
    >
      <button
        v-for="theme in THEMES"
        :key="theme.id"
        type="button"
        class="theme-card"
        :class="{ 'is-active': activeTheme === theme.id }"
        :aria-pressed="activeTheme === theme.id"
        :disabled="!!themeBusy"
        @click="applyTheme(theme)"
      >
        <span class="theme-card-art" :style="themeArt(theme, 'night')">
          <span class="theme-card-day" :style="themeArt(theme, 'day')"></span>
          <span class="theme-card-dots" aria-hidden="true">
            <span v-for="(dot, idx) in themeDots(theme)" :key="idx" :style="{ background: dot }"></span>
          </span>
        </span>
        <span class="theme-card-name">{{ themeBusy === theme.id ? $t('Applying…') : theme.name }}</span>
      </button>
      <div class="theme-card theme-card-custom" :class="{ 'is-active': wallpaperPreference === 'personal' }">
        <button
          type="button"
          class="theme-card-art"
          :style="customArt"
          :disabled="!!themeBusy || wallpaperBusy"
          :aria-pressed="wallpaperPreference === 'personal'"
          :aria-label="wallpaperImage ? $t('Use your own image') : $t('Upload your own image')"
          @click="wallpaperImage ? chooseWallpaper('personal') : wallpaperFileInput?.click()"
        >
          <span v-if="!wallpaperImage" class="theme-card-empty">{{
            wallpaperBusy ? $t('Saving…') : $t('+ Upload an image')
          }}</span>
          <span v-else class="theme-card-dots" aria-hidden="true">
            <span
              v-for="(dot, idx) in [form.accent_color, '#121628', '#ffffff', '#f59e0b']"
              :key="idx"
              :style="{ background: dot }"
            ></span>
          </span>
        </button>
        <span class="theme-card-name">{{ $t('Your own') }}</span>
        <input
          ref="wallpaperFileInput"
          type="file"
          accept="image/jpeg,image/png,image/webp,image/gif"
          :disabled="wallpaperBusy"
          hidden
          @change="onWallpaperFileChange"
        />
        <span v-if="wallpaperImage" class="theme-card-actions">
          <button
            type="button"
            class="ui-btn ui-btn-ghost"
            :disabled="wallpaperBusy"
            @click="wallpaperFileInput?.click()"
          >
            {{ wallpaperBusy ? $t('Saving…') : $t('Replace') }}
          </button>
          <button
            type="button"
            class="ui-btn ui-btn-ghost"
            :disabled="wallpaperBusy"
            @click="removeWallpaperImage"
          >
            {{ $t('Remove') }}
          </button>
        </span>
      </div>
    </div>
    <button
      type="button"
      class="ui-btn ui-btn-ghost theme-gallery-more"
      :aria-expanded="themesExpanded"
      @click="themesExpanded = !themesExpanded"
    >
      {{ themesExpanded ? $t('Show fewer themes') : $t('Show all {count} themes', { count: THEMES.length }) }}
    </button>
  </div>
  <div class="glass-card settings-card">
    <div class="settings-card-head">
      <h3>{{ $t('Display size') }}</h3>
      <p>{{ $t('Adjust text and spacing. Applies immediately and is saved only in this browser.') }}</p>
    </div>
    <div class="theme-picker" role="group" :aria-label="$t('Display size')">
      <button
        v-for="item in DISPLAY_SIZES"
        :key="item.value"
        type="button"
        class="theme-option"
        :class="{ 'is-active': displaySize === item.value }"
        :aria-pressed="displaySize === item.value"
        @click="setDisplaySize(item.value)"
      >
        {{ $t(item.label) }} · {{ Math.round(item.scale * 100) }}%
      </button>
    </div>
    <div class="display-size-actions">
      <button
        type="button"
        class="ui-btn ui-btn-ghost"
        :disabled="displaySize === 'standard'"
        @click="setDisplaySize('standard')"
      >
        {{ $t('Reset') }}
      </button>
    </div>
  </div>
  <div v-if="uiStyle !== 'cinema'" class="glass-card settings-card">
    <div class="settings-card-head">
      <span class="accent-badge">{{ $t('GLASS') }}</span>
      <h3>{{ $t('Background and transparency') }}</h3>
      <p>
        {{
          $t(
            'How clear, how soft and how deep the panels feel. Changes show as you drag and are saved on your profile.',
          )
        }}
      </p>
    </div>
    <details>
      <summary>{{ $t('Advanced') }}</summary>
      <div class="glass-sliders">
        <label v-for="row in GLASS_SLIDERS" :key="row.key" class="glass-slider">
          <span class="glass-slider-head">
            <span>{{ $t(row.label) }}</span>
            <output class="font-mono">{{ row.fmt(row.get()) }}</output>
          </span>
          <input
            type="range"
            :min="row.min"
            :max="row.max"
            :step="row.step"
            :value="row.get()"
            @input="tuneGlass(row, $event.target.value)"
          />
          <span class="glass-slider-hint">{{ $t(row.hint) }}</span>
        </label>
      </div>
      <div class="wallpaper-personal-actions">
        <button type="button" class="ui-btn ui-btn-ghost" @click="resetGlass">
          {{ $t('Reset to defaults') }}
        </button>
      </div>
      <div class="theme-accent">
        <div class="theme-accent-copy">
          <strong>{{ $t('Accent colour') }}</strong>
          <span>{{ $t('Used for links and keyboard focus.') }}</span>
        </div>
        <div class="accent-presets" role="group" :aria-label="$t('Accent presets')">
          <button
            v-for="item in ACCENT_PRESETS"
            :key="item[0]"
            type="button"
            class="accent-preset"
            :class="{ 'is-active': form.accent_color === item[0] }"
            :style="{ '--preset': item[0] }"
            :aria-pressed="form.accent_color === item[0]"
            :title="$t(item[1])"
            :aria-label="$t(item[1])"
            @click="saveAccentColor(item[0])"
          ></button>
        </div>
        <div class="accent-picker">
          <label class="accent-swatch-input" :title="$t('Pick a color')">
            <input v-model="form.accent_color" type="color" @change="saveAccentColor(form.accent_color)" />
          </label>
          <label class="ui-field accent-hex-field"
            >Hex
            <input
              v-model="form.accent_color"
              class="ui-input font-mono"
              maxlength="7"
              placeholder="#0a6cff"
              @change="saveAccentColor(form.accent_color)"
            />
          </label>
          <button
            type="button"
            class="ui-btn ui-btn-primary"
            :disabled="saving"
            @click="saveAccentColor(form.accent_color)"
          >
            {{ saving ? $t('Saving…') : $t('Save accent') }}
          </button>
          <button
            v-if="branding.accent_custom"
            type="button"
            class="ui-btn ui-btn-ghost"
            :disabled="saving"
            @click="resetAccentColor"
          >
            {{ $t('Reset') }}
          </button>
        </div>
      </div>
    </details>
  </div>
  <div class="glass-card settings-card">
    <div class="settings-card-head">
      <span class="accent-badge">{{ $t('BRANDING') }}</span>
      <h3>{{ $t('Brand name and icons') }}</h3>
      <p>
        {{
          $t(
            'Rename the header title and replace the header icon, login logo, and favicon. Images are stored on this appliance.',
          )
        }}
      </p>
    </div>
    <form class="form-stack" @submit.prevent="saveBrandTitle">
      <label class="ui-field"
        >{{ $t('Header title') }}
        <input
          v-model="form.brand_title"
          class="ui-input"
          maxlength="64"
          required
          placeholder="AIO Media Server Manager"
        />
      </label>
      <div class="ui-switch-row">
        <div class="ui-switch-copy">
          <strong id="header-logo-only-label">{{ $t('Show only the header logo') }}</strong>
          <span id="header-logo-only-help">{{ $t('Uses the image uploaded under Logo.') }}</span>
        </div>
        <button
          type="button"
          class="ui-switch"
          role="switch"
          aria-labelledby="header-logo-only-label"
          aria-describedby="header-logo-only-help"
          :aria-checked="form.header_logo_only"
          @click="form.header_logo_only = !form.header_logo_only"
        >
          <span class="ui-switch-thumb"></span>
        </button>
      </div>
      <button type="submit" class="ui-btn ui-btn-primary" :disabled="saving">
        {{ saving ? $t('Saving…') : $t('Save header') }}
      </button>
    </form>
    <div class="brand-asset-list">
      <div v-for="(slot, key) in branding.slots" :key="key" class="brand-asset-row brand-style-asset">
        <h4 class="brand-style-title">{{ $t(slot.label) }}</h4>
        <img
          :src="slot.url"
          :alt="$t(slot.label)"
          class="brand-asset-preview"
          :class="{ 'is-logo': key === 'logo' }"
        />
        <div class="brand-asset-copy">
          <span>{{ $t(slot.help) }}</span>
          <span class="brand-asset-size">{{ $t('Required / recommended:') }} {{ $t(slot.recommended) }}</span>
          <span class="share-idle">{{
            slot.custom ? $t('Custom image in use.') : $t('Built-in placeholder — upload to replace.')
          }}</span>
        </div>
        <div class="brand-asset-actions">
          <label class="ui-btn ui-btn-ghost brand-upload-btn">
            {{ brandUploading === key ? $t('Uploading…') : $t('Upload') }}
            <input
              type="file"
              accept="image/png,image/jpeg,image/webp,image/gif,image/x-icon,.ico"
              :disabled="brandUploading === key"
              @change="uploadBrandSlot(key, $event)"
            />
          </label>
          <button
            v-if="slot.custom"
            type="button"
            class="ui-btn ui-btn-ghost"
            :disabled="brandUploading === key"
            @click="resetBrandSlot(key)"
          >
            {{ $t('Reset') }}
          </button>
        </div>
      </div>
      <p v-if="!Object.keys(branding.slots || {}).length" class="share-idle">
        {{ $t('Loading branding options…') }}
      </p>
    </div>
  </div>
</template>

<style scoped src="../settingsPanel.css"></style>
<style scoped src="./settingsForms.css"></style>
