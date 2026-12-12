<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import HomeGreeting from './HomeGreeting.vue'
import HomeGrid from './HomeGrid.vue'
import MemberPosterRail from './MemberPosterRail.vue'
import MemberPosterTile from './MemberPosterTile.vue'
import HomeWidgetPicker from './HomeWidgetPicker.vue'
import HomeLooksMedia from './HomeLooksMedia.vue'
import HomeLooksPlanned from './HomeLooksPlanned.vue'
import HomeLooksStatus from './HomeLooksStatus.vue'
import MemberMediaDetails from './MemberMediaDetails.vue'
import * as looks from './homeLooks.js'
import { homeEditing, viewportBp } from './homeLayout.js'
import { BREAKPOINTS, collapseEmptyRows, firstFree, fitItem, resolve } from './homeGrid.js'
import {
  MEMBER_WIDGETS,
  defaultMemberLayout,
  memberLayoutFor,
  readMemberLayouts,
  saveMemberLayouts,
} from './memberHomeLayout.js'
import MemberUtilityWidgets from './MemberUtilityWidgets.vue'
import MemberTrendingDialog from './MemberTrendingDialog.vue'
import MemberRequestDialog from './MemberRequestDialog.vue'
import CalendarFeed from './CalendarFeed.vue'
import MemberRecent from './MemberRecent.vue'
import MemberResume from './MemberResume.vue'
import MemberRequests from './MemberRequests.vue'
import { t } from './i18n/index.js'
import { apiJson } from './api.js'
import { startGuardedInterval } from './pageVisible.js'
import {
  memberRecentRow,
  memberRequestRow,
  useNewLooks,
  useRequestLooks,
  useUpcomingLooks,
} from './composables/useLookFeeds.js'

const props = defineProps({ accountId: { type: String, required: true }, displayName: String })
const layouts = ref(readMemberLayouts(props.accountId))
const layout = computed(() => memberLayoutFor(layouts.value, viewportBp.value))
const calendarPhone = computed(() => viewportBp.value === 'phone')
const calendarWide = computed(() => {
  const item = layout.value.find((entry) => entry.id === 'calendar')
  return !!item && !calendarPhone.value && item.w * 12 >= 7 * BREAKPOINTS[viewportBp.value].cols
})
const editingWidget = ref('')
/** Writes the given screen sizes' layouts; the other sizes keep what they have. */
function writeLayouts(patch) {
  const upgraded = Object.fromEntries(
    Object.keys(BREAKPOINTS)
      .filter((bp) => Array.isArray(layouts.value[bp]))
      .map((bp) => [bp, memberLayoutFor(layouts.value, bp)]),
  )
  const changed = Object.fromEntries(Object.entries(patch).map(([bp, next]) => [bp, collapseEmptyRows(next)]))
  layouts.value = { ...upgraded, greetingAdded: true, ...changed }
  saveMemberLayouts(props.accountId, layouts.value)
}
function saveLayout(next) {
  writeLayouts({ [viewportBp.value]: next })
}
function removeWidget(id) {
  saveLayout(layout.value.filter((item) => item.id !== id))
  editingWidget.value = ''
}

/** The picker's add: a size chosen for this screen, the default for the others; "Every size" fills all three. */
function addLook(id, size = null, everySize = false) {
  const patch = {}
  for (const bp of everySize ? Object.keys(BREAKPOINTS) : [viewportBp.value]) {
    const current = memberLayoutFor(layouts.value, bp)
    if (current.some((item) => item.id === id)) continue
    const cols = BREAKPOINTS[bp].cols
    const [w, h] = size && bp === viewportBp.value ? size : MEMBER_WIDGETS[id].size[bp]
    const fitted = fitItem({ id, x: 0, y: 0, w, h }, cols, MEMBER_WIDGETS)
    patch[bp] = [...current, { ...fitted, ...firstFree(current, fitted.w, fitted.h, cols) }]
  }
  if (Object.keys(patch).length) writeLayouts(patch)
}

const pickerOpen = ref(false)
const pickerCategories = looks.memberPickerCategories()
/** Per widget, the other screen sizes it is already on. */
const elsewhere = computed(() =>
  Object.fromEntries(
    Object.keys(MEMBER_WIDGETS).map((id) => [
      id,
      Object.keys(BREAKPOINTS)
        .filter(
          (bp) => bp !== viewportBp.value && memberLayoutFor(layouts.value, bp).some((item) => item.id === id),
        )
        .map((bp) => BREAKPOINTS[bp].label),
    ]),
  ),
)
watch(homeEditing, (on) => {
  if (!on) pickerOpen.value = false
})

// Member looks read /api/media-discovery/* only. Each source is fetched (page 1) while a look that uses it is on Home
// or the picker is open. Trending reuses the list this page already loads.
const MEMBER_NEW_LOOKS = ['newCarousel', 'newBillboard', 'newPosters', 'newBanners', 'newSpotlight']
const MEMBER_TREND_LOOKS = ['trendMosaic', 'trendSpotlight']
const MEMBER_TOP_LOOKS = ['trendTop', 'trendTopTv']
const MEMBER_PLANNED_LOOKS = ['reqPipeline', 'reqTiles', 'calWeek', 'calTimeline', 'calNext']
const lookRows = ref({ recent: [], requests: [], calendar: [], top: { movie: [], tv: [] } })
// Later pages of the same three member feeds: page 1 is what the loaders below fetch, the looks ask for the rest.
const recentLooks = useNewLooks(computed(() => lookRows.value.recent), 'member')
const requestLooks = useRequestLooks(computed(() => lookRows.value.requests), 'member')
const calendarLooks = useUpcomingLooks(computed(() => lookRows.value.calendar), 'member')
const wanted = (ids) => computed(() => pickerOpen.value || layout.value.some((item) => ids.includes(item.id)))
const wantRecent = wanted(MEMBER_NEW_LOOKS)
const wantRequests = wanted(['reqPipeline', 'reqTiles'])
const wantCalendar = wanted(['calWeek', 'calTimeline', 'calNext'])
// Top 10 films and series: this week's list from /api/media-discovery/trending/top, refreshed every 10 minutes while shown.
const wantTop = wanted(MEMBER_TOP_LOOKS)
async function loadTopLook() {
  try {
    const { res, data } = await apiJson('/api/media-discovery/trending/top')
    if (res.ok) lookRows.value.top = { movie: data.movie || [], tv: data.tv || [] }
  } catch (_) {
    /* the looks keep what they had */
  }
}
watch(wantTop, (on) => on && loadTopLook(), { immediate: true })
const topPoll = startGuardedInterval(() => wantTop.value && loadTopLook(), 600000)

async function loadRecentLook() {
  try {
    const { res, data } = await apiJson('/api/media-discovery/recent?page=1')
    if (!res.ok) return
    lookRows.value.recent = data.items.map(memberRecentRow)
  } catch (_) {
    /* the looks keep what they had */
  }
}
async function loadRequestsLook() {
  try {
    const { res, data } = await apiJson('/api/media-discovery/requests?page=1')
    // The looks read asked, approved and available; the API sends pending, approved or declined.
    if (res.ok) lookRows.value.requests = data.items.map(memberRequestRow)
  } catch (_) {
    /* the looks keep what they had */
  }
}
async function loadCalendarLook() {
  try {
    const now = new Date()
    const start = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
    const { res, data } = await apiJson(`/api/media-discovery/calendar?start=${start}&days=28`)
    if (res.ok) lookRows.value.calendar = data.items
  } catch (_) {
    /* the looks keep what they had */
  }
}
watch(wantRecent, (on) => on && loadRecentLook(), { immediate: true })
watch(wantRequests, (on) => on && loadRequestsLook(), { immediate: true })
watch(wantCalendar, (on) => on && loadCalendarLook(), { immediate: true })
const lookDetails = ref(null)

const memberRecent = computed(() => looks.memberNewItems(recentLooks.rows.value))
const memberTrending = computed(() => looks.memberTrendingItems(trending.value))
const memberTopFilms = computed(() => looks.memberTopItems(lookRows.value.top.movie))
const memberTopSeries = computed(() => looks.memberTopItems(lookRows.value.top.tv))
const memberRequests = computed(() => looks.memberRequestItems(requestLooks.rows.value))
const memberCalendar = computed(() => looks.memberCalendarItems(calendarLooks.rows.value))
const MEMBER_ITEMS = {
  newCarousel: memberRecent,
  newBillboard: memberRecent,
  newPosters: memberRecent,
  newBanners: memberRecent,
  newSpotlight: memberRecent,
  trendTop: memberTopFilms,
  trendTopTv: memberTopSeries,
  trendMosaic: memberTrending,
  trendSpotlight: memberTrending,
  reqPipeline: memberRequests,
  reqTiles: memberRequests,
  calWeek: memberCalendar,
  calTimeline: memberCalendar,
  calNext: memberCalendar,
}
function memberItemsOf(id) {
  return MEMBER_ITEMS[id]?.value ?? []
}
/** A member look asked for more: the next page of its feed. Single-title looks have none. */
function moreMemberFor(id) {
  if (MEMBER_NEW_LOOKS.includes(id)) return recentLooks.more()
  if (MEMBER_TREND_LOOKS.includes(id)) return hasMore.value ? loadTrending() : undefined
  if (id === 'reqPipeline' || id === 'reqTiles') return requestLooks.more()
  if (id === 'calWeek' || id === 'calTimeline') return calendarLooks.more()
  return undefined
}
/** Newly available titles open the member's detail page; trending, request and calendar titles open the title dialog. */
function openRecentLook(item) {
  if (item.raw?.id && !item.raw?.mediaId) lookDetails.value?.open({ ...item.raw, poster: item.poster }, 'Available')
}
function openMemberTitle(item) {
  const raw = item.raw || {}
  // Keep the availability flags, so the dialog knows the title is already in the library or requested.
  if (raw.mediaType && raw.mediaId) trendingDialog.value?.open(raw)
}
function resizeWidget(w, h) {
  const item = layout.value.find((row) => row.id === editingWidget.value)
  if (!item) return
  const cols = BREAKPOINTS[viewportBp.value].cols
  saveLayout(resolve(layout.value, item.id, fitItem({ ...item, w, h }, cols, MEMBER_WIDGETS), cols))
}
onUnmounted(() => {
  homeEditing.value = false
  topPoll()
})

const query = ref('')
const searchInput = ref(null)
/** The Home grid's own copy of the search field; the picker's preview copy never takes this ref. */
function liveSearchInput(el) {
  searchInput.value = looks.liveEl(searchInput.value, el)
}
const gridRef = ref(null)
let searchVersion = 0
const requestDialog = ref(null)
const trendingDialog = ref(null)
const requestRevision = ref(0)
const reportRevision = ref(0)
const results = ref([])
const trending = ref([])
const searched = ref(false)
const searchBusy = ref(false)
const trendingBusy = ref(false)
const searchError = ref(false)
const trendingError = ref(false)
const hasMore = ref(false)
let page = 0
let trendingVersion = 0

function seasonLabel(numbers) {
  return numbers.map((number) => (number === 0 ? t('Specials') : t('Season {number}', { number }))).join(', ')
}

function clearSearch() {
  searchVersion += 1
  query.value = ''
  searched.value = false
  searchBusy.value = false
  searchError.value = false
  results.value = []
  searchInput.value?.focus()
}

async function search() {
  const term = query.value.trim()
  if (searchBusy.value || term.length < 2) return
  const current = ++searchVersion
  searchBusy.value = true
  searchError.value = false
  searched.value = false
  results.value = []
  try {
    const { res, data } = await apiJson(`/api/media-discovery/search?q=${encodeURIComponent(term)}`)
    if (!res.ok) throw new Error()
    if (current !== searchVersion) return
    results.value = data.items
    searched.value = true
  } catch (_) {
    if (current === searchVersion) searchError.value = true
  } finally {
    if (current === searchVersion) searchBusy.value = false
  }
}

async function loadTrending({ replace = false } = {}) {
  if (trendingBusy.value && !replace) return
  const current = ++trendingVersion
  const nextPage = replace ? 1 : page + 1
  trendingBusy.value = true
  trendingError.value = false
  if (replace) {
    trending.value = []
    page = 0
  }
  try {
    const { res, data } = await apiJson(`/api/media-discovery/trending?page=${nextPage}`)
    if (!res.ok) throw new Error()
    if (current !== trendingVersion) return
    const seen = new Set(trending.value.map((item) => `${item.mediaType}:${item.mediaId}`))
    trending.value.push(...data.items.filter((item) => !seen.has(`${item.mediaType}:${item.mediaId}`)))
    page = nextPage
    hasMore.value = data.has_more
  } catch (_) {
    if (current === trendingVersion) trendingError.value = true
  } finally {
    if (current === trendingVersion) trendingBusy.value = false
  }
}

function onRequestSubmitted() {
  requestRevision.value += 1
  loadTrending({ replace: true })
}
watch(requestRevision, () => wantRequests.value && loadRequestsLook())

onMounted(() => loadTrending())

// Notification links: /home?media=<movie|tv>:<tmdbId> opens that title, then the query is cleared.
const route = useRoute()
const router = useRouter()
function openLinkedMedia() {
  const match = /^(movie|tv):(\d+)$/.exec(String(route.query.media || ''))
  if (!route.query.media) return
  const { media: _media, ...query } = route.query
  router.replace({ query })
  if (match) trendingDialog.value?.open({ mediaType: match[1], mediaId: Number(match[2]) })
}
onMounted(openLinkedMedia)
watch(() => route.query.media, openLinkedMedia)
</script>

<template>
  <div class="member-discovery">
    <div v-if="homeEditing" class="glass-card home-card member-edit-controls">
      <div class="home-widget-head">
        <h3>{{ $t('Edit the Home layout') }}</h3>
        <button
          type="button"
          class="ui-btn ui-btn-ghost"
          @click="saveLayout(defaultMemberLayout(viewportBp))"
        >
          {{ $t('Reset to defaults') }}
        </button>
      </div>
      <div class="member-edit-actions">
        <button type="button" class="ui-btn ui-btn-primary" @click="pickerOpen = true">
          {{ $t('Add widget') }}
        </button>
      </div>
      <div v-if="editingWidget" class="member-edit-actions">
        <strong>{{ $t(MEMBER_WIDGETS[editingWidget].label) }}</strong>
        <button
          v-for="[w, h, label] in MEMBER_WIDGETS[editingWidget].presets || [
            [4, 2, 'Small'],
            [6, 2, 'Half'],
            [12, 3, 'Full'],
          ]"
          :key="label"
          type="button"
          class="ui-btn ui-btn-ghost"
          @click="resizeWidget(w, h)"
        >
          {{ $t(label) }}
        </button>
        <button type="button" class="ui-btn ui-btn-ghost" @click="editingWidget = ''">
          {{ $t('Close') }}
        </button>
      </div>
    </div>
    <p v-if="requestRevision" class="home-muted" role="status">{{ $t('Request sent.') }}</p>
    <HomeGrid
      ref="gridRef"
      :layout="layout"
      :bp="viewportBp"
      :editing="homeEditing"
      :widget-specs="MEMBER_WIDGETS"
      :raise="!homeEditing && (searched || searchBusy || searchError) ? 'searchbar' : ''"
      @change="saveLayout"
      @remove="removeWidget"
      @open="editingWidget = $event"
    >
      <template #greeting><HomeGreeting :name="displayName" /></template>
      <template #searchbar>
        <section class="home-search member-search" :aria-label="$t('Search')">
          <form class="home-search-pill glass-pill" role="search" @submit.prevent="search">
            <svg
              class="home-search-mark"
              width="20"
              height="20"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="2"
              aria-hidden="true"
            >
              <circle cx="11" cy="11" r="7" />
              <path d="m20 20-4-4" />
            </svg>
            <input
              :ref="liveSearchInput"
              v-model="query"
              class="home-search-input"
              type="search"
              maxlength="160"
              enterkeyhint="search"
              :aria-label="$t('Search films and series')"
              :placeholder="$t('Search movies and TV to request')"
            />
            <button
              v-if="query"
              type="button"
              class="home-search-clear"
              :aria-label="$t('Clear search')"
              @click="clearSearch"
            >
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="2.5"
                aria-hidden="true"
              >
                <path d="m6 6 12 12M18 6 6 18" />
              </svg>
            </button>
            <button
              class="ui-btn ui-btn-primary home-search-btn"
              type="submit"
              :aria-label="$t('Search')"
              :disabled="searchBusy || query.trim().length < 2"
            >
              <svg
                class="home-search-go"
                width="18"
                height="18"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="2"
                aria-hidden="true"
              >
                <circle cx="11" cy="11" r="7" />
                <path d="m20 20-4-4" />
              </svg>
              <span>{{ $t('Search') }}</span>
            </button>
          </form>
          <div
            v-if="!homeEditing && (searched || searchBusy || searchError)"
            class="home-hero-results glass-popover"
          >
            <div class="home-results-scroll">
              <div class="home-widget-head">
                <h3>{{ $t('Search') }}</h3>
                <button type="button" class="ui-btn ui-btn-ghost" @click="clearSearch">
                  {{ $t('Close') }}
                </button>
              </div>
              <p v-if="searchBusy" class="home-muted" role="status">{{ $t('Searching…') }}</p>
              <p v-else-if="searchError" class="home-muted" role="alert">
                {{ $t('Media search is temporarily unavailable.') }}
              </p>
              <p v-else-if="!results.length" class="home-muted">{{ $t('No matching titles.') }}</p>
              <ul v-else class="home-results">
                <li v-for="item in results" :key="`${item.mediaType}:${item.mediaId}`" class="home-result">
                  <img
                    v-if="item.poster"
                    :src="item.poster"
                    alt=""
                    loading="lazy"
                    referrerpolicy="no-referrer"
                    class="home-poster"
                  />
                  <div class="home-result-body">
                    <strong>{{ item.title }}</strong>
                    <span
                      >{{ $t(item.mediaType === 'tv' ? 'TV' : 'Movie') }} {{ item.year?.slice(0, 4) }}</span
                    >
                    <span v-if="item.available" class="home-status is-available">{{ $t('Available') }}</span>
                    <span v-else-if="item.availableSeasons?.length" class="home-status is-partial">
                      {{
                        $t('Available seasons: {seasons}', { seasons: seasonLabel(item.availableSeasons) })
                      }}
                    </span>
                    <span v-else-if="item.partiallyAvailable" class="home-status is-partial">{{
                      $t('Partially available')
                    }}</span>
                  </div>
                  <span v-if="item.requestUnavailable" class="home-status">{{
                    $t('Nothing left to request.')
                  }}</span>
                  <button
                    v-if="!item.available && !item.requestUnavailable"
                    type="button"
                    class="ui-btn ui-btn-primary"
                    @click="requestDialog.open(item)"
                  >
                    {{ $t(item.mediaType === 'tv' ? 'Request seasons' : 'Request') }}
                  </button>
                </li>
              </ul>
            </div>
          </div>
        </section>
      </template>
      <template #requests
        ><MemberRequests :key="requestRevision" @report-sent="reportRevision += 1"
      /></template>
      <template v-for="id in MEMBER_NEW_LOOKS" #[id] :key="id">
        <HomeLooksMedia :look="id" :items="memberItemsOf(id)" member @open="openRecentLook" @more="moreMemberFor(id)" />
      </template>
      <template v-for="id in MEMBER_TREND_LOOKS" #[id] :key="id">
        <HomeLooksMedia :look="id" :items="memberItemsOf(id)" member @open="openMemberTitle" @more="moreMemberFor(id)" />
      </template>
      <template v-for="id in MEMBER_PLANNED_LOOKS" #[id] :key="id">
        <HomeLooksPlanned :look="id" :items="memberItemsOf(id)" member @open="openMemberTitle" @more="moreMemberFor(id)" />
      </template>
      <template #resume><MemberResume /></template>
      <template #recent><MemberRecent @report-sent="reportRevision += 1" /></template>
      <template #calendar><CalendarFeed member :wide="calendarWide" :phone="calendarPhone" /></template>
      <template #limits><MemberUtilityWidgets :key="requestRevision" widget="limits" /></template>
      <template #support><MemberUtilityWidgets :key="reportRevision" widget="support" /></template>
      <template #trending>
        <MemberPosterRail
          :title="$t('Trending')"
          :has-items="!!trending.length"
          :auto-load="hasMore && !trendingBusy && !trendingError"
          @load-more="loadTrending()"
        >
          <MemberPosterTile
            v-for="item in trending"
            :key="`${item.mediaType}:${item.mediaId}`"
            :title="item.title"
            :poster="item.poster"
            :media-type="item.mediaType"
            :meta="item.partiallyAvailable || item.availableSeasons?.length ? $t('Partially available') : ''"
            :tone="item.partiallyAvailable || item.availableSeasons?.length ? 'is-partial' : ''"
            :action-label="item.title"
            @open="trendingDialog.open(item)"
          />
          <template #status>
            <p v-if="trendingBusy" class="home-muted" role="status">{{ $t('Loading Trending…') }}</p>
            <template v-else-if="trendingError">
              <p class="home-muted" role="alert">{{ $t('Trending is temporarily unavailable.') }}</p>
              <button type="button" class="ui-btn ui-btn-ghost" @click="loadTrending()">
                {{ $t('Retry') }}
              </button>
            </template>
            <p v-else-if="!trending.length && !hasMore" class="home-muted">{{ $t('No trending titles.') }}</p>
          </template>
        </MemberPosterRail>
      </template>
    </HomeGrid>
    <HomeWidgetPicker
      v-if="homeEditing && pickerOpen"
      :categories="pickerCategories"
      :layout="layout"
      :bp="viewportBp"
      :specs="MEMBER_WIDGETS"
      :elsewhere="elsewhere"
      :widget-slots="gridRef?.widgetSlots"
      :grid="gridRef?.metrics"
      @add="addLook"
      @remove="removeWidget"
      @close="pickerOpen = false"
    >
    </HomeWidgetPicker>
    <MemberMediaDetails ref="lookDetails" library-title />
    <MemberTrendingDialog ref="trendingDialog" @request="requestDialog.open($event)" />
    <MemberRequestDialog ref="requestDialog" @submitted="onRequestSubmitted" />
  </div>
</template>

<style scoped>
.member-discovery {
  display: grid;
  gap: 1rem;
  min-width: 0;
}
.member-edit-controls {
  container-type: inline-size;
  height: auto;
}
.member-edit-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem;
}
.member-search .home-search-pill {
  padding-inline-start: 1rem;
}
</style>
