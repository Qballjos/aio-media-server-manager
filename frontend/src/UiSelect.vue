<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'

const props = defineProps({
  modelValue: { type: [String, Number, Boolean], default: '' },
  options: { type: Array, default: () => [] },
  ariaLabel: { type: String, default: '' },
  id: { type: String, default: '' },
  disabled: { type: Boolean, default: false },
  /** field fills the form row. inline hugs its label. search sits in the Home search pill. */
  variant: { type: String, default: 'field' },
  /** Filter box for long lists (timezones). The menu still scrolls inside the viewport. */
  searchable: { type: Boolean, default: false },
  searchPlaceholder: { type: String, default: 'Search' },
  emptyLabel: { type: String, default: 'No matches' },
  /** Trigger text while no option is selected, e.g. a menu that acts on pick. */
  placeholder: { type: String, default: '' },
})

const emit = defineEmits(['update:modelValue', 'change'])

const open = ref(false)
const root = ref(null)
const button = ref(null)
const menu = ref(null)
const list = ref(null)
const searchInput = ref(null)
const query = ref('')
const activeIndex = ref(-1)
// Inside a modal dialog the menu has to live in it, or it opens behind the dialog.
const menuTarget = ref('body')
const menuStyle = ref({})
const listId = `ui-select-${Math.random().toString(36).slice(2, 9)}`

const current = computed(() => props.options.find((opt) => opt.value === props.modelValue) || null)
const currentLabel = computed(() => current.value?.label || props.placeholder)
const visible = computed(() => {
  const rows = props.options.map((opt, index) => ({ opt, index }))
  const q = query.value.trim().toLowerCase()
  if (!props.searchable || !q) return rows
  return rows.filter(({ opt }) => {
    const label = String(opt.label ?? opt.value).toLowerCase()
    const value = String(opt.value).toLowerCase()
    return label.includes(q) || value.includes(q)
  })
})

function optionId(index) {
  return `${listId}-opt-${index}`
}

function place() {
  const el = button.value
  if (!el) return
  const rect = el.getBoundingClientRect()
  const gap = 6
  const margin = 8
  const minWidth = props.searchable ? 240 : 168
  const width = Math.min(Math.max(rect.width, minWidth), window.innerWidth - margin * 2)
  let left = rect.left
  if (left + width > window.innerWidth - margin) left = Math.max(margin, window.innerWidth - margin - width)
  const below = Math.max(0, window.innerHeight - rect.bottom - gap - margin)
  const above = Math.max(0, rect.top - gap - margin)
  const openUp = above > below
  const room = Math.floor(openUp ? above : below)
  menuStyle.value = {
    left: `${left}px`,
    width: `${width}px`,
    maxHeight: `${room > 0 ? Math.min(room, 352) : 160}px`,
    top: openUp ? 'auto' : `${rect.bottom + gap}px`,
    bottom: openUp ? `${window.innerHeight - rect.top + gap}px` : 'auto',
  }
}

function onPlace(event) {
  if (!open.value) return
  const target = event?.target
  if (target && menu.value && (target === menu.value || menu.value.contains(target))) return
  place()
}

function highlightCurrent() {
  const idx = visible.value.findIndex((row) => row.opt.value === props.modelValue)
  activeIndex.value = idx >= 0 ? idx : visible.value.length ? 0 : -1
}

async function setOpen(next) {
  if (props.disabled) return
  if (next) menuTarget.value = root.value?.closest('dialog, [popover]') || 'body'
  open.value = next
  if (!next) {
    query.value = ''
    return
  }
  highlightCurrent()
  await nextTick()
  place()
  if (props.searchable) searchInput.value?.focus()
  list.value?.querySelector(`#${optionId(activeIndex.value)}`)?.scrollIntoView({ block: 'nearest' })
}

function toggle() {
  setOpen(!open.value)
}

function choose(opt) {
  if (!opt || opt.disabled) return
  emit('update:modelValue', opt.value)
  emit('change', opt.value)
  open.value = false
  query.value = ''
  button.value?.focus()
}

function setActive(index) {
  activeIndex.value = index
  list.value?.querySelector(`#${optionId(index)}`)?.scrollIntoView({ block: 'nearest' })
}

function move(delta, from = activeIndex.value) {
  const count = visible.value.length
  if (!count) return
  let index = from
  for (let step = 0; step < count; step += 1) {
    index = (index + delta + count) % count
    if (!visible.value[index].opt.disabled) {
      setActive(index)
      return
    }
  }
}

// Type-ahead: printable keys jump to the next option whose label starts with what was typed.
let typed = ''
let typedTimer = 0

function typeAhead(char) {
  window.clearTimeout(typedTimer)
  typedTimer = window.setTimeout(() => {
    typed = ''
  }, 500)
  typed += char.toLowerCase()
  const rows = visible.value
  const count = rows.length
  if (!count) return
  const repeat = [...typed].every((c) => c === typed[0])
  const needle = repeat ? typed[0] : typed
  const start = repeat ? activeIndex.value + 1 : Math.max(activeIndex.value, 0)
  for (let step = 0; step < count; step += 1) {
    const index = (start + step) % count
    const { opt } = rows[index]
    if (
      !opt.disabled &&
      String(opt.label ?? opt.value)
        .toLowerCase()
        .startsWith(needle)
    ) {
      setActive(index)
      return
    }
  }
}

function isPrintable(event) {
  return event.key.length === 1 && !event.ctrlKey && !event.metaKey && !event.altKey
}

function onKey(event) {
  if (props.disabled) return
  if (event.key === 'Tab') {
    open.value = false
    query.value = ''
    return
  }
  const typing = !props.searchable && isPrintable(event) && (event.key !== ' ' || typed)
  if (!open.value) {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp' || event.key === 'Enter' || event.key === ' ') {
      event.preventDefault()
      setOpen(true)
    } else if (typing) {
      event.preventDefault()
      setOpen(true)
      typeAhead(event.key)
    }
    return
  }
  if (typing) {
    event.preventDefault()
    typeAhead(event.key)
    return
  }
  if (event.key === 'Escape') {
    event.preventDefault()
    open.value = false
    query.value = ''
    button.value?.focus()
    return
  }
  if (event.key === 'ArrowDown') {
    event.preventDefault()
    move(1)
  } else if (event.key === 'ArrowUp') {
    event.preventDefault()
    move(-1)
  } else if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault()
    choose(visible.value[activeIndex.value]?.opt)
  } else if (event.key === 'Home') {
    event.preventDefault()
    move(1, -1)
  } else if (event.key === 'End') {
    event.preventDefault()
    move(-1, 0)
  }
}

function onSearchKey(event) {
  if (event.key === ' ') return
  onKey(event)
}

function onPointerDown(event) {
  if (root.value?.contains(event.target) || menu.value?.contains(event.target)) return
  open.value = false
}

onMounted(() => {
  document.addEventListener('pointerdown', onPointerDown)
  window.addEventListener('resize', onPlace)
  window.addEventListener('scroll', onPlace, true)
})

onBeforeUnmount(() => {
  window.clearTimeout(typedTimer)
  document.removeEventListener('pointerdown', onPointerDown)
  window.removeEventListener('resize', onPlace)
  window.removeEventListener('scroll', onPlace, true)
})

watch(
  () => props.disabled,
  (disabled) => {
    if (disabled) open.value = false
  },
)

watch(query, () => {
  if (!open.value) return
  if (!query.value.trim()) highlightCurrent()
  else activeIndex.value = visible.value.length ? 0 : -1
})
</script>

<template>
  <div ref="root" class="ui-select" :class="[`is-${variant}`, { 'is-open': open, 'is-disabled': disabled }]">
    <!-- APG select-only combobox: focus stays here and aria-activedescendant tracks the highlighted option. -->
    <button
      :id="id || undefined"
      ref="button"
      type="button"
      class="ui-select-btn"
      role="combobox"
      :disabled="disabled"
      :aria-label="ariaLabel || undefined"
      aria-haspopup="listbox"
      :aria-expanded="open ? 'true' : 'false'"
      :aria-controls="listId"
      :aria-activedescendant="open && activeIndex >= 0 ? optionId(activeIndex) : undefined"
      @click="toggle"
      @keydown="onKey"
    >
      <span class="ui-select-value" :title="currentLabel">{{ currentLabel }}</span>
      <!-- Optional option.short: a narrow parent can show it instead of truncating the full label. -->
      <span v-if="current?.short" class="ui-select-value ui-select-value-short" aria-hidden="true">{{
        current.short
      }}</span>
      <svg
        class="ui-select-chevron"
        width="14"
        height="14"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="2.4"
        stroke-linecap="round"
        stroke-linejoin="round"
        aria-hidden="true"
      >
        <path d="M6 9l6 6 6-6" />
      </svg>
    </button>
    <Teleport :to="menuTarget">
      <div v-if="open" ref="menu" class="ui-select-menu glass-popover" :style="menuStyle">
        <div v-if="searchable" class="ui-select-search-bar">
          <input
            ref="searchInput"
            v-model="query"
            class="ui-select-search"
            type="search"
            autocomplete="off"
            :placeholder="$t(searchPlaceholder)"
            role="combobox"
            aria-autocomplete="list"
            aria-expanded="true"
            :aria-label="$t(searchPlaceholder)"
            :aria-controls="listId"
            :aria-activedescendant="activeIndex >= 0 ? optionId(activeIndex) : undefined"
            @keydown="onSearchKey"
          />
        </div>
        <div
          :id="listId"
          ref="list"
          class="ui-select-list"
          role="listbox"
          :aria-label="ariaLabel || undefined"
          @mousedown.prevent
        >
          <p v-if="!visible.length" class="ui-select-empty">{{ $t(emptyLabel) }}</p>
          <div
            v-for="(row, index) in visible"
            :id="optionId(index)"
            :key="`${row.index}-${row.opt.value}`"
            class="ui-select-option"
            role="option"
            :aria-selected="row.opt.value === modelValue ? 'true' : 'false'"
            :aria-disabled="row.opt.disabled ? 'true' : undefined"
            :class="{ 'is-selected': row.opt.value === modelValue, 'is-active': index === activeIndex }"
            :title="row.opt.label"
            @mouseenter="activeIndex = index"
            @click="choose(row.opt)"
          >
            <span>{{ row.opt.label }}</span>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style>
.ui-select {
  position: relative;
  display: inline-flex;
  max-width: 100%;
  min-width: 0;
  vertical-align: middle;
}

.ui-select.is-field {
  display: flex;
  width: 100%;
}

.ui-select.is-search {
  display: flex;
  align-self: stretch;
  width: 100%;
  min-width: 0;
  height: 100%;
  overflow: hidden;
}

.ui-select-btn {
  appearance: none;
  -webkit-appearance: none;
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.55rem;
  min-height: var(--btn-h);
  margin: 0;
  padding: 0.3rem 0.85rem 0.3rem 0.95rem;
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-control);
  background: var(--bg-input);
  color: var(--text-main);
  font-family: inherit;
  font-size: var(--btn-font);
  font-weight: 600;
  line-height: 1.2;
  letter-spacing: -0.01em;
  text-align: left;
  cursor: pointer;
  transition:
    background 0.2s,
    border-color 0.2s,
    box-shadow 0.2s;
}

.ui-select.is-inline {
  max-width: 100%;
}

.ui-select-btn:hover:not(:disabled),
.ui-select.is-open .ui-select-btn {
  background: var(--pill-active);
  border-color: var(--border-strong);
}

.ui-select.is-open .ui-select-btn {
  border-color: var(--border-strong);
  box-shadow: var(--material-lift);
}

.ui-select-btn:focus {
  outline: none;
}

.ui-select-btn:focus-visible {
  border-color: var(--color-primary);
  box-shadow: 0 0 0 3px rgba(var(--color-primary-rgb), 0.2);
}

.ui-select-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.ui-select-value {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.ui-select-value-short {
  display: none;
}

.ui-select-chevron {
  flex: 0 0 auto;
  color: var(--text-muted);
  transition: transform 0.2s;
}

.ui-select.is-open .ui-select-chevron {
  transform: rotate(180deg);
}

.ui-select.is-search .ui-select-btn {
  height: 100%;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
  border: 0;
  border-radius: 999px 0 0 999px;
  background: transparent;
  box-shadow: none;
  font-size: var(--ui-select-font, var(--text-body));
  padding: 0 0.7rem 0 var(--ui-select-pad, 1.15rem);
}

.ui-select.is-search .ui-select-btn:hover:not(:disabled),
.ui-select.is-search.is-open .ui-select-btn,
.ui-select.is-search .ui-select-btn:focus-visible {
  background: var(--pill-active);
  border-color: transparent;
  box-shadow: none;
}

.ui-select-menu {
  position: fixed;
  z-index: 180;
  display: flex;
  flex-direction: column;
  margin: 0;
  padding: 0;
  overflow: auto;
  overscroll-behavior: contain;
  -webkit-overflow-scrolling: touch;
  touch-action: pan-y;
}

.ui-select-search-bar {
  position: sticky;
  top: 0;
  z-index: 1;
  padding: 0.4rem 0.4rem 0.3rem;
  background: var(--control-bg);
}

.ui-select-search {
  width: 100%;
  box-sizing: border-box;
  margin: 0;
  appearance: none;
  -webkit-appearance: none;
  padding: 0.4rem 0.8rem;
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-control);
  background: var(--bg-input);
  color: var(--text-main);
  font: inherit;
  font-size: var(--text-body);
  font-weight: 600;
}

.ui-select-search:focus {
  outline: none;
  border-color: var(--color-primary);
  box-shadow: 0 0 0 3px rgba(var(--color-primary-rgb), 0.2);
}

.ui-select-list {
  display: flex;
  flex-direction: column;
  gap: 0.15rem;
  padding: 0.15rem 0.4rem 0.4rem;
}

.ui-select-empty {
  margin: 0;
  padding: 0.45rem 0.9rem;
  color: var(--text-muted);
  font-size: var(--text-body);
  font-weight: 600;
}

.ui-select-option {
  appearance: none;
  display: flex;
  align-items: center;
  width: 100%;
  min-height: 2.15rem;
  margin: 0;
  padding: 0.35rem 0.9rem;
  border: 1px solid transparent;
  border-radius: var(--radius-control);
  background: transparent;
  color: var(--text-main);
  font-family: inherit;
  font-size: var(--text-body);
  font-weight: 600;
  letter-spacing: -0.01em;
  line-height: 1.25;
  text-align: left;
  cursor: pointer;
}

.ui-select-option span {
  min-width: 0;
  overflow-wrap: anywhere;
  white-space: normal;
}

.ui-select-option:hover:not([aria-disabled='true']),
.ui-select-option.is-active:not([aria-disabled='true']) {
  background: var(--pill-active);
  color: var(--text-heading);
}

.ui-select-option.is-selected {
  background: var(--material-selected);
  color: var(--text-heading);
  border-color: var(--border-strong);
  box-shadow: var(--material-lift);
}

.ui-select-option[aria-disabled='true'] {
  opacity: 0.45;
  cursor: not-allowed;
}

.ui-select-option:focus {
  outline: none;
}
</style>
