<script setup>
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import TitleCard from './TitleCard.vue'
import TitleInfo from './TitleInfo.vue'
import SeasonStrip from './SeasonStrip.vue'
import UiSelect from './UiSelect.vue'
import { apiError, apiRequest, readJson } from './api.js'
import { regionLocale } from './regionLocale.js'
import { useTitleDetail } from './composables/useTitleDetail.js'

/** The one card for a title on the administrator's Home: look, request, or review a request. */
const props = defineProps({
  /** (item, extra) => { ok, detail, seasons } */
  submit: { type: Function, required: true },
  /** (item, action, choice) => boolean */
  decide: { type: Function, required: true },
  busy: Boolean,
})

const { t } = useI18n()
const card = ref(null)
const title = useTitleDetail()
const { item, detail, logo, loading, error, series, facts } = title

const mode = ref('view')
const servers = ref([])
const serverId = ref(null)
const profileId = ref(null)
const rootFolder = ref('')
const languageProfileId = ref(null)
const tags = ref([])
const requestable = ref([])
const selected = ref([])
const optionsReady = ref(false)
const optionsLoading = ref(false)
const problem = ref('')
const confirming = ref(false)
let initial = {}
let version = 0

const server = computed(() => servers.value.find((one) => one.id === serverId.value) || null)
const canRequest = computed(() => mode.value === 'view' && !!item.value?.can_request)

const sameTags = (a, b) => String([...a].sort()) === String([...(b || [])].sort())
const preferred = (ids, current) => (ids.includes(current) ? current : (ids[0] ?? null))
function pickServer(id, wanted = {}) {
  const next = servers.value.find((one) => one.id === id)
  if (!next) return
  serverId.value = next.id
  profileId.value = preferred(
    (next.profiles || []).map((one) => one.id),
    wanted.profileId ?? next.profileId,
  )
  rootFolder.value =
    preferred(
      (next.folders || []).map((one) => one.path),
      wanted.rootFolder || next.rootFolder,
    ) || ''
  languageProfileId.value = preferred(
    (next.languages || []).map((one) => one.id),
    next.languageProfileId,
  )
  const known = (next.tags || []).map((one) => one.id)
  tags.value = (wanted.tags ?? next.activeTags ?? []).filter((tag) => known.includes(tag))
}

async function loadOptions(media, current) {
  optionsLoading.value = true
  const query = new URLSearchParams({ mediaType: media.mediaType })
  if (mode.value === 'view') query.set('mediaId', media.mediaId)
  try {
    const res = await apiRequest(`/api/homepage/request-options?${query}`)
    const options = await readJson(res)
    if (current !== version) return
    if (!res.ok || options.ok === false) {
      problem.value = apiError(options, t('Request failed.'))
      return
    }
    requestable.value = options.seasons || []
    if (mode.value === 'review') {
      servers.value = (options.servers || []).filter((one) => !!one.is4k === !!media.is4k)
      const wanted = servers.value.find((one) => one.id === media.serverId)
      const fallback = servers.value.find((one) => one.isDefault) || servers.value[0]
      pickServer((wanted || fallback)?.id, wanted ? media : {})
    } else {
      servers.value = options.needsChoice ? options.servers || [] : []
      pickServer((servers.value.find((one) => one.isDefault) || servers.value[0])?.id)
    }
    initial = { serverId: serverId.value, profileId: profileId.value, rootFolder: rootFolder.value, tags: [...tags.value] }
    optionsReady.value = true
  } catch (err) {
    if (current === version) problem.value = err.message || t('Request failed.')
  } finally {
    if (current === version) optionsLoading.value = false
  }
}

function start(media, nextMode) {
  const current = ++version
  mode.value = nextMode
  servers.value = []
  serverId.value = null
  requestable.value = []
  selected.value = []
  optionsReady.value = false
  optionsLoading.value = false
  problem.value = ''
  confirming.value = false
  const query = new URLSearchParams({ mediaType: media.mediaType || '', mediaId: media.mediaId || '' })
  title.load(
    media,
    media.mediaId ? `/api/homepage/title?${query}` : '',
    media.mediaId ? `/api/homepage/title-logo?${query}` : '',
  )
  card.value.show()
  if (nextMode === 'review' || media.can_request) loadOptions(media, current)
}
const open = (media) => start(media, 'view')
const review = (media) => start(media, 'review')
function closed() {
  version += 1
  title.clear()
}

/** Every season of the series; what can be picked comes from the request options. */
const seasons = computed(() => {
  const known = detail.value?.seasons || []
  if (mode.value === 'review') {
    const asked = item.value?.seasons || []
    return known.map((row) => (asked.includes(row.number) ? { ...row, state: 'requested' } : row))
  }
  const extra = requestable.value
    .filter((number) => !known.some((row) => row.number === number))
    .map((number) => ({ number, year: '', episodes: 0, state: '' }))
  return [...known, ...extra].sort((a, b) => a.number - b.number)
})

const seasonCount = (n) => t(n === 1 ? '{n} season' : '{n} seasons', { n })
const summary = computed(() => {
  const numbers = mode.value === 'review' ? item.value?.seasons || [] : selected.value
  if (!series.value || !numbers.length) return ''
  const episodes = (detail.value?.seasons || [])
    .filter((row) => numbers.includes(row.number))
    .reduce((total, row) => total + (row.episodes || 0), 0)
  const count = episodes ? t(episodes === 1 ? '{n} episode' : '{n} episodes', { n: episodes }) : ''
  return [seasonCount(numbers.length), count]
    .filter(Boolean)
    .join(', ')
})
const askedSeasons = computed(() =>
  (item.value?.seasons || [])
    .map((number) => (number === 0 ? t('Specials') : t('Season {number}', { number })))
    .join(', '),
)
const askedOn = computed(() => {
  const date = new Date(item.value?.createdAt || '')
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleDateString(regionLocale(), { dateStyle: 'medium' })
})

async function sendRequest() {
  if (props.busy) return
  const media = item.value
  const extra = {}
  if (media.mediaType === 'tv') {
    if (!selected.value.length) return
    extra.seasons = [...selected.value]
  }
  const chosen = server.value
  if (chosen) {
    extra.serverId = chosen.id
    if (profileId.value != null && chosen.profiles?.length) extra.profileId = profileId.value
    if (rootFolder.value && chosen.folders?.length) extra.rootFolder = rootFolder.value
    if (languageProfileId.value != null && (chosen.languages?.length || 0) > 1) {
      extra.languageProfileId = languageProfileId.value
    }
    // Untouched tags are left to Seerr, so its own tag rules keep working.
    if (!sameTags(tags.value, chosen.activeTags)) extra.tags = [...tags.value]
  }
  problem.value = ''
  const current = version
  const result = await props.submit(media, extra)
  if (current !== version) return
  if (result.ok) return card.value.close()
  problem.value = result.detail
  if (result.seasons) {
    requestable.value = result.seasons
    selected.value = selected.value.filter((season) => result.seasons.includes(season))
  }
}

async function answer(action) {
  if (props.busy) return
  // Only what the administrator changed is sent; untouched requests are approved as they are.
  const choice = {}
  if (action === 'approve' && server.value) {
    if (serverId.value !== initial.serverId) choice.serverId = serverId.value
    if (profileId.value !== initial.profileId) choice.profileId = profileId.value
    if (rootFolder.value !== initial.rootFolder) choice.rootFolder = rootFolder.value
    const moved = serverId.value !== initial.serverId
    if (server.value.tags?.length && (moved || !sameTags(tags.value, initial.tags))) choice.tags = [...tags.value]
    if (choice.profileId != null || choice.rootFolder || choice.tags) choice.serverId = serverId.value
  }
  problem.value = ''
  const current = version
  const ok = await props.decide(item.value, action, choice)
  if (current !== version) return
  if (ok) card.value.close()
  else {
    confirming.value = false
    problem.value = t('Could not update the request.')
  }
}

defineExpose({ open, review })
</script>

<template>
  <TitleCard
    ref="card"
    :label="$t(mode === 'review' ? 'Review request' : 'Title details')"
    :title="title.title.value"
    :backdrop="detail?.backdrop || ''"
    :trailer="detail?.trailer || ''"
    :logo="logo"
    :facts="facts"
    :busy="busy"
    @close="closed"
  >
    <template v-if="item">
      <section v-if="mode === 'review'" class="tc-section tc-asker">
        <p v-if="item.detail">
          <strong>{{ $t('Requested by {name}', { name: item.detail }) }}</strong>
        </p>
        <p class="tc-muted">
          <span v-if="askedOn">{{ askedOn }}</span>
          <span v-if="askedSeasons">{{ askedSeasons }}</span>
        </p>
      </section>
      <TitleInfo
        :detail="detail"
        :overview="item.overview || ''"
        :title="title.title.value"
        :series="series"
        :loading="loading"
        :error="error"
      />
      <section v-if="server" class="tc-section tc-fields">
        <label v-if="servers.length > 1">
          {{ $t('Server') }}
          <UiSelect
            :model-value="serverId"
            :options="
              servers.map((one) => ({ value: one.id, label: one.name + (one.is4k ? ' (4K)' : '') }))
            "
            @update:model-value="pickServer"
          />
        </label>
        <label v-if="server.profiles?.length > 1">
          {{ $t('Quality profile') }}
          <UiSelect
            v-model="profileId"
            :options="server.profiles.map((one) => ({ value: one.id, label: one.name }))"
          />
        </label>
        <label v-if="server.folders?.length > 1">
          {{ $t('Folder') }}
          <UiSelect
            v-model="rootFolder"
            :options="server.folders.map((one) => ({ value: one.path, label: one.path }))"
          />
        </label>
        <label v-if="mode === 'view' && server.languages?.length > 1">
          {{ $t('Language profile') }}
          <UiSelect
            v-model="languageProfileId"
            :options="server.languages.map((one) => ({ value: one.id, label: one.name }))"
          />
        </label>
        <fieldset v-if="server.tags?.length" class="tc-tags" :disabled="busy">
          <legend>{{ $t('Tags') }}</legend>
          <label v-for="one in server.tags" :key="one.id">
            <input v-model="tags" type="checkbox" :value="one.id" />
            {{ one.name }}
          </label>
        </fieldset>
      </section>
      <p v-if="optionsLoading" class="tc-muted" role="status">{{ $t('Loading request options…') }}</p>
      <SeasonStrip
        v-if="series && seasons.length"
        v-model="selected"
        :seasons="seasons"
        :selectable="canRequest ? requestable : []"
        :disabled="busy"
      />
      <p v-if="problem" class="ui-alert ui-alert-error" role="alert">{{ problem }}</p>
    </template>

    <template v-if="item && (canRequest || mode === 'review')" #footer>
      <footer v-if="confirming" class="tc-dock is-confirm">
        <div>
          <strong>{{
            askedSeasons
              ? $t('Decline {seasons}?', { seasons: askedSeasons })
              : $t('Decline this request?')
          }}</strong>
          <p class="tc-muted">{{ $t('The requester sees the request as declined. It can be requested again.') }}</p>
        </div>
        <div class="tc-actions">
          <button type="button" class="ui-btn" :disabled="busy" @click="confirming = false">
            {{ $t('Keep request') }}
          </button>
          <button type="button" class="ui-btn btn-danger" :disabled="busy" @click="answer('decline')">
            {{ $t('Decline request') }}
          </button>
        </div>
      </footer>
      <footer v-else class="tc-dock">
        <p class="tc-muted">
          <template v-if="summary">{{ summary }}</template>
          <template v-else-if="canRequest && series && optionsReady && !requestable.length">
            {{ $t('No seasons left to request.') }}
          </template>
        </p>
        <div v-if="mode === 'review'" class="tc-actions">
          <button type="button" class="ui-btn" :disabled="busy" @click="confirming = true">
            {{ $t('Decline') }}
          </button>
          <button
            type="button"
            class="ui-btn ui-btn-primary"
            :disabled="busy || optionsLoading"
            @click="answer('approve')"
          >
            {{ $t('Approve') }}
          </button>
        </div>
        <div v-else class="tc-actions">
          <button
            type="button"
            class="ui-btn ui-btn-primary"
            :disabled="!optionsReady || busy || (series && !selected.length)"
            @click="sendRequest"
          >
            {{ $t(busy ? 'Requesting…' : 'Request') }}
          </button>
        </div>
      </footer>
    </template>
  </TitleCard>
</template>
