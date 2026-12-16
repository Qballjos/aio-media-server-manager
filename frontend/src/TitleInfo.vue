<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { streamingUrl } from './streamingLinks.js'
import tmdbMark from './assets/ratings/tmdb.svg'
import imdbMark from './assets/ratings/imdb.svg'
import criticsFresh from './assets/ratings/rt_fresh.svg'
import criticsRotten from './assets/ratings/rt_rotten.svg'
import audienceFresh from './assets/ratings/rt_aud_fresh.svg'
import audienceRotten from './assets/ratings/rt_aud_rotten.svg'

const props = defineProps({
  detail: { type: Object, default: null },
  overview: { type: String, default: '' },
  title: { type: String, default: '' },
  series: Boolean,
  loading: Boolean,
  error: { type: String, default: '' },
})
const { t } = useI18n()
const expanded = ref(false)
const broken = reactive(new Set())
watch(
  () => props.title,
  () => (expanded.value = false),
)

const text = computed(() => props.detail?.overview || props.overview)
// Rotten Tomatoes shows another mark under 60%.
const tomato = (fresh, rotten) => (score) => (score >= 60 ? fresh : rotten)
const ratings = computed(() =>
  [
    ['TMDB', props.detail?.voteAverage, () => tmdbMark, 'tmdb'],
    ['IMDb', props.detail?.imdb, () => imdbMark, 'imdb'],
    [`RT ${t('Critics')}`, props.detail?.rtCritics, tomato(criticsFresh, criticsRotten), 'rt'],
    [`RT ${t('Audience')}`, props.detail?.rtAudience, tomato(audienceFresh, audienceRotten), 'rt'],
  ]
    .filter(([, score]) => score != null)
    .map(([label, score, mark, kind]) => ({
      label,
      kind,
      mark: mark(score),
      value: kind === 'rt' ? `${score}%` : Number(score).toFixed(1),
    })),
)
const providers = computed(() => props.detail?.streaming?.providers || [])
</script>

<template>
  <section class="tc-section tc-info">
    <p v-if="error && !text" class="tc-muted" role="alert">{{ error }}</p>
    <div v-if="ratings.length || providers.length" class="tc-scores">
      <ul v-if="ratings.length" class="tc-ratings" :aria-label="$t('Ratings')">
        <li v-for="row in ratings" :key="row.label">
          <img :src="row.mark" :alt="row.label" :title="row.label" :class="`is-${row.kind}`" />
          <b>{{ row.value }}</b>
        </li>
      </ul>
      <!-- Only services that carry the title; the logo is the one link on the card. -->
      <section v-if="providers.length" class="tc-streaming" :aria-label="$t('Streaming availability')">
        <ul>
          <li v-for="provider in providers" :key="provider.id">
            <component
              :is="streamingUrl(provider.id, title) ? 'a' : 'span'"
              v-if="provider.logo_url && !broken.has(provider.id)"
              class="tc-service"
              :href="streamingUrl(provider.id, title) || undefined"
              :target="streamingUrl(provider.id, title) ? '_blank' : undefined"
              :rel="streamingUrl(provider.id, title) ? 'noopener noreferrer' : undefined"
            >
              <img
                :src="provider.logo_url"
                :alt="provider.name"
                referrerpolicy="no-referrer"
                @error="broken.add(provider.id)"
              />
            </component>
            <span v-if="provider.logo_url && !broken.has(provider.id)" hidden>{{ provider.name }}</span>
            <!-- Without a logo the name is the link. -->
            <component
              :is="streamingUrl(provider.id, title) ? 'a' : 'strong'"
              v-else
              class="tc-service-name"
              :href="streamingUrl(provider.id, title) || undefined"
              :target="streamingUrl(provider.id, title) ? '_blank' : undefined"
              :rel="streamingUrl(provider.id, title) ? 'noopener noreferrer' : undefined"
            >
              {{ provider.name }}
            </component>
          </li>
        </ul>
        <p class="tc-muted">
          {{ $t('Availability by JustWatch') }}
          <template v-if="series">· {{ $t('Season availability may vary.') }}</template>
        </p>
      </section>
    </div>
    <p v-if="detail?.genres?.length" class="tc-genres">
      <span v-for="genre in detail.genres" :key="genre">{{ genre }}</span>
    </p>
    <p v-if="text" class="tc-overview" :class="{ 'is-clamped': !expanded }">{{ text }}</p>
    <p v-else-if="loading" class="tc-muted" role="status">{{ $t('Loading title…') }}</p>
    <p v-else-if="!error" class="tc-muted">{{ $t('No overview from Seerr.') }}</p>
    <button v-if="text.length > 160" type="button" class="tc-text-btn" @click="expanded = !expanded">
      {{ $t(expanded ? 'Show less' : 'More') }}
    </button>
    <p v-if="!loading && !error && detail && !ratings.length" class="tc-muted">
      {{ $t('Seerr did not include ratings.') }}
    </p>
  </section>
</template>
