<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { apiError, apiJson } from './api.js'
import { appIconSrc } from './appIcons.js'

// Opens HolyArrs, imports the old apps into it, and removes them afterwards.
defineProps({ url: { type: String, required: true } })
const emit = defineEmits(['open', 'removed'])
const { t } = useI18n()

/** 'running', 'failed' or ''. */
const state = ref('')
/** Old apps still to import, and imported ones that can be removed. */
const pending = ref([])
const removable = ref([])
const busy = ref('')
const error = ref('')
let timer = null
let gone = false

const names = (apps) => apps.map((app) => app.display_name).join(', ')
const status = computed(() => {
  if (busy.value === 'reading') return t('Reading your apps…')
  if (busy.value === 'removing') return t('Removing…')
  if (state.value === 'running') return t('Importing your setup…')
  if (state.value === 'failed') return t('The last import failed. Check HolyArrs.')
  if (removable.value.length)
    return t('Import finished. You can now remove: {apps}', { apps: names(removable.value) })
  return t('Your library, requests and calendar')
})

async function load() {
  clearTimeout(timer)
  let found = {}
  try {
    const { res, data } = await apiJson('/api/catalog/holyarrs-import')
    if (res.ok) found = data
  } catch (_) {
    /* no buttons until HolyArrs answers again */
  }
  state.value = found.state || ''
  pending.value = found.pending || []
  removable.value = found.removable || []
  if (state.value === 'running' && !gone) timer = setTimeout(load, 5000)
}

async function post(path, body, failed) {
  const { res, data } = await apiJson(path, { method: 'POST', body: JSON.stringify(body) })
  if (!res.ok) throw new Error(apiError(data, failed))
  return data
}

/** Run one of the two actions, showing what went wrong if it does. */
async function run(name, action) {
  busy.value = name
  error.value = ''
  try {
    await action()
  } catch (err) {
    error.value = err.message
  } finally {
    busy.value = ''
    await load()
  }
}

function importSetup() {
  return run('reading', async () => {
    const failed = t('Import failed')
    const plan = await post('/api/catalog/holyarrs-import/preview', {}, failed)
    const summary = plan.apps
      .map((app) =>
        app.titles ? t('{name}: {count} titles', { name: app.name, count: app.titles }) : app.name,
      )
      .join('\n')
    let question = t(
      'Import into HolyArrs?\n\n{summary}\n\nYour old apps are not changed and no files are moved.',
      { summary },
    )
    if (pending.value.some((app) => app.name === 'seerr'))
      question += `\n\n${t('Seerr users arrive switched off. Invite them in HolyArrs.')}`
    if (!window.confirm(question)) return
    await post(
      '/api/catalog/holyarrs-import',
      { snapshots: plan.snapshots, plan_hash: plan.plan_hash },
      failed,
    )
  })
}

function removeOldApps() {
  const question = t(
    'Remove {apps}, including their settings and data?\n\nCheck in HolyArrs first that everything came over. Your media files are kept. This cannot be undone.',
    { apps: names(removable.value) },
  )
  if (!window.confirm(question)) return
  return run('removing', async () => {
    try {
      for (const app of removable.value) {
        await post(
          `/api/applications/${app.name}/uninstall`,
          { remove_application: true, remove_config: true, remove_data: true },
          t('Failed to uninstall {name}', { name: app.display_name }),
        )
      }
    } finally {
      emit('removed')
    }
  })
}

onMounted(load)
onUnmounted(() => {
  gone = true
  clearTimeout(timer)
})
</script>

<template>
  <div class="home-holyarrs glass-card">
    <img :src="appIconSrc('holyarrs')" alt="" class="home-holyarrs-icon" />
    <span class="home-holyarrs-copy">
      <strong>HolyArrs</strong>
      <span v-if="error" class="home-holyarrs-error" role="alert" :title="error">{{ error }}</span>
      <span v-else class="home-holyarrs-status" role="status" :title="status">{{ status }}</span>
    </span>
    <button
      v-if="pending.length"
      type="button"
      class="ui-btn ui-btn-ghost"
      :disabled="!!busy"
      @click="importSetup"
    >
      {{ busy === 'reading' ? $t('Reading…') : $t('Import') }}
    </button>
    <button
      v-if="removable.length"
      type="button"
      class="ui-btn ui-btn-ghost"
      :disabled="!!busy"
      @click="removeOldApps"
    >
      {{ busy === 'removing' ? $t('Removing…') : $t('Remove old apps') }}
    </button>
    <a
      class="ui-btn ui-btn-primary"
      :href="url"
      target="_blank"
      rel="noopener noreferrer"
      @click="emit('open', $event)"
      >{{ $t('Open HolyArrs') }}</a
    >
  </div>
</template>

<style scoped>
.home-holyarrs {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  height: 100%;
  overflow: hidden;
  padding: 0.5rem 1.25rem;
}
.home-holyarrs-icon {
  width: 2.5rem;
  height: 2.5rem;
}
.home-holyarrs-copy {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
}
.home-holyarrs-status,
.home-holyarrs-error {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.home-holyarrs-status {
  color: var(--text-muted);
  font-size: var(--text-body);
}
.home-holyarrs .ui-btn {
  text-decoration: none;
  white-space: nowrap;
}
@media (max-width: 719px) {
  .home-holyarrs {
    padding: 0.5rem 0.75rem;
  }
  /* A phone has room for the icon and the buttons, plus an error if there is one. */
  .home-holyarrs-status,
  .home-holyarrs-copy strong {
    display: none;
  }
  .home-holyarrs .ui-btn {
    padding-inline: 0.75rem;
  }
}
</style>
