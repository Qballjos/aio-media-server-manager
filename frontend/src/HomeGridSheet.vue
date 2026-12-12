<script setup>
/** The sheet over Home while arranging it: set one widget's size, or remove it. Adding is HomeWidgetPicker's job. */
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { BREAKPOINTS, WIDGETS } from './homeGrid.js'
import { trapDialogTab } from './dialogFocus.js'

const props = defineProps({
  bp: { type: String, required: true },
  /** The widget whose sheet this is. */
  item: { type: Object, required: true },
})
const emit = defineEmits(['resize', 'remove', 'close'])

const closeButton = ref(null)

/** The widget's presets as they fit this screen size, each once. */
const presets = computed(() => {
  const spec = WIDGETS[props.item.id]
  const cols = BREAKPOINTS[props.bp].cols
  const seen = new Set()
  return spec.presets
    .map(([w, h, name]) => [Math.max(Math.min(w, cols), Math.min(spec.min[0], cols)), h, name])
    .filter(([w, h]) => {
      const key = `${w}x${h}`
      if (seen.has(key)) return false
      seen.add(key)
      return true
    })
})

function onKey(event) {
  if (event.key !== 'Escape') return
  event.preventDefault()
  event.stopPropagation()
  emit('close')
}
// Focus returns to what opened the sheet (the widget) when it closes.
const opener = typeof document === 'undefined' ? null : document.activeElement
onMounted(() => {
  window.addEventListener('keydown', onKey, true)
  closeButton.value?.focus()
})
onUnmounted(() => {
  window.removeEventListener('keydown', onKey, true)
  if (opener?.isConnected) opener.focus()
})
</script>

<template>
  <Teleport to=".app-container">
    <div class="home-sheet-layer" @click.self="emit('close')">
      <div
        class="home-sheet glass-dialog"
        role="dialog"
        aria-modal="true"
        @keydown="trapDialogTab($event, $event.currentTarget)"
        :aria-label="$t('{name} settings', { name: $t(WIDGETS[item.id].label) })"
      >
        <div class="home-sheet-head">
          <h3>{{ $t(WIDGETS[item.id].label) }}</h3>
          <span class="home-sheet-dim">{{ `${item.w} × ${item.h}` }}</span>
          <button
            ref="closeButton"
            type="button"
            class="ui-btn ui-btn-ghost ui-btn-icon"
            :aria-label="$t('Close')"
            @click="emit('close')"
          >
            <svg
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="2.4"
              stroke-linecap="round"
              aria-hidden="true"
            >
              <path d="M6 6l12 12M18 6L6 18" />
            </svg>
          </button>
        </div>

        <div class="home-sheet-section">
          <span class="home-sheet-label">{{ $t('Size on {size}', { size: $t(BREAKPOINTS[bp].label) }) }}</span>
          <div class="home-sheet-options">
            <button
              v-for="[w, h, name] in presets"
              :key="`${w}x${h}`"
              type="button"
              class="home-sheet-option"
              :class="{ 'is-on': item.w === w && item.h === h }"
              :aria-pressed="item.w === w && item.h === h"
              @click="emit('resize', w, h)"
            >
              {{ $t(name) }}<small>{{ w }} × {{ h }}</small>
            </button>
          </div>
          <p class="home-sheet-note">
            {{ $t('Or drag the corner of the widget for any size in between.') }}
          </p>
        </div>
        <button type="button" class="ui-btn ui-btn-ghost home-sheet-remove" @click="emit('remove')">
          {{ $t('Remove from {size}', { size: $t(BREAKPOINTS[bp].label) }) }}
        </button>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.home-sheet-layer {
  position: fixed;
  inset: 0;
  z-index: 60;
  display: grid;
  place-items: center;
  padding: 1.5rem;
  background: var(--modal-scrim);
}
.home-sheet {
  width: min(28rem, 100%);
  max-height: calc(100dvh - 3rem);
  overflow-y: auto;
  padding: 1.15rem;
  display: flex;
  flex-direction: column;
  gap: 1rem;
}
.home-sheet-head {
  display: flex;
  align-items: center;
  gap: 0.6rem;
}
.home-sheet-head h3 {
  flex: 1;
  min-width: 0;
  margin: 0;
  font-size: var(--text-strong);
  font-weight: 800;
}
.home-sheet-dim {
  font-family: var(--font-mono);
  font-size: var(--text-kicker);
  color: var(--text-muted);
  white-space: nowrap;
}
.home-sheet-section {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}
.home-sheet-label {
  font-size: var(--text-kicker);
  font-weight: 700;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--text-dim);
}
.home-sheet-options {
  display: flex;
  flex-wrap: wrap;
  gap: 0.4rem;
}
.home-sheet-option {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 0.1rem;
  padding: 0.5rem 0.8rem;
  border: 1px solid var(--border-subtle);
  border-radius: 0.8rem;
  background: var(--bg-surface);
  color: var(--text-main);
  font: inherit;
  font-size: var(--text-body);
  font-weight: 700;
  cursor: pointer;
}
.home-sheet-option small {
  font-family: var(--font-mono);
  font-size: var(--text-kicker);
  font-weight: 500;
  color: var(--text-muted);
}
.home-sheet-option.is-on {
  border-color: var(--border-strong);
  background: var(--material-selected);
  box-shadow: var(--material-lift);
}
.home-sheet-note {
  margin: 0;
  font-size: var(--text-body);
  color: var(--text-muted);
}
.home-sheet-remove {
  align-self: flex-start;
  color: var(--color-danger-fg);
}
.home-sheet-option:hover {
  border-color: var(--border-strong);
}
@media (max-width: 719px) {
  .home-sheet-layer {
    place-items: end center;
    padding: 0;
  }
  .home-sheet {
    width: 100%;
    border-radius: var(--radius-glass) var(--radius-glass) 0 0;
    padding-bottom: calc(1.15rem + env(safe-area-inset-bottom, 0px));
  }
}
</style>
