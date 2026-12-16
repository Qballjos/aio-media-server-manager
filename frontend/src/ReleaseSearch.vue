<script setup>
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import UiSelect from './UiSelect.vue'
import {
  AGES,
  CATEGORIES,
  MIN_SEEDERS,
  RESOLUTIONS,
  SIZES,
  SORTS,
  emptyFilters,
  filterReleases,
} from './releaseFilters.js'

/** "Search all": everything Prowlarr finds, with its filters. */
const props = defineProps({
  items: { type: Array, required: true },
  searching: Boolean,
  searched: Boolean,
  failed: Boolean,
  category: { type: String, default: '' },
  /** resultKey of the release being sent. */
  busy: { type: String, default: '' },
})
const emit = defineEmits(['category', 'download'])
const { t } = useI18n()

const filters = ref(emptyFilters())
const sort = ref('seeders')
const panel = ref(false)

const visual = computed(() => props.category === 'movies' || props.category === 'series')
watch(visual, (on) => {
  if (!on) filters.value.resolution = ''
})
const indexers = computed(() =>
  [...new Set([filters.value.indexer, ...props.items.map((row) => row.indexer)].filter(Boolean))].sort(),
)
const protocols = computed(() => new Set(props.items.map((row) => row.protocol).filter(Boolean)))
const shown = computed(() => filterReleases(props.items, filters.value, sort.value))

const chips = computed(() => {
  const f = filters.value
  return [
    f.resolution && ['resolution', f.resolution],
    f.indexer && ['indexer', f.indexer],
    f.seeders && ['seeders', t('Min. {n} seeders', { n: f.seeders })],
    f.size && ['size', SIZES.find((one) => one.value === f.size).label],
    f.age && ['age', t(AGES.find((one) => one.value === f.age).label)],
    f.protocol && ['protocol', f.protocol === 'usenet' ? 'Usenet' : 'Torrent'],
  ].filter(Boolean)
})
const drop = (key) => (filters.value[key] = emptyFilters()[key])
const reset = () => (filters.value = emptyFilters())
const toggle = (key, value) => (filters.value[key] = filters.value[key] === value ? emptyFilters()[key] : value)
const countLabel = computed(() =>
  t(shown.value.length === 1 ? '{n} result' : '{n} results', { n: shown.value.length }),
)
</script>

<template>
  <div class="release-search">
    <div class="release-cats" role="group" :aria-label="$t('Category')">
      <button
        v-for="[value, label] in CATEGORIES"
        :key="value"
        type="button"
        class="release-chip"
        :aria-pressed="category === value"
        @click="emit('category', value)"
      >
        {{ $t(label) }}
      </button>
    </div>
    <div class="release-bar">
      <button v-for="[key, label] in chips" :key="key" type="button" class="release-chip is-active" @click="drop(key)">
        {{ label }} <span aria-hidden="true">✕</span><span class="home-sr">{{ $t('Remove') }}</span>
      </button>
      <button type="button" class="ui-btn release-filters-toggle" :aria-expanded="panel" @click="panel = !panel">
        {{ $t('Filters') }}<span v-if="chips.length" class="release-count">{{ chips.length }}</span>
      </button>
    </div>

    <div v-if="panel" class="release-panel" role="group" :aria-label="$t('Filters')">
      <fieldset v-if="visual">
        <legend>{{ $t('Resolution') }}</legend>
        <button
          v-for="value in RESOLUTIONS"
          :key="value"
          type="button"
          class="release-chip"
          :aria-pressed="filters.resolution === value"
          @click="toggle('resolution', value)"
        >
          {{ value }}
        </button>
      </fieldset>
      <fieldset>
        <legend>{{ $t('Minimum seeders') }}</legend>
        <button
          v-for="value in MIN_SEEDERS"
          :key="value"
          type="button"
          class="release-chip"
          :aria-pressed="filters.seeders === value"
          @click="toggle('seeders', value)"
        >
          {{ value }}
        </button>
      </fieldset>
      <label>
        {{ $t('Indexer') }}
        <UiSelect
          v-model="filters.indexer"
          :aria-label="$t('Indexer')"
          :options="[{ value: '', label: $t('All indexers') }, ...indexers.map((value) => ({ value, label: value }))]"
        />
      </label>
      <label>
        {{ $t('File size') }}
        <UiSelect
          v-model="filters.size"
          :aria-label="$t('File size')"
          :options="[{ value: '', label: $t('All') }, ...SIZES.map(({ value, label }) => ({ value, label }))]"
        />
      </label>
      <label>
        {{ $t('Age') }}
        <UiSelect
          v-model="filters.age"
          :aria-label="$t('Age')"
          :options="[
            { value: 0, label: $t('All') },
            ...AGES.map(({ value, label }) => ({ value, label: $t(label) })),
          ]"
        />
      </label>
      <fieldset v-if="protocols.size > 1 || filters.protocol">
        <legend>{{ $t('Protocol') }}</legend>
        <button
          v-for="value in ['torrent', 'usenet']"
          :key="value"
          type="button"
          class="release-chip"
          :aria-pressed="filters.protocol === value"
          @click="toggle('protocol', value)"
        >
          {{ value === 'usenet' ? 'Usenet' : 'Torrent' }}
        </button>
      </fieldset>
      <label>
        {{ $t('Sort') }}
        <UiSelect
          v-model="sort"
          :aria-label="$t('Sort')"
          :options="SORTS.map(({ value, label }) => ({ value, label: $t(label) }))"
        />
      </label>
      <div class="release-panel-actions">
        <button type="button" class="ui-btn" :disabled="!chips.length" @click="reset">{{ $t('Clear filters') }}</button>
        <button type="button" class="ui-btn ui-btn-primary" @click="panel = false">{{ $t('Done') }}</button>
      </div>
    </div>

    <p v-if="searching" class="home-muted" role="status">{{ $t('Searching…') }}</p>
    <p v-else-if="!searched" class="search-empty">
      <span class="home-muted">{{ $t('Type a search term and press Enter.') }}</span>
    </p>
    <p v-else-if="!items.length && !failed" class="search-empty" role="status">
      <strong>{{ $t('No releases found') }}</strong>
      <span class="home-muted">{{ $t('Try a shorter search term.') }}</span>
    </p>
    <div v-else-if="items.length && !shown.length" class="search-empty" role="status">
      <strong>{{ $t('No releases with these filters') }}</strong>
      <button type="button" class="ui-btn" @click="reset">{{ $t('Clear filters') }}</button>
    </div>
    <template v-else-if="shown.length">
      <p class="home-muted search-count" role="status">{{ countLabel }}</p>
      <ul class="home-results">
        <li v-for="item in shown" :key="item.token" class="home-result">
          <div class="home-result-body release-name">
            <strong>{{ item.title }}</strong>
            <span>{{ item.detail }}</span>
          </div>
          <button
            type="button"
            class="ui-btn"
            :disabled="!item.can_request || busy === item.token"
            @click="emit('download', item)"
          >
            {{ busy === item.token ? $t('Sending…') : item.can_request ? $t('Download') : $t('Sent') }}
          </button>
        </li>
      </ul>
    </template>
  </div>
</template>
