<script setup>
import { useI18n } from 'vue-i18n'
import { ref, onMounted } from 'vue'
import { apiRequest, apiJson, readJson, apiError } from '../api.js'
import { useInstalledApps } from '../composables/useInstalledApps.js'
import UiSelect from '../UiSelect.vue'
import IncidentHistory from '../IncidentHistory.vue'
import WebPushSettings from './WebPushSettings.vue'
const { t } = useI18n()
const installed = useInstalledApps()
const saving = ref(false),
  error = ref(''),
  notice = ref('')
// Settings → Notifications: the saved state (secrets only as "saved") and the editable form.
const notif = ref(null)
const notifForm = ref(null)
const notifTesting = ref('')
const NOTIF_EVENT_NAMES = {
  apps: 'Apps',
  vpn: 'VPN',
  tunnel: 'Cloudflare tunnel',
  updates: 'Updates',
  update_success: 'Completed updates',
  update_failures: 'Update failures',
  disk: 'Storage',
  backups: 'Backups and restore',
  backup_stale: 'Missed backups',
  security: 'Security',
  resources: 'CPU, memory and temperature',
}

/**
 * The channels with simple fields. Secret fields are never filled from the server: blank keeps the
 * saved value, "Remove" sends an empty string. E-mail has its own fields in the template; browser
 * push is configured in its own section.
 */
const CHANNELS = [
  {
    key: 'discord',
    title: 'Discord',
    toggle: 'Send to Discord',
    help: "Messages go to a Discord channel through a webhook: in Discord open the channel's settings → Integrations → Webhooks → New Webhook, and copy its URL.",
    fields: [
      {
        key: 'webhook_url',
        label: 'Webhook URL',
        secret: true,
        saved: 'webhook_saved',
        placeholder: 'https://discord.com/api/webhooks/…',
        remove: 'Remove webhook',
      },
    ],
  },
  {
    key: 'email',
    title: 'E-mail',
    toggle: 'Send e-mail',
    help: 'Messages go out through your own mail server or provider (SMTP). Gmail and Outlook need an app password.',
    fields: [
      { key: 'password', secret: true, saved: 'password_saved', remove: 'Remove password', custom: true },
    ],
  },
  {
    key: 'ntfy',
    title: 'ntfy',
    toggle: 'Send to ntfy',
    help: 'Push messages to the ntfy app on your phone. On the public server anyone who knows the topic can read it, so pick a long, hard-to-guess topic or use your own server.',
    fields: [
      { key: 'server', label: 'Server', placeholder: 'https://ntfy.sh' },
      { key: 'topic', label: 'Topic', placeholder: 'media-server-x7k2q9' },
      {
        key: 'token',
        label: 'Access token (optional)',
        secret: true,
        saved: 'token_saved',
        placeholder: 'tk_…',
        remove: 'Remove token',
      },
    ],
  },
  {
    key: 'gotify',
    title: 'Gotify',
    toggle: 'Send to Gotify',
    help: 'Push messages to your own Gotify server. Create an application in Gotify and copy its token.',
    fields: [
      { key: 'server', label: 'Server', placeholder: 'https://gotify.example.com' },
      { key: 'token', label: 'App token', secret: true, saved: 'token_saved', remove: 'Remove token' },
    ],
  },
  {
    key: 'pushover',
    title: 'Pushover',
    toggle: 'Send to Pushover',
    help: 'Push messages through Pushover. Your user key is on the Pushover dashboard; create an application there for the app token.',
    fields: [
      {
        key: 'user_key',
        label: 'User key',
        secret: true,
        saved: 'user_key_saved',
        remove: 'Remove user key',
      },
      {
        key: 'app_token',
        label: 'App token',
        secret: true,
        saved: 'app_token_saved',
        remove: 'Remove token',
      },
    ],
  },
  {
    key: 'telegram',
    title: 'Telegram',
    toggle: 'Send to Telegram',
    help: 'Messages come from your own Telegram bot: create one with BotFather, send it a message, then enter its token and your chat ID.',
    fields: [
      {
        key: 'bot_token',
        label: 'Bot token',
        secret: true,
        saved: 'bot_token_saved',
        placeholder: '123456:ABC…',
        remove: 'Remove token',
      },
      { key: 'chat_id', label: 'Chat ID', placeholder: '123456789' },
    ],
  },
  {
    key: 'webhook',
    title: 'Webhook',
    toggle: 'Send to a webhook',
    help: 'Sends each message as JSON (title, message, level, event, instance) to any address, for example Home Assistant or n8n.',
    fields: [
      {
        key: 'url',
        label: 'Webhook URL',
        secret: true,
        saved: 'url_saved',
        placeholder: 'https://…',
        remove: 'Remove URL',
      },
    ],
  },
]
const SECRET_FIELDS = Object.fromEntries(
  CHANNELS.map((ch) => [ch.key, ch.fields.filter((f) => f.secret).map((f) => f.key)]),
)

function fillNotifForm(data) {
  notif.value = data
  const form = {
    events: { ...data.events },
    disk_alert_percent: data.disk_alert_percent ?? 90,
    disk_clear_percent: data.disk_clear_percent ?? 85,
    quiet_hours: { enabled: false, start: '22:00', end: '07:00', ...(data.quiet_hours || {}) },
    digest: data.digest || 'off',
    digest_time: data.digest_time || '08:00',
    down_checks: data.down_checks ?? 2,
    backup_stale_days: data.backup_stale_days ?? 7,
  }
  for (const ch of CHANNELS) {
    const saved = { ...(data[ch.key] || {}) }
    for (const field of ch.fields) {
      if (field.saved) delete saved[field.saved]
      if (field.secret) saved[field.key] = ''
      else saved[field.key] = saved[field.key] ?? ''
    }
    form[ch.key] = {
      enabled: false,
      min_level: 'all',
      ...saved,
      events: [...(saved.events || Object.keys(data.event_labels || {}))],
    }
  }
  form.email.recipients = (data.email?.recipients || []).join(', ')
  notifForm.value = form
}

async function loadNotifications() {
  try {
    const res = await apiRequest('/api/notifications')
    if (res.ok) fillNotifForm(await readJson(res))
  } catch (_) {
    /* the form still works without the saved values */
  }
}

/** One channel as the API takes it: blank secrets become null (keep what is saved). */
function channelBody(key) {
  const body = { ...notifForm.value[key] }
  for (const field of SECRET_FIELDS[key]) body[field] = (body[field] || '').trim() || null
  return body
}

/** Saves every channel and option. `remove` = { channel, field } removes that saved secret and turns the channel off. */
async function saveNotifications(remove = null) {
  if (!notifForm.value) return false
  saving.value = true
  error.value = ''
  notice.value = ''
  const form = notifForm.value
  const body = {
    events: form.events,
    disk_alert_percent: Number(form.disk_alert_percent ?? 90),
    disk_clear_percent: Number(form.disk_clear_percent ?? 85),
    quiet_hours: form.quiet_hours,
    digest: form.digest,
    digest_time: form.digest_time,
    down_checks: Number(form.down_checks || 2),
    backup_stale_days: Number(form.backup_stale_days ?? 7),
  }
  for (const ch of CHANNELS) body[ch.key] = channelBody(ch.key)
  if (remove) Object.assign(body[remove.channel], { [remove.field]: '', enabled: false })
  try {
    const res = await apiRequest('/api/notifications', { method: 'PUT', body: JSON.stringify(body) })
    const data = await readJson(res)
    if (!res.ok) {
      error.value = apiError(data, t('Could not save notifications.'))
      return false
    }
    fillNotifForm(data)
    notice.value = t('Notifications saved.')
    return true
  } catch (err) {
    error.value = err?.message || t('Could not save notifications.')
    return false
  } finally {
    saving.value = false
  }
}

/** Tests with what is in the form now, saved or not; blank secrets use the saved ones. */
async function testNotification(ch) {
  error.value = ''
  notice.value = ''
  notifTesting.value = ch.key
  const settings = { ...channelBody(ch.key) }
  for (const field of SECRET_FIELDS[ch.key]) settings[field] = settings[field] || ''
  try {
    const res = await apiRequest('/api/notifications/test', {
      method: 'POST',
      body: JSON.stringify({ channel: ch.key, settings }),
    })
    const data = await readJson(res)
    if (!res.ok) error.value = apiError(data, t('Could not send the test message.'))
    else
      notice.value =
        ch.key === 'email'
          ? t('Test e-mail sent.')
          : t('Test message sent to {channel}.', { channel: t(ch.title) })
  } catch (err) {
    error.value = err?.message || t('Could not send the test message.')
  } finally {
    notifTesting.value = ''
  }
}

function toggleChannelEvent(key, event) {
  const list = notifForm.value[key].events
  const at = list.indexOf(event)
  if (at === -1) list.push(event)
  else list.splice(at, 1)
}

function savedHint(ch) {
  const saved = notif.value?.[ch.key] || {}
  const flags = ch.fields.filter((f) => f.saved)
  if (!flags.length) return ''
  return flags.every((f) => saved[f.saved]) ? t('Saved.') : t('Not set up yet.')
}

// Which channels media users may use for updates about their own requests.
const MEMBER_CHANNELS = [
  { key: 'webpush', title: 'Push notifications' },
  { key: 'email', title: 'E-mail' },
  { key: 'ntfy', title: 'ntfy' },
]
const WEBHOOK_STATUS = {
  ok: 'Seerr sends request updates.',
  not_connected: 'Seerr is not connected.',
  error: 'Could not set up updates from Seerr.',
}
const members = ref(null)
const membersBusy = ref(false)

async function loadMembers() {
  try {
    const { res, data } = await apiJson('/api/notifications/members')
    if (res.ok) members.value = data
  } catch (_) {
    /* the section stays hidden */
  }
}

async function toggleMemberChannel(key) {
  membersBusy.value = true
  error.value = ''
  notice.value = ''
  const channels = { ...members.value.channels, [key]: !members.value.channels[key] }
  try {
    const { res, data } = await apiJson('/api/notifications/members', {
      method: 'PUT',
      body: JSON.stringify({ channels }),
    })
    if (!res.ok) error.value = apiError(data, t('Could not save notifications.'))
    else members.value = data
  } catch (err) {
    error.value = err?.message || t('Could not save notifications.')
  } finally {
    membersBusy.value = false
  }
}

onMounted(loadNotifications)
onMounted(loadMembers)
</script>

<template>
  <div class="settings-section">
    <p v-if="error" class="ui-alert ui-alert-error" role="alert">{{ error }}</p>
    <p v-if="notice" role="status">{{ notice }}</p>
    <IncidentHistory />
    <template v-if="notifForm">
      <form class="glass-card settings-card" @submit.prevent="saveNotifications()">
        <div class="settings-card-head">
          <h3>{{ $t('Delivery') }}</h3>
          <p>
            {{
              $t(
                'Problems are always sent straight away. Other messages can wait for quiet hours to end or be bundled into a digest.',
              )
            }}
          </p>
        </div>
        <div class="form-stack">
          <div class="ui-switch-row">
            <div class="ui-switch-copy">
              <strong>{{ $t('Quiet hours') }}</strong>
              <span>{{
                $t(
                  'Only problems are sent during these hours; the rest follows when they end. Uses the appliance time zone.',
                )
              }}</span>
            </div>
            <button
              type="button"
              class="ui-switch"
              role="switch"
              :aria-label="$t('Quiet hours')"
              :aria-checked="notifForm.quiet_hours.enabled ? 'true' : 'false'"
              @click="notifForm.quiet_hours.enabled = !notifForm.quiet_hours.enabled"
            >
              <span class="ui-switch-thumb"></span>
            </button>
          </div>
          <div v-if="notifForm.quiet_hours.enabled" class="usenet-pair">
            <label class="ui-field"
              >{{ $t('From')
              }}<input v-model="notifForm.quiet_hours.start" class="ui-input" type="time" required
            /></label>
            <label class="ui-field"
              >{{ $t('Until')
              }}<input v-model="notifForm.quiet_hours.end" class="ui-input" type="time" required
            /></label>
          </div>
          <div class="usenet-pair">
            <label class="ui-field"
              >{{ $t('Digest') }}
              <UiSelect
                v-model="notifForm.digest"
                :options="[
                  { value: 'off', label: $t('Off — send right away') },
                  { value: 'daily', label: $t('Daily') },
                  { value: 'weekly', label: $t('Weekly (Mondays)') },
                ]"
              />
            </label>
            <label v-if="notifForm.digest !== 'off'" class="ui-field"
              >{{ $t('Send at')
              }}<input v-model="notifForm.digest_time" class="ui-input" type="time" required
            /></label>
          </div>
          <p v-if="notifForm.digest !== 'off'" class="notif-hint">
            {{
              $t(
                'Updates, recoveries and other messages that are not problems are collected and sent as one message.',
              )
            }}
          </p>
          <div class="usenet-pair">
            <label class="ui-field"
              >{{ $t('Report VPN or tunnel down after (minutes)') }}
              <input
                v-model.number="notifForm.down_checks"
                class="ui-input"
                type="number"
                min="1"
                max="30"
                required
              />
            </label>
            <label class="ui-field"
              >{{ $t('Warn when no backup for (days, 0 = off)') }}
              <input
                v-model.number="notifForm.backup_stale_days"
                class="ui-input"
                type="number"
                min="0"
                max="365"
                required
              />
            </label>
          </div>
          <p class="notif-hint">{{ $t('Storage warning thresholds') }}</p>
          <div class="usenet-pair">
            <label class="ui-field"
              >{{ $t('Warn above (%)')
              }}<input
                class="ui-input"
                type="number"
                min="2"
                max="99"
                v-model.number="notifForm.disk_alert_percent"
            /></label>
            <label class="ui-field"
              >{{ $t('Recovered below (%)')
              }}<input
                class="ui-input"
                type="number"
                min="1"
                :max="(notifForm.disk_alert_percent || 90) - 1"
                v-model.number="notifForm.disk_clear_percent"
            /></label>
          </div>
          <button class="ui-btn ui-btn-primary" :disabled="saving">
            {{ saving ? $t('Saving…') : $t('Save') }}
          </button>
        </div>
      </form>

      <div v-for="ch in CHANNELS" :key="ch.key" class="glass-card settings-card">
        <div class="settings-card-head">
          <h3>{{ $t(ch.title) }}</h3>
          <p>{{ $t(ch.help) }}</p>
        </div>
        <form class="form-stack" @submit.prevent="saveNotifications()">
          <div class="ui-switch-row">
            <div class="ui-switch-copy">
              <strong>{{ $t(ch.toggle) }}</strong>
              <span v-if="ch.key === 'email'">{{ $t('To every address under To.') }}</span>
              <span v-else>{{ savedHint(ch) }}</span>
            </div>
            <button
              type="button"
              class="ui-switch"
              role="switch"
              :aria-label="$t(ch.toggle)"
              :aria-checked="notifForm[ch.key].enabled ? 'true' : 'false'"
              @click="notifForm[ch.key].enabled = !notifForm[ch.key].enabled"
            >
              <span class="ui-switch-thumb"></span>
            </button>
          </div>

          <template v-if="notifForm[ch.key].enabled">
            <template v-if="ch.key === 'email'">
              <div class="usenet-pair">
                <label class="ui-field"
                  >{{ $t('SMTP server') }}
                  <input
                    v-model.trim="notifForm.email.host"
                    class="ui-input font-mono"
                    placeholder="smtp.example.com"
                    autocomplete="off"
                  />
                </label>
                <label class="ui-field"
                  >{{ $t('Port') }}
                  <input
                    v-model.number="notifForm.email.port"
                    class="ui-input font-mono"
                    type="number"
                    min="1"
                    max="65535"
                  />
                </label>
              </div>
              <label class="ui-field"
                >{{ $t('Security') }}
                <UiSelect
                  v-model="notifForm.email.security"
                  :options="[
                    { value: 'starttls', label: $t('STARTTLS (usually port 587)') },
                    { value: 'ssl', label: $t('SSL/TLS (usually port 465)') },
                    { value: 'none', label: $t('None (local relay only)') },
                  ]"
                />
              </label>
              <div class="usenet-pair">
                <label class="ui-field"
                  >{{ $t('Username') }}
                  <input
                    v-model.trim="notifForm.email.username"
                    class="ui-input font-mono"
                    autocomplete="off"
                  />
                </label>
                <label class="ui-field"
                  >{{ $t('Password') }}
                  <input
                    v-model="notifForm.email.password"
                    class="ui-input"
                    type="password"
                    autocomplete="new-password"
                    :placeholder="notif?.email.password_saved ? $t('Saved — leave blank to keep') : ''"
                  />
                </label>
              </div>
              <label class="ui-field"
                >{{ $t('From') }}
                <input
                  v-model.trim="notifForm.email.sender"
                  class="ui-input font-mono"
                  :placeholder="$t('Defaults to the username')"
                  autocomplete="off"
                />
              </label>
              <label class="ui-field"
                >To
                <input
                  v-model="notifForm.email.recipients"
                  class="ui-input font-mono"
                  placeholder="you@example.com, family@example.com"
                  autocomplete="off"
                />
              </label>
            </template>
            <template v-else>
              <label v-for="field in ch.fields" :key="field.key" class="ui-field"
                >{{ $t(field.label) }}
                <input
                  v-model.trim="notifForm[ch.key][field.key]"
                  class="ui-input font-mono"
                  :type="field.secret ? 'password' : 'text'"
                  autocomplete="off"
                  spellcheck="false"
                  :placeholder="
                    field.secret && notif?.[ch.key]?.[field.saved]
                      ? $t('Saved — leave blank to keep')
                      : field.placeholder || ''
                  "
                />
              </label>
            </template>

            <fieldset class="notif-events">
              <legend>{{ $t('Receives') }}</legend>
              <div class="notif-chips">
                <label v-for="(_label, event) in notif?.event_labels || {}" :key="event" class="notif-chip">
                  <input
                    type="checkbox"
                    :checked="notifForm[ch.key].events.includes(event)"
                    @change="toggleChannelEvent(ch.key, event)"
                  />
                  {{ $t(NOTIF_EVENT_NAMES[event] || event) }}
                </label>
              </div>
            </fieldset>
            <div class="ui-switch-row">
              <div class="ui-switch-copy">
                <strong>{{ $t('Problems only') }}</strong>
                <span>{{ $t('Only problems and their recoveries; no update or other info messages.') }}</span>
              </div>
              <button
                type="button"
                class="ui-switch"
                role="switch"
                :aria-label="$t('Problems only')"
                :aria-checked="notifForm[ch.key].min_level === 'problems' ? 'true' : 'false'"
                @click="
                  notifForm[ch.key].min_level =
                    notifForm[ch.key].min_level === 'problems' ? 'all' : 'problems'
                "
              >
                <span class="ui-switch-thumb"></span>
              </button>
            </div>
          </template>

          <div class="notif-actions">
            <button type="submit" class="ui-btn ui-btn-primary" :disabled="saving">
              {{ saving ? $t('Saving…') : $t('Save') }}
            </button>
            <button
              v-if="notifForm[ch.key].enabled"
              type="button"
              class="ui-btn ui-btn-ghost"
              :disabled="saving || !!notifTesting"
              @click="testNotification(ch)"
            >
              {{ notifTesting === ch.key ? $t('Sending…') : $t('Send a test') }}
            </button>
            <template v-for="field in ch.fields" :key="field.key">
              <button
                v-if="field.remove && notif?.[ch.key]?.[field.saved]"
                type="button"
                class="ui-btn ui-btn-ghost"
                :disabled="saving"
                @click="saveNotifications({ channel: ch.key, field: field.key })"
              >
                {{ $t(field.remove) }}
              </button>
            </template>
          </div>
        </form>
      </div>

      <WebPushSettings />

      <div v-if="members" class="glass-card settings-card">
        <div class="settings-card-head">
          <h3>{{ $t('User notifications') }}</h3>
          <p>
            {{
              $t(
                'Let users get updates about their own requests and support reports. They choose the details on their Notifications page.',
              )
            }}
          </p>
        </div>
        <div class="form-stack">
          <div v-for="ch in MEMBER_CHANNELS" :key="ch.key" class="ui-switch-row">
            <div class="ui-switch-copy">
              <strong>{{ $t(ch.title) }}</strong>
              <span v-if="ch.key === 'email' && !members.email_ready">{{
                $t('Set up e-mail above first.')
              }}</span>
              <span v-else-if="ch.key === 'ntfy' && members.ntfy_server">{{ members.ntfy_server }}</span>
            </div>
            <button
              type="button"
              class="ui-switch"
              role="switch"
              :aria-label="$t(ch.title)"
              :aria-checked="members.channels[ch.key] ? 'true' : 'false'"
              :disabled="membersBusy || (ch.key === 'email' && !members.email_ready)"
              @click="toggleMemberChannel(ch.key)"
            >
              <span class="ui-switch-thumb"></span>
            </button>
          </div>
          <p
            v-if="installed('seerr') && WEBHOOK_STATUS[members.seerr_webhook]"
            class="notif-hint"
            role="status"
          >
            <span :class="['notif-dot', `is-${members.seerr_webhook}`]" aria-hidden="true"></span
            >{{ $t(WEBHOOK_STATUS[members.seerr_webhook]) }}
          </p>
        </div>
      </div>

      <div class="glass-card settings-card">
        <div class="settings-card-head">
          <h3>{{ $t('What to send') }}</h3>
          <p>{{ $t('Checked every minute. Each problem is sent once, and again when it is solved.') }}</p>
        </div>
        <div class="form-stack">
          <div v-for="(label, key) in notif?.event_labels || {}" :key="key" class="ui-switch-row">
            <div class="ui-switch-copy">
              <strong>{{ $t(NOTIF_EVENT_NAMES[key] || key) }}</strong>
              <span>{{ label }}</span>
            </div>
            <button
              type="button"
              class="ui-switch"
              role="switch"
              :aria-label="$t(NOTIF_EVENT_NAMES[key] || key)"
              :aria-checked="notifForm.events[key] ? 'true' : 'false'"
              :disabled="saving"
              @click="((notifForm.events[key] = !notifForm.events[key]), saveNotifications())"
            >
              <span class="ui-switch-thumb"></span>
            </button>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>
<style scoped src="./settingsForms.css"></style>
<style scoped>
.settings-section {
  display: contents;
}
.notif-hint {
  margin: 0;
  color: var(--text-muted);
  font-size: var(--text-ui);
}
.notif-events {
  border: 0;
  margin: 0;
  padding: 0;
  min-width: 0;
}
.notif-events legend {
  padding: 0;
  margin-bottom: 0.5rem;
  font-weight: 600;
}
.notif-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
}
.notif-chip {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  min-height: 2.25rem;
  padding: 0.25rem 0.75rem;
  border-radius: var(--radius-control);
  border: 1px solid var(--border-subtle);
  cursor: pointer;
}
.notif-chip input {
  accent-color: var(--color-primary);
}
.notif-dot {
  display: inline-block;
  width: 0.5rem;
  height: 0.5rem;
  margin-inline-end: 0.5rem;
  border-radius: 50%;
  background: var(--text-dim);
}
.notif-dot.is-ok {
  background: var(--color-success);
}
.notif-dot.is-error {
  background: var(--color-danger);
}
</style>
