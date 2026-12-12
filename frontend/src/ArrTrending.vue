<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import HomePoster from './HomePoster.vue'

// Seerr's trending titles in the same style as the other Sonarr, Radarr and Seerr widgets: a banner that steps through
// the top titles and a rail with the rest. Home owns the data, filter and paging; this only draws them.
const props = defineProps({
  items: { type: Array, required: true },
  filter: { type: String, default: 'all' },
  busy: Boolean,
  error: { type: String, default: '' },
  pending: Boolean,
  empty: { type: String, default: '' },
  dot: { type: Function, default: () => null },
  label: { type: Function, default: () => '' },
  kind: { type: Function, default: () => '' },
})
const emit = defineEmits(['filter', 'open', 'more', 'rail'])

const BANNER = 5
const SLIDE_MS = 7000
// Artwork that failed to load is dropped, so the card shows its title instead.
const broken = ref(new Set())
const usable = (url) => !!url && !broken.value.has(url)
const failed = (url) => (broken.value = new Set(broken.value).add(url))
// Backdrops first; a title with only a poster still gets a banner slot, drawn whole over a blurred copy.
const slides = computed(() => {
  const withArt = props.items.filter((item) => usable(item.backdrop) || usable(item.poster))
  return [...withArt.filter((item) => usable(item.backdrop)), ...withArt.filter((item) => !usable(item.backdrop))].slice(0, BANNER)
})
const others = computed(() => props.items.filter((item) => !slides.value.includes(item)))
const current = ref(0)
const paused = ref(false)
const rail = ref(null)
let timer = null
const still = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
watch(slides, (list) => {
  if (current.value >= list.length) current.value = 0
})
onMounted(() => {
  emit('rail', rail.value)
  if (!still())
    timer = setInterval(() => {
      if (!paused.value && slides.value.length > 1 && !document.hidden) current.value = (current.value + 1) % slides.value.length
    }, SLIDE_MS)
})
watch(rail, (el) => emit('rail', el))
onUnmounted(() => clearInterval(timer))

const FILTERS = [
  ['all', 'All'],
  ['movie', 'Movies'],
  ['tv', 'Series'],
]
const MEDIA = { tv: 'Series', movie: 'Movie' }
const score = (item) => (item.voteAverage != null ? `★ ${Number(item.voteAverage).toFixed(1)}` : '')
</script>

<template>
  <article class="home-card glass-card tr" role="region" :aria-label="$t('Trending')">
    <header class="home-rail-head tr-head">
      <h3>{{ $t('Trending') }}</h3>
      <div v-if="items.length || filter !== 'all'" class="tr-tools" role="group" :aria-label="$t('Filter trending')">
        <button
          v-for="[id, name] in FILTERS"
          :key="id"
          type="button"
          class="tr-chip"
          :aria-pressed="filter === id"
          :disabled="busy"
          @click="emit('filter', id)"
        >
          {{ $t(name) }}
        </button>
      </div>
    </header>
    <p v-if="error" class="tr-note" role="alert">{{ error }}</p>
    <div class="tr-body">
      <div
        v-if="slides.length"
        class="tr-hero"
        @pointerenter="paused = true"
        @pointerleave="paused = false"
        @focusin="paused = true"
        @focusout="paused = false"
      >
        <button
          v-for="(item, idx) in slides"
          :key="item.mediaType + item.mediaId"
          type="button"
          class="tr-slide tr-art"
          :class="{ 'tr-slide-on': idx === current }"
          :tabindex="idx === current ? 0 : -1"
          :aria-hidden="idx === current ? null : 'true'"
          :aria-haspopup="item.mediaId ? 'dialog' : undefined"
          @click="emit('open', item)"
        >
          <img v-if="usable(item.backdrop)" class="tr-img" :src="item.backdrop" alt="" loading="lazy" @error="failed(item.backdrop)" />
          <template v-else-if="usable(item.poster)">
            <!-- A poster is shown whole; the blurred copy behind it only fills the banner's edges. -->
            <img class="tr-img tr-blur" :src="item.poster" alt="" aria-hidden="true" loading="lazy" />
            <img class="tr-img tr-whole" :src="item.poster" alt="" loading="lazy" @error="failed(item.poster)" />
          </template>
          <span class="tr-copy">
            <strong class="tr-title">{{ item.title }}</strong>
            <span class="tr-line">
              {{ [item.detail, kind(item) ? $t(MEDIA[kind(item)]) : '', score(item)].filter(Boolean).join(' · ') }}
            </span>
            <span v-if="label(item) && item.status !== 'missing'" class="tr-state">{{ label(item) }}</span>
            <span v-else-if="item.can_request" class="tr-state tr-ask">{{ $t('Request') }}</span>
          </span>
        </button>
        <span v-if="slides.length > 1" class="tr-dots">
          <button
            v-for="(item, idx) in slides"
            :key="idx"
            type="button"
            class="tr-dot"
            :class="{ 'tr-dot-on': idx === current }"
            :aria-label="item.title"
            :aria-current="idx === current ? 'true' : null"
            @click="current = idx"
          ></button>
        </span>
      </div>
      <div
        v-if="others.length || (slides.length === 0 && items.length)"
        ref="rail"
        class="tr-rail"
        tabindex="0"
        role="group"
        :aria-label="$t('Trending')"
        @scroll.passive="emit('more')"
      >
        <button
          v-for="item in slides.length ? others : items"
          :key="item.mediaType + item.mediaId"
          type="button"
          class="tr-tile"
          :aria-haspopup="item.mediaId ? 'dialog' : undefined"
          @click="emit('open', item)"
        >
          <span class="tr-art tr-poster">
            <HomePoster v-if="item.poster" :src="item.poster" :title="item.title" class="tr-img" />
            <span v-else class="tr-art-title">{{ item.title }}</span>
            <span v-if="dot(item)" class="home-status-dot" :class="dot(item).cls" :title="dot(item).label" role="img" :aria-label="dot(item).label"></span>
          </span>
          <b>{{ item.title }}</b>
          <small v-if="item.status !== 'missing' && label(item)">{{ label(item) }}</small>
          <small v-else-if="item.detail">{{ item.detail }}</small>
        </button>
      </div>
      <template v-else-if="pending">
        <div class="tr-rail" aria-hidden="true">
          <span v-for="n in 6" :key="n" class="home-skel home-skel-poster"></span>
        </div>
      </template>
      <p v-if="!items.length && !pending" class="tr-note">{{ empty }}</p>
    </div>
  </article>
</template>

<style scoped>
.tr {
  --muted: var(--text-muted);
  --text: var(--text-main);
  --s3: color-mix(in srgb, var(--text-main) 12%, transparent);
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  gap: 12px;
  height: 100%;
  overflow: hidden;
  color: var(--text);
}
/* One row that scrolls sideways on a phone, with no bar, rather than wrapping the chips over the content. */
.tr-tools {
  display: flex;
  flex-wrap: nowrap;
  gap: 6px;
  min-width: 0;
  max-width: 100%;
  overflow-x: auto;
  scrollbar-width: none;
}
.tr-tools::-webkit-scrollbar {
  display: none;
}
.tr-chip {
  flex: none;
  white-space: nowrap;
  border: 0;
  border-radius: 999px;
  padding: 7px 12px;
  background: var(--s3);
  color: var(--muted);
  font: inherit;
  font-size: var(--text-kicker);
  font-weight: 600;
  cursor: pointer;
}
.tr-chip[aria-pressed='true'] {
  background: var(--text);
  color: var(--bg-card, #fff);
}
.tr-chip:disabled {
  opacity: 0.6;
  cursor: progress;
}
.tr-note {
  margin: 0;
  color: var(--muted);
  font-size: var(--text-body);
}
.tr-body {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  gap: 12px;
  min-height: 0;
  overflow-y: auto;
}
.tr-art {
  position: relative;
  display: block;
  overflow: hidden;
  border-radius: 12px;
  background: #2a2a2e;
  color: #fff;
}
.tr-art::after {
  content: '';
  position: absolute;
  inset: 0;
  background: linear-gradient(to top, rgb(0 0 0 / 86%), rgb(0 0 0 / 40%) 50%, rgb(0 0 0 / 0%));
  pointer-events: none;
}
.tr-poster::after {
  background: linear-gradient(to top, rgb(0 0 0 / 34%), rgb(0 0 0 / 0%) 40%);
}
.tr-img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.tr-hero {
  position: relative;
  flex: 1 1 170px;
  min-height: 170px;
}
.tr-slide {
  position: absolute;
  inset: 0;
  padding: 0;
  border: 0;
  text-align: left;
  font: inherit;
  cursor: pointer;
  opacity: 0;
  pointer-events: none;
  transition: opacity 0.6s ease;
}
.tr-slide-on {
  opacity: 1;
  pointer-events: auto;
}
.tr-slide:focus-visible,
.tr-tile:focus-visible {
  outline: 2px solid var(--color-primary);
  outline-offset: 2px;
}
.tr-copy {
  position: absolute;
  inset: auto 14px 14px;
  z-index: 1;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 4px;
}
.tr-title {
  font-size: var(--text-strong);
  line-height: 1.1;
  letter-spacing: -0.02em;
}
.tr-line {
  color: rgb(255 255 255 / 90%);
  font-size: var(--text-body);
}
.tr-state {
  margin-top: 4px;
  border-radius: 999px;
  padding: 3px 10px;
  background: rgb(255 255 255 / 20%);
  font-size: var(--text-kicker);
  font-weight: 600;
}
.tr-ask {
  background: rgb(255 255 255 / 88%);
  color: #111;
}
.tr-dots {
  position: absolute;
  top: 10px;
  right: 12px;
  z-index: 2;
  display: flex;
  gap: 6px;
}
.tr-dot {
  width: 7px;
  height: 7px;
  padding: 0;
  border: 0;
  border-radius: 50%;
  background: rgb(255 255 255 / 45%);
  cursor: pointer;
}
.tr-dot-on {
  background: #fff;
}
.tr-rail {
  display: grid;
  grid-auto-flow: column;
  grid-auto-columns: 96px;
  gap: 10px;
  overflow-x: auto;
  scroll-snap-type: x mandatory;
  padding-bottom: 6px;
}
.tr-tile {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
  padding: 0;
  border: 0;
  background: none;
  color: inherit;
  font: inherit;
  text-align: left;
  cursor: pointer;
  scroll-snap-align: start;
}
.tr-poster {
  aspect-ratio: 2 / 3;
}
/* Stands in for artwork that is missing or failed: the title on the art's own background. */
.tr-art-title {
  position: absolute;
  inset: 0;
  z-index: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0.5rem;
  overflow: hidden;
  overflow-wrap: anywhere;
  font-size: var(--text-body);
  font-weight: 700;
  line-height: 1.25;
  text-align: center;
}
/* Backdrop at its own proportions, cropped to fill the banner. A poster-only title shows whole, over a blurred copy. */
.tr-blur {
  object-fit: cover;
  filter: blur(18px) saturate(1.15);
  transform: scale(1.15);
  opacity: 0.8;
}
.tr-whole {
  object-fit: contain;
}
.tr-tile b {
  overflow: hidden;
  font-size: var(--text-body);
  font-weight: 700;
  line-height: 1.25;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.tr-tile small {
  color: var(--muted);
  font-size: var(--text-kicker);
}
@media (prefers-reduced-motion: reduce) {
  .tr-slide {
    transition: none;
  }
}
</style>
