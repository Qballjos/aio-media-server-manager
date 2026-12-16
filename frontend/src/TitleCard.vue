<script setup>
import { computed, ref, watch } from 'vue'
import { youtubeIdFromUrl } from './trailer.js'
import './titleCard.css'

const props = defineProps({
  label: { type: String, required: true },
  title: { type: String, default: '' },
  backdrop: { type: String, default: '' },
  trailer: { type: String, default: '' },
  logo: { type: String, default: '' },
  facts: { type: Array, default: () => [] },
  busy: Boolean,
})
const emit = defineEmits(['close'])

const dialog = ref(null)
const playing = ref(false)
const trailerId = computed(() => youtubeIdFromUrl(props.trailer))

// The logo replaces the letters only once it has loaded, so a broken address changes nothing.
const art = ref('')
watch(
  () => props.logo,
  (url) => {
    art.value = ''
    if (!url) return
    const image = new Image()
    image.referrerPolicy = 'no-referrer'
    image.onload = () => {
      if (props.logo === url) art.value = url
    }
    image.src = url
  },
  { immediate: true },
)

function show() {
  playing.value = false
  if (!dialog.value.open) dialog.value.showModal()
}
function close() {
  dialog.value.close()
}
function closed() {
  playing.value = false
  emit('close')
}
// The dialog covers the whole screen, so a click on it and not on the card is a click outside.
function onClick(event) {
  if (event.target === dialog.value && !props.busy) close()
}

defineExpose({ show, close })
</script>

<template>
  <Teleport to="body">
    <dialog
      ref="dialog"
      class="title-card"
      :aria-label="label"
      @click="onClick"
      @close="closed"
      @cancel="busy && $event.preventDefault()"
    >
      <div class="tc">
        <header class="tc-hero" :class="{ 'has-trailer': trailerId }">
          <img
            v-if="backdrop"
            :src="backdrop"
            alt=""
            class="tc-backdrop"
            referrerpolicy="no-referrer"
            @error="$event.target.hidden = true"
          />
          <button type="button" class="tc-close" :aria-label="$t('Close')" :disabled="busy" @click="close">
            <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
              <path d="M6 6l12 12M18 6L6 18" fill="none" stroke="currentColor" stroke-width="2.6" />
            </svg>
          </button>
          <button
            v-if="trailerId"
            type="button"
            class="tc-trailer"
            :aria-label="$t('Trailer')"
            :title="$t('Trailer')"
            :aria-pressed="playing"
            @click="playing = !playing"
          >
            <svg viewBox="0 0 24 24" width="28" height="28" aria-hidden="true">
              <path
                d="M7 4.8c0-.9 1-1.5 1.8-1L20 11c.8.5.8 1.5 0 2L8.8 20.2c-.8.5-1.8-.1-1.8-1z"
                fill="currentColor"
              />
            </svg>
          </button>
          <div class="tc-hero-text">
            <h2>
              <img v-if="art" :src="art" :alt="title" class="tc-logo" referrerpolicy="no-referrer" />
              <template v-else>{{ title }}</template>
            </h2>
            <p v-if="facts.length" class="tc-facts">
              <span v-for="fact in facts" :key="fact">{{ fact }}</span>
            </p>
          </div>
        </header>
        <div class="tc-body">
          <div v-if="playing && trailerId" class="tc-player">
            <iframe
              :src="`https://www.youtube-nocookie.com/embed/${trailerId}?autoplay=1&rel=0`"
              :title="`${$t('Trailer')} · ${title}`"
              allow="autoplay; encrypted-media; picture-in-picture"
              allowfullscreen
              referrerpolicy="strict-origin-when-cross-origin"
            />
          </div>
          <slot />
        </div>
        <slot name="footer" />
      </div>
    </dialog>
  </Teleport>
</template>
