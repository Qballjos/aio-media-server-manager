<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { regionLocale } from './regionLocale.js'

const props = defineProps({
  state: { type: String, default: 'running' }, // running | queued | done | stopped | failed
  percent: { type: Number, default: 0 },
  step: { type: String, default: '' },
  elapsed: { type: String, default: '' },
  detail: { type: String, default: '' }, // result text for done/stopped/failed
  log: { type: Array, default: () => [] }, // [{ at, message }]
  id: { type: String, required: true },
  label: { type: String, default: '' },
  kind: { type: String, default: 'update' }, // update | install
  stages: { type: Array, default: () => ['Stop', 'Back up', 'Install', 'Start', 'Check'] },
  bounds: { type: Array, default: () => [0, 12, 32, 82, 90, 100] },
})

// Five named stages; bounds are the percent range each one covers (see updateProgressFor / installProgressFor).
const segments = computed(() => {
  const rows = props.stages.map((name, i) => {
    const fill = Math.max(
      0,
      Math.min(1, (props.percent - props.bounds[i]) / (props.bounds[i + 1] - props.bounds[i])),
    )
    return { name, fill: Math.round(fill * 100), done: fill >= 1, current: false }
  })
  const first = rows.find((row) => !row.done)
  if (first && props.state !== 'queued') first.current = true
  return rows
})
const open = ref(false)
const logEl = ref(null)
const lines = computed(() => {
  const fmt = new Intl.DateTimeFormat(regionLocale(), {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
  return props.log.map((entry) => `${fmt.format(new Date(entry.at * 1000))}  ${entry.message}`)
})
watch([lines, open], async () => {
  if (!open.value) return
  await nextTick()
  if (logEl.value) logEl.value.scrollTop = logEl.value.scrollHeight
})
</script>

<template>
  <div class="update-progress" :class="`is-${state}`">
    <div
      class="update-stages"
      role="progressbar"
      :aria-label="
        kind === 'install'
          ? $t('Installation progress for {app}', { app: label })
          : $t('Update progress for {app}', { app: label })
      "
      aria-valuemin="0"
      aria-valuemax="100"
      :aria-valuenow="percent"
    >
      <div
        v-for="seg in segments"
        :key="seg.name"
        class="update-stage"
        :class="{ 'is-done': seg.done, 'is-current': seg.current }"
      >
        <span class="update-seg"><span :style="{ width: seg.fill + '%' }"></span></span>
        <span class="update-stage-name">{{ $t(seg.name) }}</span>
      </div>
    </div>
    <div class="update-line" role="status">
      <span class="update-step">
        <template v-if="state === 'running'"
          >{{ step || (kind === 'install' ? $t('Starting the installation…') : $t('Starting the update…'))
          }}<template v-if="elapsed"> · {{ elapsed }}</template></template
        >
        <template v-else-if="state === 'queued'">{{ $t('Waiting for its turn') }}</template>
        <template v-else>{{ detail }}</template>
      </span>
      <span class="update-percent font-mono">{{ percent }}%</span>
    </div>
    <template v-if="state !== 'queued'">
      <button
        type="button"
        class="update-log-toggle"
        :aria-expanded="open"
        :aria-controls="`update-log-${id}`"
        @click="open = !open"
      >
        <svg
          viewBox="0 0 24 24"
          width="16"
          height="16"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path d="m6 9 6 6 6-6" />
        </svg>
        <span>{{ open ? $t('Hide details') : $t('Show details') }}</span>
      </button>
      <pre
        v-show="open"
        :id="`update-log-${id}`"
        ref="logEl"
        class="update-log font-mono"
        tabindex="0"
        :aria-label="
          kind === 'install'
            ? $t('Installation log for {app}', { app: label })
            : $t('Update log for {app}', { app: label })
        "
        >{{ lines.join('\n') || $t('Waiting for the first step…') }}</pre>
    </template>
  </div>
</template>

<style scoped>
.update-progress {
  display: grid;
  gap: 0.4rem;
  min-width: 0;
}
.update-stages {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 6px;
}
.update-stage {
  display: grid;
  gap: 6px;
  justify-items: center;
  font-size: 0.75rem;
  color: var(--text-dim);
  min-width: 0;
}
.update-stage-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 100%;
}
.update-seg {
  width: 100%;
  height: 6px;
  border-radius: 6px;
  overflow: hidden;
  background: color-mix(in srgb, var(--text-main) 12%, transparent);
}
.update-seg span {
  display: block;
  height: 100%;
  border-radius: 6px;
  background: var(--color-primary);
  transition: width 0.5s ease-out;
}
.update-stage.is-done {
  color: var(--color-success-fg);
}
.update-stage.is-done .update-seg span {
  background: var(--color-success-fg);
}
.update-stage.is-current {
  color: var(--color-primary);
  font-weight: 600;
}
.is-failed .update-stage.is-current {
  color: var(--color-danger-fg);
}
.is-failed .update-seg span {
  background: var(--color-danger-fg);
}
.is-stopped .update-seg span {
  background: var(--color-warning-fg);
}
.update-line {
  display: flex;
  justify-content: space-between;
  gap: 0.75rem;
  font-size: 0.85rem;
  color: var(--text-muted);
}
.update-step {
  min-width: 0;
  overflow-wrap: anywhere;
}
.update-percent {
  flex: none;
  color: var(--text-dim);
}
.update-log-toggle {
  justify-self: start;
  display: inline-flex;
  align-items: center;
  gap: 0.3rem;
  padding: 0.2rem 0.4rem 0.2rem 0;
  background: none;
  border: 0;
  color: var(--text-muted);
  font: inherit;
  font-size: 0.85rem;
  cursor: pointer;
  border-radius: 0.4rem;
}
.update-log-toggle:hover {
  color: var(--text-main);
}
.update-log-toggle:focus-visible,
.update-log:focus-visible {
  outline: 2px solid var(--color-primary);
  outline-offset: 2px;
}
.update-log-toggle svg {
  transition: transform 0.2s ease-out;
}
.update-log-toggle[aria-expanded='true'] svg {
  transform: rotate(180deg);
}
.update-log {
  margin: 0;
  padding: 0.75rem 0.9rem;
  max-height: 12rem;
  overflow: auto;
  border-radius: 0.7rem;
  background: rgba(8, 12, 24, 0.82);
  color: #cfe3ff;
  font-size: 0.8rem;
  line-height: 1.55;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
@media (max-width: 640px) {
  .update-log-toggle {
    min-height: 44px;
  }
}
@media (prefers-reduced-motion: reduce) {
  .update-seg span,
  .update-log-toggle svg {
    transition: none;
  }
}
</style>
