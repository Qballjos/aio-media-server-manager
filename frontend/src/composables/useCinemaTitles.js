import { ref, watch } from 'vue'
import { apiJson } from '../api.js'
import { uiStyle } from '../uiStyle.js'

/** The header's titles, asked for once per visit and only in Cinema. ``null`` until the answer is in. */
export function useCinemaTitles(url) {
  const items = ref(null)
  let asked = false
  async function load() {
    if (uiStyle.value !== 'cinema' || asked) return
    asked = true
    try {
      const { res, data } = await apiJson(url)
      items.value = res.ok && Array.isArray(data.items) ? data.items : []
    } catch (_) {
      items.value = []
    }
  }
  watch(uiStyle, load, { immediate: true })
  return { items }
}
