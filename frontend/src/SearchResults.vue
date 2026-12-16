<script setup>
import { useI18n } from 'vue-i18n'
import { regionLocale } from './regionLocale.js'

/** Films and series as posters; a poster opens the title's card. */
defineProps({
  items: { type: Array, required: true },
  loading: Boolean,
  searched: Boolean,
  /** (item) => 'library' | 'partial' | 'requested' | '' */
  state: { type: Function, required: true },
  openable: { type: Function, default: () => true },
})
defineEmits(['open'])

const { t } = useI18n()
const BADGES = { library: 'In library', partial: 'Partly in library', requested: 'Requested' }
const meta = (item) =>
  [
    String(item.year || '').slice(0, 4),
    t(item.mediaType === 'tv' ? 'TV series' : 'Movie'),
    item.voteAverage
      ? `TMDB ${item.voteAverage.toLocaleString(regionLocale(), { minimumFractionDigits: 1 })}`
      : '',
  ]
    .filter(Boolean)
    .join(' · ')
</script>

<template>
  <div v-if="loading" class="search-grid" role="status" :aria-label="$t('Searching…')">
    <span v-for="n in 4" :key="n" class="search-tile is-loading"><span class="search-art" /></span>
  </div>
  <template v-else-if="searched && !items.length">
    <p class="search-empty" role="status">
      <strong>{{ $t('No films or series found') }}</strong>
      <span class="home-muted">{{ $t('Check the spelling or try a shorter title.') }}</span>
    </p>
  </template>
  <template v-else-if="items.length">
    <p class="home-muted search-count" role="status">
      {{ $t(items.length === 1 ? '{n} result' : '{n} results', { n: items.length }) }}
    </p>
    <ul class="search-grid">
      <li v-for="item in items" :key="`${item.mediaType}:${item.mediaId}`">
        <component
          :is="openable(item) ? 'button' : 'div'"
          class="search-tile"
          :type="openable(item) ? 'button' : undefined"
          @click="openable(item) && $emit('open', item)"
        >
          <span class="search-art">
            <img v-if="item.poster" :src="item.poster" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer" />
            <span v-if="state(item)" class="search-badge" :class="`is-${state(item)}`">{{
              $t(BADGES[state(item)])
            }}</span>
          </span>
          <strong>{{ item.title }}</strong>
          <span class="search-meta">{{ meta(item) }}</span>
        </component>
      </li>
    </ul>
  </template>
</template>
