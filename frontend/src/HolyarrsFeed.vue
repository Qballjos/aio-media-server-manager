<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { apiJson } from './api.js'
import HomePoster from './HomePoster.vue'
import { regionLocale } from './regionLocale.js'

// Three Home widgets that show what HolyArrs knows, drawn the way HolyArrs draws it (own tokens, art with a dark scrim).
const props = defineProps({
  kind: { type: String, required: true }, // 'new' | 'soon' | 'asks'
  feed: { type: Object, required: true },
  url: { type: String, required: true },
  // HolyArrs's own feed (its later pages come from /api/homepage/holyarrs/*); Sonarr, Radarr and Seerr pass false.
  holy: { type: Boolean, default: false },
  // Requests the admin still has to decide on; those in the list get a review button.
  pending: { type: Array, default: () => [] },
})
const emit = defineEmits(['open', 'review'])
const { t } = useI18n()

const link = (href) => props.url.replace(/\/$/, '') + (href || '')
// Later pages come from the feed's own endpoint: HolyArrs's or Sonarr/Radarr/Seerr's.
const canPage = computed(() => !!props.feed.links || props.holy)
const pageUrl = (kind, n) => (props.holy ? `/api/homepage/holyarrs/${kind}?page=${n}` : `/api/homepage/arrs/${kind}?page=${n}`)
/** A title that is in the library opens in the media server, anything else in HolyArrs. */
const open = (event, item, fallback = item.href) => {
  if (item.play_url) return emit('open', event, item.play_url, item.play_app)
  // Sonarr, Radarr and Seerr give the page of the title themselves.
  if (item.open_url) return emit('open', event, item.open_url, item.open_app)
  emit('open', event, link(fallback), 'holyarrs')
}
const target = (item, fallback = item.href) => item.play_url || item.open_url || link(fallback)
/** Artwork that failed to load is dropped, so the card shows its title instead. */
const broken = ref(new Set())
const usable = (url) => !!url && !broken.value.has(url)
const failed = (url) => (broken.value = new Set(broken.value).add(url))
/** The feed from Sonarr, Radarr and Seerr names where its header links go; HolyArrs's own feed does not. */
const head = (kind, path) => {
  const own = props.feed.links?.[kind]
  return own ? { href: own.url, app: own.app } : { href: link(path), app: 'holyarrs' }
}
/** The first episode or release that has not come out yet, with a picture. */
// Later weeks load as the list scrolls (Sonarr and Radarr only).
const extraSoon = ref([])
const soonList = ref(null)
const soonAll = computed(() => {
  const seen = new Set()
  return [...props.feed.soon, ...extraSoon.value].filter((item) => {
    const key = `${item.kind}|${item.name}|${item.date}`
    return !seen.has(key) && seen.add(key)
  })
})
let soonPage = props.holy ? 1 : 0
let soonLoading = false
let soonDone = false
async function moreSoon() {
  const el = soonList.value
  if (!canPage.value || soonLoading || soonDone || (el && el.scrollHeight - el.scrollTop - el.clientHeight > el.clientHeight)) return
  soonLoading = true
  try {
    const { res, data } = await apiJson(pageUrl('soon', soonPage + 1))
    if (res.ok) {
      soonPage += 1
      extraSoon.value = [...extraSoon.value, ...(data.items || [])]
      soonDone = !!data.done
      // A list that still ends inside the screen asks for the next weeks.
      nextTick(moreSoon)
    }
  } catch (_) {
    /* tried again on the next scroll */
  } finally {
    soonLoading = false
  }
}
// Caps the coming-up list at whole rows (day headers and episodes count), so no row is cut in half at the bottom.
let soonObserver = null
function fitSoonRows() {
  const el = soonList.value
  if (!el) return
  el.style.maxHeight = ''
  const rows = el.querySelectorAll('.hf-day > h4, .hf-ep')
  if (!rows.length) return
  const top = el.getBoundingClientRect().top
  let cap = 0
  for (const row of rows) {
    const bottom = row.getBoundingClientRect().bottom - top + el.scrollTop
    if (bottom <= el.clientHeight + 0.5) cap = Math.max(cap, bottom)
  }
  if (cap > 0) el.style.maxHeight = `${cap}px`
}
watch(soonList, (el) => {
  soonObserver?.disconnect()
  soonObserver = null
  if (el && typeof ResizeObserver !== 'undefined') {
    soonObserver = new ResizeObserver(() => fitSoonRows())
    soonObserver.observe(el)
  }
  nextTick(() => {
    moreSoon()
    fitSoonRows()
  })
})
watch(() => soonAll.value.length, () => nextTick(fitSoonRows))
const next = computed(() => props.feed.soon.find((item) => item.image && whenOf(item) >= new Date(Date.now() - 3600000)) || null)
const heading = computed(() => (props.feed.links ? t('Just added') : t('New in HolyArrs')))
// The banner steps through the newest titles; the rail holds all of them, newest first (the banner ones included).
const BANNER = 5
const SLIDE_MS = 7000
const slides = computed(() => props.feed.new.slice(0, BANNER))
// The rail loads further pages of imports as it scrolls (Sonarr and Radarr only; HolyArrs's feed is one page).
const extra = ref([])
const rail = ref(null)
const others = computed(() => {
  const seen = new Set()
  return [...props.feed.new, ...extra.value].filter((item) => !seen.has(item.name) && seen.add(item.name))
})
let page = 1
let loading = false
let exhausted = false
async function more() {
  const el = rail.value
  if (!canPage.value || loading || exhausted || (el && el.scrollWidth - el.scrollLeft - el.clientWidth > el.clientWidth)) return
  loading = true
  try {
    const { res, data } = await apiJson(pageUrl('new', page + 1))
    if (res.ok) {
      page += 1
      extra.value = [...extra.value, ...(data.items || [])]
      exhausted = !!data.done || page >= 500
      // A rail that still ends inside the screen asks for the next page.
      nextTick(more)
    }
  } catch (_) {
    /* tried again on the next scroll */
  } finally {
    loading = false
  }
}
watch(rail, () => nextTick(more))

// The requests list loads further pages the same way, downwards.
const extraAsks = ref([])
const list = ref(null)
let askObserver = null
// Caps the list at a whole number of rows, so no request is cut in half at the bottom.
function fitWholeRows() {
  const el = list.value
  if (!el) return
  el.style.maxHeight = ''
  const items = [...el.querySelectorAll('.hf-ask')]
  if (!items.length) return
  // Grid rows are found from the items' tops, so the cap ends at the bottom of a whole row of any column count.
  const top = el.getBoundingClientRect().top
  let cap = 0
  for (const item of items) {
    const bottom = item.getBoundingClientRect().bottom - top + el.scrollTop
    if (bottom <= el.clientHeight + 0.5) cap = Math.max(cap, bottom)
  }
  if (cap > 0) el.style.maxHeight = `${cap}px`
}
watch(list, (el) => {
  askObserver?.disconnect()
  askObserver = null
  if (el && typeof ResizeObserver !== 'undefined') {
    askObserver = new ResizeObserver(fitWholeRows)
    askObserver.observe(el)
  }
  nextTick(fitWholeRows)
})
onUnmounted(() => {
  clearInterval(timer)
  askObserver?.disconnect()
})
const asks = computed(() => {
  const seen = new Set()
  return [...props.feed.asks, ...extraAsks.value].filter((ask) => {
    const key = `${ask.kind}-${ask.tmdb_id || ask.id}`
    return !seen.has(key) && seen.add(key)
  })
})
let askPage = 1
let askLoading = false
let askDone = false
async function moreAsks() {
  const el = list.value
  if (!canPage.value || askLoading || askDone || (el && el.scrollHeight - el.scrollTop - el.clientHeight > el.clientHeight)) return
  askLoading = true
  try {
    const { res, data } = await apiJson(pageUrl('asks', askPage + 1))
    if (res.ok) {
      askPage += 1
      extraAsks.value = [...extraAsks.value, ...(data.items || [])]
      askDone = !!data.done || askPage >= 500
      nextTick(moreAsks)
    }
  } catch (_) {
    /* tried again on the next scroll */
  } finally {
    askLoading = false
  }
}
watch(list, () => nextTick(moreAsks))
watch(() => asks.value.length, () => nextTick(fitWholeRows))
const current = ref(0)
// A slide loads its picture when it is first shown, so the banner costs one image instead of five.
const seen = ref(new Set([0]))
watch(current, (n) => (seen.value = new Set(seen.value).add(n)))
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
  for (const item of soonAll.value) {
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
  // Sonarr's and Radarr's busy days show their first few releases; the rest opens with a tap.
  for (const group of groups) {
    const cap = props.feed.links && !opened.value.has(group.key) ? PER_DAY : Infinity
    group.more = Math.max(0, group.items.length - cap)
    group.items = group.items.slice(0, cap)
  }
  return groups
})
const PER_DAY = 3
const opened = ref(new Set())
function toggleDay(key) {
  const next = new Set(opened.value)
  next.has(key) ? next.delete(key) : next.add(key)
  opened.value = next
}

const STEPS = { asked: 0, approved: 1, unreleased: 1, available: 3 }
const STATE_LABEL = {
  asked: 'Waiting for approval',
  approved: 'Approved',
  unreleased: 'Waiting for release',
  available: 'Ready to watch',
}
function askState(ask) {
  if (ask.state === 'approved' && ask.progress != null) return t('Downloading')
  return t(STATE_LABEL[ask.state] || ask.state_label)
}
const reviewOf = (ask) => (ask.state === 'asked' ? props.pending.find((item) => item.requestId === ask.id) : null)
// A small thumbnail shows one letter, never the whole title.
const initial = (name) => (name || '').trim().charAt(0).toUpperCase()
const percent = (ask) => (ask.progress == null ? '' : `${Math.round(ask.progress * 100)}%`)
const releaseOn = (ask) =>
  ask.release ? new Date(`${ask.release}T00:00:00`).toLocaleDateString(regionLocale(), { year: 'numeric', month: 'short', day: 'numeric' }) : ''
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
        <h3>{{ heading }}</h3>
        <a v-if="head('new', '/library').href" :href="head('new', '/library').href" target="_blank" rel="noopener noreferrer" @click="emit('open', $event, head('new', '/library').href, head('new', '/library').app)">{{ $t('Library') }}</a>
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
          :href="target(item)"
          :tabindex="idx === current ? 0 : -1"
          :aria-hidden="idx === current ? null : 'true'"
          target="_blank"
          rel="noopener noreferrer"
          @click="open($event, item)"
        >
          <img
            v-if="usable(item.backdrop) && seen.has(idx)"
            class="hf-art-img"
            :src="item.backdrop"
            alt=""
            loading="lazy"
            @error="failed(item.backdrop)"
          />
          <span class="hf-hero-copy">
            <!-- The wide title logo only ever sits over the backdrop; without one the title is text. -->
            <img
              v-if="usable(item.logo) && usable(item.backdrop)"
              class="hf-logo"
              :src="item.logo"
              :alt="item.name"
              loading="lazy"
              @error="failed(item.logo)"
            />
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
      <div v-if="others.length" ref="rail" class="hf-rail" tabindex="0" role="group" :aria-label="heading" @scroll.passive="more">
        <a
          v-for="item in others"
          :key="item.href + item.name"
          class="hf-tile"
          :href="target(item)"
          target="_blank"
          rel="noopener noreferrer"
          @click="open($event, item)"
        >
          <span class="hf-art hf-poster">
            <HomePoster v-if="item.poster" :src="item.poster" :title="item.name" class="hf-art-img" />
            <span v-else class="hf-art-title">{{ item.name }}</span>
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
        <a v-if="head('soon', '/calendar').href" :href="head('soon', '/calendar').href" target="_blank" rel="noopener noreferrer" @click="emit('open', $event, head('soon', '/calendar').href, head('soon', '/calendar').app)">{{ $t('Calendar') }}</a>
      </header>
      <div ref="soonList" class="hf-body hf-soon-body" @scroll.passive="moreSoon">
      <section v-for="day in days" :key="day.key" class="hf-day">
        <h4 :class="{ 'hf-today': day.today }">{{ day.label }}</h4>
        <a
          v-for="(item, idx) in day.items"
          :key="idx"
          class="hf-ep"
          :href="target(item)"
          target="_blank"
          rel="noopener noreferrer"
          @click="open($event, item)"
        >
          <span class="hf-art hf-still">
            <img v-if="usable(item.image)" class="hf-art-img" :src="item.image" alt="" loading="lazy" @error="failed(item.image)" />
            <HomePoster v-else-if="item.poster" :src="item.poster" :title="item.name" class="hf-art-img" />
            <span v-else class="hf-art-title">{{ item.name }}</span>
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
        <button v-if="day.more" type="button" class="hf-more" :aria-expanded="false" @click="toggleDay(day.key)">
          {{ $t('+ {count} more', { count: day.more }) }}
        </button>
        <button v-else-if="feed.links && opened.has(day.key)" type="button" class="hf-more" :aria-expanded="true" @click="toggleDay(day.key)">
          {{ $t('Show less') }}
        </button>
      </section>
      </div>
    </template>

    <!-- Downloading -->
    <template v-else-if="kind === 'busy'">
      <header class="home-rail-head hf-head">
        <h3>{{ $t('Downloading') }}</h3>
      </header>
      <div class="hf-body">
        <a v-for="item in feed.queue" :key="item.name + item.kind" class="hf-ask" :href="item.open_url" target="_blank" rel="noopener noreferrer" @click="open($event, item)">
          <span class="hf-art hf-ask-poster">
            <HomePoster v-if="item.poster" :src="item.poster" :title="item.name" class="hf-art-img" />
            <span v-else class="hf-art-title">{{ item.name }}</span>
          </span>
          <span class="hf-ask-copy">
            <b>{{ item.name }}</b>
            <small>{{ item.problem || item.eta || $t('Downloading') }}</small>
            <span class="hf-steps" aria-hidden="true">
              <i class="done"></i><i :class="item.problem ? '' : item.progress >= 1 ? 'done' : 'on'"></i><i></i>
            </span>
          </span>
          <span v-if="item.problem" class="hf-pill hf-pill-red">{{ $t('Needs attention') }}</span>
          <span v-else-if="item.progress != null" class="hf-pill hf-pill-blue">{{ Math.round(item.progress * 100) }}%</span>
        </a>
      </div>
    </template>

    <!-- A third of the screen: the next episode and three numbers -->
    <template v-else-if="kind === 'brief'">
      <header class="home-rail-head hf-head">
        <h3>{{ $t('Overview') }}</h3>
      </header>
      <div class="hf-body">
        <a v-if="next" class="hf-art hf-brief-art" :href="target(next)" target="_blank" rel="noopener noreferrer" @click="open($event, next)">
          <img v-if="usable(next.image)" class="hf-art-img" :src="next.image" alt="" loading="lazy" @error="failed(next.image)" />
          <span class="hf-hero-copy">
            <strong class="hf-logo-text hf-brief-name">{{ next.name }}</strong>
            <span class="hf-line">{{ dayLabel(whenOf(next)) }}<template v-if="next.timed"> · {{ whenOf(next).toLocaleTimeString(regionLocale(), { hour: '2-digit', minute: '2-digit' }) }}</template></span>
          </span>
        </a>
        <dl class="hf-lines">
          <div v-if="feed.counts?.imported"><dt>{{ $t('Imported today') }}</dt><dd>{{ feed.counts.imported }}</dd></div>
          <div v-if="feed.counts?.upcoming"><dt>{{ $t('Coming up') }}</dt><dd>{{ feed.counts.upcoming }}</dd></div>
          <div v-if="feed.counts?.running"><dt>{{ $t('Requests in progress') }}</dt><dd>{{ feed.counts.running }}</dd></div>
          <div v-if="feed.waiting"><dt>{{ $t('Waiting for you') }}</dt><dd class="hf-need">{{ feed.waiting }}</dd></div>
        </dl>
      </div>
    </template>

    <!-- Requests -->
    <template v-else>
      <header class="home-rail-head hf-head">
        <h3 class="hf-say">{{ headline }}</h3>
        <a v-if="head('asks', '/requests').href" :href="head('asks', '/requests').href" target="_blank" rel="noopener noreferrer" @click="emit('open', $event, head('asks', '/requests').href, head('asks', '/requests').app)">{{ $t('Open requests') }}</a>
      </header>
      <div ref="list" class="hf-body" @scroll.passive="moreAsks">
      <a
        v-for="ask in asks"
        :key="ask.id"
        class="hf-ask"
        :href="target(ask, '/requests')"
        target="_blank"
        rel="noopener noreferrer"
        @click="open($event, ask, '/requests')"
      >
        <span class="hf-art hf-ask-poster">
          <HomePoster v-if="ask.poster" :src="ask.poster" :title="initial(ask.name)" class="hf-art-img" />
          <span v-else class="hf-art-title">{{ initial(ask.name) }}</span>
        </span>
        <span class="hf-ask-copy">
          <b>{{ ask.name }}</b>
          <small>{{ askState(ask) }}<template v-if="ask.asked_by && ask.state === 'asked'"> · {{ ask.asked_by }}</template></small>
          <span class="hf-steps" aria-hidden="true">
            <i v-for="n in 3" :key="n" :class="{ done: steps(ask) >= n, on: steps(ask) > n - 1 && steps(ask) < n }"></i>
          </span>
        </span>
        <button v-if="reviewOf(ask)" type="button" class="ui-btn ui-btn-ghost" :aria-label="$t('Review request') + ' · ' + ask.name" @click.prevent.stop="emit('review', reviewOf(ask))">
          {{ $t('Review request') }}
        </button>
        <span v-else-if="percent(ask)" class="hf-pill hf-pill-blue">{{ percent(ask) }}</span>
        <span v-else-if="ask.state === 'available'" class="hf-pill hf-pill-green">{{ $t('Ready') }}</span>
        <span v-else-if="ask.state === 'unreleased' && releaseOn(ask)" class="hf-pill">{{ $t('Out {date}', { date: releaseOn(ask) }) }}</span>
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
  font-size: var(--text-title);
  line-height: 1.1;
  letter-spacing: -0.02em;
}
.hf-line {
  font-size: var(--text-body);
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
  font-size: var(--text-body);
  font-weight: 700;
}
.hf-tile small,
.hf-ep small,
.hf-ask small {
  color: var(--muted);
  font-size: var(--text-kicker);
}
/* Stands in for artwork that is missing or failed: the title, on the art's own dark background. */
.hf-art-title {
  position: absolute;
  inset: 0;
  z-index: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0.5rem;
  overflow: hidden;
  overflow-wrap: anywhere;
  font-size: var(--text-kicker);
  font-weight: 700;
  line-height: 1.25;
  text-align: center;
}
.hf-ask-poster .hf-art-title {
  padding: 2px;
  font-size: 0.5rem;
}

/* Coming up */
.hf-more {
  align-self: flex-start;
  margin: 2px 0 0;
  padding: 6px 12px;
  border: 0;
  border-radius: 999px;
  background: var(--s3);
  color: var(--muted);
  font: inherit;
  font-size: var(--text-kicker);
  font-weight: 600;
  cursor: pointer;
}
.hf-more:hover {
  color: var(--text);
}
.hf-more:focus-visible {
  outline: 2px solid var(--color-primary);
  outline-offset: 2px;
}
.hf-day h4 {
  margin: 4px 0 6px;
  font-size: var(--text-kicker);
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
  font-size: var(--text-body);
  font-weight: 700;
}
.hf-ep-copy small {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: var(--text-kicker);
}
.hf-ep-time {
  text-align: right;
}
.hf-ep-time b {
  font-size: var(--text-kicker);
  font-weight: 600;
}

/* Coming up: the list snaps on whole rows and hides its bar, as the request list does. */
.hf-soon-body {
  scroll-snap-type: y mandatory;
  scrollbar-width: none;
}
.hf-soon-body::-webkit-scrollbar {
  display: none;
}
.hf-soon-body .hf-day > h4,
.hf-soon-body .hf-ep {
  scroll-snap-align: start;
}

/* Requests: tiles in a grid, so a wide card never stretches one request across the screen. */
.hf-asks .hf-body,
.hf-busy .hf-body {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
  align-content: start;
  gap: 10px 14px;
}
/* The request list scrolls inside its card with no visible bar, and snaps so it stops on whole rows. */
.hf-asks .hf-body {
  scroll-snap-type: y mandatory;
  scrollbar-width: none;
}
.hf-asks .hf-body::-webkit-scrollbar {
  display: none;
}
.hf-asks .hf-ask {
  scroll-snap-align: start;
}
.hf-ask-copy small {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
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
  font-size: var(--text-kicker);
  font-weight: 600;
}
.hf-pill-blue {
  background: color-mix(in srgb, var(--dl) 18%, transparent);
  color: var(--dl);
}
.hf-pill-red {
  background: color-mix(in srgb, var(--color-danger-fg, #d93a30) 18%, transparent);
  color: var(--color-danger-fg, #d93a30);
}
.hf-brief-art {
  flex: none;
  height: 150px;
}
.hf-brief-name {
  font-size: var(--text-strong);
}
.hf-lines {
  display: grid;
  gap: 8px;
  margin: 0;
  font-size: var(--text-body);
}
.hf-lines div {
  display: flex;
  justify-content: space-between;
  gap: 10px;
}
.hf-lines dt {
  color: var(--muted);
}
.hf-lines dd {
  margin: 0;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.hf-lines dd.hf-need {
  color: var(--accent-text);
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

