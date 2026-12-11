<script setup>
import { ref, onMounted } from 'vue'
import { apiRequest, readJson, apiError } from '../api.js'
import { describeRule, formatValues } from './recommendedSettings.js'

const items = ref([]),
  busyId = ref(''),
  error = ref(''),
  loaded = ref(false)

async function load() {
  try {
    const response = await apiRequest('/api/integrations/recommendations'),
      data = await readJson(response)
    if (!response.ok) throw new Error(apiError(data))
    items.value = data.items || []
  } catch (err) {
    error.value = err.message
  } finally {
    loaded.value = true
  }
}
async function act(item, action) {
  busyId.value = item.id
  error.value = ''
  try {
    const response = await apiRequest(
      `/api/integrations/recommendations/${encodeURIComponent(item.id)}/${action}`,
      { method: 'POST' },
    )
    if (!response.ok) throw new Error(apiError(await readJson(response)))
    items.value = items.value.filter((entry) => entry.id !== item.id)
  } catch (err) {
    error.value = err.message
  } finally {
    busyId.value = ''
  }
}
onMounted(load)
</script>
<template>
  <section
    v-if="!loaded || items.length || error"
    class="glass-card settings-card"
    data-testid="recommended-settings"
    aria-labelledby="recommended-heading"
  >
    <h3 id="recommended-heading">{{ $t('Recommended settings') }}</h3>
    <p>{{ $t('These settings suit the apps you have installed. Nothing changes until you apply it.') }}</p>
    <p v-if="!loaded" aria-live="polite">{{ $t('Working…') }}</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <ul v-if="items.length" class="recommended-list">
      <li v-for="item in items" :key="item.id" class="recommended-item">
        <strong>{{ describeRule(item).app }} — {{ $t(describeRule(item).title) }}</strong>
        <p>{{ $t(describeRule(item).reason) }}</p>
        <p v-if="item.risk === 'disruptive' && describeRule(item).impact" class="recommended-impact">
          {{ $t(describeRule(item).impact) }}
        </p>
        <dl>
          <dt>{{ $t('Current') }}</dt>
          <dd>{{ formatValues(item.current) }}</dd>
          <dt>{{ $t('Recommended') }}</dt>
          <dd>{{ formatValues(item.recommended) }}</dd>
        </dl>
        <div class="share-row">
          <button class="ui-btn ui-btn-primary" :disabled="busyId === item.id" @click="act(item, 'apply')">
            {{ $t('Apply') }}
          </button>
          <button class="ui-btn ui-btn-ghost" :disabled="busyId === item.id" @click="act(item, 'dismiss')">
            {{ $t('Dismiss') }}
          </button>
        </div>
      </li>
    </ul>
  </section>
</template>
<style scoped>
.recommended-list {
  list-style: none;
  padding: 0;
  margin: 0;
  display: grid;
  gap: 1rem;
}
.recommended-item dl {
  display: grid;
  grid-template-columns: max-content 1fr;
  gap: 0.25rem 1rem;
  margin: 0.5rem 0;
}
.recommended-item dd {
  margin: 0;
  white-space: pre-line;
}
.recommended-impact {
  font-weight: 600;
}
</style>
