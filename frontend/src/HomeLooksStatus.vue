<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { t } from './i18n/index.js'
import { regionLocale } from './regionLocale.js'
import { formatBytes } from './format.js'
import { cleanReleaseTitle } from './releaseTitle.js'

const props = defineProps({
  look: { type: String, required: true },
  items: { type: Array, default: () => [] },
  data: { type: Object, default: null },
})
const emit = defineEmits(['open'])

const ICON = {
  down: 'M12 4v11M7 10l5 5 5-5M5 20h14',
  pause: 'M9 6v12M15 6v12',
  problem: 'M6 6l12 12M18 6L6 18',
  play: 'M8 5.5v13l10-6.5z',
  search: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM16 16l4 4',
}

const fmtBytes = formatBytes
const pct = (value) => Math.max(0, Math.min(100, Math.round(Number(value) || 0)))
/** The title a person reads for a download: the release group and quality tags are left out. */
const titleOf = (item) => cleanReleaseTitle(item.title)
/** Background style for artwork from the server. Quotes and line breaks are stripped so the url() stays intact. */
const art = (src) => (src ? { backgroundImage: `url("${String(src).replace(/["\\\r\n]/g, '')}")` } : {})
const bps = (item) => Math.max(0, Number(item.raw?.speed_bps) || 0)

function dlState(item) {
  if (item.raw?.paused) return { icon: 'pause', text: t('Paused'), cls: '' }
  if (item.state === 'problem') return { icon: 'problem', text: t('Needs a look'), cls: 'is-problem' }
  return { icon: 'down', text: t('Downloading'), cls: '' }
}

function playState(item) {
  if (item.state === 'paused' || item.raw?.paused) return { icon: 'pause', text: t('Paused'), cls: '' }
  return { icon: 'play', text: t('Playing now'), cls: 'is-ok' }
}

function watchText(item) {
  const user = item.raw?.user
  const device = item.raw?.device
  if (user && device) return t('Watched by {user} on {device}', { user, device })
  if (user) return t('Watched by {user}', { user })
  return t('On {device}', { device })
}

const rows = computed(() => props.items)

// Posters: the fewest columns that keep one whole card (poster and its title, bar and speed) inside the body's height,
// so no card is cut at the bottom. More rows scroll in whole steps.
const body = ref(null)
const posterFit = reactive({ cols: 0, tileW: 0 })
function fitPosters() {
  const el = body.value
  if (!el || rows.value.length <= 3) {
    posterFit.cols = 0
    return
  }
  const list = el.querySelector('.lk-posters')
  if (!list) return
  const rootPx = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16
  const gap = parseFloat(getComputedStyle(list).columnGap) || 0.7 * rootPx
  const W = el.clientWidth
  const H = el.clientHeight
  const caption = (el.querySelector('.lk-dl-text')?.offsetHeight || 4.6 * rootPx) + 0.4 * rootPx
  for (let c = 1; c <= rows.value.length; c += 1) {
    const tw = (W - gap * (c - 1)) / c
    if (tw * 1.5 + caption + 8 <= H || c === rows.value.length) {
      posterFit.cols = c
      posterFit.tileW = Math.max(0, tw)
      break
    }
  }
  nextTick(capRows)
}
// Only whole rows of posters show: the list is capped at the rows that fit and scrolls among them in steps.
function capRows() {
  const el = body.value
  const list = el?.querySelector('.lk-posters')
  if (!list) return
  list.style.maxHeight = ''
  const row = list.querySelector('li')
  if (!posterFit.cols || !row || rows.value.length <= 3) return
  const gap = parseFloat(getComputedStyle(list).rowGap) || 0
  const step = row.offsetHeight + gap
  const fitRows = Math.max(1, Math.floor((el.clientHeight + gap) / step))
  list.style.maxHeight = `${fitRows * step - gap}px`
  list.style.overflowY = 'auto'
  list.style.scrollbarWidth = 'none'
  list.style.scrollSnapType = 'y mandatory'
}
const posterStyle = computed(() =>
  posterFit.cols && rows.value.length > 3
    ? { gridTemplateColumns: `repeat(${posterFit.cols}, ${posterFit.tileW}px)`, justifyContent: 'center' }
    : {},
)
let bodyObserver = null
onMounted(() => {
  if (typeof ResizeObserver !== 'undefined' && body.value) {
    bodyObserver = new ResizeObserver(() => fitPosters())
    bodyObserver.observe(body.value)
  }
  nextTick(fitPosters)
})
onBeforeUnmount(() => bodyObserver?.disconnect())
watch(
  () => rows.value.length,
  () => nextTick(fitPosters),
)
const current = computed(() => rows.value[0] || null)
const activeCount = computed(() => rows.value.filter((item) => !item.raw?.paused).length)
const speedTotal = computed(() => rows.value.reduce((sum, item) => sum + bps(item), 0))
const speedMax = computed(() => Math.max(1, ...rows.value.map(bps)))

const sys = computed(() => props.data)
const attention = computed(() => sys.value?.attention ?? [])

const stripText = computed(() => {
  const problems = attention.value.filter((item) => item.level === 'problem').length
  if (problems) return t('{n} need a look', { n: problems })
  if (attention.value.length) return t('{n} to check', { n: attention.value.length })
  return t('All good · nothing needs a look')
})

const heading = computed(() => {
  switch (props.look) {
    case 'dlPosters':
    case 'dlList':
      return t('Downloads')
    case 'dlSpeed':
      return t('Download speed')
    case 'sysStrip':
      return t('Status')
    case 'playBackdrop':
    case 'playList':
      return t('Now playing')
    default:
      return ''
  }
})

const dateText = computed(() => new Date().toLocaleDateString(regionLocale(), { weekday: 'long', day: 'numeric', month: 'long' }))
const greetingText = computed(() => {
  const hour = new Date().getHours()
  if (hour < 12) return t('Good morning')
  if (hour < 18) return t('Good afternoon')
  return t('Good evening')
})
</script>

<template>
  <article class="home-card glass-card home-look" :class="`look-${look}`" :data-look="look">
    <header v-if="heading" class="lk-head">
      <h3 class="lk-title">{{ heading }}</h3>
    </header>

    <div ref="body" class="lk-body" tabindex="0" role="region" :aria-label="heading || $t('Widget content')">
      <!-- Downloads as posters or as a list -->
      <template v-if="look === 'dlPosters'">
        <ul v-if="rows.length" class="lk-posters" :class="{ 'is-few': rows.length <= 3 }" :style="posterStyle">
          <li v-for="item in rows" :key="item.key">
            <button type="button" class="lk-item lk-poster" @click="emit('open', item, $event)">
              <span class="lk-art" :style="art(item.poster)">
                <span v-if="!item.poster" class="lk-art-title" aria-hidden="true">{{ titleOf(item) }}</span>
              </span>
              <span class="lk-dl-text">
                <span class="lk-dl-title" :title="item.title">{{ titleOf(item) }}</span>
                <span class="lk-state" :class="dlState(item).cls">
                  <svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path :d="ICON[dlState(item).icon]" /></svg>
                  {{ dlState(item).text }}
                </span>
                <span v-if="item.progress != null" class="lk-bar" role="progressbar" :aria-valuenow="pct(item.progress)" aria-valuemin="0" aria-valuemax="100" :aria-label="$t('Progress')">
                  <b :style="{ width: pct(item.progress) + '%' }"></b>
                </span>
                <span class="lk-meta">
                  <template v-if="item.progress != null">{{ $t('{percent}%', { percent: pct(item.progress) }) }}</template>
                  <template v-if="item.line"> · {{ $t('ETA {time}', { time: item.line }) }}</template>
                  <template v-if="bps(item) > 0 && !item.raw?.paused"> · {{ $t('{speed}/s', { speed: fmtBytes(bps(item)) }) }}</template>
                </span>
              </span>
            </button>
          </li>
        </ul>
        <p v-else class="lk-muted">{{ $t('Nothing downloading right now.') }}</p>
      </template>

      <!-- Download speed: one total, the active count, and a bar per download -->
      <template v-else-if="look === 'dlSpeed'">
        <p class="lk-meta">{{ $t('{count} active', { count: activeCount }) }}</p>
        <p class="lk-speed-big">
          <span>{{ fmtBytes(speedTotal) }}</span>
          <span class="lk-unit">{{ $t('per second') }}</span>
        </p>
        <ul v-if="rows.length" class="lk-list lk-speed-list">
          <li v-for="item in rows" :key="item.key" class="lk-speed-row">
            <span class="lk-speed-name">{{ item.title }}</span>
            <span class="lk-bar"><b :style="{ width: (bps(item) / speedMax) * 100 + '%' }"></b></span>
            <span class="lk-meta">{{ item.raw?.paused ? $t('Paused') : $t('{speed}/s', { speed: fmtBytes(bps(item)) }) }}</span>
          </li>
        </ul>
        <p v-else class="lk-muted">{{ $t('Nothing downloading right now.') }}</p>
      </template>

      <!-- Now playing over the backdrop of the first stream -->
      <template v-else-if="look === 'playBackdrop'">
        <div v-if="current" class="lk-stage">
          <button
            type="button"
            class="lk-item lk-backdrop"
            :class="{ 'has-art': !!(current.backdrop || current.poster) }"
            :style="art(current.backdrop || current.poster)"
            @click="emit('open', current, $event)"
          >
            <span class="lk-shade" aria-hidden="true"></span>
            <span class="lk-now">
              <span v-if="current.poster" class="lk-art lk-now-poster" :style="art(current.poster)"></span>
              <span class="lk-now-text">
                <span class="lk-state" :class="playState(current).cls">
                  <svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path :d="ICON[playState(current).icon]" /></svg>
                  {{ playState(current).text }}
                </span>
                <strong class="lk-now-title">{{ current.title }}</strong>
                <span v-if="current.line" class="lk-meta">{{ current.line }}</span>
                <span v-if="current.raw?.user || current.raw?.device" class="lk-meta">{{ watchText(current) }}</span>
                <span v-if="current.progress != null" class="lk-bar" role="progressbar" :aria-valuenow="pct(current.progress)" aria-valuemin="0" aria-valuemax="100" :aria-label="$t('Progress')">
                  <b :style="{ width: pct(current.progress) + '%' }"></b>
                </span>
                <span v-if="current.raw?.minutes_left != null" class="lk-meta">{{ $t('{min} min left', { min: current.raw.minutes_left }) }}</span>
              </span>
            </span>
          </button>
          <span v-if="rows.length > 1" class="lk-more">{{ $t('+{n} more', { n: rows.length - 1 }) }}</span>
        </div>
        <p v-else class="lk-muted">{{ $t('Nothing is playing.') }}</p>
      </template>

      <!-- One line: whether anything needs the user -->
      <template v-else-if="look === 'sysStrip'">
        <p v-if="!sys" class="lk-muted">{{ $t('Reading the server…') }}</p>
        <div v-else class="lk-strip" :class="{ 'is-attn': attention.length > 0 }">
          <span class="lk-dot" aria-hidden="true"></span>
          <span class="lk-strip-text">{{ stripText }}</span>
        </div>
      </template>

      <!-- Preview only -->
      <template v-else-if="look === 'greeting'">
        <div class="lk-greet">
          <span class="lk-meta">{{ dateText }}</span>
          <strong class="lk-greet-hi">{{ greetingText }}</strong>
          <span class="lk-muted lk-hide-short">{{ $t('Two downloads finished overnight, and nothing needs you today.') }}</span>
        </div>
      </template>

      <template v-else-if="look === 'search'">
        <div class="lk-search">
          <span class="lk-field">
            <svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path :d="ICON.search" /></svg>
            <span>{{ $t('Search your apps') }}</span>
          </span>
          <span class="lk-chips lk-hide-short">
            <span class="lk-chip">{{ $t('Movies') }}</span>
            <span class="lk-chip">{{ $t('Series') }}</span>
            <span class="lk-chip">{{ $t('Requests') }}</span>
          </span>
        </div>
      </template>

      <template v-else-if="look === 'launcher'">
        <ul class="lk-doors">
          <li class="lk-door"><strong>{{ $t('Requests') }}</strong><small class="lk-meta">{{ $t('Ask for a title') }}</small></li>
          <li class="lk-door"><strong>{{ $t('Calendar') }}</strong><small class="lk-meta">{{ $t('What is coming') }}</small></li>
          <li class="lk-door"><strong>{{ $t('Discover') }}</strong><small class="lk-meta">{{ $t('Find something new') }}</small></li>
          <li class="lk-door"><strong>{{ $t('Downloads') }}</strong><small class="lk-meta">{{ $t('What is moving') }}</small></li>
        </ul>
      </template>
    </div>
  </article>
</template>

<style scoped>
.home-look {
  min-width: 0;
  min-height: 0;
}
.lk-head {
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  min-width: 0;
}
.lk-title {
  margin: 0;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--text-heading);
}
.lk-body {
  flex: 1 1 auto;
  min-height: 0;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 0.6rem;
  overflow: auto;
  overscroll-behavior: contain;
  border-radius: var(--radius-tile);
}
.home-look :focus-visible {
  outline: 2px solid var(--color-primary);
  outline-offset: 2px;
}

.lk-muted {
  margin: 0;
  color: var(--text-muted);
  font-size: var(--text-body);
}
.lk-meta {
  min-width: 0;
  color: var(--text-muted);
  font-size: var(--text-kicker);
  line-height: 1.3;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.lk-state {
  display: inline-flex;
  align-items: center;
  gap: 0.3rem;
  min-width: 0;
  font-size: var(--text-kicker);
  font-weight: 700;
  color: var(--text-main);
  white-space: nowrap;
}
.lk-state.is-problem {
  color: var(--color-danger-fg);
}
.lk-state.is-warn {
  color: var(--color-warning-fg);
}
.lk-state.is-ok {
  color: var(--color-success-fg);
}
.ic {
  width: 1rem;
  height: 1rem;
  flex: none;
  fill: none;
  stroke: currentColor;
  stroke-width: 2;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.lk-bar {
  display: block;
  height: 0.4rem;
  flex: none;
  border-radius: 999px;
  background: color-mix(in srgb, var(--text-main) 14%, transparent);
  overflow: hidden;
}
.lk-bar > b {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: var(--color-primary);
}
@media (prefers-reduced-motion: no-preference) {
  .lk-bar > b {
    transition: width 240ms cubic-bezier(0.2, 0.75, 0.25, 1);
  }
}

/* Buttons used as cards and rows: reset to plain content, keep the keyboard focus ring. */
.lk-item {
  appearance: none;
  margin: 0;
  padding: 0;
  border: 0;
  background: none;
  color: inherit;
  font: inherit;
  text-align: start;
  cursor: pointer;
  min-width: 0;
  width: 100%;
  display: flex;
}
.lk-art {
  position: relative;
  flex: none;
  display: grid;
  place-items: center;
  background-size: cover;
  background-position: center;
  background-color: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  border-radius: 12px;
  color: var(--text-muted);
  font-weight: 700;
  overflow: hidden;
}
.lk-dl-text {
  display: flex;
  flex-direction: column;
  gap: 0.3rem;
  min-width: 0;
  flex: 1 1 auto;
}
.lk-dl-title {
  font-size: var(--text-body);
  font-weight: 700;
  color: var(--text-heading);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  min-width: 0;
}

/* Posters: a grid of cards with the bar and ETA underneath. */
.lk-posters {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(6.5rem, 100%), 1fr));
  gap: 0.7rem;
}
.lk-poster {
  flex-direction: column;
  gap: 0.4rem;
}
.lk-posters > li {
  scroll-snap-align: start;
}
.lk-poster .lk-art {
  width: 100%;
  aspect-ratio: 2 / 3;
  font-size: var(--text-title);
}
.lk-poster .lk-dl-text {
  width: 100%;
}
.lk-poster .lk-dl-title {
  white-space: normal;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  line-height: 1.2;
}
/* Without artwork the card shows the cleaned title in its own frame. */
.lk-art-title {
  width: 100%;
  padding: 0.6rem;
  overflow: hidden;
  overflow-wrap: anywhere;
  color: var(--text-heading);
  font-size: var(--text-body);
  font-weight: 700;
  line-height: 1.25;
  text-align: center;
  display: -webkit-box;
  -webkit-line-clamp: 6;
  -webkit-box-orient: vertical;
}
/* One to three downloads: each one is a row with a large cover and room for the speed and ETA, centred vertically. */
.lk-posters.is-few {
  grid-template-columns: minmax(0, 1fr);
  gap: 0.9rem;
  margin: auto 0;
}
.lk-posters.is-few .lk-poster {
  flex-direction: row;
  align-items: center;
  gap: 1rem;
}
.lk-posters.is-few .lk-poster .lk-art {
  width: 6rem;
  height: auto;
  aspect-ratio: 2 / 3;
}
.lk-posters.is-few .lk-art-title {
  font-size: var(--text-ui);
}
.lk-posters.is-few .lk-dl-title {
  font-size: var(--text-strong);
}

/* Rows: one download or stream per line. */
.lk-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 0.5rem;
}
.lk-dl {
  flex-direction: row;
  align-items: center;
  gap: 0.7rem;
  padding: 0.55rem 0.7rem;
  border-radius: var(--radius-tile);
  background: color-mix(in srgb, var(--text-main) 7%, transparent);
}
.lk-dl .lk-art {
  width: 3rem;
  height: 4.5rem;
  font-size: var(--text-body);
}
.lk-thumb {
  width: 5.5rem;
  height: 3.1rem;
}
.lk-item:hover .lk-dl-title {
  text-decoration: underline;
}

/* Speed */
.lk-speed-big {
  margin: 0;
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 0.4rem;
  font-size: clamp(2rem, min(16cqw, 26cqh), 4.5rem);
  font-weight: 800;
  line-height: 1;
  letter-spacing: -0.03em;
  color: var(--text-heading);
}
.lk-unit {
  font-size: var(--text-ui);
  font-weight: 700;
  letter-spacing: 0;
  color: var(--text-muted);
}
.lk-speed-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(3rem, 40%) auto;
  align-items: center;
  gap: 0.6rem;
}
.lk-speed-name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: var(--text-body);
  font-weight: 600;
}

/* Backdrop */
.lk-stage {
  position: relative;
  flex: 1 1 auto;
  min-height: 9rem;
  border-radius: var(--radius-tile);
  overflow: hidden;
  background: color-mix(in srgb, var(--text-main) 7%, transparent);
}
.lk-backdrop {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  align-items: flex-end;
  background-size: cover;
  background-position: center;
  color: var(--text-main);
  border-radius: inherit;
}
.lk-backdrop.has-art {
  color: #fff;
  text-shadow: 0 1px 6px rgb(0 0 0 / 0.65);
}
.lk-shade {
  position: absolute;
  inset: 0;
  background: linear-gradient(0deg, rgb(0 0 0 / 0.82), rgb(0 0 0 / 0.05) 65%);
}
.lk-backdrop:not(.has-art) .lk-shade {
  display: none;
}
.lk-now {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: flex-end;
  gap: 0.75rem;
  width: 100%;
  min-width: 0;
  padding: 0.9rem;
}
.lk-now-poster {
  flex: 0 0 auto;
  box-sizing: border-box;
  width: 22%;
  min-width: 3.5rem;
  max-width: 7rem;
  height: auto;
  aspect-ratio: 2 / 3;
  align-self: flex-end;
  border-radius: 10px;
}
.lk-now-text {
  display: flex;
  flex-direction: column;
  gap: 0.3rem;
  min-width: 0;
  flex: 1 1 auto;
}
.lk-now-title {
  font-size: clamp(1rem, min(4.5cqw, 9cqh), 1.6rem);
  line-height: 1.15;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  min-width: 0;
}
.lk-more {
  position: absolute;
  top: 0.6rem;
  right: 0.6rem;
  z-index: 2;
  padding: 0.1rem 0.55rem;
  border-radius: 999px;
  background: rgb(0 0 0 / 0.6);
  color: #fff;
  font-size: var(--text-kicker);
  font-weight: 700;
}

/* Status strip */
.lk-strip {
  flex: 1 1 auto;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 0.7rem;
  font-size: var(--text-ui);
  font-weight: 700;
  color: var(--text-heading);
}
.lk-strip-text {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.lk-dot {
  flex: none;
  width: 0.8rem;
  height: 0.8rem;
  border-radius: 50%;
  background: var(--color-success);
  box-shadow: 0 0 0 0.3rem var(--color-success-bg);
}
/* A diamond, not a dot, when something needs a look: the shape carries the cue too. */
.lk-strip.is-attn .lk-dot {
  border-radius: 2px;
  transform: rotate(45deg);
  background: var(--color-warning);
  box-shadow: 0 0 0 0.3rem var(--color-warning-bg);
}

/* Preview-only looks */
.lk-greet {
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 0.35rem;
  min-width: 0;
}
.lk-greet-hi {
  font-size: clamp(1.4rem, min(9cqw, 16cqh), 2.6rem);
  font-weight: 800;
  line-height: 1.05;
  color: var(--text-heading);
}
.lk-search {
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 0.7rem;
  min-width: 0;
}
.lk-field {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  min-height: 2.75rem;
  padding: 0 1rem;
  border-radius: 999px;
  border: 1px solid var(--border-subtle);
  background: color-mix(in srgb, var(--text-main) 8%, transparent);
  color: var(--text-muted);
  font-size: var(--text-ui);
  min-width: 0;
}
.lk-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 0.4rem;
}
.lk-chip {
  padding: 0.3rem 0.7rem;
  border-radius: 999px;
  background: color-mix(in srgb, var(--text-main) 8%, transparent);
  font-size: var(--text-kicker);
  color: var(--text-muted);
}
.lk-doors {
  list-style: none;
  margin: 0;
  padding: 0;
  flex: 1 1 auto;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  grid-auto-rows: minmax(0, 1fr);
  gap: 0.5rem;
}
.lk-door {
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 0.2rem;
  min-width: 0;
  padding: 0.7rem;
  border-radius: var(--radius-tile);
  background: color-mix(in srgb, var(--text-main) 7%, transparent);
  font-size: var(--text-body);
  color: var(--text-heading);
}

/* Container queries: the card is sized by its grid cell, so adapt to the cell, not the window. */
@container (max-width: 360px) {
  .lk-dl .lk-art {
    width: 2.6rem;
    height: 3.9rem;
  }
  .lk-doors {
    grid-template-columns: minmax(0, 1fr);
  }
  .lk-speed-row {
    grid-template-columns: minmax(0, 1fr) auto;
  }
  .lk-speed-row .lk-bar {
    grid-column: 1 / -1;
    grid-row: 2;
  }
}
@container (max-height: 200px) {
  .lk-hide-short {
    display: none;
  }
}
@container (max-width: 240px) {
}
</style>
