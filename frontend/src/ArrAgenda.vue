<script setup>
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { regionLocale } from './regionLocale.js'

// Four weeks of Sonarr and Radarr in one grid: a bar per day (in the library, to come, aired without a file) and the day's list beside it.
const props = defineProps({ feed: { type: Object, required: true } })
const emit = defineEmits(['open'])
const { t } = useI18n()

const key = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const today = key(new Date())
const filter = ref('all')
const selected = ref(today)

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
  for (const item of props.feed.agenda || []) {
    if (!shown(item)) continue
    ;(out[key(whenOf(item))] ||= []).push({ ...item, at: whenOf(item), mark: stateOf(item) })
  }
  for (const list of Object.values(out)) list.sort((a, b) => a.at - b.at)
  return out
})
const total = (list) => list.reduce((sum, item) => sum + (item.count || 1), 0)

const cells = computed(() => {
  const first = new Date()
  first.setHours(0, 0, 0, 0)
  first.setDate(first.getDate() - ((first.getDay() + 6) % 7))
  return Array.from({ length: 28 }, (_, n) => {
    const day = new Date(first)
    day.setDate(first.getDate() + n)
    const list = byDay.value[key(day)] || []
    const seg = { have: 0, planned: 0, missed: 0 }
    for (const item of list) seg[item.mark] += item.count || 1
    return {
      key: key(day),
      date: day,
      list,
      count: total(list),
      bar: Object.entries(seg).filter(([, n]) => n).map(([cls, n]) => ({ cls, n })),
      titles: list.filter((item) => item.image).slice(0, 2),
      past: key(day) < today,
    }
  })
})
const weekdays = computed(() =>
  cells.value.slice(0, 7).map((c) => c.date.toLocaleDateString(regionLocale(), { weekday: 'short' })),
)
const day = computed(() => cells.value.find((c) => c.key === selected.value) || cells.value[0])
const dayTitle = computed(() =>
  selected.value === today
    ? t('Today')
    : day.value.date.toLocaleDateString(regionLocale(), { weekday: 'long', day: 'numeric', month: 'long' }),
)
const FILTERS = [
  ['all', 'All'],
  ['tv', 'TV'],
  ['film', 'Movies'],
  ['missing', 'Missing'],
]
const KINDS = { digital: 'Digital release', physical: 'Disc release' }
const detail = (item) =>
  item.kind === 'episode'
    ? item.count > 1
      ? item.episode_name
      : `S${item.season}E${item.episode}${item.episode_name ? ` · ${item.episode_name}` : ''}`
    : t(KINDS[item.kind] || item.kind)
const time = (item) =>
  item.timed ? item.at.toLocaleTimeString(regionLocale(), { hour: '2-digit', minute: '2-digit' }) : ''
</script>

<template>
  <article class="home-card glass-card aa" role="region" :aria-label="$t('Agenda')">
    <header class="home-rail-head aa-head">
      <h3>{{ $t('Agenda') }}</h3>
      <div class="aa-tools" role="group" :aria-label="$t('Filter calendar')">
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
    </header>
    <div class="aa-body">
      <div class="aa-grid">
        <div class="aa-dow"><span v-for="name in weekdays" :key="name">{{ name }}</span></div>
        <div class="aa-cal">
          <button
            v-for="cell in cells"
            :key="cell.key"
            type="button"
            class="aa-cell"
            :class="{ 'aa-today': cell.key === today, 'aa-past': cell.past }"
            :aria-pressed="cell.key === selected"
            :aria-label="cell.date.toLocaleDateString(regionLocale(), { weekday: 'long', day: 'numeric', month: 'long' }) + ', ' + cell.count"
            @click="selected = cell.key"
          >
            <span class="aa-n">
              <b>{{ cell.date.getDate() }}</b>
              <span>{{ cell.count || '' }}</span>
            </span>
            <span class="aa-bar" aria-hidden="true"
              ><i v-for="seg in cell.bar" :key="seg.cls" :class="seg.cls" :style="{ flex: seg.n }"></i
            ></span>
            <small v-for="item in cell.titles" :key="item.name">{{ item.name }}</small>
          </button>
        </div>
        <p class="aa-key">
          <span><i class="have"></i>{{ $t('In library') }}</span>
          <span><i class="planned"></i>{{ $t('Upcoming') }}</span>
          <span><i class="missed"></i>{{ $t('Missing') }}</span>
        </p>
      </div>
      <section class="aa-day">
        <h4>{{ dayTitle }}</h4>
        <p v-if="!day.list.length" class="aa-empty">{{ $t('Nothing in this range.') }}</p>
        <a
          v-for="(item, idx) in day.list"
          :key="idx"
          class="aa-ep"
          :href="item.open_url"
          target="_blank"
          rel="noopener noreferrer"
          @click="emit('open', $event, item.open_url, item.open_app)"
        >
          <span class="aa-still"><img v-if="item.image" :src="item.image" alt="" loading="lazy" /></span>
          <span class="aa-copy">
            <b>{{ item.name }}<i v-if="item.mark === 'have'" class="aa-ok"> ✓</i><i v-else-if="item.mark === 'missed'" class="aa-bad"> · {{ $t('Missing') }}</i></b>
            <small>{{ detail(item) }}</small>
          </span>
          <span v-if="time(item) || item.network" class="aa-time">
            <b v-if="time(item)">{{ time(item) }}</b>
            <small v-if="item.network">{{ item.network }}</small>
          </span>
        </a>
      </section>
    </div>
  </article>
</template>

<style scoped>
.aa {
  --muted: var(--text-muted);
  --text: var(--text-main);
  --line: color-mix(in srgb, var(--text-main) 12%, transparent);
  --s3: color-mix(in srgb, var(--text-main) 12%, transparent);
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  gap: 12px;
  height: 100%;
  overflow: hidden;
  color: var(--text);
}
.aa-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px 12px;
}
.aa-head h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
}
.aa-tools {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}
.aa-chip {
  border: 0;
  border-radius: 999px;
  padding: 7px 12px;
  background: var(--s3);
  color: var(--muted);
  font: inherit;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}
.aa-chip[aria-pressed='true'] {
  background: var(--text);
  color: var(--bg-card, #fff);
}
.aa-body {
  display: flex;
  flex: 1 1 auto;
  flex-wrap: wrap;
  gap: 16px 20px;
  min-height: 0;
  overflow-y: auto;
}
.aa-grid {
  flex: 3 1 360px;
  min-width: 0;
}
.aa-day {
  flex: 2 1 240px;
  min-width: 0;
}
.aa-dow,
.aa-cal {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  gap: 6px;
}
.aa-dow span {
  padding: 0 4px 6px;
  color: var(--muted);
  font-size: 12px;
}
.aa-cell {
  display: flex;
  flex-direction: column;
  gap: 5px;
  min-width: 0;
  min-height: 84px;
  padding: 8px;
  border: 1.5px solid transparent;
  border-radius: 10px;
  background: color-mix(in srgb, var(--text-main) 6%, transparent);
  color: inherit;
  font: inherit;
  text-align: left;
  cursor: pointer;
}
.aa-cell:hover {
  background: var(--s3);
}
.aa-cell:focus-visible {
  outline: 2px solid var(--color-primary);
  outline-offset: 2px;
}
.aa-cell[aria-pressed='true'] {
  border-color: var(--text);
}
.aa-past {
  opacity: 0.62;
}
.aa-n {
  display: flex;
  justify-content: space-between;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}
.aa-n span {
  color: var(--muted);
}
.aa-today .aa-n b {
  margin: -2px 0 0 -3px;
  padding: 2px 7px;
  border-radius: 99px;
  background: var(--color-primary);
  color: #fff;
}
.aa-bar {
  display: flex;
  gap: 2px;
  height: 4px;
}
.aa-bar i,
.aa-key i {
  border-radius: 99px;
  min-width: 3px;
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
.aa-cell small {
  display: -webkit-box;
  overflow: hidden;
  color: var(--muted);
  font-size: 11.5px;
  line-height: 1.25;
  -webkit-line-clamp: 1;
  -webkit-box-orient: vertical;
  word-break: break-word;
}
.aa-key {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  margin: 12px 0 0;
  color: var(--muted);
  font-size: 12.5px;
}
.aa-key i {
  display: inline-block;
  width: 14px;
  height: 4px;
  margin-right: 6px;
  vertical-align: middle;
}
.aa-day h4 {
  margin: 0 0 6px;
  font-size: 16px;
  font-weight: 700;
}
.aa-empty {
  margin: 0;
  color: var(--muted);
  font-size: 14px;
}
.aa-ep {
  display: grid;
  grid-template-columns: 72px 1fr auto;
  gap: 12px;
  align-items: center;
  padding: 5px 0;
  color: inherit;
  text-decoration: none;
}
.aa-still {
  position: relative;
  aspect-ratio: 16 / 9;
  overflow: hidden;
  border-radius: 8px;
  background: #2a2a2e;
}
.aa-still img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.aa-copy,
.aa-time {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.aa-copy b {
  overflow: hidden;
  font-size: 14px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.aa-copy small,
.aa-time small {
  overflow: hidden;
  color: var(--muted);
  font-size: 13px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.aa-time {
  text-align: right;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}
.aa-ok {
  color: var(--color-success-fg);
  font-style: normal;
}
.aa-bad {
  color: var(--color-danger);
  font-style: normal;
  font-weight: 500;
}
@media (max-width: 719px) {
  .aa-cell small {
    display: none;
  }
  .aa-cell {
    min-height: 58px;
  }
}
</style>
