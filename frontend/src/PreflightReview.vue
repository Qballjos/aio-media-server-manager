<script setup>
import { ref, computed, nextTick, onUnmounted } from 'vue'
import { trapDialogTab } from './dialogFocus.js'
import { apiRequest, readJson, apiError } from './api.js'
import { appIconSrc } from './appIcons.js'
const open = ref(false),
  loading = ref(false),
  report = ref(null),
  error = ref(''),
  app = ref(''),
  operation = ref('install')
let resolve
let sequence = 0
let previousFocus
const dialog = ref(null)
const verb = computed(() =>
  operation.value === 'update' ? 'update' : operation.value === 'install' ? 'install' : operation.value,
)
const blocked = computed(() => (report.value?.checks || []).filter((c) => c.status === 'blocked').length)
async function review(name, op = 'install') {
  if (resolve) resolve(false)
  const current = ++sequence
  previousFocus = globalThis.document?.activeElement
  app.value = name
  operation.value = op
  open.value = true
  loading.value = true
  report.value = null
  error.value = ''
  const result = new Promise((done) => {
    resolve = done
  })
  nextTick(() => dialog.value?.querySelector('button')?.focus())
  try {
    const response = await apiRequest(`/api/catalog/${encodeURIComponent(name)}/preflight?operation=${op}`)
    const data = await readJson(response)
    if (!response.ok) throw new Error(apiError(data))
    if (current === sequence) report.value = data
  } catch (err) {
    if (current === sequence) error.value = err.message
  } finally {
    if (current === sequence) loading.value = false
  }
  return result
}
function finish(value) {
  if (value && !report.value?.ok) return
  ++sequence
  open.value = false
  resolve?.(value)
  resolve = null
  previousFocus?.focus()
}
onUnmounted(() => finish(false))
defineExpose({ review })
</script>
<template>
  <Teleport to="body"
    ><div v-if="open" class="preflight-overlay" @click.self="finish(false)" @keydown.esc="finish(false)">
      <section
        role="dialog"
        aria-modal="true"
        aria-labelledby="preflight-title"
        ref="dialog"
        tabindex="-1"
        @keydown.tab="trapDialogTab($event, dialog)"
        class="glass-dialog preflight-card"
      >
        <header class="preflight-head">
          <span class="preflight-icon" aria-hidden="true"
            ><img v-if="appIconSrc(app)" :src="appIconSrc(app)" alt="" width="40" height="40"
          /></span>
          <div>
            <h2 id="preflight-title">
              {{ verb === 'update' ? $t('Update {app}?', { app }) : $t('Install {app}?', { app }) }}
            </h2>
            <p v-if="loading" class="preflight-sub" aria-live="polite">
              {{ $t('Checking storage, maintenance and download access…') }}
            </p>
            <p v-else-if="report?.ok" class="preflight-sub">
              {{ $t('All checks passed. Your media library is not touched.') }}
            </p>
            <p v-else-if="report" class="preflight-sub">
              {{ $t('{count} check(s) must be fixed first.', { count: blocked }) }}
            </p>
          </div>
        </header>
        <p v-if="error" class="preflight-error" role="alert">{{ error }}</p>
        <ul v-if="report?.checks?.length" class="preflight-checks">
          <li v-for="check in report.checks" :key="check.name" :class="`is-${check.status}`">
            <span class="preflight-mark" aria-hidden="true">{{
              check.status === 'pass' ? '✓' : check.status === 'blocked' ? '✕' : '!'
            }}</span>
            <span class="preflight-detail">
              <span class="preflight-state">{{
                check.status === 'pass'
                  ? $t('Passed')
                  : check.status === 'blocked'
                    ? $t('Blocked')
                    : $t('Heads up')
              }}</span>
              {{ check.detail }}
            </span>
          </li>
        </ul>
        <div class="preflight-actions">
          <button autofocus class="ui-btn ui-btn-ghost" @click="finish(false)">{{ $t('Cancel') }}</button>
          <button class="ui-btn ui-btn-primary" :disabled="loading || !report?.ok" @click="finish(true)">
            {{ verb === 'update' ? $t('Update') : $t('Install') }}
          </button>
        </div>
      </section>
    </div></Teleport
  >
</template>
<style scoped>
.preflight-overlay {
  position: fixed;
  inset: 0;
  z-index: 1100;
  display: grid;
  place-items: center;
  background: var(--modal-scrim);
  padding: 1rem;
}
.preflight-card {
  width: min(34rem, 100%);
  padding: 1.5rem;
  max-height: 85dvh;
  overflow: auto;
  display: grid;
  gap: 1.1rem;
}
.preflight-head {
  display: flex;
  align-items: center;
  gap: 0.9rem;
}
.preflight-head h2 {
  margin: 0;
  font-size: 1.2rem;
  color: var(--text-heading);
  overflow-wrap: anywhere;
}
.preflight-sub {
  margin: 0.2rem 0 0;
  color: var(--text-muted);
}
.preflight-icon {
  flex: none;
  width: 2.5rem;
  height: 2.5rem;
}
.preflight-icon img {
  width: 100%;
  height: 100%;
  object-fit: contain;
}
.preflight-icon:empty {
  display: none;
}
.preflight-error {
  margin: 0;
  padding: 0.6rem 0.85rem;
  border-radius: var(--radius-tile);
  background: var(--color-danger-bg);
  color: var(--color-danger-fg);
}
.preflight-checks {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 0.5rem;
}
.preflight-checks li {
  display: flex;
  gap: 0.7rem;
  align-items: flex-start;
  padding: 0.6rem 0.8rem;
  border-radius: var(--radius-tile);
  background: color-mix(in srgb, var(--text-main) 5%, transparent);
  overflow-wrap: anywhere;
}
.preflight-mark {
  flex: none;
  display: grid;
  place-items: center;
  width: 1.4rem;
  height: 1.4rem;
  border-radius: 50%;
  font-size: 0.8rem;
  font-weight: 700;
}
.is-pass .preflight-mark {
  background: var(--color-success-bg);
  color: var(--color-success-fg);
}
.is-warning .preflight-mark {
  background: var(--color-warning-bg);
  color: var(--color-warning-fg);
}
.is-blocked .preflight-mark {
  background: var(--color-danger-bg);
  color: var(--color-danger-fg);
}
.preflight-detail {
  display: grid;
  gap: 0.1rem;
}
.preflight-state {
  font-weight: 600;
  color: var(--text-heading);
}
.preflight-actions {
  display: flex;
  justify-content: flex-end;
  gap: 0.6rem;
}
@media (max-width: 480px) {
  .preflight-actions .ui-btn {
    flex: 1 1 0;
    min-height: 44px;
  }
}
</style>
