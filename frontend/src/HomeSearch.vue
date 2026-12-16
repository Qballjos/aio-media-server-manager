<script setup>
import { computed, ref, watch } from 'vue'

/**
 * The search bar on Home and what opens under it. On a phone it takes the whole screen: the element goes to the
 * top layer in place (a popover), so the field keeps its focus and grid transforms cannot trap it.
 */
const props = defineProps({
  query: { type: String, required: true },
  open: Boolean,
  /** Something was searched or a panel is showing: on a phone that means full screen. */
  active: Boolean,
  phone: Boolean,
  anchor: { type: String, default: '' },
  placeholder: { type: String, default: '' },
  inputLabel: { type: String, required: true },
  title: { type: String, required: true },
  rootRef: { type: Function, default: null },
  inputRef: { type: Function, default: null },
})
const emit = defineEmits(['update:query', 'input', 'submit', 'clear', 'close', 'focus'])

const root = ref(null)
const input = ref(null)
const engaged = ref(false)
const full = computed(() => props.phone && (engaged.value || props.active))

function setRoot(el) {
  root.value = el
  props.rootRef?.(el)
}
function setInput(el) {
  input.value = el
  props.inputRef?.(el)
}
function onFocus() {
  engaged.value = true
  emit('focus')
}
function close() {
  engaged.value = false
  input.value?.blur()
  emit('close')
}

watch(
  full,
  (on) => {
    const el = root.value
    if (!el?.showPopover) return
    if (on) {
      el.popover = 'manual'
      el.showPopover()
    } else el.removeAttribute('popover')
  },
  { flush: 'post' },
)
// A tap outside closes the results; the next look starts from the bar again.
watch(
  () => props.open,
  (open) => {
    if (!open && document.activeElement !== input.value) engaged.value = false
  },
)
</script>

<template>
  <section :ref="setRoot" class="home-search" :aria-label="$t('Search')" @keydown.esc="close">
    <div v-if="full" class="home-search-top">
      <h2>{{ title }}</h2>
      <button type="button" class="ui-btn" @click="close">{{ $t('Close') }}</button>
    </div>
    <form class="home-search-pill glass-pill" role="search" @submit.prevent="$emit('submit')">
      <svg
        class="home-search-mark"
        width="20"
        height="20"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="2"
        stroke-linecap="round"
        aria-hidden="true"
      >
        <circle cx="11" cy="11" r="7" />
        <path d="M20 20l-3.5-3.5" />
      </svg>
      <input
        :ref="setInput"
        class="home-search-input"
        type="search"
        maxlength="160"
        enterkeyhint="search"
        autocomplete="off"
        :value="query"
        :aria-label="inputLabel"
        :placeholder="placeholder"
        @focus="onFocus"
        @input="
          $emit('update:query', $event.target.value),
          $emit('input')
        "
      />
      <button
        v-if="query"
        type="button"
        class="home-search-clear"
        :aria-label="$t('Clear search')"
        :title="$t('Clear search')"
        @click="$emit('clear'), input.focus()"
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
      <slot name="action" />
    </form>
    <div v-if="open" class="home-hero-results glass-popover" :class="anchor">
      <div class="home-results-scroll">
        <div v-if="!full" class="home-widget-head">
          <h3>{{ title }}</h3>
          <button type="button" class="ui-btn ui-btn-ghost" @click="close">{{ $t('Close') }}</button>
        </div>
        <slot />
      </div>
    </div>
  </section>
</template>
