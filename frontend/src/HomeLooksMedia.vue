<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

// One Home widget "look": a media picture (covers, billboard, posters, banners, spotlight or Top 10 rail) drawn from
// the normalised items in homeLooks.js. The grid cell owns the size; this fills it and scrolls inside it.
const props = defineProps({
  look: { type: String, default: '' },
  items: { type: Array, default: () => [] },
  member: { type: Boolean, default: false },
})
const emit = defineEmits(['open', 'more'])
const { t: $t } = useI18n()

// Widget titles: the labels homeLooks.js gives these looks in the picker. The posters, banners and billboard looks
// have no separate title; their artwork and text carry the content.
const TITLE = {
  newCarousel: 'Cover carousel',
  newSpotlight: 'Spotlight',
  trendTop: 'Top 10 films',
  trendTopTv: 'Top 10 series',
  trendMosaic: 'Mosaic',
}
const heading = computed(() => (TITLE[props.look] ? $t(TITLE[props.look]) : ''))

const POSTER = ['poster', 'backdrop', 'hero', 'banner']
const WIDE = ['hero', 'backdrop', 'poster']
const STRIP = ['banner', 'backdrop', 'poster']
const LOGO = ['logo']

// Artwork that failed to load is skipped, so the next candidate (or the text fallback) shows instead.
const failed = reactive(new Set())
function fail(event) {
  const src = event?.target?.getAttribute?.('src')
  if (src) failed.add(src)
}
function art(item, keys) {
  for (const key of keys) {
    const url = item?.[key]
    if (url && !failed.has(url)) return url
  }
  return ''
}
/** Blurred copy of the same artwork behind a letterboxed hero, so nothing is cropped. */
function bgStyle(item) {
  const url = art(item, WIDE)
  return url ? { backgroundImage: `url("${url.replace(/"/g, '%22')}")` } : {}
}

const TYPE_KEY = { movie: 'Film', tv: 'Series' }
/** Second title line: year and Film or Series; falls back to the source's own detail line. */
function metaOf(item) {
  const type = TYPE_KEY[item?.raw?.mediaType] ? $t(TYPE_KEY[item.raw.mediaType]) : ''
  const year = item?.raw?.year
  return [year, type].filter(Boolean).join(' · ') || item?.line || ''
}

const reduced = () => typeof window !== 'undefined' && !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

function open(item, event) {
  emit('open', item, event)
}

const topItems = computed(() => props.items.slice(0, 10))
const spotItems = computed(() => props.items.slice(0, 8))
const pick = ref(0)
const current = computed(() => {
  const list = props.look === 'newBillboard' ? props.items : spotItems.value
  return list[Math.min(pick.value, list.length - 1)] || null
})
function choose(index) {
  pick.value = index
}

// Measured box of the body. Vertical grids are sized from it so that a whole number of rows fits exactly: nothing is
// cut at the top or bottom edge at rest, and rows below the fold are only reached by scrolling.
const GAP = 8
const body = ref(null)
const box = reactive({ w: 0, h: 0 })
function measure() {
  const el = body.value
  if (!el) return
  box.w = el.clientWidth
  box.h = el.clientHeight
}

// Vertical grids keep a strip free under them for the scroll cue, so no tile runs under the chevron.
const CUE = 40
const CUE_LOOKS = ['newPosters', 'newBanners', 'trendMosaic']
const fit = computed(() => {
  const W = box.w
  const H = box.h - (CUE_LOOKS.includes(props.look) ? CUE : 0)
  if (!W || !H) return null
  if (props.look === 'newCarousel') {
    // Whole covers only: the smallest number that lets a cover fit the height, each spanning the strip exactly.
    const S = W - 2 * 54.4
    const G = 12
    let n = 1
    let w = S
    while (n < 30 && w * 1.5 > H - 8) {
      n += 1
      w = (S - (n - 1) * G) / n
    }
    return { cw: w, ch: w * 1.5 }
  }
  if (props.look === 'newPosters') {
    // Posters are 2:3. Rows aim for about 150 px, rounded to a whole number that fits the height.
    const rows = Math.max(1, Math.round((H + GAP) / (150 + GAP)))
    const rowH = (H - GAP * (rows - 1)) / rows
    const tileW = Math.min(W, (rowH * 2) / 3)
    const cols = Math.max(1, Math.floor((W + GAP) / (tileW + GAP)))
    return { cols, rowH, tileW }
  }
  if (props.look === 'trendMosaic') {
    // Tall tiles (2:3): four columns, or two on a narrow box. The first title spans two by two.
    const cols = W >= 360 ? 4 : 2
    const cw = (W - GAP * (cols - 1)) / cols
    const rows = Math.max(1, Math.round((H + GAP) / (cw * 1.5 + GAP)))
    const rowH = (H - GAP * (rows - 1)) / rows
    return { cols, cw, rowH, big: cols >= 2 && rows >= 2 }
  }
  if (props.look === 'newBanners') {
    // Banners keep 16:9 and follow the width; when the box is too short they follow the height instead.
    let h = (W * 9) / 16
    let w = W
    if (h > H) {
      h = H
      w = (H * 16) / 9
    }
    const rows = Math.max(1, Math.floor((H + GAP) / (h + GAP)))
    const boxH = rows * h + GAP * (rows - 1)
    return { stripW: Math.min(w, W), stripH: h, boxH, top: (H - boxH) / 2, left: (W - Math.min(w, W)) / 2 }
  }
  return null
})

const gridStyle = computed(() => {
  const f = fit.value
  if (!f) return {}
  if (props.look === 'newPosters') {
    return {
      gridTemplateColumns: `repeat(${f.cols}, ${f.tileW}px)`,
      gridAutoRows: `${f.rowH}px`,
    }
  }
  return {
    gridTemplateColumns: `repeat(${f.cols}, ${f.cw}px)`,
    gridAutoRows: `${f.rowH}px`,
  }
})
// Top 10: the width sets the tile size, so a whole number of rank-and-poster pairs fills the row exactly.
const topFit = computed(() => {
  const W = box.w
  const H = box.h
  if (!W || !H || !['trendTop', 'trendTopTv'].includes(props.look)) return null
  const hMax = H - 16
  const avail = W - 32 + 5.6
  const itemW = (h) => 0.62 * Math.min(0.46 * h, 144) + (h * 2) / 3 + 5.6
  const widest = (n) => {
    let lo = 0
    let hi = 1000
    for (let i = 0; i < 40; i += 1) {
      const mid = (lo + hi) / 2
      if (n * itemW(mid) <= avail) lo = mid
      else hi = mid
    }
    return lo
  }
  for (let n = 2; n <= 30; n += 1) {
    const h = widest(n)
    if (h <= hMax) return { h, num: Math.min(0.46 * h, 144) }
  }
  return null
})
const topStyle = computed(() => {
  const f = topFit.value
  return f ? { '--hm-h': `${f.h}px`, '--hm-num': `${f.num}px` } : {}
})
const coverStyle = computed(() => {
  const f = fit.value
  return f && props.look === 'newCarousel' ? { width: `${f.cw}px`, height: `${f.ch}px` } : {}
})

const stripsStyle = computed(() => {
  const f = fit.value
  if (!f) return {}
  return { top: `${f.top}px`, height: `${f.boxH}px`, left: `${f.left}px`, right: 'auto', width: `${f.stripW}px` }
})
const stripStyle = computed(() => {
  const f = fit.value
  return f ? { height: `${f.stripH}px`, width: `${f.stripW}px` } : {}
})

// Scrollers: one ref serves whichever look is showing. Vertical ones get a cue at the bottom, horizontal at the end.
const scroller = ref(null)
const more = ref(false)
const midIndex = ref(0)
const vertical = computed(() => ['newPosters', 'newBanners', 'trendMosaic'].includes(props.look))

function check() {
  const el = scroller.value
  if (!el) {
    more.value = false
    return
  }
  const pos = vertical.value ? el.scrollTop : el.scrollLeft
  const view = vertical.value ? el.clientHeight : el.clientWidth
  const total = vertical.value ? el.scrollHeight : el.scrollWidth
  more.value = total - (pos + view) > 4
  // Near the end, or not filling the box: ask for the next page. The parent does nothing when none is left.
  if (total - (pos + view) <= view) emit('more')
}

// The cover nearest the middle of the carousel is drawn large.
function updateMid() {
  const el = scroller.value
  if (!el || props.look !== 'newCarousel') return
  const centre = el.scrollLeft + el.clientWidth / 2
  let best = 0
  let gap = Infinity
  Array.from(el.children).forEach((node, i) => {
    const d = Math.abs(node.offsetLeft + node.offsetWidth / 2 - centre)
    if (d < gap) {
      gap = d
      best = i
    }
  })
  midIndex.value = best
}

function onScroll() {
  check()
  updateMid()
}

function step(dir) {
  const el = scroller.value
  const kids = el ? el.children : []
  const target = kids[Math.min(kids.length - 1, Math.max(0, midIndex.value + dir))]
  target?.scrollIntoView({ inline: 'center', block: 'nearest', behavior: reduced() ? 'auto' : 'smooth' })
}

let ro = null
watch(scroller, (el) => {
  ro?.disconnect()
  if (el) ro?.observe(el)
  nextTick(() => {
    check()
    updateMid()
  })
})
watch(
  () => [props.look, props.items],
  () => {
    pick.value = 0
    midIndex.value = 0
    nextTick(() => {
      measure()
      check()
      updateMid()
    })
  },
)
onMounted(() => {
  measure()
  if (typeof ResizeObserver !== 'undefined') {
    ro = new ResizeObserver(() => {
      measure()
      check()
      updateMid()
    })
    if (scroller.value) ro.observe(scroller.value)
    if (body.value) ro.observe(body.value)
  }
  check()
  updateMid()
})
onBeforeUnmount(() => ro?.disconnect())
</script>

<template>
  <article class="home-card glass-card hm" :class="{ 'is-bleed': look === 'newSpotlight' || look === 'trendSpotlight', 'is-member': member }" :data-look="look">
    <header v-if="heading" class="home-widget-head hm-head">
      <h3 :title="heading">{{ heading }}</h3>
    </header>
    <div ref="body" class="hm-body">
      <p v-if="!items.length" class="hm-empty">{{ $t('Nothing here yet') }}</p>

      <!-- New: cover carousel -->
      <div v-else-if="look === 'newCarousel'" class="hm-wrap">
        <div ref="scroller" class="hm-scroll hm-cov" tabindex="0" role="group" :aria-label="$t('Scroll for more')" @scroll="onScroll">
          <button
            v-for="(item, i) in items"
            :key="item.key"
            type="button"
            class="hm-cv"
            :class="{ 'is-mid': i === midIndex }"
            :style="coverStyle"
            :title="item.title"
            :aria-label="item.title"
            @click="open(item, $event)"
          >
            <img v-if="art(item, POSTER)" :src="art(item, POSTER)" alt="" loading="lazy" decoding="async" class="hm-img" @error="fail" />
            <span v-else class="hm-ph">{{ item.title }}</span>
            <span class="hm-tt"><strong>{{ item.title }}</strong><span v-if="metaOf(item)">{{ metaOf(item) }}</span></span>
          </button>
        </div>
        <button type="button" class="hm-arrow hm-arrow--prev" :aria-label="$t('Previous cover')" @click="step(-1)">
          <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M15 6l-6 6 6 6" /></svg>
        </button>
        <button type="button" class="hm-arrow hm-arrow--next" :aria-label="$t('Next cover')" @click="step(1)">
          <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M9 6l6 6-6 6" /></svg>
        </button>
      </div>

      <!-- New: billboard with a poster row that changes it -->
      <template v-else-if="look === 'newBillboard' && current">
        <button type="button" class="hm-bb" :aria-label="current.title" @click="open(current, $event)">
          <span class="hm-bg" aria-hidden="true" :style="bgStyle(current)"></span>
          <img v-if="art(current, WIDE)" :src="art(current, WIDE)" alt="" loading="lazy" decoding="async" class="hm-img" @error="fail" />
          <span v-else class="hm-ph hm-ph-title" aria-hidden="true">{{ current.title }}</span>
          <span class="hm-shade" aria-hidden="true"></span>
          <img
            v-if="art(current, WIDE) && art(current, LOGO)"
            :src="art(current, LOGO)"
            alt=""
            loading="lazy"
            decoding="async"
            class="hm-logo hm-bb-logo"
            @error="fail"
          />
          <strong v-else-if="art(current, WIDE)" class="hm-bb-title">{{ current.title }}</strong>
          <span v-if="current.line" class="hm-on hm-bb-line">{{ current.line }}</span>
        </button>
        <div class="hm-wrap hm-wrap--row">
          <div ref="scroller" class="hm-scroll hm-bbrow" tabindex="0" role="group" :aria-label="$t('Scroll for more')" @scroll="onScroll">
            <button
              v-for="(item, i) in items"
              :key="item.key"
              type="button"
              class="hm-bbp"
              :class="{ 'is-on': i === pick }"
              :aria-pressed="String(i === pick)"
              :title="item.title"
              :aria-label="item.title"
              @click="choose(i)"
            >
              <img v-if="art(item, POSTER)" :src="art(item, POSTER)" alt="" loading="lazy" decoding="async" class="hm-img" @error="fail" />
              <span v-else class="hm-ph">{{ item.title }}</span>
            </button>
          </div>
          <span class="hm-cue hm-cue--x" :class="{ 'is-on': more }" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M9 6l6 6-6 6" /></svg></span>
        </div>
      </template>

      <!-- New: poster grid. Whole rows only; they snap when scrolled. -->
      <div v-else-if="look === 'newPosters'" class="hm-wrap">
        <div ref="scroller" class="hm-scroll hm-scroll--cue hm-grid" :style="gridStyle" tabindex="0" role="group" :aria-label="$t('Scroll for more')" @scroll="onScroll">
          <button v-for="item in items" :key="item.key" type="button" class="hm-gp" :title="item.title" :aria-label="item.title" @click="open(item, $event)">
            <img v-if="art(item, POSTER)" :src="art(item, POSTER)" alt="" loading="lazy" decoding="async" class="hm-img" @error="fail" />
            <span v-else class="hm-ph">{{ item.title }}</span>
          </button>
        </div>
        <span class="hm-cue hm-cue--y" :class="{ 'is-on': more }" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M6 9l6 6 6-6" /></svg></span>
      </div>

      <!-- New: stacked banners, 16:9 and whole -->
      <div v-else-if="look === 'newBanners'" class="hm-wrap">
        <div ref="scroller" class="hm-scroll hm-scroll--cue hm-strips" :style="stripsStyle" tabindex="0" role="group" :aria-label="$t('Scroll for more')" @scroll="onScroll">
          <button v-for="item in items" :key="item.key" type="button" class="hm-strip" :style="stripStyle" :title="item.title" :aria-label="item.title" @click="open(item, $event)">
            <img v-if="art(item, STRIP)" :src="art(item, STRIP)" alt="" loading="lazy" decoding="async" class="hm-img" @error="fail" />
            <span v-else class="hm-ph">{{ item.title }}</span>
            <span class="hm-shade" aria-hidden="true"></span>
            <span class="hm-on hm-strip-text">
              <strong>{{ item.title }}</strong>
              <span v-if="item.line">{{ item.line }}</span>
            </span>
          </button>
        </div>
        <span class="hm-cue hm-cue--y" :class="{ 'is-on': more }" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M6 9l6 6 6-6" /></svg></span>
      </div>

      <!-- New and trending: full-bleed spotlight with dots -->
      <template v-else-if="(look === 'newSpotlight' || look === 'trendSpotlight') && current">
        <button type="button" class="hm-spot" :aria-label="current.title" @click="open(current, $event)">
          <span class="hm-bg" aria-hidden="true" :style="bgStyle(current)"></span>
          <img v-if="art(current, WIDE)" :src="art(current, WIDE)" alt="" loading="lazy" decoding="async" class="hm-img" @error="fail" />
          <span v-else class="hm-ph hm-ph-title" aria-hidden="true">{{ current.title }}</span>
          <span class="hm-shade" aria-hidden="true"></span>
          <span class="hm-tag">{{ look === 'trendSpotlight' ? $t('Top pick') : $t('New') }}</span>
          <img
            v-if="art(current, WIDE) && art(current, LOGO)"
            :src="art(current, LOGO)"
            alt=""
            loading="lazy"
            decoding="async"
            class="hm-logo hm-spot-logo"
            @error="fail"
          />
          <strong v-else-if="art(current, WIDE)" class="hm-spot-title">{{ current.title }}</strong>
          <span v-if="current.line" class="hm-spot-line">{{ current.line }}</span>
        </button>
        <div class="hm-dots">
          <button
            v-for="(item, i) in spotItems"
            :key="item.key"
            type="button"
            class="hm-dot"
            :aria-label="$t('Show title {n}', { n: i + 1 })"
            :aria-pressed="String(i === pick)"
            @click="choose(i)"
          ></button>
        </div>
      </template>

      <!-- Trending: Top 10 with outlined numerals -->
      <div v-else-if="look === 'trendTop' || look === 'trendTopTv'" class="hm-wrap">
        <div ref="scroller" class="hm-scroll hm-top" tabindex="0" role="group" :aria-label="$t('Scroll for more')" :style="topStyle" @scroll="onScroll">
          <div v-for="(item, i) in topItems" :key="item.key" class="hm-t">
            <span class="hm-num" aria-hidden="true">{{ i + 1 }}</span>
            <button type="button" class="hm-tp" :title="item.title" :aria-label="$t('{n}. {title}', { n: i + 1, title: item.title })" @click="open(item, $event)">
              <img v-if="art(item, POSTER)" :src="art(item, POSTER)" alt="" loading="lazy" decoding="async" class="hm-img" @error="fail" />
              <span v-else class="hm-ph">{{ item.title }}</span>
              <span class="hm-tt"><strong>{{ item.title }}</strong><span v-if="metaOf(item)">{{ metaOf(item) }}</span></span>
            </button>
            <span v-if="item.inLibrary" class="hm-lib" role="img" :aria-label="$t('In your library')" :title="$t('In your library')">
              <svg viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7.5" /></svg>
            </span>
          </div>
        </div>
        <span class="hm-cue hm-cue--x" :class="{ 'is-on': more }" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M9 6l6 6-6 6" /></svg></span>
      </div>

      <!-- Trending: one large poster with small ones around it. Whole rows only. -->
      <div v-else-if="look === 'trendMosaic'" class="hm-wrap">
        <div ref="scroller" class="hm-scroll hm-scroll--cue hm-mosaic" :style="gridStyle" tabindex="0" role="group" :aria-label="$t('Scroll for more')" @scroll="onScroll">
          <button
            v-for="(item, i) in items"
            :key="item.key"
            type="button"
            class="hm-mtile"
            :class="{ 'is-big': i === 0 && fit?.big }"
            :title="item.title"
            :aria-label="item.title"
            @click="open(item, $event)"
          >
            <img v-if="art(item, POSTER)" :src="art(item, POSTER)" alt="" loading="lazy" decoding="async" class="hm-img" @error="fail" />
            <span v-else class="hm-ph">{{ item.title }}</span>
            <span class="hm-tt"><strong>{{ item.title }}</strong><span v-if="metaOf(item)">{{ metaOf(item) }}</span></span>
          </button>
        </div>
        <span class="hm-cue hm-cue--y" :class="{ 'is-on': more }" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M6 9l6 6 6-6" /></svg></span>
      </div>
    </div>
  </article>
</template>

<style scoped>
.hm {
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  height: 100%;
  min-width: 0;
  gap: 0;
  padding: 0.9rem;
  overflow: hidden;
  color: var(--text-main);
}
.hm.is-bleed {
  padding: 0;
}
.hm-head {
  flex: 0 0 auto;
  margin-bottom: 0.5rem;
  min-width: 0;
}
.hm.is-bleed .hm-head {
  padding: 0.9rem 0.9rem 0;
  margin-bottom: 0.5rem;
}
.hm-head h3 {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.hm-body {
  position: relative;
  flex: 1 1 auto;
  min-width: 0;
  min-height: 0;
  container: hm / size;
}
.hm-empty {
  position: absolute;
  inset: 0;
  margin: 0;
  display: grid;
  place-items: center;
  color: var(--text-muted);
  font-size: var(--text-body);
  text-align: center;
}
.hm-wrap {
  position: absolute;
  inset: 0;
  min-width: 0;
  min-height: 0;
}
.hm-wrap--row {
  top: auto;
  height: 36cqh;
  min-height: 4.5rem;
  bottom: 0;
}
.hm-scroll {
  position: absolute;
  inset: 0;
  overflow: auto;
  overscroll-behavior: contain;
  scrollbar-width: none;
}
.hm-scroll::-webkit-scrollbar {
  display: none;
}
.hm svg {
  width: 1rem;
  height: 1rem;
  flex: none;
  fill: none;
  stroke: currentColor;
  stroke-width: 2;
  stroke-linecap: round;
  stroke-linejoin: round;
}
:where(.hm) button {
  position: relative;
  overflow: hidden;
  margin: 0;
  padding: 0;
  border: 0;
  background: none;
  color: inherit;
  font: inherit;
  text-align: inherit;
  cursor: pointer;
}
.hm button:focus-visible,
.hm-scroll:focus-visible {
  outline: 2px solid var(--color-primary);
  outline-offset: 2px;
}

/* Artwork, fallbacks and scrims. Art is never cropped: it is fitted, and the empty space is filled behind it. */
.hm-img {
  position: absolute;
  inset: 0;
  display: block;
  width: 100%;
  height: 100%;
  object-fit: contain;
}
.hm-bg {
  position: absolute;
  inset: -4%;
  background-size: cover;
  background-position: center;
  filter: blur(22px) saturate(1.15);
  opacity: 0.55;
  pointer-events: none;
}
.hm-ph,
.hm-ph-bg {
  position: absolute;
  inset: 0;
  display: grid;
  place-items: center;
  padding: 0.4rem;
  overflow: hidden;
  text-align: center;
  font-size: var(--text-kicker);
  color: var(--text-main);
  background: var(--bg-surface-elevated);
}
/* Artwork missing on a large card: the title itself, centred on a plain surface. */
.hm-ph-title {
  padding: 1rem;
  font-size: var(--text-strong);
  font-weight: 800;
  line-height: 1.15;
  overflow-wrap: anywhere;
}
.hm-shade {
  position: absolute;
  inset: 0;
  pointer-events: none;
  background: linear-gradient(0deg, rgb(0 0 0 / 0.82), rgb(0 0 0 / 0.05) 62%);
}
.hm-on {
  color: #fff;
  text-shadow: 0 1px 6px rgb(0 0 0 / 0.65);
}
/* Title strip under a tile: one or two lines, year and Film or Series beneath. */
.hm-tt {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 1;
  display: flex;
  flex-direction: column;
  gap: 1px;
  padding: 1.6rem 0.4rem 0.35rem;
  background: linear-gradient(0deg, rgb(0 0 0 / 0.88), rgb(0 0 0 / 0.5) 55%, transparent);
  color: #fff;
  text-align: left;
  font-size: var(--text-kicker);
  line-height: 1.15;
  pointer-events: none;
}
.hm-tt strong {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  font-weight: 700;
}
.hm-tt span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  opacity: 0.85;
}
.hm-logo {
  position: absolute;
  left: 6%;
  bottom: 24%;
  width: 46%;
  height: 30%;
  object-fit: contain;
  object-position: left bottom;
  filter: drop-shadow(0 2px 8px rgb(0 0 0 / 0.7));
}
.hm-tag {
  position: absolute;
  z-index: 1;
  top: 0.7rem;
  left: 0.7rem;
  padding: 2px 9px;
  border-radius: 999px;
  background: rgb(0 0 0 / 0.72);
  color: #fff;
  font-size: var(--text-kicker);
  font-weight: 700;
  white-space: nowrap;
}

/* Cues and arrows: a small chip when more items lie beyond the edge. */
.hm-cue {
  position: absolute;
  right: 0.35rem;
  top: 50%;
  z-index: 2;
  translate: 0 -50%;
  display: grid;
  place-items: center;
  width: 1.9rem;
  height: 1.9rem;
  border-radius: 999px;
  background: var(--bg-surface-elevated);
  color: var(--text-main);
  border: 1px solid var(--border-subtle);
  opacity: 0;
  pointer-events: none;
  transition: opacity 0.3s ease;
}
.hm-cue.is-on {
  opacity: 1;
}
.hm-cue--y {
  top: auto;
  right: auto;
  bottom: 0.35rem;
  left: 50%;
  translate: -50% 0;
}
.hm-arrow {
  position: absolute;
  top: 50%;
  z-index: 3;
  translate: 0 -50%;
  display: grid;
  place-items: center;
  width: 2.75rem;
  height: 2.75rem;
  border-radius: 999px;
  background: var(--bg-surface-elevated);
  color: var(--text-main);
  border: 1px solid var(--border-subtle);
}
.hm-arrow--prev {
  left: 0.3rem;
}
.hm-arrow--next {
  right: 0.3rem;
}

/* New: covers. The arrows sit in gutters beside the strip, so no cover slides under them. */
.hm-cov {
  left: 3.4rem;
  right: 3.4rem;
  display: flex;
  align-items: center;
  justify-content: safe center;
  gap: 12px;
  padding: 0;
  scroll-snap-type: x mandatory;
  scrollbar-width: none;
}
.hm-cov::-webkit-scrollbar {
  display: none;
}
.hm-cv {
  flex: 0 0 auto;
  border-radius: 16px;
  scroll-snap-align: center;
  opacity: 0.9;
  box-shadow: 0 14px 26px -12px rgb(0 0 0 / 0.7);
  transition: opacity 0.25s ease;
}
.hm-cv.is-mid {
  opacity: 1;
}
.hm-scroll--cue {
  bottom: 40px;
}

/* New: billboard */
.hm-bb {
  position: absolute;
  left: 0;
  right: 0;
  top: 0;
  bottom: calc(38cqh + 0.5rem);
  border-radius: 16px;
}
.hm-bb-logo {
  left: 5%;
  top: 14%;
  bottom: auto;
  width: 46%;
  height: 34%;
}
.hm-bb-title {
  position: absolute;
  left: 5%;
  top: 14%;
  right: 30%;
  font-size: clamp(1.1rem, 12cqh, 2.2rem);
  font-weight: 800;
  line-height: 1.05;
  color: #fff;
  text-shadow: 0 1px 6px rgb(0 0 0 / 0.65);
}
.hm-bb-line {
  position: absolute;
  left: 5%;
  bottom: 0.7rem;
  font-size: var(--text-kicker);
  font-weight: 600;
}
.hm-bbrow {
  display: flex;
  align-items: flex-end;
  justify-content: safe center;
  gap: 0.45rem;
  padding: 0.3rem 0.5rem;
}
.hm-bbp {
  flex: 0 0 auto;
  box-sizing: border-box;
  width: auto;
  height: calc(100% - 0.2rem);
  max-height: 100%;
  aspect-ratio: 2 / 3;
  border-radius: 9px;
  border: 2px solid transparent;
  box-shadow: 0 6px 14px -8px rgb(0 0 0 / 0.6);
  transition: transform 0.2s ease;
}
.hm-bbp.is-on {
  border-color: var(--color-primary);
  transform: translateY(-3px);
}

/* New: posters and banners. Rows are sized from the box in script (whole rows only). */
.hm-grid {
  display: grid;
  justify-content: center;
  align-content: start;
  gap: 8px;
  padding: 0;
  scroll-snap-type: y mandatory;
}
.hm-gp {
  scroll-snap-align: start;
  border-radius: 10px;
  box-shadow: 0 6px 14px -8px rgb(0 0 0 / 0.6);
  background: var(--bg-surface-elevated);
}
.hm-strips {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 0;
  scroll-snap-type: y mandatory;
}
.hm-strip {
  flex: 0 0 auto;
  scroll-snap-align: start;
  border-radius: 12px;
  background: var(--bg-surface-elevated);
}
.hm-strip-text {
  position: absolute;
  left: 0.7rem;
  right: 0.7rem;
  bottom: 0.5rem;
  z-index: 1;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
  min-width: 0;
  text-align: left;
  font-size: var(--text-kicker);
}
.hm-strip-text strong {
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: var(--text-body);
  font-weight: 700;
}

/* New and trending: spotlight */
.hm-spot {
  position: absolute;
  inset: 0;
  display: block;
  width: 100%;
  height: 100%;
}
.hm-spot-logo {
  left: 6%;
  bottom: 24%;
}
.hm-spot-title {
  position: absolute;
  left: 6%;
  bottom: 26%;
  right: 30%;
  font-size: clamp(1.2rem, 14cqh, 2.4rem);
  font-weight: 800;
  line-height: 1.05;
  color: #fff;
  text-shadow: 0 1px 6px rgb(0 0 0 / 0.65);
}
.hm-spot-line {
  position: absolute;
  left: 6%;
  bottom: 18%;
  color: #fff;
  font-size: var(--text-kicker);
  text-shadow: 0 1px 6px rgb(0 0 0 / 0.65);
}
.hm-dots {
  position: absolute;
  left: 6%;
  bottom: 0.4rem;
  z-index: 2;
  display: flex;
  gap: 0;
}
.hm-dot {
  display: grid;
  place-items: center;
  width: 1.5rem;
  height: 1.5rem;
  overflow: visible;
}
.hm-dot::before {
  content: '';
  width: 0.5rem;
  height: 0.5rem;
  border-radius: 999px;
  background: rgb(255 255 255 / 0.5);
  transition: width 0.2s ease;
}
.hm-dot[aria-pressed='true']::before {
  width: 1.5rem;
  background: #fff;
}

/* Trending: Top 10. One row that scrolls sideways only; numbers and posters fit the widget's height. */
.hm-top {
  --hm-num: min(46cqh, 9rem);
  --hm-h: 100%;
  box-sizing: border-box;
  display: flex;
  align-items: center;
  overflow-x: auto;
  overflow-y: hidden;
  padding: 0.6rem 1rem 0.4rem;
}
.hm-t {
  position: relative;
  flex: 0 0 auto;
  height: var(--hm-h);
  margin-right: 0.35rem;
  padding-left: calc(var(--hm-num) * 0.62);
}
.hm-num {
  position: absolute;
  left: 0;
  bottom: 0;
  z-index: 0;
  font-size: var(--hm-num);
  font-weight: 800;
  line-height: 0.9;
  letter-spacing: -0.04em;
  color: transparent;
  -webkit-text-stroke: 2px var(--color-primary);
  pointer-events: none;
}
.hm-tp {
  z-index: 1;
  height: 100%;
  aspect-ratio: 2 / 3;
  border-radius: 10px;
  box-shadow: 0 6px 14px -8px rgb(0 0 0 / 0.6);
  background: var(--bg-surface-elevated);
}
.hm-lib {
  position: absolute;
  top: 0.35rem;
  left: calc(var(--hm-num) * 0.62 + 0.35rem);
  z-index: 2;
  display: grid;
  place-items: center;
  width: 1.4rem;
  height: 1.4rem;
  border-radius: 999px;
  background: rgb(0 0 0 / 0.6);
  color: var(--text-success);
}
.hm-lib svg {
  width: 0.9rem;
  height: 0.9rem;
  stroke-width: 3;
}

/* Trending: mosaic. Tracks are set in script; the large title spans two by two. */
.hm-mosaic {
  display: grid;
  justify-content: center;
  align-content: start;
  gap: 8px;
  padding: 0;
  scroll-snap-type: y mandatory;
}
.hm-mtile {
  scroll-snap-align: start;
  border-radius: 10px;
  background: var(--bg-surface-elevated);
  box-shadow: 0 6px 14px -8px rgb(0 0 0 / 0.6);
}
.hm-mtile.is-big {
  grid-column: span 2;
  grid-row: span 2;
}

@media (prefers-reduced-motion: reduce) {
  .hm-cv,
  .hm-bbp,
  .hm-dot::before,
  .hm-cue {
    transition: none;
  }
}
</style>
