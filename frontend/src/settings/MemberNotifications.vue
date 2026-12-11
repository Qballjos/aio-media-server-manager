<script setup>
import { regionLocale } from '../regionLocale.js'
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { apiError, apiJson } from '../api.js'
import {
  currentSubscription,
  deviceLabel,
  idFor,
  iosNeedsInstall,
  notificationPermission,
  pushSupported,
  subscribePush,
} from '../webPush.js'

const API = '/api/me/notifications'
const TOPIC = /^[A-Za-z0-9_-]{1,64}$/
const EVENT_NAMES = {
  request_available: ['Available to watch', 'A title or season you requested can be watched.'],
  request_approved: ['Request approved', 'Your request was approved.'],
  request_declined: ['Request declined', 'Your request was declined.'],
  support_reply: ['Support replies', 'An administrator replied to one of your reports.'],
}
const CHANNEL_NAMES = { webpush: 'Push notifications', email: 'E-mail', ntfy: 'ntfy' }

const { t } = useI18n()
const state = ref(null)
const form = ref(null)
const loading = ref(true)
const busy = ref(false)
const testing = ref('')
const error = ref('')
const notice = ref('')
const deviceId = ref('')
const permission = ref(notificationPermission())

const channels = computed(() => state.value?.channels || {})
const hasChannels = computed(() => Object.keys(channels.value).length > 0)
const devices = computed(() => state.value?.push?.devices || [])
const subscribed = computed(() => !!deviceId.value && devices.value.some((row) => row.id === deviceId.value))
const topicValid = computed(
  () => !form.value?.ntfy || !form.value.ntfy.enabled || TOPIC.test(form.value.ntfy.topic),
)

function fill(data) {
  state.value = data
  const ch = data.channels || {}
  form.value = {
    prefs: { ...(data.prefs || {}) },
    webpush: { enabled: !!ch.webpush?.enabled },
    email: { enabled: !!ch.email?.enabled },
    ntfy: { enabled: !!ch.ntfy?.enabled, topic: ch.ntfy?.topic || '' },
  }
}

async function request(path = '', options) {
  const { res, data } = await apiJson(`${API}${path}`, options)
  if (!res.ok) throw new Error(apiError(data, t('Request failed')))
  return data
}

async function run(operation) {
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    await operation()
  } catch (err) {
    error.value = err?.message || t('Request failed')
  } finally {
    busy.value = false
  }
}

async function load() {
  loading.value = true
  await run(async () => {
    fill(await request())
    const sub = await currentSubscription()
    deviceId.value = sub ? await idFor(sub.endpoint) : ''
  })
  loading.value = false
}

function body() {
  const out = { prefs: form.value.prefs }
  for (const key of ['webpush', 'email', 'ntfy']) if (channels.value[key]) out[key] = { ...form.value[key] }
  if (out.ntfy) out.ntfy.topic = out.ntfy.topic.trim()
  return out
}

function save() {
  return run(async () => {
    if (!topicValid.value)
      throw new Error(t('Use 1–64 letters, numbers, dashes or underscores for the topic.'))
    fill(await request('', { method: 'PUT', body: JSON.stringify(body()) }))
    notice.value = t('Notifications saved.')
  })
}

/** Keeps unsaved choices on the page when only the device list changed. */
function applyPush(data) {
  state.value = { ...state.value, push: data.push, channels: data.channels || state.value.channels }
}

function subscribeDevice() {
  return run(async () => {
    const sub = await subscribePush(state.value.push.public_key)
    permission.value = notificationPermission()
    if (!sub)
      throw new Error(
        t(
          'Notifications are blocked for this site. Allow them in the browser or system settings, then try again.',
        ),
      )
    applyPush(
      await request('/push', {
        method: 'POST',
        body: JSON.stringify({ subscription: sub.toJSON(), label: deviceLabel(t) }),
      }),
    )
    deviceId.value = await idFor(sub.endpoint)
    if (!channels.value.webpush?.enabled) {
      form.value.webpush.enabled = true
      fill(await request('', { method: 'PUT', body: JSON.stringify(body()) }))
    }
  })
}

function unsubscribeDevice() {
  return run(async () => {
    const sub = await currentSubscription()
    if (sub) {
      applyPush(
        await request('/push', { method: 'DELETE', body: JSON.stringify({ endpoint: sub.endpoint }) }),
      )
      await sub.unsubscribe()
    }
    deviceId.value = ''
  })
}

function removeDevice(row) {
  if (row.id === deviceId.value) return unsubscribeDevice()
  return run(async () =>
    applyPush(await request('/push', { method: 'DELETE', body: JSON.stringify({ id: row.id }) })),
  )
}

async function sendTest(channel) {
  testing.value = channel
  await run(async () => {
    await request('/test', { method: 'POST', body: JSON.stringify({ channel }) })
    notice.value = t('Test sent. It can take a few seconds to arrive.')
  })
  testing.value = ''
}

function generateTopic() {
  const alphabet = 'abcdefghijkmnpqrstuvwxyz23456789'
  const bytes = crypto.getRandomValues(new Uint8Array(20))
  form.value.ntfy.topic = `aio-${Array.from(bytes, (b) => alphabet[b % alphabet.length]).join('')}`
}

function created(row) {
  if (!row.created) return ''
  const date = new Date(typeof row.created === 'number' ? row.created * 1000 : row.created)
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleDateString(regionLocale())
}

onMounted(load)
</script>

<template>
  <div class="settings-section">
    <p v-if="error" class="ui-alert ui-alert-error" role="alert">{{ error }}</p>
    <p v-if="notice" class="share-meta" role="status">{{ notice }}</p>
    <div v-if="loading" class="glass-card settings-card">
      <p role="status">{{ $t('Loading…') }}</p>
    </div>
    <div v-else-if="state && !hasChannels" class="glass-card settings-card">
      <p>{{ $t("Your administrator hasn't turned on notifications yet.") }}</p>
    </div>
    <form v-else-if="form" class="settings-section" @submit.prevent="save">
      <section class="glass-card settings-card">
        <div class="settings-card-head">
          <h3>{{ $t('What to tell you') }}</h3>
          <p>{{ $t('You only hear about your own requests and reports.') }}</p>
        </div>
        <div class="form-stack">
          <div v-for="event in state.events || []" :key="event.key" class="ui-switch-row">
            <div class="ui-switch-copy">
              <strong>{{ EVENT_NAMES[event.key] ? $t(EVENT_NAMES[event.key][0]) : event.label }}</strong>
              <span v-if="EVENT_NAMES[event.key]">{{ $t(EVENT_NAMES[event.key][1]) }}</span>
            </div>
            <button
              type="button"
              class="ui-switch"
              role="switch"
              :aria-label="EVENT_NAMES[event.key] ? $t(EVENT_NAMES[event.key][0]) : event.label"
              :aria-checked="form.prefs[event.key] ? 'true' : 'false'"
              @click="form.prefs[event.key] = !form.prefs[event.key]"
            >
              <span class="ui-switch-thumb"></span>
            </button>
          </div>
        </div>
      </section>

      <section v-if="channels.webpush" class="glass-card settings-card">
        <div class="settings-card-head">
          <h3>{{ $t('Push notifications') }}</h3>
          <p>{{ $t('Get updates on this browser or the installed app, even when it is closed.') }}</p>
        </div>
        <div class="form-stack">
          <div class="ui-switch-row">
            <div class="ui-switch-copy">
              <strong>{{ $t('Send push notifications') }}</strong>
              <span>{{ $t('To every device below.') }}</span>
            </div>
            <button
              type="button"
              class="ui-switch"
              role="switch"
              :aria-label="$t('Send push notifications')"
              :aria-checked="form.webpush.enabled ? 'true' : 'false'"
              @click="form.webpush.enabled = !form.webpush.enabled"
            >
              <span class="ui-switch-thumb"></span>
            </button>
          </div>
          <div class="ui-switch-row">
            <div class="ui-switch-copy">
              <strong>{{ $t('This device') }}</strong>
              <span v-if="iosNeedsInstall">{{
                $t(
                  'On iPhone and iPad, add this dashboard to the Home Screen and open it from there to turn on push notifications.',
                )
              }}</span>
              <span v-else-if="!pushSupported">{{
                $t(
                  'This browser does not support push notifications. Open the dashboard at its HTTPS address in a current browser.',
                )
              }}</span>
              <span v-else-if="permission === 'denied'">{{
                $t(
                  'Notifications are blocked for this site. Allow them in the browser or system settings, then try again.',
                )
              }}</span>
              <span v-else-if="subscribed">{{ $t('This device receives push notifications.') }}</span>
              <span v-else>{{ $t('This device does not receive push notifications.') }}</span>
            </div>
            <button
              v-if="pushSupported && !iosNeedsInstall && state.push?.public_key"
              type="button"
              class="ui-btn"
              :class="subscribed ? 'ui-btn-ghost' : 'ui-btn-primary'"
              :disabled="busy || (!subscribed && permission === 'denied')"
              @click="subscribed ? unsubscribeDevice() : subscribeDevice()"
            >
              {{ subscribed ? $t('Turn off on this device') : $t('Turn on for this device') }}
            </button>
          </div>
          <ul v-if="devices.length" class="push-devices">
            <li v-for="row in devices" :key="row.id" class="ui-switch-row">
              <div class="ui-switch-copy">
                <strong
                  >{{ row.label
                  }}<template v-if="row.id === deviceId"> · {{ $t('This device') }}</template></strong
                >
                <span v-if="created(row)">{{ $t('Added {date}', { date: created(row) }) }}</span>
              </div>
              <button type="button" class="ui-btn ui-btn-ghost" :disabled="busy" @click="removeDevice(row)">
                {{ $t('Remove') }}
              </button>
            </li>
          </ul>
          <p v-else class="share-meta">{{ $t('No devices are subscribed yet.') }}</p>
          <div v-if="channels.webpush.enabled && devices.length" class="notif-actions">
            <button type="button" class="ui-btn ui-btn-ghost" :disabled="busy" @click="sendTest('webpush')">
              {{ testing === 'webpush' ? $t('Sending…') : $t('Send a test') }}
            </button>
          </div>
        </div>
      </section>

      <section v-if="channels.email" class="glass-card settings-card">
        <div class="settings-card-head">
          <h3>{{ $t('E-mail') }}</h3>
          <p>{{ $t('Updates go to the e-mail address of your media account.') }}</p>
        </div>
        <div class="form-stack">
          <div class="ui-switch-row">
            <div class="ui-switch-copy">
              <strong>{{ $t('Send e-mail') }}</strong>
              <span v-if="channels.email.available && channels.email.address" class="font-mono">{{
                channels.email.address
              }}</span>
              <span v-else>{{ $t('E-mail is not available for your account.') }}</span>
            </div>
            <button
              type="button"
              class="ui-switch"
              role="switch"
              :aria-label="$t('Send e-mail')"
              :aria-checked="form.email.enabled ? 'true' : 'false'"
              :disabled="!channels.email.available"
              @click="form.email.enabled = !form.email.enabled"
            >
              <span class="ui-switch-thumb"></span>
            </button>
          </div>
          <div v-if="channels.email.enabled" class="notif-actions">
            <button type="button" class="ui-btn ui-btn-ghost" :disabled="busy" @click="sendTest('email')">
              {{ testing === 'email' ? $t('Sending…') : $t('Send a test') }}
            </button>
          </div>
        </div>
      </section>

      <section v-if="channels.ntfy" class="glass-card settings-card">
        <div class="settings-card-head">
          <h3>ntfy</h3>
          <p>
            {{
              $t(
                'Install the ntfy app on your phone and subscribe to your topic on {server}. Anyone who knows the topic can read it, so keep it hard to guess.',
                { server: channels.ntfy.server || 'https://ntfy.sh' },
              )
            }}
          </p>
        </div>
        <div class="form-stack">
          <div class="ui-switch-row">
            <div class="ui-switch-copy">
              <strong>{{ $t('Send to ntfy') }}</strong>
              <span>{{ channels.ntfy.server || 'https://ntfy.sh' }}</span>
            </div>
            <button
              type="button"
              class="ui-switch"
              role="switch"
              :aria-label="$t('Send to ntfy')"
              :aria-checked="form.ntfy.enabled ? 'true' : 'false'"
              @click="form.ntfy.enabled = !form.ntfy.enabled"
            >
              <span class="ui-switch-thumb"></span>
            </button>
          </div>
          <template v-if="form.ntfy.enabled">
            <div class="topic-row">
              <label class="ui-field"
                >{{ $t('Topic') }}
                <input
                  v-model.trim="form.ntfy.topic"
                  class="ui-input font-mono"
                  maxlength="64"
                  pattern="[A-Za-z0-9_\-]{1,64}"
                  autocomplete="off"
                  spellcheck="false"
                  required
                  :aria-invalid="topicValid ? 'false' : 'true'"
                />
              </label>
              <button type="button" class="ui-btn ui-btn-ghost" @click="generateTopic">
                {{ $t('Generate') }}
              </button>
            </div>
            <p v-if="!topicValid" class="share-meta" role="alert">
              {{ $t('Use 1–64 letters, numbers, dashes or underscores for the topic.') }}
            </p>
          </template>
          <div v-if="channels.ntfy.enabled" class="notif-actions">
            <button type="button" class="ui-btn ui-btn-ghost" :disabled="busy" @click="sendTest('ntfy')">
              {{ testing === 'ntfy' ? $t('Sending…') : $t('Send a test') }}
            </button>
          </div>
        </div>
      </section>

      <div class="notif-actions">
        <button type="submit" class="ui-btn ui-btn-primary" :disabled="busy || !topicValid">
          {{ busy ? $t('Saving…') : $t('Save') }}
        </button>
      </div>
    </form>
  </div>
</template>

<style scoped src="./settingsForms.css"></style>
<style scoped>
.settings-section {
  display: contents;
}
.push-devices {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  margin: 0;
  padding: 0;
  list-style: none;
}
.topic-row {
  display: flex;
  align-items: flex-end;
  flex-wrap: wrap;
  gap: 0.5rem;
}
.topic-row .ui-field {
  flex: 1 1 14rem;
  min-width: 0;
}
</style>
