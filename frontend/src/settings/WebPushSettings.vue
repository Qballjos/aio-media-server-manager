<script setup>
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { apiError, apiJson } from '../api.js'
import { isIosDevice, isStandaloneDisplay } from '../pwaInstall.js'

const API = '/api/notifications/webpush'
const { t } = useI18n()

const pushSupported =
  typeof window !== 'undefined' &&
  window.isSecureContext &&
  'serviceWorker' in navigator &&
  'PushManager' in window &&
  'Notification' in window
const iosNeedsInstall = isIosDevice() && !isStandaloneDisplay()

const publicKey = ref('')
const devices = ref([])
const deviceId = ref('')
const permission = ref(typeof Notification !== 'undefined' ? Notification.permission : 'default')
const busy = ref(false)
const error = ref('')
const notice = ref('')

const subscribed = computed(() => !!deviceId.value && devices.value.some((row) => row.id === deviceId.value))

function keyBytes(base64url) {
  const padded = (base64url + '='.repeat((4 - (base64url.length % 4)) % 4)).replace(/-/g, '+').replace(/_/g, '/')
  return Uint8Array.from(atob(padded), (c) => c.charCodeAt(0))
}

function sameBytes(a, b) {
  return a.length === b.length && a.every((value, i) => value === b[i])
}

async function idFor(endpoint) {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(endpoint))
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('').slice(0, 12)
}

function deviceLabel() {
  const ua = navigator.userAgent
  const os = /iphone/i.test(ua) ? 'iPhone' : /ipad/i.test(ua) ? 'iPad' : /android/i.test(ua) ? 'Android'
    : /mac os/i.test(ua) ? 'Mac' : /windows/i.test(ua) ? 'Windows' : /linux/i.test(ua) ? 'Linux' : ''
  const browser = /edg\//i.test(ua) ? 'Edge' : /firefox\//i.test(ua) ? 'Firefox'
    : /chrome\//i.test(ua) ? 'Chrome' : /safari\//i.test(ua) ? 'Safari' : ''
  const name = browser && os ? t('{browser} on {os}', { browser, os }) : browser || os || t('Browser')
  return isStandaloneDisplay() ? t('{name} (app)', { name }) : name
}

async function currentSubscription() {
  if (!pushSupported) return null
  const registration = await navigator.serviceWorker.getRegistration()
  return registration ? registration.pushManager.getSubscription() : null
}

async function request(path, options) {
  const { res, data } = await apiJson(`${API}${path}`, options)
  if (!res.ok) throw new Error(apiError(data, t('Request failed')))
  if (data.subscriptions) devices.value = data.subscriptions
  return data
}

async function run(operation) {
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    await operation()
  } catch (err) {
    error.value = err.message
  } finally {
    busy.value = false
  }
}

function load() {
  return run(async () => {
    const data = await request('')
    publicKey.value = data.public_key
    const sub = await currentSubscription()
    deviceId.value = sub ? await idFor(sub.endpoint) : ''
  })
}

function subscribeDevice() {
  return run(async () => {
    permission.value = await Notification.requestPermission()
    if (permission.value !== 'granted') throw new Error(t('Notifications are blocked for this site. Allow them in the browser or system settings, then try again.'))
    const registration = await navigator.serviceWorker.ready
    const serverKey = keyBytes(publicKey.value)
    let sub = await registration.pushManager.getSubscription()
    // A subscription made with another server key cannot receive our pushes.
    const oldKey = sub?.options?.applicationServerKey
    if (sub && !(oldKey && sameBytes(new Uint8Array(oldKey), serverKey))) {
      await sub.unsubscribe()
      sub = null
    }
    sub = sub || (await registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: serverKey }))
    await request('/subscriptions', {
      method: 'POST',
      body: JSON.stringify({ subscription: sub.toJSON(), label: deviceLabel() }),
    })
    deviceId.value = await idFor(sub.endpoint)
  })
}

function unsubscribeDevice() {
  return run(async () => {
    const sub = await currentSubscription()
    if (sub) {
      await request('/subscriptions', { method: 'DELETE', body: JSON.stringify({ endpoint: sub.endpoint }) })
      await sub.unsubscribe()
    }
    deviceId.value = ''
  })
}

function removeDevice(row) {
  if (row.id === deviceId.value) return unsubscribeDevice()
  return run(() => request('/subscriptions', { method: 'DELETE', body: JSON.stringify({ id: row.id }) }))
}

function sendTest() {
  return run(async () => {
    await request('/test', { method: 'POST' })
    notice.value = t('Test sent. It can take a few seconds to arrive.')
  })
}

function created(row) {
  return row.created ? new Date(row.created * 1000).toLocaleDateString() : ''
}

onMounted(load)
</script>

<template>
  <section class="glass-card settings-card">
    <div class="settings-card-head">
      <h3>{{ $t('Push notifications') }}</h3>
      <p>{{ $t('Send the same alerts to this browser or the installed app, even when the dashboard is closed.') }}</p>
    </div>

    <p v-if="error" class="alert-banner alert-error" role="alert">{{ error }}</p>
    <p v-if="notice" class="share-meta" role="status">{{ notice }}</p>

    <div class="ui-switch-row">
      <div class="ui-switch-copy">
        <strong>{{ $t('This device') }}</strong>
        <span v-if="iosNeedsInstall">{{ $t('On iPhone and iPad, add this dashboard to the Home Screen and open it from there to turn on push notifications.') }}</span>
        <span v-else-if="!pushSupported">{{ $t('This browser does not support push notifications. Open the dashboard at its HTTPS address in a current browser.') }}</span>
        <span v-else-if="permission === 'denied'">{{ $t('Notifications are blocked for this site. Allow them in the browser or system settings, then try again.') }}</span>
        <span v-else-if="subscribed">{{ $t('This device receives push notifications.') }}</span>
        <span v-else>{{ $t('This device does not receive push notifications.') }}</span>
      </div>
      <button
        v-if="pushSupported && !iosNeedsInstall && publicKey"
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
          <strong>{{ row.label }}<template v-if="row.id === deviceId"> · {{ $t('This device') }}</template></strong>
          <span>{{ $t('Added {date}', { date: created(row) }) }}</span>
        </div>
        <button type="button" class="ui-btn ui-btn-ghost" :disabled="busy" @click="removeDevice(row)">{{ $t('Remove') }}</button>
      </li>
    </ul>
    <p v-else-if="publicKey" class="share-meta">{{ $t('No devices are subscribed yet.') }}</p>

    <div class="share-row">
      <button type="button" class="ui-btn ui-btn-ghost" :disabled="busy || !devices.length" @click="sendTest">{{ $t('Send a test') }}</button>
    </div>
  </section>
</template>

<style scoped src="./settingsForms.css"></style>
<style scoped>
.push-devices {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  margin: 0;
  padding: 0;
  list-style: none;
}
</style>
