<script setup>
/** Pull down at the top of the page (touch only) to reload now, with a spinner while it runs. */
import { onMounted, onUnmounted, ref } from 'vue'

const props = defineProps({
  refresh: { type: Function, required: true },
  disabled: Boolean,
})

const TRIGGER = 64
const MAX = 96
const pull = ref(0)
const busy = ref(false)
let start = null

function atTop(target) {
  if (window.scrollY > 0 || target.closest?.('dialog, [role="dialog"]')) return false
  // A list that is scrolled down inside a card scrolls itself first.
  for (let el = target; el && el !== document.body; el = el.parentElement) {
    if (el.scrollTop > 0) return false
  }
  return true
}

function onStart(event) {
  start = null
  if (busy.value || props.disabled || event.touches.length !== 1 || !atTop(event.target)) return
  start = { x: event.touches[0].clientX, y: event.touches[0].clientY }
}

function onMove(event) {
  if (!start) return
  const dx = event.touches[0].clientX - start.x
  const dy = event.touches[0].clientY - start.y
  // Sideways or upward movement belongs to the rails and the page.
  if (event.touches.length !== 1 || (!pull.value && (dy < 0 || Math.abs(dx) > Math.abs(dy)))) {
    start = null
    pull.value = 0
    return
  }
  if (event.cancelable) event.preventDefault()
  pull.value = Math.max(0, Math.min(MAX, dy * 0.5))
}

async function onEnd(event) {
  if (!start) return
  start = null
  if (event.type === 'touchcancel' || pull.value < TRIGGER) {
    pull.value = 0
    return
  }
  busy.value = true
  pull.value = TRIGGER
  try {
    // Long enough to be seen when the server answers at once.
    await Promise.all([props.refresh(), new Promise((resolve) => setTimeout(resolve, 600))])
  } finally {
    busy.value = false
    pull.value = 0
  }
}

let previousOverscroll = ''
onMounted(() => {
  // Otherwise Android reloads the whole page on the same gesture.
  previousOverscroll = document.documentElement.style.overscrollBehaviorY
  document.documentElement.style.overscrollBehaviorY = 'contain'
  window.addEventListener('touchstart', onStart, { passive: true })
  window.addEventListener('touchmove', onMove, { passive: false })
  window.addEventListener('touchend', onEnd)
  window.addEventListener('touchcancel', onEnd)
})
onUnmounted(() => {
  document.documentElement.style.overscrollBehaviorY = previousOverscroll
  window.removeEventListener('touchstart', onStart)
  window.removeEventListener('touchmove', onMove)
  window.removeEventListener('touchend', onEnd)
  window.removeEventListener('touchcancel', onEnd)
})
</script>

<template>
  <Teleport to="body">
    <div
      v-if="pull || busy"
      class="pull-refresh"
      :style="{ transform: `translate(-50%, ${pull}px)`, opacity: Math.min(1, pull / TRIGGER) }"
      :role="busy ? 'status' : undefined"
      :aria-label="busy ? $t('Refreshing Home') : undefined"
    >
      <span
        class="spinner pull-refresh-spinner"
        :class="{ 'is-pulling': !busy }"
        :style="busy ? undefined : { transform: `rotate(${pull * 4}deg)` }"
        aria-hidden="true"
      ></span>
    </div>
  </Teleport>
</template>

<style scoped>
.pull-refresh {
  position: fixed;
  top: calc(env(safe-area-inset-top, 0px) - 40px);
  left: 50%;
  z-index: 1000;
  display: grid;
  place-items: center;
  width: 40px;
  height: 40px;
  border-radius: 50%;
  background: var(--bg-base);
  box-shadow: 0 4px 14px rgba(0, 0, 0, 0.25);
  pointer-events: none;
}
.pull-refresh-spinner {
  width: 20px;
  height: 20px;
}
/* While pulling the ring follows the finger; it spins on its own once the reload starts. */
.pull-refresh-spinner.is-pulling {
  animation: none;
}
</style>
