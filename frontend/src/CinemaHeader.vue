<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import HomeGreeting from './HomeGreeting.vue'
import { hueOfImage, shortestHue, shouldRoll } from './picture.js'

const ROLL_MS = 9000

const props = defineProps({
  /** ``null`` while loading; ``[]`` leaves only the greeting and the search. */
  items: { type: Array, default: null },
  name: { type: String, default: '' },
  summary: { type: String, default: '' },
  canInfo: { type: Function, default: () => true },
  /** Search results are open: they must cover the grid below. */
  raise: Boolean,
})
const emit = defineEmits(['info'])

const index = ref(0)
const current = computed(() => props.items?.[index.value] || null)
// Room is held for a quick answer only; a media server that hangs leaves no empty band.
const slow = ref(false)
const slowTimer = setTimeout(() => (slow.value = true), 1500)
const hasTitles = computed(() => (props.items ? !!props.items.length : !slow.value))
watch(
  () => props.items,
  () => (index.value = 0),
)

const motion = window.matchMedia('(prefers-reduced-motion: reduce)')
const reducedMotion = ref(motion.matches)
const hidden = ref(document.hidden)
const pointed = ref(false)
const focused = ref(false)
const onMotion = () => (reducedMotion.value = motion.matches)
const onVisibility = () => (hidden.value = document.hidden)
motion.addEventListener('change', onMotion)
document.addEventListener('visibilitychange', onVisibility)

// A mouse click leaves focus on a thumbnail; only keyboard focus (and typing) holds the header.
function onFocusIn(event) {
  focused.value = event.target.matches(':focus-visible')
}
function onFocusOut(event) {
  if (!event.currentTarget.contains(event.relatedTarget)) focused.value = false
}

let timer = 0
const rolling = computed(() =>
  shouldRoll({
    count: props.items?.length || 0,
    reducedMotion: reducedMotion.value,
    hidden: hidden.value,
    held: pointed.value || focused.value,
  }),
)
watch(
  [rolling, index],
  () => {
    clearTimeout(timer)
    if (rolling.value)
      timer = setTimeout(() => (index.value = (index.value + 1) % props.items.length), ROLL_MS)
  },
  { immediate: true },
)
onBeforeUnmount(() => {
  clearTimeout(timer)
  clearTimeout(slowTimer)
  motion.removeEventListener('change', onMotion)
  document.removeEventListener('visibilitychange', onVisibility)
})

const broken = ref(new Set())
function markBroken(url) {
  broken.value = new Set(broken.value).add(url)
}

// The accent follows the picture; one without colour keeps the previous one.
watch(
  () => current.value?.backdropUrl,
  async (url) => {
    if (!url) return
    const hue = await hueOfImage(url)
    if (hue === null || url !== current.value?.backdropUrl) return
    const root = document.documentElement.style
    const from = parseFloat(root.getPropertyValue('--cinema-h')) || 250
    root.setProperty('--cinema-h', String(shortestHue(from, hue)))
  },
  { immediate: true },
)
</script>

<template>
  <section
    class="cinema-header"
    :class="{ 'is-plain': !hasTitles, 'is-raised': raise }"
    @pointerenter="pointed = true"
    @pointerleave="pointed = false"
    @focusin="onFocusIn"
    @focusout="onFocusOut"
  >
    <div v-if="hasTitles" class="cinema-art" aria-hidden="true">
      <Transition name="cinema-fade">
        <img
          v-if="current && !broken.has(current.backdropUrl)"
          :key="current.id"
          :src="current.backdropUrl"
          alt=""
          @error="markBroken(current.backdropUrl)"
        />
      </Transition>
    </div>
    <div class="cinema-search">
      <slot name="search" />
    </div>
    <div class="cinema-now">
      <HomeGreeting :name="name" :summary="summary" />
      <template v-if="current">
        <div class="cinema-title">
          <img
            v-if="current.logoUrl && !broken.has(current.logoUrl)"
            :key="current.logoUrl"
            :src="current.logoUrl"
            :alt="current.title"
            @error="markBroken(current.logoUrl)"
          />
          <h2 v-else>{{ current.title }}</h2>
        </div>
        <p class="cinema-meta">
          <template v-if="current.year">
            {{
              current.mediaType === 'movie'
                ? $t('Film from {year}', { year: current.year })
                : $t('Series from {year}', { year: current.year })
            }}
          </template>
          <template v-else>{{ current.mediaType === 'movie' ? $t('Film') : $t('Series') }}</template>
        </p>
        <div class="cinema-actions">
          <a
            v-if="current.playUrl"
            class="cinema-play"
            :href="current.playUrl"
            target="_blank"
            rel="noopener noreferrer"
          >
            {{ $t('Play') }}
          </a>
          <button v-if="canInfo(current)" type="button" class="cinema-more" @click="emit('info', current)">
            {{ $t('More info') }}
          </button>
        </div>
      </template>
    </div>
    <div v-if="items?.length > 1" class="cinema-queue">
      <button
        v-for="(item, i) in items"
        :key="item.id"
        type="button"
        :class="{ 'is-on': i === index }"
        :aria-label="item.title"
        :aria-current="i === index || undefined"
        :title="item.title"
        @click="index = i"
      >
        <img
          v-if="!broken.has(item.thumbUrl || item.backdropUrl)"
          :src="item.thumbUrl || item.backdropUrl"
          alt=""
          loading="lazy"
          @error="markBroken(item.thumbUrl || item.backdropUrl)"
        />
      </button>
    </div>
  </section>
</template>

<style scoped>
/* Edge to edge inside the page: undoes the content wrapper's padding. At the top only when nothing is above. */
.cinema-header {
  --field: var(--cinema-field);
  position: relative;
  z-index: 1;
  height: 450px;
  margin: 0 calc(-1 * clamp(0.85rem, 3vw, 1.75rem)) 1rem;
}
.cinema-header:first-child {
  margin-top: calc(-1 * clamp(1rem, 2.5vw, 2rem));
}
.cinema-header:is(:focus-within, .is-raised) {
  z-index: 30;
}
.cinema-art {
  position: absolute;
  inset: 0;
  overflow: hidden;
}
.cinema-art img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
  object-position: center 18%;
  animation: cinema-drift 14s ease-out forwards;
}
.cinema-art::after {
  content: '';
  position: absolute;
  inset: 0;
  background:
    linear-gradient(90deg, var(--field) 0%, oklch(0.165 0.014 var(--cinema-h) / 0.78) 26%, transparent 58%),
    linear-gradient(0deg, var(--field) 0%, transparent 45%),
    linear-gradient(180deg, oklch(0.1 0.01 var(--cinema-h) / 0.65), transparent 28%);
}
@keyframes cinema-drift {
  from {
    transform: scale(1.07);
  }
  to {
    transform: scale(1);
  }
}
.cinema-fade-enter-active,
.cinema-fade-leave-active {
  transition: opacity 1.6s ease;
}
.cinema-fade-enter-from,
.cinema-fade-leave-to {
  opacity: 0;
}
.cinema-search {
  position: absolute;
  z-index: 3;
  top: 1.25rem;
  right: clamp(0.85rem, 3vw, 2.5rem);
  /* Wide enough for the longer Dutch and German prompts. */
  width: min(520px, 50%);
  height: 3.25rem;
}
.cinema-now {
  position: absolute;
  z-index: 2;
  left: clamp(0.85rem, 3vw, 2.5rem);
  bottom: 20px;
  width: min(600px, 60%);
}
.cinema-now :deep(.home-hero) {
  align-items: flex-start;
  text-align: left;
  gap: 0.15rem;
  height: auto;
  padding: 0;
  /* In a widget it is sized by its tile; here its own text gives it its height. */
  container-type: normal;
  text-shadow: 0 1px 8px rgb(0 0 0 / 0.9);
}
.cinema-now :deep(.home-hero-date) {
  display: none;
}
.cinema-now :deep(.home-hero-title) {
  font-size: 0.95rem;
  font-weight: 500;
  letter-spacing: 0;
}
.cinema-title {
  display: flex;
  align-items: flex-end;
  height: 140px;
}
.cinema-title img {
  max-width: min(380px, 100%);
  max-height: 135px;
  filter: drop-shadow(0 4px 22px rgb(0 0 0 / 0.65));
}
.cinema-title h2 {
  margin: 0;
  font-size: 46px;
  font-weight: 800;
  line-height: 0.98;
  letter-spacing: -0.03em;
  text-wrap: balance;
  overflow-wrap: anywhere;
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  overflow: hidden;
}
.cinema-meta {
  margin: 12px 0 14px;
  font-size: var(--text-ui);
  color: var(--text-muted);
}
.cinema-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  min-height: 2.75rem;
}
.cinema-play,
.cinema-more {
  display: inline-flex;
  align-items: center;
  min-height: 2.75rem;
  padding: 0 1.4rem;
  border: 0;
  border-radius: 10px;
  font: inherit;
  font-weight: 700;
  text-decoration: none;
  cursor: pointer;
}
.cinema-play {
  color: var(--cinema-ink);
  background: var(--cinema-accent);
}
.cinema-more {
  color: var(--text-heading);
  background: oklch(0.97 0.01 var(--cinema-h) / 0.16);
}
.cinema-queue {
  position: absolute;
  z-index: 2;
  right: clamp(0.85rem, 3vw, 2.5rem);
  bottom: 22px;
  display: flex;
  gap: 8px;
}
.cinema-queue button {
  position: relative;
  width: 96px;
  height: 54px;
  padding: 0;
  overflow: hidden;
  border: 0;
  border-radius: 8px;
  background: var(--cinema-surface);
  opacity: 0.65;
  cursor: pointer;
  transition:
    width 240ms ease,
    opacity 240ms ease;
}
.cinema-queue button.is-on {
  width: 128px;
  opacity: 1;
  box-shadow: inset 0 -3px 0 var(--cinema-accent);
}
.cinema-queue button img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.cinema-queue button.is-on img {
  height: calc(100% - 3px);
  display: block;
}

/* No titles: only the greeting and the search, on the plain field. */
.cinema-header.is-plain {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  height: auto;
  margin: 0 0 1rem;
}
.cinema-header.is-plain :is(.cinema-now, .cinema-search) {
  position: static;
}
.cinema-header.is-plain .cinema-search {
  order: 2;
  width: min(440px, 100%);
}
.cinema-header.is-plain :deep(.home-hero-title) {
  font-size: 1.6rem;
  font-weight: 800;
}

/* Below this the thumbnails would run into the title. */
@media (max-width: 1100px) {
  .cinema-queue {
    bottom: 26px;
  }
  .cinema-queue button {
    width: 20px;
    height: 5px;
    border-radius: 3px;
    background: rgb(255 255 255 / 0.4);
    opacity: 1;
  }
  .cinema-queue button.is-on {
    width: 36px;
    box-shadow: none;
    background: var(--cinema-accent);
  }
  .cinema-queue img {
    display: none;
  }
}
@media (max-width: 760px) {
  .cinema-header:not(.is-plain) {
    height: 440px;
  }
  .cinema-art img {
    object-position: 62% 18%;
  }
  .cinema-art::after {
    background:
      linear-gradient(0deg, var(--field) 0%, oklch(0.165 0.014 var(--cinema-h) / 0.7) 24%, transparent 50%),
      linear-gradient(180deg, oklch(0.1 0.01 var(--cinema-h) / 0.75), transparent 28%);
  }
  .cinema-search {
    left: clamp(0.85rem, 3vw, 2.5rem);
    width: auto;
  }
  .cinema-now {
    right: clamp(0.85rem, 3vw, 2.5rem);
    bottom: 30px;
    width: auto;
    text-align: center;
  }
  .cinema-now :deep(.home-hero) {
    align-items: center;
    text-align: center;
  }
  .cinema-title,
  .cinema-actions {
    justify-content: center;
  }
  .cinema-title {
    height: 110px;
  }
  .cinema-title img {
    max-height: 105px;
  }
  .cinema-title h2 {
    font-size: 32px;
  }
  .cinema-queue {
    right: 0;
    left: 0;
    bottom: 10px;
    justify-content: center;
  }
}
@media (prefers-reduced-motion: reduce) {
  .cinema-art img {
    animation: none;
  }
  .cinema-fade-enter-active,
  .cinema-fade-leave-active,
  .cinema-queue button {
    transition: none;
  }
}
</style>
