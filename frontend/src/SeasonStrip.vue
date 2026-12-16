<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

const props = defineProps({
  /** Every season to draw: { number, year, state }. */
  seasons: { type: Array, default: () => [] },
  /** Season numbers that can be picked. Empty makes the strip read-only. */
  selectable: { type: Array, default: () => [] },
  disabled: Boolean,
})
const selected = defineModel({ type: Array, default: () => [] })
const { t } = useI18n()

const STATES = {
  library: 'In library',
  partial: 'Partly available',
  coming: 'On the way',
  requested: 'Requested',
}
const legend = computed(() => Object.keys(STATES).filter((key) => props.seasons.some((s) => s.state === key)))
const name = (number) => (number === 0 ? t('Specials') : t('Season {number}', { number }))
const allChosen = computed(() => props.selectable.every((number) => selected.value.includes(number)))
function toggleAll() {
  selected.value = allChosen.value ? [] : [...props.selectable]
}
</script>

<template>
  <section class="tc-section tc-seasons">
    <div class="tc-head">
      <h3>{{ $t('Seasons') }}</h3>
      <p v-if="legend.length || selectable.length" class="tc-legend">
        <span v-for="key in legend" :key="key" :data-state="key">{{ $t(STATES[key]) }}</span>
        <span v-if="selectable.length" data-state="chosen">{{ $t('Chosen') }}</span>
      </p>
      <button
        v-if="selectable.length > 1"
        type="button"
        class="tc-text-btn"
        :disabled="disabled"
        @click="toggleAll"
      >
        {{ $t(allChosen ? 'Clear selection' : 'Select all') }}
      </button>
    </div>
    <ul class="tc-strip">
      <li v-for="season in seasons" :key="season.number">
        <label v-if="selectable.includes(season.number)" class="tc-frame is-pick" :data-state="season.state">
          <input
            v-model="selected"
            type="checkbox"
            :value="season.number"
            :aria-label="name(season.number)"
            :disabled="disabled"
          />
          <b aria-hidden="true">{{ season.number || 'S' }}</b>
          <small v-if="season.year" aria-hidden="true">{{ season.year }}</small>
        </label>
        <div v-else class="tc-frame" :data-state="season.state">
          <span class="tc-sr">{{ name(season.number) }}</span>
          <b aria-hidden="true">{{ season.number || 'S' }}</b>
          <small v-if="season.year" aria-hidden="true">{{ season.year }}</small>
          <span v-if="STATES[season.state]" class="tc-sr">{{ $t(STATES[season.state]) }}</span>
        </div>
      </li>
    </ul>
  </section>
</template>
