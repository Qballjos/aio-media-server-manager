<script setup>
/**
 * Draws one Home widget look from the shared item shape (see homeLooks.js). Each look is a plain view over `items`;
 * artwork is optional and falls back to a neutral block when it is missing or fails to load.
 */
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { regionLocale } from './regionLocale.js'
import { i18n } from './i18n/index.js'

// Reading the i18n locale here makes every date re-render when the dashboard language switches.
const dateLocale = () => (void i18n.global.locale.value, regionLocale())
import { stackFit, tileGridFit } from './homeTileFit.js'

const props = defineProps({
  look: { type: String, required: true },
  items: { type: Array, default: () => [] },
  member: { type: Boolean, default: false },
})
const emit = defineEmits(['open', 'more'])
// The scrolling lists (requests and the calendar) ask for their next page near the end, and once when they do not fill.
const scroller = ref(null)
function nearEnd(el) {
  if (!el) return
  const vertical = el.scrollHeight > el.clientHeight + 1 && el.scrollWidth <= el.clientWidth + 1
  const pos = vertical ? el.scrollTop : el.scrollLeft
  const view = vertical ? el.clientHeight : el.clientWidth
  const total = vertical ? el.scrollHeight : el.scrollWidth
  if (total - (pos + view) <= view) emit('more')
}
function onScroll(event) {
  nearEnd(event.currentTarget)
}
watch(
  () => props.items,
  () => nextTick(() => nearEnd(scroller.value)),
)
onMounted(() => nextTick(() => nearEnd(scroller.value)))

// Whole tiles at rest: the tile grid and the week column are sized from the scroller's box (see homeTileFit.js).
const box = reactive({ w: 0, h: 0, fit: 0, cap: 0 })
function measure() {
  const el = scroller.value
  if (!el) return
  box.w = el.clientWidth
  box.h = el.clientHeight
  const rootPx = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16
  const col = el.querySelector('.hl-day')?.clientWidth || 0
  const headH = el.querySelector('.hl-day-head')?.offsetHeight || 0
  // A day column: head, then posters of 2:3 with a caption of 2.6rem each, and a line for the rest.
  const itemH = col * 1.5 + 2.6 * rootPx + 4
  const availH = box.h - headH - 1.6 * rootPx
  box.fit = col ? stackFit(availH, itemH, 6) : 0
  // When the height is the limit, the day columns narrow so one whole poster and its caption still fit.
  const cap = availH > 0 ? Math.max(0, (availH - 2.85 * rootPx) / 1.5) : 0
  if (Math.abs(cap - box.cap) > 0.5) {
    box.cap = cap
    nextTick(measure)
  }
}
let boxObserver = null
watch(scroller, (el) => {
  boxObserver?.disconnect()
  if (el && boxObserver) boxObserver.observe(el)
  nextTick(measure)
})
watch(
  () => [props.look, props.items],
  () => nextTick(measure),
)
onMounted(() => {
  if (typeof ResizeObserver !== 'undefined') {
    boxObserver = new ResizeObserver(() => measure())
    if (scroller.value) boxObserver.observe(scroller.value)
  }
  measure()
})
onBeforeUnmount(() => {
  boxObserver?.disconnect()
  laterObserver?.disconnect()
})
const weekStyle = computed(() => (box.cap > 0 ? { '--week-col': `${box.cap}px` } : {}))
const tilesStyle = computed(() => {
  const f = tileGridFit(box.w, box.h, { ideal: 156 })
  if (!f) return {}
  return {
    gridTemplateColumns: `repeat(${f.cols}, ${f.tileW}px)`,
    gridAutoRows: `${f.rowH}px`,
    justifyContent: 'center',
    gap: `${f.gap}px`,
  }
})
const { t: $t, locale } = useI18n()

const DAY = 24 * 60 * 60 * 1000
const list = computed(() => props.items || [])

/* ---------- artwork: lazy, and dropped once it fails ---------- */
const failed = reactive(new Set())
const art = (url) => (url && !failed.has(url) ? url : '')
const fail = (url) => failed.add(url)
const heroArt = (item) => art(item.hero) || art(item.backdrop) || art(item.banner)

/* ---------- week strip caption: "S2E7" for episodes, the kind for movies ---------- */
// The feed sends a bare release kind ("digital", "physical", "cinema") when there is no episode line; show it translated.
const KIND_LABEL = { digital: 'Digital release', physical: 'Disc release', cinema: 'In cinemas' }
const KIND_TEXT = new Set(Object.values(KIND_LABEL))
const kindText = (text) => (KIND_TEXT.has(text) || KIND_LABEL[text] ? $t(KIND_LABEL[text] || text) : text)
const dayCode = (item) => kindText(String(item.line || '').split(' · ')[0])
// Days whose posters are all showing after "N more" was pressed.
const expandedDays = reactive(new Set())
function toggleDay(key) {
  if (expandedDays.has(key)) expandedDays.delete(key)
  else expandedDays.add(key)
}
const dayShown = (day) => (expandedDays.has(day.key) ? day.items : day.items.slice(0, box.fit))

/* ---------- clicks ---------- */
function open(item, event) {
  emit('open', item, event)
}

/* ---------- dates, in the viewer's region ---------- */
function parseDate(value) {
  const text = String(value || '')
  if (!text) return null
  // A bare YYYY-MM-DD is a calendar day: read it as local midnight, not UTC.
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(text)
  const ms = m ? new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])).getTime() : Date.parse(text)
  return Number.isFinite(ms) ? new Date(ms) : null
}
const pad2 = (n) => String(n).padStart(2, '0')
/** A local calendar day as YYYY-MM-DD (month is 1-based). */
const dayKey = (d) => `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`
const fmtDay = (d) => new Intl.DateTimeFormat(dateLocale(), { weekday: 'short', day: 'numeric', month: 'short' }).format(d)
const fmtTime = (d) => new Intl.DateTimeFormat(dateLocale(), { hour: '2-digit', minute: '2-digit' }).format(d)
const fmtDayNum = (d) => new Intl.DateTimeFormat(dateLocale(), { day: 'numeric' }).format(d)
const fmtMonth = (d) => new Intl.DateTimeFormat(dateLocale(), { month: 'short' }).format(d)
const hasTime = (value) => /T\d{2}:\d{2}/.test(String(value || ''))
function weekdayName(index) {
  // 1 January 2024 was a Monday, so index 0 is Monday.
  return new Intl.DateTimeFormat(dateLocale(), { weekday: 'short' }).format(new Date(2024, 0, 1 + index))
}

/* ---------- the clock, for the countdown and the day columns ---------- */
const now = ref(Date.now())
let timer = 0
onMounted(() => {
  timer = setInterval(() => {
    now.value = Date.now()
  }, 60 * 1000)
})
onBeforeUnmount(() => clearInterval(timer))

/* ---------- requests: where each one sits ---------- */
function stage(item) {
  if (item.state === 'available') return 'ready'
  if (item.progress != null) return 'downloading'
  return 'requested'
}
function stateText(item) {
  if (item.state === 'available') return $t('Ready to watch')
  if (item.progress != null) return $t('Downloading {percent}%', { percent: Math.round(item.progress) })
  if (item.state === 'asked') return $t('Waiting for approval')
  if (item.state === 'approved') return $t('Approved')
  if (item.state === 'unreleased') return $t('Not released yet')
  return item.line || $t('Requested')
}
function stateTone(item) {
  if (item.state === 'available') return 'ok'
  if (item.progress != null) return 'info'
  if (item.state === 'asked') return 'warn'
  return 'neutral'
}
const columns = computed(() => {
  const out = { requested: [], downloading: [], ready: [] }
  for (const item of list.value) out[stage(item)].push(item)
  return [
    { id: 'requested', title: $t('Requested'), items: out.requested },
    { id: 'downloading', title: $t('Downloading'), items: out.downloading },
    { id: 'ready', title: $t('Ready'), items: out.ready },
  ]
})

/* ---------- calendar: items grouped by local day ---------- */
const dated = computed(() =>
  list.value.flatMap((item) => {
    const when = parseDate(item.date)
    return when ? [{ item, when, key: dayKey(when) }] : []
  }),
)
const dayGroups = computed(() => {
  const groups = new Map()
  for (const entry of dated.value) {
    if (!groups.has(entry.key)) groups.set(entry.key, { key: entry.key, when: entry.when, items: [] })
    groups.get(entry.key).items.push(entry)
  }
  return [...groups.values()]
})
const todayStart = computed(() => {
  const d = new Date(now.value)
  return new Date(d.getFullYear(), d.getMonth(), d.getDate())
})
const weekDays = computed(() => {
  void locale.value // the day labels follow the dashboard language
  const start = todayStart.value
  return Array.from({ length: 7 }, (_, i) => {
    const d = new Date(start.getFullYear(), start.getMonth(), start.getDate() + i)
    const key = dayKey(d)
    const found = dayGroups.value.find((g) => g.key === key)
    // Groups hold {item, when, key} entries; the tiles read the item itself.
    return { key, when: d, label: fmtDay(d), items: found ? found.items.map((entry) => entry.item) : [] }
  })
})

/* Upcoming: on a narrow card the list below the hero shows whole rows only; the hero keeps its minimum height. */
const nextBody = ref(null)
const laterList = ref(null)
function fitLater() {
  const body = nextBody.value
  const ul = laterList.value
  if (!body || !ul) return
  ul.style.maxHeight = ''
  if (body.clientWidth >= 640) return
  const row = ul.querySelector('li')
  if (!row) return
  const rootPx = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16
  const gap = parseFloat(getComputedStyle(ul).rowGap) || 0
  const step = row.offsetHeight + gap
  const bodyGap = parseFloat(getComputedStyle(body).rowGap) || 0
  const avail = body.clientHeight - 11 * rootPx - bodyGap
  const rows = Math.max(0, Math.floor((avail + gap) / step))
  ul.style.maxHeight = rows ? `${rows * step - gap}px` : '0px'
}
let laterObserver = null
watch(nextBody, (el) => {
  laterObserver?.disconnect()
  laterObserver = null
  if (el && typeof ResizeObserver !== 'undefined') {
    laterObserver = new ResizeObserver(() => fitLater())
    laterObserver.observe(el)
  }
  nextTick(fitLater)
})

/* Next up: the first dated item, with a countdown that updates every minute. */
const next = computed(() => dated.value[0] || null)
const later = computed(() => dated.value.slice(1, 7))
watch(
  () => later.value.length,
  () => nextTick(fitLater),
)
/** Whether the release is already due: the hero then says "Out now" instead of a countdown. */
function isDue(when) {
  return when.getTime() - now.value <= 0
}
function countdown(when) {
  const ms = when.getTime() - now.value
  const mins = Math.floor(ms / 60000)
  const days = Math.floor(mins / 1440)
  const hours = Math.floor((mins % 1440) / 60)
  const minutes = mins % 60
  if (days === 1) return $t('{days} day {hours} hours', { days, hours })
  if (days >= 1) return $t('{days} days {hours} hours', { days, hours })
  if (hours >= 1) return $t('{hours} hours {minutes} minutes', { hours, minutes })
  return $t('{minutes} minutes', { minutes })
}

/* Month grid (Monday first) for the current month. */
const month = computed(() => {
  void locale.value
  const start = todayStart.value
  const first = new Date(start.getFullYear(), start.getMonth(), 1)
  const offset = (first.getDay() + 6) % 7
  const total = new Date(start.getFullYear(), start.getMonth() + 1, 0).getDate()
  const cells = []
  for (let i = 0; i < offset; i++) cells.push(null)
  for (let day = 1; day <= total; day++) {
    const d = new Date(start.getFullYear(), start.getMonth(), day)
    const key = dayKey(d)
    const group = dayGroups.value.find((g) => g.key === key)
    cells.push({ day, key, count: group ? group.items.length : 0 })
  }
  return { label: new Intl.DateTimeFormat(dateLocale(), { month: 'long', year: 'numeric' }).format(first), cells }
})

/* Approvals are only offered to the admin; members see their own requests. */
const showActions = computed(() => !props.member)
</script>

<template>
  <article class="home-card glass-card hl-look" :data-look="look">
    <div class="hl-frame">
    <!-- Requests: three columns, stacked when the card is narrow -->
    <template v-if="look === 'reqPipeline'">
      <p v-if="!list.length" class="hl-empty">{{ $t('Nothing here yet') }}</p>
      <div v-else class="hl-scroll hl-pipe" role="region" tabindex="0" :aria-label="$t('Request progress')" ref="scroller" @scroll="onScroll">
        <section v-for="col in columns" :key="col.id" class="hl-col" :data-stage="col.id">
          <h4 class="hl-col-head">
            <span>{{ col.title }}</span>
            <span class="hl-count">{{ col.items.length }}</span>
          </h4>
          <p v-if="!col.items.length" class="hl-muted">{{ $t('None') }}</p>
          <ul v-else class="hl-plain">
            <li v-for="item in col.items" :key="item.key">
              <button type="button" class="hl-row" @click="open(item, $event)">
                <span class="hl-thumb hl-thumb-sm">
                  <img v-if="art(item.poster)" :src="art(item.poster)" alt="" loading="lazy" decoding="async" @error="fail(item.poster)" />
                </span>
                <span class="hl-row-text">
                  <strong>{{ item.title }}</strong>
                  <span class="hl-muted">{{ stateText(item) }}</span>
                  <span v-if="item.progress != null" class="hl-bar" role="img" :aria-label="$t('Downloading {percent}%', { percent: Math.round(item.progress) })">
                    <b :style="{ width: Math.max(0, Math.min(100, item.progress)) + '%' }"></b>
                  </span>
                </span>
              </button>
            </li>
          </ul>
        </section>
      </div>
    </template>

    <!-- Requests as poster tiles with a status ribbon -->
    <template v-else-if="look === 'reqTiles'">
      <p v-if="!list.length" class="hl-empty">{{ $t('Nothing here yet') }}</p>
      <div v-else class="hl-scroll hl-tiles" role="region" tabindex="0" :aria-label="$t('Poster tiles')" ref="scroller" :style="tilesStyle" @scroll="onScroll">
        <button v-for="item in list" :key="item.key" type="button" class="hl-tile" @click="open(item, $event)">
          <img v-if="art(item.poster)" :src="art(item.poster)" alt="" loading="lazy" decoding="async" @error="fail(item.poster)" />
          <span v-else class="hl-art-empty" aria-hidden="true"></span>
          <span class="hl-ribbon" :class="'is-' + stateTone(item)">{{ stateText(item) }}</span>
          <span v-if="item.progress != null" class="hl-tile-bar"><span class="hl-bar"><b :style="{ width: Math.max(0, Math.min(100, item.progress)) + '%' }"></b></span></span>
          <span class="hl-sr">{{ item.title }}</span>
        </button>
      </div>
    </template>

    <!-- Calendar: seven days in one strip. Empty days stay as columns; a day with more posters than fit says "N more". -->
    <template v-else-if="look === 'calWeek'">
      <div class="hl-week-wrap">
      <h4 class="hl-look-title">{{ $t('Week strip') }}</h4>
      <div class="hl-scroll hl-week" role="region" tabindex="0" :aria-label="$t('Next seven days')" ref="scroller" :style="weekStyle" @scroll="onScroll">
        <section v-for="day in weekDays" :key="day.key" class="hl-day" :class="{ 'is-empty': !day.items.length }" :data-day="day.key">
          <h4 class="hl-day-head">{{ day.label }}</h4>
          <div class="hl-day-posters">
            <div v-for="item in dayShown(day)" :key="item.key" class="hl-day-item">
              <button type="button" class="hl-tile hl-tile-day" @click="open(item, $event)">
                <img v-if="art(item.poster)" :src="art(item.poster)" alt="" loading="lazy" decoding="async" @error="fail(item.poster)" />
                <span v-else class="hl-art-empty" aria-hidden="true"></span>
                <span class="hl-sr">{{ item.title }}</span>
              </button>
              <span class="hl-day-cap" aria-hidden="true">
                <strong class="hl-day-title">{{ item.title }}</strong>
                <span class="hl-day-code">{{ dayCode(item) }}</span>
              </span>
            </div>
            <button
              v-if="day.items.length > box.fit"
              type="button"
              class="hl-more"
              :aria-expanded="expandedDays.has(day.key)"
              @click="toggleDay(day.key)"
            >
              {{ expandedDays.has(day.key) ? $t('Show less') : $t('{count} more', { count: day.items.length - box.fit }) }}
            </button>
            <p v-if="!day.items.length" class="hl-day-none">{{ $t('Nothing') }}</p>
          </div>
        </section>
      </div>
      </div>
    </template>

    <!-- Calendar: the next release as a countdown hero -->
    <template v-else-if="look === 'calNext'">
      <p v-if="!next" class="hl-empty">{{ $t('Nothing here yet') }}</p>
      <div v-else class="hl-next-wrap">
        <h4 class="hl-look-title">{{ $t('Upcoming') }}</h4>
        <div ref="nextBody" class="hl-next-body">
        <button type="button" class="hl-hero" @click="open(next.item, $event)">
          <img v-if="heroArt(next.item)" class="hl-hero-art" :src="heroArt(next.item)" alt="" loading="lazy" decoding="async" @error="fail(next.item.hero || next.item.backdrop || next.item.banner)" />
          <span class="hl-hero-shade" aria-hidden="true"></span>
          <img v-if="art(next.item.logo)" class="hl-hero-logo" :src="art(next.item.logo)" alt="" loading="lazy" decoding="async" @error="fail(next.item.logo)" />
          <span class="hl-hero-text">
            <span class="hl-kicker">{{ isDue(next.when) ? $t('Out now') : $t('Next up in {time}', { time: countdown(next.when) }) }}</span>
            <strong class="hl-hero-title">{{ next.item.title }}</strong>
            <span class="hl-hero-line">{{ kindText(next.item.line) }}</span>
            <span class="hl-hero-line">{{ fmtDay(next.when) }}<template v-if="hasTime(next.item.date)"> · {{ fmtTime(next.when) }}</template></span>
          </span>
        </button>
        <ul v-if="later.length" ref="laterList" class="hl-plain hl-later">
          <li v-for="entry in later" :key="entry.item.key">
            <button type="button" class="hl-row" @click="open(entry.item, $event)">
              <span class="hl-row-text">
                <strong>{{ entry.item.title }}</strong>
                <span class="hl-muted">{{ fmtDay(entry.when) }}</span>
              </span>
            </button>
          </li>
        </ul>
        </div>
      </div>
    </template>

    <p v-else class="hl-empty">{{ $t('Nothing here yet') }}</p>
    </div>
  </article>
</template>

<style scoped>
/* Card body: fills the Home card and never spills outside it. */
.hl-look {
  min-width: 0;
  min-height: 0;
  overflow: hidden;
  color: var(--text-main);
}
/* The look's own container: queries here see the card's inner width, not the grid cell. */
.hl-frame {
  container: hl-look / inline-size;
  flex: 1 1 auto;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
.hl-frame > .hl-empty,
.hl-frame > .hl-scroll,
.hl-frame > .hl-next-wrap {
  flex: 1 1 auto;
  min-height: 0;
}
.hl-scroll {
  overflow: auto;
  scrollbar-width: none;
  overscroll-behavior: contain auto;
  border-radius: var(--radius-sm);
}
.hl-scroll::-webkit-scrollbar {
  display: none;
}
.hl-scroll:focus-visible,
.hl-look button:focus-visible {
  outline: 2px solid var(--color-primary-text);
  outline-offset: 2px;
}
.hl-empty,
.hl-muted {
  margin: 0;
  font-size: var(--text-kicker);
  color: var(--text-muted);
  line-height: 1.35;
  overflow-wrap: anywhere;
}
.hl-empty {
  display: grid;
  place-items: center;
  min-height: 6rem;
}
.hl-sr {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
  white-space: nowrap;
}
.hl-look img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: contain;
}
.hl-look button {
  font: inherit;
  color: inherit;
  text-align: left;
  background: none;
  border: 0;
  padding: 0;
  cursor: pointer;
}
.hl-plain {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 0.45rem;
}
.hl-row-text {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 0.2rem;
  flex: 1;
}
.hl-row-text strong {
  color: var(--text-heading);
  font-size: var(--text-body);
  font-weight: 600;
  line-height: 1.3;
  overflow-wrap: anywhere;
}
.hl-row {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  width: 100%;
  min-width: 0;
  padding: 0.45rem;
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--text-main) 7%, transparent);
}
.hl-row:hover {
  background: color-mix(in srgb, var(--text-main) 12%, transparent);
}
.hl-thumb {
  flex: none;
  display: block;
  border-radius: 0.45rem;
  overflow: hidden;
  background: var(--color-primary-soft);
}
.hl-thumb-sm {
  width: 2.25rem;
  height: 3.25rem;
}
.hl-thumb-md {
  width: 3.5rem;
  height: 5rem;
}
.hl-art-empty {
  display: block;
  width: 100%;
  height: 100%;
  background: linear-gradient(160deg, var(--color-primary-soft), color-mix(in srgb, var(--text-main) 6%, transparent));
}
.hl-bar {
  display: block;
  height: 0.35rem;
  border-radius: 999px;
  background: color-mix(in srgb, var(--text-main) 14%, transparent);
  overflow: hidden;
}
.hl-bar b {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: var(--color-primary);
}
.hl-pill {
  flex: none;
  align-self: flex-start;
  padding: 0.15rem 0.55rem;
  border-radius: 999px;
  font-size: var(--text-kicker);
  font-weight: 600;
  line-height: 1.5;
  white-space: normal;
  background: color-mix(in srgb, var(--text-main) 10%, transparent);
  color: var(--text-main);
}
.is-ok {
  background: var(--color-success-bg);
  color: var(--color-success-fg);
}
.is-info {
  background: var(--color-info-bg);
  color: var(--color-info-fg);
}
.is-warn {
  background: var(--color-warning-bg);
  color: var(--color-warning-fg);
}

/* Requests: pipeline columns */
.hl-pipe {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0.6rem;
  align-items: start;
}
.hl-col {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  min-width: 0;
}
.hl-col-head {
  margin: 0;
  display: flex;
  justify-content: space-between;
  gap: 0.35rem;
  font-size: var(--text-kicker);
  font-weight: 700;
  color: var(--text-muted);
}
.hl-count {
  min-width: 1.5rem;
  padding: 0 0.4rem;
  border-radius: 999px;
  text-align: center;
  background: color-mix(in srgb, var(--text-main) 10%, transparent);
}
.hl-col .hl-row-text {
  gap: 0.25rem;
}
/* Narrow card: the three columns stack, each with its own heading. */
@container hl-look (max-width: 36rem) {
  .hl-pipe {
    grid-template-columns: minmax(0, 1fr);
  }
}

/* Requests: poster tiles */
.hl-tiles {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(6.5rem, 1fr));
  gap: 0.55rem;
  align-content: start;
  scroll-snap-type: y mandatory;
}
.hl-tiles > .hl-tile {
  scroll-snap-align: start;
}
.hl-tile {
  container-type: inline-size;
  position: relative;
  display: block;
  aspect-ratio: 2 / 3;
  border-radius: var(--radius-sm);
  overflow: hidden;
  background: var(--color-primary-soft);
  min-width: 0;
}
.hl-ribbon {
  position: absolute;
  left: 0.25rem;
  right: 0.25rem;
  top: 0.35rem;
  padding: 0.2rem 0.25rem;
  border-radius: 999px;
  /* Shrinks with a narrow tile, so a long word such as "Goedgekeurd" is not split. */
  font-size: min(var(--text-kicker), 11cqw);
  font-weight: 700;
  line-height: 1.35;
  color: #fff;
  background: rgb(8 12 26 / 0.9);
  overflow-wrap: anywhere;
}
.hl-ribbon.is-ok {
  color: #bbf7d0;
}
.hl-ribbon.is-info {
  color: #bfdbfe;
}
.hl-ribbon.is-warn {
  color: #fde68a;
}
.hl-tile-bar {
  position: absolute;
  left: 0.35rem;
  right: 0.35rem;
  bottom: 0.35rem;
  padding: 0.3rem;
  border-radius: 0.5rem;
  background: rgb(8 12 26 / 0.9);
}

/* Calendar: week strip. Seven equal columns when they fit; otherwise a sideways scroll that
   shows part of the next day. No vertical bar: the day lists hide theirs too. */
.hl-week-wrap {
  flex: 1 1 auto;
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}
.hl-week-wrap > .hl-week {
  flex: 1 1 auto;
  min-height: 0;
}
.hl-week {
  --week-gap: 0.5rem;
  display: grid;
  grid-auto-flow: column;
  grid-auto-columns: min(var(--week-col, 100cqw), max(6.5rem, calc((100cqw - 7 * var(--week-gap)) / 6.3)));
  gap: var(--week-gap);
  align-items: stretch;
  overflow-x: auto;
  overflow-y: hidden;
  scroll-snap-type: x mandatory;
}
.hl-day {
  display: flex;
  flex-direction: column;
  gap: 0.4rem;
  min-width: 0;
  min-height: 0;
  scroll-snap-align: start;
}
.hl-day-head {
  margin: 0;
  font-size: var(--text-kicker);
  font-weight: 700;
  color: var(--text-muted);
  overflow-wrap: anywhere;
}
.hl-day-posters {
  flex: 1 1 auto;
  min-height: 0;
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 0.35rem;
  overflow-y: auto;
  scrollbar-width: none;
}
.hl-day-posters::-webkit-scrollbar {
  display: none;
}
.hl-day.is-empty .hl-day-posters {
  align-items: center;
  justify-content: center;
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--text-main) 4%, transparent);
}
.hl-day-none {
  margin: 0;
  padding: 0.5rem 0;
  font-size: var(--text-kicker);
  color: var(--text-dim);
}
.hl-tile-day {
  aspect-ratio: 2 / 3;
  width: 100%;
}
.hl-day-item {
  display: flex;
  flex: none;
  flex-direction: column;
  gap: 0.25rem;
  min-width: 0;
}
.hl-day-cap {
  display: block;
  height: 2.6rem;
  overflow: hidden;
  min-width: 0;
  font-size: var(--text-kicker);
  line-height: 1.25;
}
.hl-day-title,
.hl-day-code {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.hl-day-title {
  font-weight: 600;
  color: var(--text-main);
}
.hl-day-code {
  color: var(--text-muted);
}
.hl-look .hl-more {
  flex: none;
  align-self: flex-start;
  min-height: 2rem;
  padding: 0.3rem 0.8rem;
  border: 1px solid color-mix(in srgb, var(--color-primary) 45%, transparent);
  border-radius: 999px;
  font-size: var(--text-body);
  font-weight: 700;
  cursor: pointer;
  color: var(--color-primary-text);
  background: color-mix(in srgb, var(--color-primary) 18%, transparent);
}
.hl-look .hl-more:hover {
  background: color-mix(in srgb, var(--color-primary) 30%, transparent);
}
.hl-look .hl-more:focus-visible {
  outline: 2px solid var(--color-primary);
  outline-offset: 2px;
}
/* Seven equal columns once the box is about 36rem wide (the posters shrink to fit); narrower, the strip scrolls. */
@container hl-look (min-width: 36rem) {
  .hl-week {
    grid-template-columns: repeat(7, minmax(0, 1fr));
    grid-auto-columns: auto;
    overflow-x: hidden;
    scroll-snap-type: none;
  }
}

/* Calendar: next up hero */
.hl-next-wrap {
  flex: 1 1 auto;
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 0.6rem;
  overflow: auto;
}
.hl-hero {
  position: relative;
  display: block;
  flex: 1 1 auto;
  min-height: 11rem;
  border-radius: var(--radius-sm);
  overflow: hidden;
  background: linear-gradient(135deg, var(--color-primary-soft), color-mix(in srgb, var(--text-main) 8%, transparent));
  color: #fff;
  isolation: isolate;
}
.hl-hero-art,
.hl-hero-shade {
  position: absolute;
  inset: 0;
}
.hl-hero-art {
  z-index: -2;
}
.hl-hero-shade {
  z-index: -1;
  background: linear-gradient(0deg, rgb(0 0 0 / 0.85), rgb(0 0 0 / 0.1) 65%);
}
.hl-hero-logo {
  position: absolute;
  left: 5%;
  top: 8%;
  width: 46%;
  height: 30%;
  object-fit: contain;
  object-position: left top;
  filter: drop-shadow(0 2px 8px rgb(0 0 0 / 0.7));
}
.hl-hero-text {
  position: absolute;
  left: 5%;
  right: 5%;
  bottom: 6%;
  display: flex;
  flex-direction: column;
  gap: 0.2rem;
}
.hl-kicker,
.hl-hero-line {
  font-size: var(--text-kicker);
  color: #fff;
  overflow-wrap: anywhere;
}
.hl-hero-title {
  font-size: clamp(1.2rem, 4cqw, 2rem);
  font-weight: 800;
  line-height: 1.1;
  overflow-wrap: anywhere;
}
.hl-look-title {
  margin: 0;
  font-size: 18px;
  font-weight: 800;
  line-height: 1.2;
  letter-spacing: -0.01em;
  color: var(--text-heading);
}
.hl-next-body {
  flex: 1 1 auto;
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 0.6rem;
}
.hl-later {
  flex: 0 1 auto;
  min-height: 0;
  overflow-y: auto;
  scrollbar-width: none;
  scroll-snap-type: y mandatory;
}
.hl-later::-webkit-scrollbar {
  display: none;
}
.hl-later > li {
  scroll-snap-align: start;
}
/* Wide card: the hero on the left and the upcoming list beside it, instead of a short hero over empty space. */
@container hl-look (min-width: 40rem) {
  .hl-next-body {
    display: grid;
    grid-template-columns: minmax(0, 1.6fr) minmax(0, 1fr);
    align-items: stretch;
  }
  .hl-later {
    min-height: 0;
    overflow-y: auto;
    align-content: start;
  }
}

/* Calendar: agenda and month */
.hl-agenda .hl-row {
  gap: 0.75rem;
}
.hl-dateblock {
  flex: none;
  width: 2.9rem;
  height: 3.1rem;
  border-radius: 0.6rem;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  line-height: 1;
  background: var(--color-primary-soft);
  color: var(--color-primary-text);
}
.hl-dateblock strong {
  font-size: var(--text-strong);
  font-weight: 800;
}
.hl-dateblock small {
  font-size: var(--text-kicker);
  font-weight: 700;
  margin-top: 0.15rem;
}
.hl-month {
  display: flex;
  flex-direction: column;
  gap: 0.4rem;
}
.hl-month-title {
  margin: 0;
  font-size: var(--text-kicker);
  font-weight: 700;
  color: var(--text-muted);
}
.hl-month-grid {
  display: grid;
  grid-template-columns: repeat(7, minmax(2.1rem, 1fr));
  gap: 0.25rem;
}
.hl-wd {
  font-size: var(--text-kicker);
  font-weight: 700;
  color: var(--text-dim);
  text-align: center;
}
.hl-cell {
  position: relative;
  display: grid;
  place-items: center;
  min-height: 2.2rem;
  border-radius: 0.5rem;
  font-size: var(--text-kicker);
  font-weight: 600;
  background: color-mix(in srgb, var(--text-main) 7%, transparent);
}
.hl-cell.is-blank {
  background: transparent;
}
.hl-cell.is-today {
  outline: 1px solid var(--color-primary-text);
  outline-offset: -1px;
}
.hl-dot {
  position: absolute;
  left: 50%;
  bottom: 0.25rem;
  width: 0.3rem;
  height: 0.3rem;
  margin-left: -0.15rem;
  border-radius: 999px;
  background: var(--color-primary);
}

/* Requests: approval cards */
.hl-cards {
  display: grid;
  gap: 0.55rem;
}
.hl-card {
  display: flex;
  gap: 0.7rem;
  align-items: flex-start;
  padding: 0.55rem;
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--text-main) 7%, transparent);
  min-width: 0;
}
.hl-card .hl-row-text {
  gap: 0.25rem;
}
.hl-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.4rem;
  margin-top: 0.2rem;
}
.hl-btn {
  min-height: 2.25rem;
  padding: 0 0.85rem;
  font-size: var(--text-kicker);
}

@media (prefers-reduced-motion: reduce) {
  .hl-look * {
    transition: none !important;
    animation: none !important;
    scroll-behavior: auto !important;
  }
}
</style>
