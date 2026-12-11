import { computed, nextTick, ref, watch } from 'vue'
import { apiRequest as defaultApiRequest } from '../api.js'
import { t } from '../i18n/index.js'

const REQUESTS_WINDOW_SIZE = 20

/** Requests rail, filters and the approve/decline review dialog for the Home Requests and Approvals widgets. */
export function useHomeRequests({
  snapshot,
  loadSnapshot,
  mediaTypeMatches,
  withPublicUrls,
  apiRequest = defaultApiRequest,
}) {
  const requestsFilter = ref('all')
  const requestAvailability = ref('all')
  const pendingRequests = computed(() =>
    snapshot.value.requests.filter((item) => item.requestStatus === 1 && item.requestId),
  )
  const reviewDialog = ref(null)
  const pendingReview = ref(null)
  const reviewBusy = ref(false)
  const reviewError = ref('')
  const reviewNotice = ref('')

  async function openRequestReview(item) {
    pendingReview.value = item
    reviewError.value = ''
    reviewNotice.value = ''
    await nextTick()
    reviewDialog.value.showModal()
  }

  async function reviewRequest(action) {
    const item = pendingReview.value
    if (!item || reviewBusy.value) return
    reviewBusy.value = true
    reviewError.value = ''
    try {
      const res = await apiRequest(`/api/homepage/requests/${item.requestId}/${action}`, { method: 'POST' })
      if (!res.ok) throw new Error()
      const requestStatus = action === 'approve' ? 2 : 3
      snapshot.value.requests = snapshot.value.requests.map((row) =>
        row.requestId === item.requestId ? { ...row, requestStatus } : row,
      )
      reviewNotice.value = t(action === 'approve' ? 'Request approved.' : 'Request declined.')
      reviewDialog.value.close()
      await loadSnapshot(true)
    } catch (_) {
      reviewError.value = t('Could not update the request.')
    } finally {
      reviewBusy.value = false
    }
  }

  const requestsWindowStart = ref(0)
  const requestsRail = ref(null)
  const requestItems = computed(() =>
    (snapshot.value.requests || [])
      .filter(
        (item) =>
          mediaTypeMatches(item, requestsFilter.value) &&
          (requestAvailability.value === 'all' || (item.requestStatus === 2 && item.status !== 'available')),
      )
      .map((item) => withPublicUrls(item, 'seerr')),
  )
  const requestsWindowItems = computed(() =>
    requestItems.value.slice(requestsWindowStart.value, requestsWindowStart.value + REQUESTS_WINDOW_SIZE),
  )
  let shiftingRequests = false
  async function scrollRequests() {
    const rail = requestsRail.value
    if (!rail || shiftingRequests || rail.children.length < 2) return
    const pitch = rail.children[1].offsetLeft - rail.children[0].offsetLeft
    if (pitch <= 0) return
    const start = requestsWindowStart.value
    let shift = 0
    if (rail.scrollLeft <= 1 && start > 0) {
      shift = -Math.min(10, start)
    } else if (rail.scrollWidth - rail.scrollLeft - rail.clientWidth <= pitch) {
      shift = Math.min(
        10,
        Math.floor(rail.scrollLeft / pitch),
        Math.max(0, requestItems.value.length - REQUESTS_WINDOW_SIZE - start),
      )
    }
    if (!shift) return
    shiftingRequests = true
    const left = rail.scrollLeft
    requestsWindowStart.value += shift
    await nextTick()
    // Keep the same titles under the user's finger while recycling offscreen tiles.
    rail.scrollLeft = left - shift * pitch
    shiftingRequests = false
  }
  watch([requestsFilter, requestAvailability], async () => {
    requestsWindowStart.value = 0
    await nextTick()
    if (requestsRail.value) requestsRail.value.scrollLeft = 0
  })
  watch(
    () => requestItems.value.length,
    (count) => {
      requestsWindowStart.value = Math.min(
        requestsWindowStart.value,
        Math.max(0, count - REQUESTS_WINDOW_SIZE),
      )
    },
  )

  return {
    requestsFilter,
    requestAvailability,
    pendingRequests,
    reviewDialog,
    pendingReview,
    reviewBusy,
    reviewError,
    reviewNotice,
    openRequestReview,
    reviewRequest,
    requestsWindowStart,
    requestItems,
    requestsWindowItems,
    scrollRequests,
    requestsRail,
  }
}
