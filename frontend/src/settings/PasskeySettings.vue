<script setup>
import { regionLocale } from '../regionLocale.js'
import { computed, onMounted, ref } from 'vue'
import { canUsePasskeys, requestPasskey, usePasskey } from '../passkeys.js'

const MAX_PASSKEYS = 10
const supported = canUsePasskeys()
const passkeys = ref([])
const configured = ref(false)
const twoFactor = ref(false)
const name = ref('')
const password = ref('')
const code = ref('')
const removing = ref(null)
const busy = ref(false)
const error = ref('')

const canAdd = computed(() => supported && passkeys.value.length < MAX_PASSKEYS)

async function run(operation) {
  busy.value = true
  error.value = ''
  try {
    await operation()
  } catch (err) {
    error.value = err.message
  } finally {
    busy.value = false
  }
}

async function refresh() {
  const data = await requestPasskey('')
  passkeys.value = data.passkeys
  twoFactor.value = data.two_factor_enabled
  configured.value = true
}

function load() {
  return run(refresh)
}

function startRemove(row) {
  removing.value = row
  error.value = ''
}

function cancelRemove() {
  removing.value = null
  password.value = ''
  code.value = ''
}

function save() {
  const credentials = { password: password.value, code: code.value }
  password.value = ''
  code.value = ''
  const target = removing.value
  return run(async () => {
    if (target) {
      await requestPasskey('/remove', { ...credentials, id: target.id })
      removing.value = null
    } else {
      await usePasskey('register', { ...credentials, name: name.value.trim() || 'Passkey' })
      name.value = ''
    }
    await refresh()
  })
}

function created(row) {
  return row.created ? new Date(row.created * 1000).toLocaleDateString(regionLocale()) : ''
}

onMounted(load)
</script>

<template>
  <section class="glass-card settings-card">
    <div class="settings-card-head">
      <h3>{{ $t('Passkeys') }}</h3>
      <p>{{ $t('Sign in with Touch ID or another passkey.') }}</p>
      <p v-if="!supported">
        {{ $t('Open this dashboard at its HTTPS address in a browser that supports passkeys.') }}
      </p>
    </div>

    <p v-if="error" class="alert-banner alert-error" role="alert">{{ error }}</p>

    <button v-if="!configured" type="button" class="ui-btn ui-btn-ghost" :disabled="busy" @click="load">
      {{ busy ? $t('Loading…') : $t('Try again') }}
    </button>

    <template v-else>
      <ul v-if="passkeys.length" class="passkey-list">
        <li v-for="row in passkeys" :key="row.id" class="ui-switch-row">
          <div class="ui-switch-copy">
            <strong>{{ row.name }}</strong>
            <span
              >{{ row.origin
              }}<template v-if="row.created">
                · {{ $t('Added {date}', { date: created(row) }) }}</template
              ></span
            >
          </div>
          <button
            type="button"
            class="ui-btn ui-btn-ghost"
            :disabled="busy || removing?.id === row.id"
            @click="startRemove(row)"
          >
            {{ $t('Remove') }}
          </button>
        </li>
      </ul>
      <p v-else class="share-meta">{{ $t('No passkeys are registered yet.') }}</p>
      <p v-if="supported && !canAdd && !removing" class="share-meta">
        {{ $t('You can register up to 10 passkeys.') }}
      </p>

      <form v-if="removing || canAdd" class="form-stack" @submit.prevent="save">
        <p v-if="removing" role="status">{{ $t('Remove the passkey “{name}”?', { name: removing.name }) }}</p>
        <label v-else class="ui-field"
          >{{ $t('Passkey name') }}
          <input
            v-model="name"
            class="ui-input"
            maxlength="64"
            autocomplete="off"
            :placeholder="$t('Passkey')"
          />
        </label>
        <label class="ui-field"
          >{{ $t('Current password') }}
          <input
            v-model="password"
            type="password"
            class="ui-input"
            autocomplete="current-password"
            required
          />
        </label>
        <label v-if="twoFactor" class="ui-field"
          >{{ $t('Authenticator or recovery code') }}
          <input
            v-model="code"
            class="ui-input"
            autocomplete="one-time-code"
            autocapitalize="off"
            spellcheck="false"
            maxlength="128"
            required
          />
        </label>
        <div class="share-row">
          <button class="ui-btn ui-btn-primary" type="submit" :disabled="busy">
            {{ busy ? $t('Saving…') : removing ? $t('Remove passkey') : $t('Add passkey') }}
          </button>
          <button
            v-if="removing"
            type="button"
            class="ui-btn ui-btn-ghost"
            :disabled="busy"
            @click="cancelRemove"
          >
            {{ $t('Cancel') }}
          </button>
        </div>
      </form>
    </template>
  </section>
</template>

<style scoped src="./settingsForms.css"></style>
<style scoped>
.passkey-list {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  margin: 0;
  padding: 0;
  list-style: none;
}
</style>
