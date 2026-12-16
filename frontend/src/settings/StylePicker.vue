<script setup>
/** Appearance → Style: Liquid Glass or Cinema. */
import { uiStyle } from '../uiStyle.js'

defineEmits(['change'])
const STYLES = [
  ['glass', 'Liquid Glass'],
  ['cinema', 'Cinema'],
]
</script>

<template>
  <div class="glass-card settings-card">
    <div class="settings-card-head">
      <h3>{{ $t('Style') }}</h3>
    </div>
    <div class="theme-picker" role="group" :aria-label="$t('Style')">
      <button
        v-for="[value, label] in STYLES"
        :key="value"
        type="button"
        class="theme-option"
        :class="{ 'is-active': uiStyle === value }"
        :aria-pressed="uiStyle === value"
        @click="$emit('change', value)"
      >
        {{ label }}
      </button>
    </div>
    <p v-if="uiStyle === 'cinema'" class="home-muted">
      {{
        $t(
          'Cinema has its own dark surfaces. Switch to Liquid Glass to change the theme, colour mode or glass.',
        )
      }}
    </p>
  </div>
</template>

<style scoped src="../settingsPanel.css"></style>
