<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import HomePoster from './HomePoster.vue'
import { regionLocale } from './regionLocale.js'

// Three Home widgets that show what HolyArrs knows, drawn the way HolyArrs draws it (own tokens, art with a dark scrim).
const props = defineProps({
  kind: { type: String, required: true }, // 'new' | 'soon' | 'asks'
  feed: { type: Object, required: true },
  url: { type: String, required: true },
})
const emit = defineEmits(['open'])
const { t } = useI18n()

const link = (href) => props.url.replace(/\/$/, '') + (href || '')
/** A title that is in the library opens in the media server, anything else in HolyArrs. */
const open = (event, item, fallback = item.href) =>
  item.play_url ? emit('open', event, item.play_url, item.play_app) : emit('open', event, link(fallback), 'holyarrs')
// The banner steps through the newest titles; the rail holds the rest.
const BANNER = 5
const SLIDE_MS = 7000
const slides = computed(() => props.feed.new.slice(0, BANNER))
const others = computed(() => props.feed.new.slice(BANNER))
const current = ref(0)
const paused = ref(false)
let timer = null
const still = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
function step() {
  if (!paused.value && slides.value.length > 1 && !document.hidden) current.value = (current.value + 1) % slides.value.length
}
watch(slides, (list) => {
  if (current.value >= list.length) current.value = 0
})
onMounted(() => {
  if (props.kind === 'new' && !still()) timer = setInterval(step, SLIDE_MS)
})
onUnmounted(() => clearInterval(timer))

const DAY = 86400000
const dayKey = (d) => d.getFullYear() * 1000 + Math.floor((d - new Date(d.getFullYear(), 0, 0)) / DAY)

/** A timed episode lands on the viewer's day; one without a time stays on the day it airs. */
function whenOf(item) {
  if (item.timed) return new Date(item.date)
  const [y, m, d] = (item.air_day || item.date.slice(0, 10)).split('-').map(Number)
  return new Date(y, m - 1, d)
}

function dayLabel(date) {
  const now = new Date()
  const diff = Math.round((new Date(date.getFullYear(), date.getMonth(), date.getDate()) - new Date(now.getFullYear(), now.getMonth(), now.getDate())) / DAY)
  if (diff === 0) return t('Today')
  if (diff === 1) return t('Tomorrow')
  return date.toLocaleDateString(regionLocale(), { weekday: 'long', day: 'numeric', month: 'long' })
}

const KINDS = { cinema: 'In cinemas', digital: 'Digital release', physical: 'Disc release', album: 'Album' }

function detail(item) {
  if (item.kind === 'episode') {
    const code = `S${item.season}E${item.episode}`
    return item.episode_name ? `${code} · ${item.episode_name}` : code
  }
  return t(KINDS[item.kind] || item.kind)
}

const days = computed(() => {
  const groups = []
  for (const item of props.feed.soon) {
    const date = whenOf(item)
    const key = dayKey(date)
    let group = groups[groups.length - 1]
    if (!group || group.key !== key) {
      group = { key, label: dayLabel(date), today: dayLabel(date) === t('Today'), items: [] }
      groups.push(group)
    }
    group.items.push({
      ...item,
      time: item.timed ? date.toLocaleTimeString(regionLocale(), { hour: '2-digit', minute: '2-digit' }) : '',
    })
  }
  return groups
})

const STEPS = { asked: 0, approved: 1, available: 3 }
const STATE_LABEL = {
  asked: 'Waiting for approval',
  approved: 'Approved',
  available: 'Ready to watch',
}
function askState(ask) {
  if (ask.state === 'approved' && ask.progress != null) return t('Downloading')
  return t(STATE_LABEL[ask.state] || ask.state_label)
}
const percent = (ask) => (ask.progress == null ? '' : `${Math.round(ask.progress * 100)}%`)
const steps = (ask) => (ask.state === 'approved' && ask.progress != null ? 1.5 : (STEPS[ask.state] ?? 0))
const headline = computed(() =>
  props.feed.waiting
    ? t('{count} requests are waiting for you', { count: props.feed.waiting })
    : t('Your requests'),
)
</script>

<template>
  <article class="home-card glass-card hf" :class="`hf-${kind}`">
    <!-- New -->
    <template v-if="kind === 'new'">
      <header class="home-rail-head hf-head">
        <h3>{{ $t('New in HolyArrs') }}</h3>
        <a :href="link('/library')" target="_blank" rel="noopener noreferrer" @click="emit('open', $event, link('/library'))">{{ $t('Library') }}</a>
      </header>
      <div class="hf-body">
      <div
        v-if="slides.length"
        class="hf-hero"
        @pointerenter="paused = true"
        @pointerleave="paused = false"
        @focusin="paused = true"
        @focusout="paused = false"
      >
        <a
          v-for="(item, idx) in slides"
          :key="item.href + item.name"
          class="hf-slide hf-art"
          :class="{ 'hf-slide-on': idx === current }"
          :href="item.play_url || link(item.href)"
          :tabindex="idx === current ? 0 : -1"
          :aria-hidden="idx === current ? null : 'true'"
          target="_blank"
          rel="noopener noreferrer"
          @click="open($event, item)"
        >
          <img v-if="item.backdrop" class="hf-art-img" :src="item.backdrop" alt="" loading="lazy" />
          <span class="hf-hero-copy">
            <img v-if="item.logo" class="hf-logo" :src="item.logo" :alt="item.name" loading="lazy" />
            <strong v-else class="hf-logo-text">{{ item.name }}</strong>
            <span v-if="item.line" class="hf-line">{{ item.line }}</span>
          </span>
        </a>
        <span v-if="slides.length > 1" class="hf-dots">
          <button
            v-for="(item, idx) in slides"
            :key="idx"
            type="button"
            class="hf-dot"
            :class="{ 'hf-dot-on': idx === current }"
            :aria-label="item.name"
            :aria-current="idx === current ? 'true' : null"
            @click="current = idx"
          ></button>
        </span>
      </div>
      <div v-if="others.length" class="hf-rail" tabindex="0" role="group" :aria-label="$t('New in HolyArrs')">
        <a
          v-for="item in others"
          :key="item.href + item.name"
          class="hf-tile"
          :href="item.play_url || link(item.href)"
          target="_blank"
          rel="noopener noreferrer"
          @click="open($event, item)"
        >
          <span class="hf-art hf-poster">
            <HomePoster v-if="item.poster" :src="item.poster" class="hf-art-img" />
            <span v-else class="hf-fallback">{{ item.name.slice(0, 1) }}</span>
          </span>
          <b>{{ item.name }}</b>
          <small v-if="item.line">{{ item.line }}</small>
        </a>
      </div>
      </div>
    </template>

    <!-- Coming up -->
    <template v-else-if="kind === 'soon'">
      <header class="home-rail-head hf-head">
        <h3>{{ $t('Coming up') }}</h3>
        <a :href="link('/calendar')" target="_blank" rel="noopener noreferrer" @click="emit('open', $event, link('/calendar'))">{{ $t('Calendar') }}</a>
      </header>
      <div class="hf-body">
      <section v-for="day in days" :key="day.key" class="hf-day">
        <h4 :class="{ 'hf-today': day.today }">{{ day.label }}</h4>
        <a
          v-for="(item, idx) in day.items"
          :key="idx"
          class="hf-ep"
          :href="item.play_url || link(item.href)"
          target="_blank"
          rel="noopener noreferrer"
          @click="open($event, item)"
        >
          <span class="hf-art hf-still">
            <img v-if="item.image" class="hf-art-img" :src="item.image" alt="" loading="lazy" />
            <HomePoster v-else-if="item.poster" :src="item.poster" class="hf-art-img" />
          </span>
          <span class="hf-ep-copy">
            <b>{{ item.name }}</b>
            <small>{{ detail(item) }}</small>
          </span>
          <span v-if="item.time || item.network" class="hf-ep-time">
            <b v-if="item.time">{{ item.time }}</b>
            <small v-if="item.network">{{ item.network }}</small>
          </span>
        </a>
      </section>
      </div>
    </template>

    <!-- Requests -->
    <template v-else>
      <header class="home-rail-head hf-head">
        <h3 class="hf-say">{{ headline }}</h3>
        <a :href="link('/requests')" target="_blank" rel="noopener noreferrer" @click="emit('open', $event, link('/requests'))">{{ $t('Open requests') }}</a>
      </header>
      <div class="hf-body">
      <a
        v-for="ask in feed.asks"
        :key="ask.id"
        class="hf-ask"
        :href="ask.play_url || link('/requests')"
        target="_blank"
        rel="noopener noreferrer"
        @click="open($event, ask, '/requests')"
      >
        <span class="hf-art hf-ask-poster">
          <HomePoster v-if="ask.poster" :src="ask.poster" class="hf-art-img" />
        </span>
        <span class="hf-ask-copy">
          <b>{{ ask.name }}</b>
          <small>{{ askState(ask) }}<template v-if="ask.asked_by && ask.state === 'asked'"> · {{ ask.asked_by }}</template></small>
          <span class="hf-steps" aria-hidden="true">
            <i v-for="n in 3" :key="n" :class="{ done: steps(ask) >= n, on: steps(ask) > n - 1 && steps(ask) < n }"></i>
          </span>
        </span>
        <span v-if="percent(ask)" class="hf-pill hf-pill-blue">{{ percent(ask) }}</span>
        <span v-else-if="ask.state === 'available'" class="hf-pill hf-pill-green">{{ $t('Ready') }}</span>
      </a>
      </div>
    </template>
  </article>
</template>

<style scoped>
/* HolyArrs's own tokens: Light by default, dark when Home is dark. */
.hf {
  --muted: var(--text-muted);
  --text: var(--text-main);
  --line: color-mix(in srgb, var(--text-main) 12%, transparent);
  --s3: color-mix(in srgb, var(--text-main) 16%, transparent);
  --accent-text: var(--color-primary);
  --have: var(--color-success-fg);
  --dl: var(--color-info-fg, var(--color-primary));
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  gap: 12px;
  height: 100%;
  overflow: hidden;
  color: var(--text);
}
/* The list scrolls inside the card, so the glass behind it always covers the whole card. */
.hf-body {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  gap: 12px;
  min-height: 0;
  overflow-y: auto;
}
.hf a,
.hf a.hf-art {
  color: inherit;
  text-decoration: none;
}
.hf-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
}
.hf-head h3 {
  margin: 0;
  font-weight: 600;
  font-size: 16px;
}
.hf-head h3.hf-say {
  font-size: 19px;
  font-weight: 700;
  letter-spacing: -0.014em;
}
.hf-head a {
  color: var(--accent-text);
  font-size: 13px;
  font-weight: 500;
  white-space: nowrap;
}
.hf a:focus-visible {
  outline: 2px solid var(--accent-text);
  outline-offset: 2px;
  border-radius: 8px;
}

/* Art: always darkened under white text, in both themes. */
.hf .hf-art,
.hf a.hf-art {
  color: #fff;
}
.hf-art {
  position: relative;
  display: block;
  overflow: hidden;
  border-radius: 12px;
  background: #2a2a2e;
  color: #fff;
}
.hf-art::after {
  content: '';
  position: absolute;
  inset: 0;
  background: linear-gradient(to top, rgb(0 0 0 / 86%), rgb(0 0 0 / 40%) 50%, rgb(0 0 0 / 0%));
  pointer-events: none;
}
.hf-art-img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.hf-hero {
  position: relative;
  flex: 1 1 96px;
  min-height: 96px;
}
.hf-slide {
  position: absolute;
  inset: 0;
  opacity: 0;
  pointer-events: none;
  transition: opacity 0.5s ease;
}
.hf-slide-on {
  opacity: 1;
  pointer-events: auto;
}
.hf-dots {
  position: absolute;
  top: 10px;
  right: 12px;
  z-index: 2;
  display: flex;
  gap: 6px;
}
.hf-dot {
  width: 8px;
  height: 8px;
  padding: 0;
  border: 0;
  border-radius: 50%;
  background: rgb(255 255 255 / 45%);
  cursor: pointer;
}
.hf-dot-on {
  background: #fff;
}
.hf-dot:focus-visible {
  outline: 2px solid #fff;
  outline-offset: 2px;
}
@media (prefers-reduced-motion: reduce) {
  .hf-slide {
    transition: none;
  }
}
.hf-hero-copy {
  position: absolute;
  inset: auto 14px 12px;
  z-index: 1;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.hf-logo {
  max-width: 60%;
  max-height: 44px;
  object-fit: contain;
  object-position: left bottom;
}
.hf-logo-text {
  font-size: 24px;
  line-height: 1.1;
  letter-spacing: -0.02em;
}
.hf-line {
  font-size: 14px;
  color: rgb(255 255 255 / 90%);
}
.hf-rail {
  display: grid;
  grid-auto-flow: column;
  grid-auto-columns: 84px;
  gap: 10px;
  overflow-x: auto;
  scroll-snap-type: x mandatory;
  padding-bottom: 4px;
}
.hf-tile {
  display: flex;
  flex-direction: column;
  min-width: 0;
  scroll-snap-align: start;
}
.hf-poster {
  aspect-ratio: 2 / 3;
}
.hf-tile b,
.hf-tile small {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.hf-tile b {
  margin-top: 6px;
  font-size: 13px;
  font-weight: 600;
}
.hf-tile small,
.hf-ep small,
.hf-ask small {
  color: var(--muted);
  font-size: 12px;
}
.hf-fallback {
  position: absolute;
  inset: 0;
  z-index: 1;
  display: grid;
  place-items: center;
  font-size: 28px;
  font-weight: 700;
}

/* Coming up */
.hf-day h4 {
  margin: 4px 0 6px;
  font-size: 13px;
  font-weight: 600;
  color: var(--muted);
}
.hf-day h4.hf-today {
  color: var(--accent-text);
}
.hf-ep {
  display: grid;
  grid-template-columns: 88px 1fr auto;
  align-items: center;
  gap: 12px;
  padding: 5px 0;
}
.hf-still {
  aspect-ratio: 16 / 9;
  border-radius: 8px;
}
.hf-ep-copy,
.hf-ep-time,
.hf-ask-copy {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.hf-ep-copy b,
.hf-ask-copy b {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 15px;
  font-weight: 600;
}
.hf-ep-copy small {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 13px;
}
.hf-ep-time {
  text-align: right;
}
.hf-ep-time b {
  font-size: 13px;
  font-weight: 600;
}

/* Requests: tiles in a grid, so a wide card never stretches one request across the screen. */
.hf-asks .hf-body {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
  align-content: start;
  gap: 10px 14px;
}
.hf-ask {
  display: grid;
  grid-template-columns: 46px minmax(0, 1fr) auto;
  align-items: center;
  gap: 12px;
  padding: 10px 12px;
  border-radius: 12px;
  background: color-mix(in srgb, var(--text-main) 7%, transparent);
}
.hf-ask-poster {
  aspect-ratio: 2 / 3;
  border-radius: 7px;
}
.hf-ask-poster::after {
  display: none;
}
.hf-steps {
  display: flex;
  gap: 4px;
  margin-top: 6px;
}
.hf-steps i {
  flex: 1;
  height: 4px;
  border-radius: 999px;
  background: var(--s3);
}
.hf-steps i.done {
  background: var(--have);
}
.hf-steps i.on {
  background: var(--dl);
}
.hf-pill {
  border-radius: 999px;
  padding: 2px 9px;
  font-size: 11px;
  font-weight: 600;
}
.hf-pill-blue {
  background: color-mix(in srgb, var(--dl) 18%, transparent);
  color: var(--dl);
}
.hf-pill-green {
  background: color-mix(in srgb, var(--have) 18%, transparent);
  color: var(--have);
}
@media (max-width: 719px) {
  .hf-ep {
    grid-template-columns: 72px 1fr auto;
  }
}
</style>

