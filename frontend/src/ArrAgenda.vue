<script setup>
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { apiJson } from './api.js'
import { regionLocale } from './regionLocale.js'
import CalendarMilestones from './CalendarMilestones.vue'

// Sonarr and Radarr as a strip of days that scrolls sideways: each day has a bar (in the library, to come, aired
// without a file) and its releases with a still. Four weeks come with the feed; the strip asks for the next four
// whenever it nears its end.
const props = defineProps({ feed: { type: Object, required: true } })
const emit = defineEmits(['open'])
const { t, locale } = useI18n()

const WEEKS = 28
const key = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const midnight = (d = new Date()) => new Date(d.getFullYear(), d.getMonth(), d.getDate())
const today = midnight()
const todayKey = key(today)
const monday = new Date(today)
monday.setDate(today.getDate() - ((today.getDay() + 6) % 7))
const filter = ref('all')
const strip = ref(null)
const extra = ref([])
/** How many four-week windows are in: the feed's own and the ones fetched since. */
const windows = ref(1)

const whenOf = (item) => {
  if (item.timed) return new Date(item.date)
  const [y, m, d] = (item.air_day || item.date.slice(0, 10)).split('-').map(Number)
  return new Date(y, m - 1, d)
}
function stateOf(item) {
  if (item.state === 'in_library') return 'have'
  return item.timed && whenOf(item) < new Date() ? 'missed' : 'planned'
}
const shown = (item) =>
  filter.value === 'all' ||
  (filter.value === 'tv' && item.kind === 'episode') ||
  (filter.value === 'film' && item.kind !== 'episode') ||
  (filter.value === 'missing' && stateOf(item) === 'missed')

const byDay = computed(() => {
  const out = {}
  for (const item of [...(props.feed.agenda || []), ...extra.value]) {
    if (!shown(item)) continue
    ;(out[key(whenOf(item))] ||= []).push({ ...item, at: whenOf(item), mark: stateOf(item) })
  }
  for (const list of Object.values(out)) list.sort((a, b) => a.at - b.at)
  return out
})
const days = computed(() =>
  // Re-label the days when the dashboard language changes.
  (void locale.value, Array.from({ length: windows.value * WEEKS - Math.round((today - monday) / 86400000) }, (_, n) => {
    const date = new Date(today)
    date.setDate(today.getDate() + n)
    const list = byDay.value[key(date)] || []
    const seg = { have: 0, planned: 0, missed: 0 }
    for (const item of list) seg[item.mark] += item.count || 1
    return {
      key: key(date),
      date,
      list,
      count: list.reduce((sum, item) => sum + (item.count || 1), 0),
      bar: Object.entries(seg).filter(([, c]) => c).map(([cls, c]) => ({ cls, c })),
      month: n === 0 || date.getDate() === 1 ? date.toLocaleDateString(regionLocale(), { month: 'short' }) : '',
    }
  })),
)

let exhausted = false
let loading = false
async function more() {
  const el = strip.value
  if (!props.feed.links || loading || exhausted || (el && el.scrollWidth - el.scrollLeft - el.clientWidth > el.clientWidth)) return
  loading = true
  try {
    const { res, data } = await apiJson(`/api/homepage/arrs/agenda?page=${windows.value}`)
    if (res.ok) {
      windows.value += 1
      extra.value = [...extra.value, ...(data.items || [])]
      exhausted = !!data.done
      nextTick(more)
    }
  } catch (_) {
    /* tried again on the next scroll */
  } finally {
    loading = false
  }
}
onMounted(() => nextTick(more))
watch(filter, () => nextTick(more))

const still = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
function page(direction) {
  const el = strip.value
  if (el) el.scrollBy({ left: direction * el.clientWidth * 0.8, behavior: still() ? 'auto' : 'smooth' })
}

const FILTERS = [
  ['all', 'All'],
  ['tv', 'TV'],
  ['film', 'Movies'],
  ['missing', 'Missing'],
]
const STATES = { have: 'In library', planned: 'Upcoming', missed: 'Missing' }
// Season and series premieres share one icon, so the legend names them once.
const MARKS = [
  ['season-premiere', 'Premiere'],
  ['season-finale', 'Season finale'],
  ['series-finale', 'Series finale'],
  ['midseason-finale', 'Season break'],
]
const KINDS = { digital: 'Digital release', physical: 'Disc release', cinema: 'In cinemas' }
const kindText = (kind) => (KINDS[kind] ? t(KINDS[kind]) : kind)
/** 1,2,3,4,6 -> "1–4, 6" */
const ranges = (numbers) => {
  const out = []
  for (const n of numbers) {
    const last = out[out.length - 1]
    if (last && n === last[1] + 1) last[1] = n
    else out.push([n, n])
  }
  return out.map(([a, b]) => (a === b ? a : `${a}–${b}`)).join(', ')
}
const detail = (item) => {
  if (item.kind !== 'episode') return kindText(item.kind)
  if (item.count <= 1) return `S${item.season}E${item.episode}${item.episode_name ? ` · ${item.episode_name}` : ''}`
  if (item.whole_season) return t('Season {season}', { season: item.season })
  return item.episodes?.length
    ? t('S{season} · episodes {range}', { season: item.season, range: ranges(item.episodes) })
    : item.episode_name
}
const time = (item) =>
  item.timed ? item.at.toLocaleTimeString(regionLocale(), { hour: '2-digit', minute: '2-digit' }) : ''
const weekday = (date) => date.toLocaleDateString(regionLocale(), { weekday: 'short' })

// Stills with no usable address show the placeholder; a still that fails to load falls back to it too.
const failedStills = ref(new Set())
const stillUrl = (item) => (typeof item.image === 'string' && item.image.trim() && !failedStills.value.has(item.image) ? item.image : '')
</script>

<template>
  <article class="home-card glass-card aa" role="region" :aria-label="$t('Agenda')">
    <header class="home-rail-head aa-head">
      <h3>{{ $t('Agenda') }}</h3>
      <div class="aa-tools">
        <div class="aa-filters" role="group" :aria-label="$t('Filter calendar')">
          <button
            v-for="[id, label] in FILTERS"
            :key="id"
            type="button"
            class="aa-chip"
            :aria-pressed="filter === id"
            @click="filter = id"
          >
            {{ $t(label) }}
          </button>
        </div>
        <button type="button" class="aa-step" :aria-label="$t('Previous')" @click="page(-1)">‹</button>
        <button type="button" class="aa-step" :aria-label="$t('Next')" @click="page(1)">›</button>
      </div>
    </header>
    <div ref="strip" class="aa-strip" tabindex="0" role="group" :aria-label="$t('Agenda')" @scroll.passive="more">
      <section v-for="day in days" :key="day.key" class="aa-col" :class="{ 'aa-today': day.key === todayKey, 'aa-empty': !day.list.length }">
        <header class="aa-colhead">
          <span class="aa-dow">{{ day.key === todayKey ? $t('Today') : weekday(day.date) }}</span>
          <span class="aa-num"><b>{{ day.date.getDate() }}</b><i v-if="day.month">{{ day.month }}</i></span>
        </header>
        <span class="aa-bar" aria-hidden="true">
          <i v-for="seg in day.bar" :key="seg.cls" :class="seg.cls" :style="{ flex: seg.c }"></i>
        </span>
        <div class="aa-list">
          <a
            v-for="(item, idx) in day.list"
            :key="idx"
            class="aa-card"
            :href="item.open_url"
            target="_blank"
            rel="noopener noreferrer"
            @click="emit('open', $event, item.open_url, item.open_app)"
          >
            <span class="aa-still">
              <img v-if="stillUrl(item)" :src="stillUrl(item)" alt="" loading="lazy" decoding="async" @error="failedStills.add(item.image)" />
              <span v-else class="aa-placeholder" aria-hidden="true"></span>
              <em v-if="time(item)">{{ time(item) }}</em>
              <i class="aa-line" :class="item.mark" role="img" :title="$t(STATES[item.mark])" :aria-label="$t(STATES[item.mark])"></i>
            </span>
            <span class="aa-title">
              <b :title="item.name">{{ item.name }}</b>
              <span class="aa-marks">
                <CalendarMilestones :milestones="item.milestones" />
              </span>
            </span>
            <small :title="detail(item)">{{ detail(item) }}</small>
          </a>
        </div>
      </section>
    </div>
    <p class="aa-key">
      <span><i class="have"></i>{{ $t('In library') }}</span>
      <span><i class="planned"></i>{{ $t('Upcoming') }}</span>
      <span><i class="missed"></i>{{ $t('Missing') }}</span>
      <span v-for="[mark, label] in MARKS" :key="mark"><CalendarMilestones :milestones="[mark]" />{{ $t(label) }}</span>
    </p>
  </article>
</template>

<style scoped>
.aa {
  --muted: var(--text-muted);
  --text: var(--text-main);
  --s3: color-mix(in srgb, var(--text-main) 12%, transparent);
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  gap: 10px;
  height: 100%;
  overflow: hidden;
  color: var(--text);
}
.aa-tools,
.aa-filters {
  display: flex;
  align-items: center;
  gap: 6px;
}
.aa-tools {
  flex-wrap: wrap;
}
.aa-chip,
.aa-step {
  border: 0;
  border-radius: 999px;
  background: var(--s3);
  color: var(--muted);
  font: inherit;
  font-weight: 600;
  cursor: pointer;
}
.aa-chip {
  padding: 7px 12px;
  font-size: var(--text-kicker);
}
.aa-chip[aria-pressed='true'] {
  background: var(--text);
  color: var(--bg-card, #fff);
}
.aa-step {
  width: 30px;
  height: 30px;
  font-size: var(--text-strong);
  line-height: 1;
}
.aa-chip:focus-visible,
.aa-step:focus-visible,
.aa-strip:focus-visible,
.aa-card:focus-visible {
  outline: 2px solid var(--color-primary);
  outline-offset: 2px;
}
.aa-strip {
  display: flex;
  flex: 1 1 auto;
  gap: 8px;
  min-height: 0;
  overflow-x: auto;
  scroll-snap-type: x proximity;
}
.aa-col {
  display: flex;
  flex: 0 0 168px;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
  padding: 8px;
  border-radius: 10px;
  background: color-mix(in srgb, var(--text-main) 6%, transparent);
  scroll-snap-align: start;
}
.aa-empty {
  flex-basis: 64px;
  opacity: 0.7;
}
/* Today's header ("Vandaag" and the day number) needs room even on an empty day, so it never runs into the next header. */
.aa-empty.aa-today {
  flex-basis: 144px;
}
.aa-colhead {
  flex: none;
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 6px;
  font-size: var(--text-kicker);
}
.aa-dow {
  min-width: 0;
  overflow: hidden;
  color: var(--muted);
  font-size: var(--text-kicker);
  text-overflow: ellipsis;
  white-space: nowrap;
}
.aa-num {
  flex: none;
  display: flex;
  align-items: baseline;
  gap: 4px;
  font-variant-numeric: tabular-nums;
}
.aa-num i {
  color: var(--muted);
  font-size: var(--text-kicker);
  font-style: normal;
}
.aa-today .aa-dow {
  color: var(--color-primary);
  font-weight: 700;
}
.aa-today .aa-num b {
  padding: 1px 7px;
  border-radius: 99px;
  background: var(--color-primary);
  color: #fff;
}
.aa-bar {
  display: flex;
  flex: none;
  gap: 2px;
  height: 4px;
}
.aa-bar i,
.aa-key i {
  min-width: 3px;
  border-radius: 99px;
}
.have {
  background: var(--color-success);
}
.planned {
  background: var(--muted);
  opacity: 0.55;
}
.missed {
  background: var(--color-danger);
}
.aa-list {
  display: flex;
  flex: 1 1 0;
  flex-direction: column;
  gap: 10px;
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain auto;
  scroll-snap-type: y proximity;
  scrollbar-width: none;
}
.aa-list::-webkit-scrollbar {
  display: none;
}
.aa-card {
  display: flex;
  flex: none;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  scroll-snap-align: start;
  color: inherit;
  text-decoration: none;
}
.aa-still {
  position: relative;
  aspect-ratio: 16 / 9;
  overflow: hidden;
  margin-bottom: 3px;
  border-radius: 8px;
  background: #2a2a2e;
  color: #fff;
}
.aa-placeholder {
  position: absolute;
  inset: 0;
  background: linear-gradient(160deg, color-mix(in srgb, var(--text-main) 14%, #2a2a2e), #2a2a2e);
}
.aa-still img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.aa-still::after {
  content: '';
  position: absolute;
  inset: 0;
  background: linear-gradient(to top, rgb(0 0 0 / 70%), rgb(0 0 0 / 0%) 60%);
}
.aa-still em {
  position: absolute;
  bottom: 8px;
  left: 7px;
  z-index: 1;
  font-size: var(--text-kicker);
  font-style: normal;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.aa-title {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  min-width: 0;
}
/* Marks sit at the right edge, centred on the title's first line. */
.aa-marks {
  display: flex;
  flex: none;
  align-items: center;
  gap: 4px;
  height: 1.25em;
  margin-inline-start: auto;
  font-size: var(--text-body);
}
.aa-line {
  position: absolute;
  inset: auto 0 0;
  z-index: 1;
  height: 4px;
}
.aa-card small {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.aa-card b {
  flex: 0 1 auto;
  display: -webkit-box;
  min-width: 0;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  line-clamp: 2;
  line-height: 1.25;
  white-space: normal;
  overflow-wrap: anywhere;
  font-size: var(--text-body);
  font-weight: 700;
}
.aa-card small {
  color: var(--muted);
  font-size: var(--text-kicker);
}
.aa-key {
  flex: none;
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  margin: 0;
  color: var(--muted);
  font-size: var(--text-kicker);
}
.aa-key > span {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.aa-key i {
  width: 14px;
  height: 4px;
}
/* A phone has no room for the title and the filters on one line. */
@media (max-width: 719px) {
  .aa-head {
    flex: 0 0 auto;
    height: auto;
    flex-wrap: wrap;
  }
}
</style>
