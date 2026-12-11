import { onMounted, ref } from 'vue'
import { apiJson } from '../api.js'

/** `installed(name)` for settings that only make sense with that app. */
export function useInstalledApps() {
  const names = ref(new Set())
  const unknown = ref(false)
  onMounted(async () => {
    try {
      const { res, data } = await apiJson('/api/catalog')
      if (!res.ok) throw new Error('catalog unavailable')
      names.value = new Set(data.applications.filter((app) => app.installed).map((app) => app.name))
    } catch (_) {
      // Better to show a setting too many than to hide one that is needed.
      unknown.value = true
    }
  })
  return (name) => unknown.value || names.value.has(name)
}
