<script setup>
import { nextTick, ref, watch, onUnmounted } from 'vue'
import { trapDialogTab } from './dialogFocus.js'
import { appIconSrc } from './appIcons.js'
import UpdateProgress from './UpdateProgress.vue'

const props = defineProps({ run: { type: Object, required: true } })
const emit = defineEmits(['close'])
const dialog = ref(null)
let previousFocus

watch(
  () => props.run.open,
  async (open) => {
    if (open) {
      previousFocus = globalThis.document?.activeElement
      await nextTick()
      dialog.value?.focus()
    } else {
      previousFocus?.focus?.()
    }
  },
)
onUnmounted(() => {
  previousFocus = null
})
function tryClose() {
  if (props.run.state !== 'running') emit('close')
}
</script>

<template>
  <Teleport to="body">
    <div v-if="run.open" class="update-overlay" @click.self="tryClose" @keydown.esc="tryClose">
      <section
        ref="dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="update-dialog-title"
        tabindex="-1"
        class="glass-dialog update-card"
        @keydown.tab="trapDialogTab($event, dialog)"
      >
        <header class="update-head">
          <span class="update-icon" aria-hidden="true"
            ><img v-if="appIconSrc(run.name)" :src="appIconSrc(run.name)" alt="" width="40" height="40"
          /></span>
          <div>
            <h2 id="update-dialog-title">
              <template v-if="run.state === 'running'">{{
                $t('Updating {app}', { app: run.label })
              }}</template>
              <template v-else-if="run.state === 'failed'">{{
                $t('{app} was not updated', { app: run.label })
              }}</template>
              <template v-else>{{ $t('{app} is updated', { app: run.label }) }}</template>
            </h2>
            <p v-if="run.state === 'running'" class="update-hint">
              {{ $t('The app restarts when this finishes. Your media library is not touched.') }}
            </p>
          </div>
        </header>
        <UpdateProgress
          :id="run.name"
          :label="run.label"
          :state="run.state"
          :percent="run.percent"
          :step="run.step"
          :elapsed="run.elapsed"
          :detail="run.detail"
          :log="run.log"
        />
        <div class="update-actions">
          <button
            type="button"
            class="ui-btn ui-btn-primary"
            :disabled="run.state === 'running'"
            @click="tryClose"
          >
            {{ run.state === 'running' ? $t('Updating…') : $t('Close') }}
          </button>
        </div>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.update-overlay {
  position: fixed;
  inset: 0;
  z-index: 1100;
  display: grid;
  place-items: center;
  background: var(--modal-scrim);
  padding: 1rem;
}
.update-card {
  width: min(34rem, 100%);
  padding: 1.5rem;
  max-height: 85dvh;
  overflow: auto;
  display: grid;
  gap: 1.1rem;
}
.update-head {
  display: flex;
  align-items: center;
  gap: 0.9rem;
}
.update-head h2 {
  margin: 0;
  font-size: 1.2rem;
  color: var(--text-heading);
  overflow-wrap: anywhere;
}
.update-hint {
  margin: 0.2rem 0 0;
  color: var(--text-muted);
}
.update-icon {
  flex: none;
  width: 2.5rem;
  height: 2.5rem;
}
.update-icon img {
  width: 100%;
  height: 100%;
  object-fit: contain;
}
.update-icon:empty {
  display: none;
}
.update-actions {
  display: flex;
  justify-content: flex-end;
}
@media (max-width: 480px) {
  .update-actions .ui-btn {
    flex: 1 1 0;
    min-height: 44px;
  }
}
</style>
