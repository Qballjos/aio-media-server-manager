<script setup>
import { computed, ref, watch } from 'vue'
import { useVisiblePoster } from './composables/useVisiblePoster.js'

// A poster that loads when it nears the screen. Until then, and when it fails, the frame shows the title
// instead of an image without a source.
const props = defineProps({
  src: { type: String, default: '' },
  title: { type: String, default: '' },
})
const emit = defineEmits(['error'])
const frame = ref(null)
const visible = useVisiblePoster(frame)
const failed = ref(false)
watch(
  () => props.src,
  () => (failed.value = false),
)
const show = computed(() => visible.value && !failed.value && !!props.src)

function onError(event) {
  failed.value = true
  emit('error', event)
}
</script>

<template>
  <span ref="frame" class="hp-frame">
    <img v-if="show" :src="src" decoding="async" alt="" @error="onError" />
    <span v-else class="hp-title" aria-hidden="true">{{ title }}</span>
  </span>
</template>

<style scoped>
.hp-frame {
  position: relative;
  display: block;
  overflow: hidden;
}
.hp-frame img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.hp-title {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0.5rem;
  overflow: hidden;
  color: inherit;
  font-size: var(--text-kicker);
  font-weight: 700;
  line-height: 1.25;
  text-align: center;
  overflow-wrap: anywhere;
}
</style>
