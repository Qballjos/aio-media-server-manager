<script setup>
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import TitleCard from './TitleCard.vue'
import TitleInfo from './TitleInfo.vue'
import SeasonStrip from './SeasonStrip.vue'
import { apiJson } from './api.js'
import { regionLocale } from './regionLocale.js'
import { useTitleDetail } from './composables/useTitleDetail.js'

/** The one card for a media user: request a title, or follow a request and report a problem. */
const emit = defineEmits(['submitted', 'report-sent'])
const { t } = useI18n()
const card = ref(null)
const title = useTitleDetail()
const { item, detail, logo, loading, error, series, facts } = title

const mode = ref('request')
const status = ref('')
const requestable = ref([])
const selected = ref([])
const seasonsLoading = ref(false)
const submitting = ref(false)
const problem = ref('')
const reporting = ref(false)
const subject = ref('')
const description = ref('')
const reportBusy = ref(false)
const reportFailed = ref(false)
const reportSent = ref(false)
let version = 0

const reference = computed(() =>
  mode.value === 'details' && item.value ? t('Request #{id}', { id: item.value.id }) : '',
)
const heading = computed(() => title.title.value || reference.value)
const wanted = computed(() => !!item.value && !item.value.available && !item.value.requestUnavailable)

function start(media, nextMode) {
  version += 1
  mode.value = nextMode
  requestable.value = []
  selected.value = []
  seasonsLoading.value = false
  submitting.value = false
  problem.value = ''
  reporting.value = false
  reportFailed.value = false
  reportSent.value = false
  description.value = ''
  const url = media.mediaId ? `/api/media-discovery/titles/${media.mediaType}/${media.mediaId}` : ''
  title.load(media, url, url && `${url}/logo`)
  card.value.show()
}

async function open(media) {
  start(media, 'request')
  if (media.mediaType !== 'tv' || media.available || media.requestUnavailable) return
  const current = version
  seasonsLoading.value = true
  try {
    const { res, data } = await apiJson(`/api/media-discovery/tv/${media.mediaId}/seasons`)
    if (!res.ok) throw new Error()
    if (current === version) requestable.value = data.seasons
  } catch (_) {
    if (current === version) problem.value = 'Could not load seasons.'
  } finally {
    if (current === version) seasonsLoading.value = false
  }
}

function details(media, statusLabel) {
  status.value = statusLabel
  start(media, 'details')
  subject.value = heading.value.slice(0, 160)
}

function closed() {
  version += 1
  title.clear()
}

const seasons = computed(() => {
  const known = detail.value?.seasons || []
  const row = (number) => known.find((one) => one.number === number) || { number, year: '', state: '' }
  if (mode.value === 'details') {
    const have = item.value?.availableSeasons || []
    const asked = item.value?.status === 'declined' ? '' : item.value?.status === 'approved' ? 'coming' : 'requested'
    return (item.value?.seasons || []).map((number) => ({
      ...row(number),
      state: have.includes(number) ? 'library' : asked,
    }))
  }
  const numbers = [...new Set([...known.map((one) => one.number), ...requestable.value])]
  return numbers.sort((a, b) => a - b).map(row)
})

const askedOn = computed(() => {
  const date = new Date(item.value?.createdAt || '')
  return Number.isNaN(date.getTime())
    ? ''
    : date.toLocaleString(regionLocale(), { dateStyle: 'medium', timeStyle: 'short' })
})
const steps = computed(() => {
  if (mode.value !== 'details' || !item.value) return []
  const { status: state, available } = item.value
  const rows = [{ label: 'Requested on', note: askedOn.value, done: true }]
  if (state === 'declined') return [...rows, { label: 'Declined', done: true }]
  const approved = state === 'approved'
  return [...rows, { label: 'Approved', done: approved }, { label: 'Available', done: !!available }]
})

const summary = computed(() => {
  const n = selected.value.length
  return n ? t(n === 1 ? '{n} season' : '{n} seasons', { n }) : ''
})

async function send() {
  if (submitting.value || !wanted.value) return
  const current = version
  const { mediaType, mediaId } = item.value
  const payload = { mediaType, mediaId }
  if (mediaType === 'tv') payload.seasons = [...selected.value]
  submitting.value = true
  problem.value = ''
  try {
    const { res, data } = await apiJson('/api/media-discovery/requests', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
    if (res.ok) {
      emit('submitted')
      if (current === version) card.value.close()
      return
    }
    if (current !== version) return
    if (res.status === 409 && Array.isArray(data.seasons)) {
      requestable.value = data.seasons
      selected.value = selected.value.filter((season) => data.seasons.includes(season))
      problem.value = 'Some seasons can no longer be requested.'
    } else if (res.status === 403) {
      problem.value = 'Request permission or limit reached.'
    } else if (
      res.status === 409 &&
      ['This film has already been requested.', 'This film is already available.'].includes(data.detail)
    ) {
      problem.value = data.detail
    } else {
      problem.value = 'This title could not be requested.'
    }
  } catch (_) {
    if (current === version) problem.value = 'This title could not be requested.'
  } finally {
    if (current === version) submitting.value = false
  }
}

async function sendReport() {
  if (reportBusy.value || !description.value.trim()) return
  const current = version
  reportBusy.value = true
  reportFailed.value = false
  try {
    const { res } = await apiJson('/api/support', {
      method: 'POST',
      body: JSON.stringify({
        subject: (subject.value.trim() || heading.value).slice(0, 160),
        message: [reference.value, description.value.trim()].join('\n\n'),
      }),
    })
    if (!res.ok) throw new Error()
    emit('report-sent')
    if (current !== version) return
    reporting.value = false
    reportSent.value = true
  } catch (_) {
    if (current === version) reportFailed.value = true
  } finally {
    reportBusy.value = false
  }
}

defineExpose({ open, details })
</script>

<template>
  <TitleCard
    ref="card"
    :label="$t(mode === 'details' ? 'Request details' : 'Title details')"
    :title="heading"
    :backdrop="detail?.backdrop || ''"
    :trailer="detail?.trailer || ''"
    :logo="logo"
    :facts="reference && title.title.value ? [...facts, reference] : facts"
    :busy="submitting || reportBusy"
    @close="closed"
  >
    <template v-if="item">
      <section v-if="mode === 'details'" class="tc-section">
        <p class="tc-status">{{ $t(status) }}</p>
        <ol class="tc-steps">
          <li v-for="step in steps" :key="step.label" :class="{ 'is-done': step.done }">
            <strong>{{ $t(step.label) }}</strong>
            <span v-if="step.note">{{ step.note }}</span>
          </li>
        </ol>
      </section>
      <TitleInfo
        :detail="detail"
        :overview="item.overview || ''"
        :title="title.title.value"
        :series="series"
        :loading="loading"
        :error="error"
      />
      <p v-if="seasonsLoading" class="tc-muted" role="status">{{ $t('Loading seasons…') }}</p>
      <SeasonStrip
        v-if="series && seasons.length"
        v-model="selected"
        :seasons="seasons"
        :selectable="mode === 'request' ? requestable : []"
        :disabled="submitting"
      />
      <p v-if="problem" class="ui-alert ui-alert-error" role="alert">{{ $t(problem) }}</p>

      <form v-if="reporting" id="tc-report" class="tc-section tc-report" @submit.prevent="sendReport">
        <h3>{{ $t('Report a problem') }}</h3>
        <label class="ui-field">
          {{ $t('Subject') }}
          <input v-model="subject" class="ui-input" maxlength="160" :disabled="reportBusy" />
        </label>
        <label class="ui-field">
          {{ $t('Description') }}
          <textarea
            v-model="description"
            class="ui-input"
            rows="3"
            :maxlength="3998 - reference.length"
            :disabled="reportBusy"
            required
          />
        </label>
        <p v-if="reportFailed" class="ui-alert ui-alert-error" role="alert">
          {{ $t('Support request failed. Try again.') }}
        </p>
      </form>
      <p v-if="reportSent" role="status">{{ $t('Report sent to the administrator.') }}</p>
    </template>

    <template v-if="item" #footer>
      <footer v-if="mode === 'details'" class="tc-dock">
        <span />
        <div v-if="reporting" class="tc-actions">
          <button type="button" class="ui-btn" :disabled="reportBusy" @click="reporting = false">
            {{ $t('Cancel') }}
          </button>
          <button
            type="submit"
            form="tc-report"
            class="ui-btn ui-btn-primary"
            :disabled="reportBusy || !description.trim()"
          >
            {{ $t('Send report') }}
          </button>
        </div>
        <div v-else-if="!reportSent" class="tc-actions">
          <button type="button" class="ui-btn" @click="reporting = true">{{ $t('Report a problem') }}</button>
        </div>
      </footer>
      <footer v-else-if="!item.available" class="tc-dock">
        <p class="tc-muted">
          <template v-if="item.requestUnavailable">{{ $t('Nothing left to request.') }}</template>
          <template v-else-if="summary">{{ summary }}</template>
          <template v-else-if="series && !seasonsLoading && !requestable.length && !problem">
            {{ $t('No seasons left to request.') }}
          </template>
        </p>
        <div v-if="wanted" class="tc-actions">
          <button
            type="button"
            class="ui-btn ui-btn-primary"
            :disabled="seasonsLoading || submitting || (series && !selected.length)"
            @click="send"
          >
            {{ $t('Send request') }}
          </button>
        </div>
      </footer>
    </template>
  </TitleCard>
</template>
