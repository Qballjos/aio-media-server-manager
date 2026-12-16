<script setup>
import { computed, reactive } from 'vue'
import { formatBytes } from './format.js'
import { artwork } from './nowPlaying.js'
import { storageMood } from './statusMood.js'

const props = defineProps({
  /** The result of ``cinemaStatus``. */
  status: { type: Object, required: true },
})
const emit = defineEmits(['open'])

const missing = reactive({})
const art = computed(() => (props.status.playing ? artwork(props.status.playing, missing) : ''))
const mood = computed(() => (props.status.free ? storageMood(props.status.free.percent) : null))
</script>

<template>
  <div class="cinema-status" :class="{ 'is-playing': status.playing }">
    <component
      :is="status.playing.url ? 'a' : 'div'"
      v-if="status.playing"
      class="cs-tile cs-playing"
      v-bind="
        status.playing.url
          ? { href: status.playing.url, target: '_blank', rel: 'noopener noreferrer' }
          : {}
      "
      @click="status.playing.url && emit('open', $event, status.playing)"
    >
      <img v-if="art" :src="art" alt="" @error="missing[art] = true" />
      <span class="cs-text">
        <span class="cs-label">
          {{ $t('Now playing') }}<template v-if="status.playing.paused"> {{ $t('· Paused') }}</template>
        </span>
        <strong>{{ status.playing.title }}</strong>
        <span v-if="status.more" class="cs-note">{{ $t('+{n} more', { n: status.more }) }}</span>
        <span v-else-if="status.playing.episode_title" class="cs-note">
          {{ status.playing.episode_title }}
        </span>
      </span>
    </component>
    <div class="cs-tile">
      <span class="cs-label">{{ $t('Downloads') }}</span>
      <strong>{{ status.downloads ? $t('{n} active', { n: status.downloads }) : $t('None active') }}</strong>
    </div>
    <div class="cs-tile">
      <span class="cs-label">{{ $t('Storage') }}</span>
      <strong>{{ status.free ? $t('{size} free', { size: formatBytes(status.free.bytes) }) : '—' }}</strong>
      <span v-if="status.free" class="cs-meter" :class="`is-${mood.level}`" :title="mood.text">
        <i :style="{ width: `${status.free.percent}%` }" />
      </span>
    </div>
    <a class="cs-tile" href="#/catalog">
      <span class="cs-label">{{ $t('Apps') }}</span>
      <strong>
        <span class="cs-dot" :class="status.up < status.total ? 'is-warn' : 'is-ok'" aria-hidden="true" />
        {{ $t('{up} of {total} running', { up: status.up, total: status.total }) }}
      </strong>
    </a>
  </div>
</template>

<style scoped>
.cinema-status {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 1rem;
  margin: 0 0 1rem;
}
.cinema-status.is-playing {
  grid-template-columns: minmax(0, 2.4fr) repeat(3, minmax(0, 1fr));
}
.cs-tile {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 0.6rem;
  min-width: 0;
  min-height: 6.5rem;
  padding: 1rem 1.15rem;
  border: 1px solid var(--cinema-line);
  border-radius: 16px;
  background: var(--cinema-surface);
  color: var(--text-main);
  text-decoration: none;
}
.cs-label,
.cs-note {
  font-size: var(--text-body);
  color: var(--text-muted);
}
.cs-tile strong {
  font-size: 1.35rem;
  line-height: 1.2;
  letter-spacing: -0.02em;
}
.cs-playing {
  flex-direction: row;
  align-items: center;
  justify-content: flex-start;
  gap: 1rem;
  padding: 0.75rem;
}
.cs-playing img {
  flex: 0 0 auto;
  width: 164px;
  max-width: 45%;
  aspect-ratio: 16 / 9;
  object-fit: cover;
  border-radius: 10px;
}
.cs-text {
  display: grid;
  min-width: 0;
  gap: 0.15rem;
}
.cs-playing strong {
  overflow: hidden;
  font-size: 1.1rem;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.cs-meter {
  display: block;
  height: 4px;
  overflow: hidden;
  border-radius: 2px;
  background: var(--cinema-line);
}
.cs-meter i {
  display: block;
  height: 100%;
  background: var(--cinema-accent);
}
.cs-meter.is-warn i,
.cs-dot.is-warn {
  background: var(--color-warning);
}
.cs-meter.is-crit i {
  background: var(--color-danger);
}
.cs-dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  margin-right: 0.4rem;
  border-radius: 50%;
  vertical-align: 2px;
}
.cs-dot.is-ok {
  background: var(--color-success);
}

@media (max-width: 1000px) {
  .cinema-status.is-playing {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
  .cs-playing {
    grid-column: 1 / -1;
    min-height: 0;
  }
}
@media (max-width: 760px) {
  .cinema-status {
    gap: 0.75rem;
  }
  .cs-tile {
    min-height: 5.5rem;
    padding: 0.75rem;
  }
  .cs-tile strong {
    font-size: 1rem;
  }
  .cs-playing {
    padding: 0.6rem;
  }
  .cs-playing img {
    width: 120px;
  }
}
</style>
