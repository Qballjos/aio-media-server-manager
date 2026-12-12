<script setup>
/**
 * The dialog opened by "Add widget" on Home, for the admin and the household member alike. Categories and looks come in
 * as props; the parent draws each real widget through the #preview slot. Adding keeps the dialog open; "Added" removes.
 */
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import { BREAKPOINTS, WIDGETS } from './homeGrid.js'
import { trapDialogTab } from './dialogFocus.js'

const props = defineProps({
  /** [{ id, label, entries: [{ id, preview, label, hint }] }], as pickerCategories() returns them. */
  categories: { type: Array, required: true },
  /** Widget specs by id: sizes per screen, presets, min and labels. */
  specs: { type: Object, default: () => WIDGETS },
  /** The widgets on the screen size being arranged: [{ id, x, y, w, h }]. */
  layout: { type: Array, default: () => [] },
  /** The screen size being arranged: 'phone', 'tablet' or 'desktop'. */
  bp: { type: String, required: true },
  /** Per widget id, the other screen labels it is already on. */
  elsewhere: { type: Object, default: () => ({}) },
})
const emit = defineEmits(['add', 'remove', 'close'])

const cols = computed(() => BREAKPOINTS[props.bp].cols)
const screenLabel = computed(() => BREAKPOINTS[props.bp].label)
const placed = computed(() => new Map(props.layout.map((item) => [item.id, item])))
const mapRows = computed(() => Math.max(1, ...props.layout.map((item) => item.y + item.h)))

const activeId = ref(props.categories[0]?.id ?? null)
const activeCategory = computed(
  () => props.categories.find((category) => category.id === activeId.value) ?? props.categories[0] ?? null,
)
const everySize = ref(false)
const mapOpen = ref(false)
/** Size chosen per widget id for its next add; placed widgets show their real size instead. */
const picked = reactive({})
const closeButton = ref(null)

function labelOf(id) {
  return props.specs[id]?.label ?? id
}

function countAdded(category) {
  return category.entries.filter((entry) => placed.value.has(entry.id)).length
}

/** The widget's presets as they fit this screen size, each size once. */
function presetsOf(id) {
  const spec = props.specs[id]
  if (!spec) return []
  const seen = new Set()
  // Compact member widgets (limits, support) have no presets of their own.
  const presets = spec.presets || [
    [4, 2, 'Small'],
    [6, 2, 'Half'],
    [12, 3, 'Full'],
  ]
  return presets
    .map(([w, h, name]) => [Math.max(Math.min(w, cols.value), Math.min(spec.min[0], cols.value)), h, name])
    .filter(([w, h]) => {
      const key = `${w}x${h}`
      if (seen.has(key)) return false
      seen.add(key)
      return true
    })
}

/** The spec's own size for this screen, clamped to its columns. */
function defaultSize(id) {
  const [w, h] = props.specs[id].size[props.bp]
  return [Math.min(w, cols.value), h]
}

/** The size the preview and chips show: the placed size when on Home, else the chosen or default size. */
function sizeOf(id) {
  const item = placed.value.get(id)
  if (item) return [item.w, item.h]
  return picked[id] ?? defaultSize(id)
}

function isChosen(id, w, h) {
  const [cw, ch] = sizeOf(id)
  return cw === w && ch === h
}

function choose(id, w, h) {
  if (placed.value.has(id)) return
  picked[id] = [w, h]
}

function toggle(entry) {
  if (placed.value.has(entry.id)) {
    emit('remove', entry.id)
    return
  }
  const chosen = picked[entry.id]
  const [dw, dh] = defaultSize(entry.id)
  const size = chosen && (chosen[0] !== dw || chosen[1] !== dh) ? [...chosen] : null
  emit('add', entry.id, size, everySize.value)
}

function tileStyle(item) {
  return {
    gridColumn: `${item.x + 1} / span ${item.w}`,
    gridRow: `${item.y + 1} / span ${item.h}`,
  }
}

function onKey(event) {
  if (event.key !== 'Escape') return
  event.preventDefault()
  event.stopPropagation()
  emit('close')
}

// Focus returns to what opened the dialog (the Add button) when it closes.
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
    <div class="wp-layer" @click.self="emit('close')">
      <div
        class="wp-dialog glass-dialog"
        role="dialog"
        aria-modal="true"
        :aria-label="$t('Add widget')"
        @keydown="trapDialogTab($event, $event.currentTarget)"
      >
        <header class="wp-head">
          <h3>{{ $t('Add widget') }}</h3>
          <span class="wp-dim">{{ $t('{size} · {count} columns', { size: $t(screenLabel), count: cols }) }}</span>
          <button
            ref="closeButton"
            type="button"
            class="ui-btn ui-btn-ghost ui-btn-icon wp-close"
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
        </header>

        <div class="wp-body">
          <nav class="wp-rail" :aria-label="$t('Categories')">
            <button
              v-for="category in categories"
              :key="category.id"
              type="button"
              class="wp-cat"
              :class="{ 'is-on': category.id === activeCategory?.id }"
              :aria-pressed="category.id === activeCategory?.id"
              @click="activeId = category.id"
            >
              <span class="wp-cat-name">{{ $t(category.label) }}</span>
              <span class="wp-cat-count">{{ countAdded(category) }}</span>
            </button>
          </nav>

          <section v-if="activeCategory" class="wp-main">
            <div class="wp-main-head">
              <h4>{{ $t(activeCategory.label) }}</h4>
              <div class="wp-seg" role="group" :aria-label="$t('Add to')">
                <button
                  type="button"
                  class="wp-seg-btn"
                  :class="{ 'is-on': !everySize }"
                  :aria-pressed="!everySize"
                  @click="everySize = false"
                >
                  {{ $t('This size') }}
                </button>
                <button
                  type="button"
                  class="wp-seg-btn"
                  :class="{ 'is-on': everySize }"
                  :aria-pressed="everySize"
                  @click="everySize = true"
                >
                  {{ $t('Every size') }}
                </button>
              </div>
            </div>

            <ul class="wp-looks">
              <li
                v-for="entry in activeCategory.entries"
                :key="entry.id"
                class="wp-look"
                :class="{ 'is-added': placed.has(entry.id) }"
              >
                <div
                  class="wp-prev"
                  :style="{ '--w': sizeOf(entry.id)[0], '--h': sizeOf(entry.id)[1] }"
                  inert
                  aria-hidden="true"
                >
                  <slot name="preview" :entry="entry" :size="sizeOf(entry.id)" />
                </div>

                <div class="wp-text">
                  <strong>
                    {{ $t(entry.label) }}
                    <span v-if="specs[entry.id]?.isNew" class="wp-new">{{ $t('New') }}</span>
                  </strong>
                  <span class="wp-hint">{{ $t(entry.hint) }}</span>
                  <span v-if="elsewhere[entry.id]?.length" class="wp-hint">
                    {{ $t('On {sizes}', { sizes: elsewhere[entry.id].map((label) => $t(label)).join(', ') }) }}
                  </span>
                </div>

                <div class="wp-foot">
                  <div class="wp-chips" role="group" :aria-label="$t('Size')">
                    <button
                      v-for="[w, h, name] in presetsOf(entry.id)"
                      :key="`${w}x${h}`"
                      type="button"
                      class="wp-chip"
                      :class="{ 'is-on': isChosen(entry.id, w, h) }"
                      :aria-pressed="isChosen(entry.id, w, h)"
                      :disabled="placed.has(entry.id)"
                      @click="choose(entry.id, w, h)"
                    >
                      {{ $t(name) }}<small>{{ w }} × {{ h }}</small>
                    </button>
                  </div>
                  <button
                    type="button"
                    class="wp-add"
                    :class="{ 'is-on': placed.has(entry.id) }"
                    :aria-pressed="placed.has(entry.id)"
                    @click="toggle(entry)"
                  >
                    {{ placed.has(entry.id) ? $t('Added') : $t('Add') }}
                  </button>
                </div>
              </li>
            </ul>
          </section>

          <aside class="wp-map" :class="{ 'is-open': mapOpen }">
            <button
              type="button"
              class="wp-map-toggle"
              :aria-expanded="mapOpen"
              aria-controls="wp-map-body"
              @click="mapOpen = !mapOpen"
            >
              <strong>{{ $t('Your Home') }}</strong>
              <span>{{ $t('{count} on Home', { count: layout.length }) }}</span>
            </button>
            <div id="wp-map-body" class="wp-map-body">
              <div
                v-if="layout.length"
                class="wp-grid"
                :style="{
                  gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))`,
                  gridTemplateRows: `repeat(${mapRows}, minmax(0, 1fr))`,
                }"
              >
                <div v-for="item in layout" :key="item.id" class="wp-tile" :style="tileStyle(item)">
                  <span class="wp-tile-name">{{ $t(labelOf(item.id)) }}</span>
                  <span class="wp-tile-dim">{{ item.w }} × {{ item.h }}</span>
                  <button
                    type="button"
                    class="wp-tile-x"
                    :aria-label="$t('Remove {name}', { name: $t(labelOf(item.id)) })"
                    @click="emit('remove', item.id)"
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
              </div>
              <p v-else class="wp-note">{{ $t('Nothing on Home yet.') }}</p>
            </div>
          </aside>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.wp-layer {
  position: fixed;
  inset: 0;
  z-index: 60;
  display: grid;
  place-items: center;
  padding: 1.5rem;
  background: var(--modal-scrim);
}
.wp-dialog {
  width: min(72rem, 100%);
  max-height: calc(100dvh - 3rem);
  display: flex;
  flex-direction: column;
  min-height: 0;
  padding: 1.15rem;
  gap: 1rem;
  color: var(--text-main);
}
.wp-head {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  flex: none;
}
.wp-head h3 {
  flex: 1;
  min-width: 0;
  margin: 0;
  font-size: var(--text-strong);
  font-weight: 800;
}
.wp-dim {
  font-family: var(--font-mono);
  font-size: var(--text-kicker);
  color: var(--text-muted);
  white-space: nowrap;
}
.wp-close {
  min-width: 2.75rem;
  min-height: 2.75rem;
}

/* Desktop: rail | looks (the only scrolling column) | Your Home map. */
.wp-body {
  flex: 1 1 auto;
  min-height: 0;
  display: grid;
  grid-template-columns: 11rem minmax(0, 1fr) 17rem;
  grid-template-areas: 'rail main map';
  gap: 1rem;
}
.wp-rail {
  grid-area: rail;
  display: flex;
  flex-direction: column;
  gap: 0.3rem;
  min-width: 0;
}
.wp-cat {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  min-height: 2.75rem;
  padding: 0 0.7rem;
  border: 1px solid transparent;
  border-radius: var(--radius-tile);
  background: transparent;
  color: var(--text-muted);
  font: inherit;
  font-size: var(--text-body);
  font-weight: 700;
  text-align: left;
  cursor: pointer;
}
.wp-cat-name {
  flex: 1;
  min-width: 0;
}
.wp-cat-count {
  min-width: 1.6rem;
  padding: 0 0.4rem;
  border-radius: 999px;
  background: var(--border-subtle);
  color: var(--text-dim);
  font-size: var(--text-kicker);
  text-align: center;
}
.wp-cat:hover {
  border-color: var(--border-subtle);
}
.wp-cat.is-on {
  border-color: var(--border-strong);
  background: var(--material-selected);
  color: var(--text-main);
  box-shadow: var(--material-lift);
}
.wp-cat.is-on .wp-cat-count {
  background: var(--color-primary);
  color: #fff;
}

.wp-main {
  grid-area: main;
  min-width: 0;
  min-height: 0;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 0.8rem;
  padding-right: 0.2rem;
}
.wp-main-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 0.5rem;
}
.wp-main-head h4 {
  margin: 0;
  font-size: var(--text-body);
  font-weight: 800;
}
.wp-seg {
  display: inline-flex;
  padding: 0.15rem;
  border-radius: 999px;
  background: var(--border-subtle);
}
.wp-seg-btn {
  min-height: 2.75rem;
  padding: 0 0.9rem;
  border: 0;
  border-radius: 999px;
  background: transparent;
  color: var(--text-muted);
  font: inherit;
  font-size: var(--text-body);
  font-weight: 700;
  cursor: pointer;
}
.wp-seg-btn.is-on {
  background: var(--material-selected);
  color: var(--text-main);
  box-shadow: var(--material-lift);
}

.wp-looks {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0.8rem;
  align-content: start;
}
.wp-look {
  display: flex;
  flex-direction: column;
  gap: 0.6rem;
  min-width: 0;
  padding: 0.7rem;
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-tile);
  background: var(--bg-surface);
}
.wp-look.is-added {
  border-color: var(--border-strong);
}
/* The preview keeps the chosen size's proportions and never draws a focusable control (inert). */
.wp-prev {
  --w: 1;
  --h: 1;
  position: relative;
  overflow: hidden;
  width: min(100%, calc(22rem * var(--w) / var(--h)));
  min-height: 4.5rem;
  margin: 0 auto;
  aspect-ratio: var(--w) / var(--h);
  border-radius: 0.9rem;
  background: var(--border-subtle);
  pointer-events: none;
}
.wp-text {
  display: flex;
  flex-direction: column;
  gap: 0.15rem;
  min-width: 0;
}
.wp-text strong {
  font-size: var(--text-body);
  font-weight: 700;
}
.wp-hint {
  font-size: var(--text-body);
  color: var(--text-muted);
}
.wp-new {
  margin-left: 6px;
  padding: 1px 7px;
  border-radius: 999px;
  background: var(--color-primary);
  color: #fff;
  font-size: 10px;
  font-weight: 700;
  vertical-align: middle;
}
.wp-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin-top: auto;
}
.wp-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 0.35rem;
}
.wp-chip {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  min-height: 2.75rem;
  padding: 0 0.7rem;
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-control);
  background: var(--bg-surface);
  color: var(--text-main);
  font: inherit;
  font-size: var(--text-kicker);
  font-weight: 700;
  cursor: pointer;
}
.wp-chip small {
  font-family: var(--font-mono);
  font-weight: 500;
  color: var(--text-muted);
}
.wp-chip.is-on {
  border-color: var(--border-strong);
  background: var(--material-selected);
  box-shadow: var(--material-lift);
}
.wp-chip:disabled {
  cursor: default;
  opacity: 0.7;
}
.wp-add {
  min-height: 2.75rem;
  min-width: 5.5rem;
  padding: 0 1rem;
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-control);
  background: var(--material-selected);
  color: var(--text-main);
  font: inherit;
  font-size: var(--text-body);
  font-weight: 700;
  cursor: pointer;
}
.wp-add.is-on {
  background: var(--color-primary);
  border-color: transparent;
  color: #fff;
}

/* Your Home map: fits the column; labels truncate rather than scroll. */
.wp-map {
  grid-area: map;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}
.wp-map-toggle {
  display: none;
}
.wp-map-body {
  flex: 1 1 auto;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
.wp-grid {
  flex: 1 1 auto;
  min-height: 0;
  display: grid;
  gap: 4px;
  padding: 0.5rem;
  border: 1px dashed var(--border-strong);
  border-radius: var(--radius-tile);
}
.wp-tile {
  position: relative;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  justify-content: center;
  padding: 0.25rem 2rem 0.25rem 0.45rem;
  border-radius: 0.6rem;
  background: var(--material-selected);
  box-shadow: var(--material-lift);
  overflow: hidden;
}
.wp-tile-name {
  font-size: var(--text-kicker);
  font-weight: 700;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.wp-tile-dim {
  font-family: var(--font-mono);
  font-size: 0.7rem;
  color: var(--text-muted);
  white-space: nowrap;
}
.wp-tile-x {
  position: absolute;
  top: 50%;
  right: 0.2rem;
  transform: translateY(-50%);
  width: 2.75rem;
  height: 2.75rem;
  display: grid;
  place-items: center;
  border: 0;
  border-radius: 999px;
  background: transparent;
  color: var(--color-danger-fg);
  cursor: pointer;
}
.wp-tile-x svg {
  width: 1rem;
  height: 1rem;
}
.wp-note {
  margin: 0;
  font-size: var(--text-body);
  color: var(--text-muted);
}

/* Phone: a bottom sheet, category chips on top, one column of looks, and the Your Home bar at the bottom. */
@media (max-width: 1199px) {
  .wp-looks {
    grid-template-columns: minmax(0, 1fr);
  }
}
@media (max-width: 719px) {
  .wp-layer {
    place-items: end center;
    padding: 0;
  }
  .wp-dialog {
    width: 100%;
    max-height: 92dvh;
    border-radius: var(--radius-glass) var(--radius-glass) 0 0;
    padding-bottom: calc(1.15rem + env(safe-area-inset-bottom, 0px));
  }
  .wp-body {
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: auto minmax(0, 1fr) auto;
    grid-template-areas:
      'rail'
      'main'
      'map';
    gap: 0.7rem;
  }
  .wp-rail {
    flex-direction: row;
    overflow-x: auto;
    scrollbar-width: none;
  }
  .wp-cat {
    flex: none;
    white-space: nowrap;
  }
  .wp-looks {
    grid-template-columns: minmax(0, 1fr);
  }
  .wp-map-toggle {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.6rem;
    min-height: 2.75rem;
    padding: 0 0.9rem;
    border: 1px solid var(--border-strong);
    border-radius: var(--radius-control);
    background: var(--material-selected);
    color: var(--text-main);
    font: inherit;
    font-size: var(--text-body);
    cursor: pointer;
  }
  .wp-map-toggle span {
    color: var(--text-muted);
  }
  .wp-map-body {
    display: none;
    max-height: 40dvh;
    overflow-y: auto;
  }
  .wp-map.is-open .wp-map-body {
    display: flex;
  }
  .wp-grid {
    display: flex;
    flex-direction: column;
    gap: 0.4rem;
    border: 0;
    padding: 0;
  }
  .wp-tile {
    flex-direction: row;
    align-items: center;
    gap: 0.5rem;
    min-height: 2.75rem;
  }
}
@media (prefers-reduced-motion: reduce) {
  .wp-cat,
  .wp-seg-btn,
  .wp-chip,
  .wp-add {
    transition: none;
  }
}
</style>
