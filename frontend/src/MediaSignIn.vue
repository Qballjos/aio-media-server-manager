<script setup>
import { computed, onUnmounted, ref } from 'vue'
import { apiError, apiJson } from './api.js'
import { t } from './i18n/index.js'
import { formatCountdown, pollMediaSignIn } from './mediaSignIn.js'

const props = defineProps({
  provider: { type: String, required: true, validator: (value) => ['plex', 'jellyfin'].includes(value) },
  disabled: { type: Boolean, default: false },
})
const emit = defineEmits(['session'])

const attempt = ref(null)
const starting = ref(false)
const expired = ref(false)
const message = ref('')
const popupOpen = ref(false)
const remaining = ref(0)
let poll = null
let countdown = null
let popup = null
let expiresAt = 0

const label = computed(() =>
  props.provider === 'plex' ? t('Sign in with Plex') : t('Sign in with Jellyfin'),
)

function tickCountdown() {
  remaining.value = Math.max(0, (expiresAt - Date.now()) / 1000)
}

function closePopup() {
  if (popup && !popup.closed) popup.close()
  popup = null
  popupOpen.value = false
}

function stop() {
  poll?.stop()
  poll = null
  clearInterval(countdown)
  countdown = null
}

function reset() {
  stop()
  closePopup()
  attempt.value = null
  expired.value = false
  message.value = ''
}

async function checkApproval() {
  const { res, data } = await apiJson(`/api/media-login/${props.provider}/complete`, {
    method: 'POST',
    headers: { 'X-AIO-Media-Attempt': attempt.value.attempt },
  })
  if (res.status === 202) return null
  if (!res.ok || !data.account_id) throw new Error(apiError(data, 'Could not complete media sign-in.'))
  return data
}

function openPopup() {
  // Opened synchronously from the click so pop-up blockers allow it; the URL follows once the POST returns.
  try {
    popup = window.open('', 'aio-plex-sign-in', 'popup,width=600,height=720')
  } catch {
    popup = null
  }
  if (popup) {
    try {
      popup.opener = null
    } catch {
      /* the blank window is ours; ignore if the browser refuses */
    }
  }
}

async function start() {
  reset()
  if (props.provider === 'plex') openPopup()
  starting.value = true
  try {
    const { res, data } = await apiJson(`/api/media-login/${props.provider}`, { method: 'POST' })
    if (!res.ok || !data.attempt) throw new Error(apiError(data, 'Could not start media sign-in.'))
    attempt.value = data
    expiresAt = Date.now() + (Number(data.expires_in) || 180) * 1000
    if (popup && !popup.closed && data.authorize_url) {
      popup.location.href = data.authorize_url
      popupOpen.value = true
    } else {
      closePopup()
    }
    tickCountdown()
    countdown = setInterval(tickCountdown, 1000)
    poll = pollMediaSignIn({
      check: checkApproval,
      expiresAt,
      onDone: (session) => {
        reset()
        emit('session', session)
      },
      onExpired: () => {
        stop()
        closePopup()
        expired.value = true
        remaining.value = 0
      },
      onError: (error) => {
        stop()
        closePopup()
        attempt.value = null
        message.value = t(error.message)
      },
    })
  } catch (error) {
    closePopup()
    message.value = t(error.message)
  } finally {
    starting.value = false
  }
}

onUnmounted(() => {
  stop()
  closePopup()
})
</script>

<template>
  <div class="media-sign-in">
    <button
      v-if="!attempt"
      type="button"
      class="ui-btn ui-btn-ghost btn-block"
      :disabled="starting || disabled"
      @click="start"
    >
      {{ starting ? $t('Starting sign-in…') : label }}
    </button>
    <template v-else-if="expired">
      <p role="status">{{ $t('Sign-in attempt expired.') }}</p>
      <div class="media-sign-in-actions">
        <button type="button" class="ui-btn ui-btn-primary" :disabled="disabled" @click="start">
          {{ $t('Try again') }}
        </button>
        <button type="button" class="ui-btn ui-btn-ghost" @click="reset">{{ $t('Cancel') }}</button>
      </div>
    </template>
    <template v-else>
      <p v-if="attempt.code">
        {{ $t('Enter this code in Jellyfin under Settings → Quick Connect.') }}
        <strong class="media-code">{{ attempt.code }}</strong>
      </p>
      <template v-else>
        <p>
          {{
            popupOpen
              ? $t('Plex opened in a new window. Approve the sign-in there.')
              : $t('Your browser blocked the Plex window. Open it with the button below.')
          }}
        </p>
        <a
          :href="attempt.authorize_url"
          target="_blank"
          rel="noopener noreferrer"
          :class="['ui-btn', 'btn-block', popupOpen ? 'ui-btn-ghost' : 'ui-btn-primary']"
          >{{ $t('Open Plex to approve') }}</a
        >
      </template>
      <p class="media-waiting">
        <span class="spinner" aria-hidden="true"></span>
        <span role="status">{{ $t('Waiting for approval') }}</span>
        <span class="media-countdown">{{
          $t('Expires in {time}', { time: formatCountdown(remaining) })
        }}</span>
      </p>
      <div class="media-sign-in-actions">
        <button type="button" class="ui-btn ui-btn-ghost" @click="reset">{{ $t('Cancel') }}</button>
      </div>
    </template>
    <p v-if="message" class="media-message" role="alert">{{ message }}</p>
  </div>
</template>

<style scoped>
.media-sign-in {
  display: grid;
  gap: 0.75rem;
  margin-top: 1rem;
  padding-top: 1rem;
  border-top: 1px solid var(--border-subtle);
}
.media-sign-in p {
  margin: 0;
}
.media-code {
  display: block;
  margin-top: 0.35rem;
  font-size: var(--text-title);
  font-variant-numeric: tabular-nums;
  letter-spacing: 0.12em;
}
.media-sign-in-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
}
.media-waiting {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem;
  color: var(--text-muted);
}
.media-countdown {
  margin-left: auto;
  font-variant-numeric: tabular-nums;
}
@media (prefers-reduced-motion: reduce) {
  .media-waiting .spinner {
    animation: none;
  }
}
</style>
