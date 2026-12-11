import { onMounted, ref } from 'vue'
import { apiJson } from '../api.js'

/** Whether HolyArrs is installed; settings it makes pointless hide on it. */
export function useHolyarrs() {
  const installed = ref(false)
  onMounted(async () => {
    try {
      const { data } = await apiJson('/api/catalog')
      installed.value = !!data?.applications?.some((app) => app.name === 'holyarrs' && app.installed)
    } catch (_) {
      /* the settings simply stay visible */
    }
  })
  return installed
}
