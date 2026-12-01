<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { apiError, apiJson, applySession, clearSession } from './api.js'
import { canUsePasskeys, usePasskey } from './passkeys.js'
import { brandLogoUrl, brandLoginMessage, brandTitle } from './branding.js'
import { useToasts } from './useToasts.js'
import AppLoader from './AppLoader.vue'
import LanguageSelect from './LanguageSelect.vue'
import { t } from './i18n/index.js'

const emit = defineEmits(['status', 'session'])
const { showToast } = useToasts()

const authStatus = ref({
  setup_required: false,
  authenticated: false,
  username: null,
})
const authReady = ref(false)
const authStatusError = ref('')
const authForm = ref({
  username: '',
  email: '',
  password: '',
  confirmPassword: '',
})
const authError = ref('')
const factorRequired = ref(false)
const factorCode = ref('')
const factorInput = ref(null)
const usernameInput = ref(null)

async function resetLogin() {
  factorRequired.value = false
  factorCode.value = ''
  authForm.value.password = ''
  authError.value = ''
  await nextTick()
  usernameInput.value?.focus()
}
const authLoading = ref(false)
const mediaProvider = ref('')
const mediaAttempt = ref(null)
const mediaBusy = ref(false)
const mediaMessage = ref('')
const mediaLabel = computed(() => mediaProvider.value === 'plex' ? t('Sign in with Plex') : t('Sign in with Jellyfin'))

async function checkMediaSession() {
  try {
    const res = await fetch('/api/media-login/session', { cache: 'no-store' })
    if (!res.ok) return false
    const data = await res.json()
    if (!data.account_id) return false
    openMediaSession(data)
    return true
  } catch (_) {
    return false
  }
}

function openMediaSession(data) {
  clearSession()
  emit('session', { ...data, username: t('Media account'), role: 'member' })
}

async function loadMediaProvider() {
  try {
    const { res, data } = await apiJson('/api/media-login/options')
    if (res.ok && ['jellyfin', 'plex'].includes(data.provider)) mediaProvider.value = data.provider
  } catch (_) {
    // Keep the default provider when options cannot be loaded.
  }
}

async function startMediaSignIn() {
  mediaBusy.value = true
  mediaMessage.value = ''
  try {
    const { res, data } = await apiJson(`/api/media-login/${mediaProvider.value}`, { method: 'POST' })
    if (!res.ok || !data.attempt) throw new Error(apiError(data, t('Could not start media sign-in.')))
    mediaAttempt.value = data
  } catch (error) {
    mediaMessage.value = t(error.message)
  } finally {
    mediaBusy.value = false
  }
}

async function completeMediaSignIn() {
  mediaBusy.value = true
  mediaMessage.value = ''
  try {
    const { res, data } = await apiJson(`/api/media-login/${mediaProvider.value}/complete`, {
      method: 'POST',
      headers: { 'X-AIO-Media-Attempt': mediaAttempt.value.attempt },
    })
    if (res.status === 202) {
      mediaMessage.value = t('Approval is still pending.')
      return
    }
    if (!res.ok || !data.account_id) throw new Error(apiError(data, t('Could not complete media sign-in.')))
    openMediaSession(data)
  } catch (error) {
    mediaAttempt.value = null
    mediaMessage.value = t(error.message)
  } finally {
    mediaBusy.value = false
  }
}
const cardRef = ref(null)
const tiltOn = ref(false)
const tilt = ref('1 0 0 0deg')
const glare = ref({ x: 50, y: 50, on: false })
const tiltStyle = computed(() => (tiltOn.value ? { rotate: tilt.value } : undefined))
const glareStyle = computed(() => ({
  '--glare-x': `${glare.value.x}%`,
  '--glare-y': `${glare.value.y}%`,
  opacity: glare.value.on ? 1 : 0,
}))

function clampUnit(value) {
  return Math.max(-1, Math.min(1, value))
}

function onPointerMove(event) {
  const card = cardRef.value
  if (!card) return
  const box = card.getBoundingClientRect()
  const nx = clampUnit((event.clientX - (box.left + box.width / 2)) / (window.innerWidth / 2))
  const ny = clampUnit((event.clientY - (box.top + box.height / 2)) / (window.innerHeight / 2))
  const x = -ny * 8
  const y = nx * 8
  const angle = Math.hypot(x, y)
  tilt.value = angle > 0 ? `${x} ${y} 0 ${angle}deg` : '1 0 0 0deg'
  glare.value = {
    x: ((event.clientX - box.left) / box.width) * 100,
    y: ((event.clientY - box.top) / box.height) * 100,
    on: true,
  }
}

function restCard() {
  tilt.value = '1 0 0 0deg'
  glare.value = { ...glare.value, on: false }
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

async function checkAuthStatus({ retries = 6 } = {}) {
  authReady.value = false
  authStatusError.value = ''
  let lastError = ''
  for (let attempt = 0; attempt < retries; attempt += 1) {
    if (attempt) await sleep(Math.min(400 * 2 ** (attempt - 1), 2000))
    try {
      const { res, data } = await apiJson('/api/auth/status')
      if (res.ok) {
        authStatus.value = data
        applySession(data)
        emit('status', data)
        if (data.authenticated) emit('session', data)
        else if (!data.setup_required && !await checkMediaSession()) loadMediaProvider()
        authReady.value = true
        return
      }
      lastError = apiError(data, t('Could not reach the manager (HTTP {status}).', { status: res.status }))
    } catch (err) {
      lastError = err?.message || t('Could not reach the manager API.')
      console.error('Failed to check auth status:', err)
    }
  }
  authStatusError.value = lastError || t('Could not reach the manager API.')
  authReady.value = true
}

async function handleSetup() {
  authError.value = ''
  if (authForm.value.password.length < 8) {
    authError.value = t('Password must be at least 8 characters long.')
    return
  }
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(authForm.value.email.trim())) {
    authError.value = t('A valid email address is required.')
    return
  }
  if (authForm.value.password !== authForm.value.confirmPassword) {
    authError.value = t('Passwords do not match.')
    return
  }

  authLoading.value = true
  try {
    const { res, data } = await apiJson('/api/auth/setup', {
      method: 'POST',
      body: JSON.stringify({
        username: authForm.value.username.trim() || 'admin',
        email: authForm.value.email.trim(),
        password: authForm.value.password,
      }),
    })

    if (!res.ok) {
      authError.value = apiError(data, t('Setup failed.'))
      return
    }

    applySession(data)
    authForm.value.password = ''
    authForm.value.confirmPassword = ''
    showToast(t('Admin setup completed successfully! Welcome to AIO Media Server Manager.'), 'success')
    emit('session', data)
  } catch (err) {
    authError.value = t('Network error during setup: {message}', { message: err.message })
  } finally {
    authLoading.value = false
  }
}

const passkeysAvailable = canUsePasskeys()

function completeLogin(data) {
  applySession(data)
  authForm.value.password = ''
  factorCode.value = ''
  showToast(t('Welcome back, {name}!', { name: data.username }), 'success')
  emit('session', data)
}

async function handlePasskeyLogin() {
  authError.value = ''
  authLoading.value = true
  try {
    completeLogin(await usePasskey('login'))
  } catch (err) {
    authError.value = err.message
  } finally {
    authLoading.value = false
  }
}

async function handleLogin() {
  authError.value = ''
  authLoading.value = true
  try {
    const { res, data } = await apiJson('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({
        username: authForm.value.username.trim(),
        password: authForm.value.password,
        code: factorCode.value,
      }),
    })

    if (!res.ok) {
      authError.value = t(apiError(data, 'Invalid username or password.'))
      return
    }

    if (data.status === 'two_factor_required') {
      factorRequired.value = true
      await nextTick()
      factorInput.value?.focus()
      return
    }

    completeLogin(data)
  } catch (err) {
    authError.value = t('Login error: {message}', { message: err.message })
  } finally {
    authLoading.value = false
  }
}

onMounted(() => {
  checkAuthStatus()
  const fine = window.matchMedia('(hover: hover) and (pointer: fine)').matches
  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  if (!fine || reduce) return
  tiltOn.value = true
  window.addEventListener('pointermove', onPointerMove)
  document.documentElement.addEventListener('mouseleave', restCard)
})

onUnmounted(() => {
  window.removeEventListener('pointermove', onPointerMove)
  document.documentElement.removeEventListener('mouseleave', restCard)
})
</script>

<template>
      <LanguageSelect v-if="authReady" codes />
      <section v-if="!authReady" class="auth-card-wrapper animate-fade">
        <AppLoader label="Connecting to the manager" />
      </section>
      <section v-else-if="authStatusError" class="auth-card-wrapper animate-fade">
        <div ref="cardRef" class="glass-card auth-card" :style="tiltStyle">
          <div class="auth-glare" :style="glareStyle"></div>
          <div class="card-header-accent">
            <h2>{{ $t('Manager unreachable') }}</h2>
            <p role="alert">{{ authStatusError }}</p>
          </div>
          <button type="button" class="ui-btn ui-btn-primary btn-block" @click="checkAuthStatus({ retries: 6 })">
            {{ $t('Retry connection') }}
          </button>
        </div>
      </section>
      <!-- 1. First-run Admin Setup View -->
      <section v-else-if="authStatus.setup_required" class="auth-card-wrapper animate-fade">
        <div ref="cardRef" class="glass-card auth-card" :style="tiltStyle">
          <div class="auth-glare" :style="glareStyle"></div>
          <div class="card-glow"></div>
          <div class="card-header-accent">
            <img
              :src="brandLogoUrl"
              :alt="brandTitle"
              class="auth-logo"
            />
            <span class="accent-badge">{{ $t('SETUP') }}</span>
            <h2>{{ $t('Create administrator') }}</h2>
            <p>{{ $t('Create the local admin account that protects the dashboard and API.') }}</p>
          </div>

          <form @submit.prevent="handleSetup" class="auth-form">
            <div v-if="authError" class="alert-banner alert-error" role="alert">
              {{ authError }}
            </div>

            <div class="form-group">
              <label class="ui-field">{{ $t('Username') }}
              <input
                v-model="authForm.username"
                type="text"
                placeholder="admin"
                required
                autocomplete="username"
                class="ui-input font-mono"
              />
              </label>
            </div>

            <div class="form-group">
              <label class="ui-field">{{ $t('Email address') }}
              <input
                v-model="authForm.email"
                type="email"
                placeholder="you@example.com"
                required
                autocomplete="email"
                class="ui-input"
              />
              </label>
            </div>

            <div class="form-group">
              <label class="ui-field">{{ $t('Password (minimum 8 characters)') }}
              <input
                v-model="authForm.password"
                type="password"
                autocomplete="new-password"
                placeholder="••••••••••••"
                required
                class="ui-input"
              />
              </label>
            </div>

            <div class="form-group">
              <label class="ui-field">{{ $t('Confirm password') }}
              <input
                v-model="authForm.confirmPassword"
                type="password"
                autocomplete="new-password"
                placeholder="••••••••••••"
                required
                class="ui-input"
              />
              </label>
            </div>

            <button type="submit" :disabled="authLoading" class="ui-btn ui-btn-primary btn-block" :aria-label="authLoading ? $t('Working…') : undefined">
              <span v-if="authLoading" class="spinner"></span>
              <span v-else>{{ $t('Create account') }}</span>
            </button>
          </form>
        </div>
      </section>

      <!-- 2. Login View (when not authenticated & setup done) -->
      <section v-else-if="!authStatus.authenticated" class="auth-card-wrapper animate-fade">
        <div ref="cardRef" class="glass-card auth-card" :style="tiltStyle">
          <div class="auth-glare" :style="glareStyle"></div>
          <div class="card-glow"></div>
          <div class="card-header-accent">
            <img
              :src="brandLogoUrl"
              :alt="brandTitle"
              class="auth-logo"
            />
            <h2>{{ $t('Sign in') }}</h2>
            <p v-if="brandLoginMessage" class="auth-personal-message">{{ brandLoginMessage }}</p>
          </div>

          <form @submit.prevent="handleLogin" class="auth-form">
            <div v-if="authError" class="alert-banner alert-error" role="alert">
              {{ authError }}
            </div>

            <div v-show="!factorRequired" class="form-group">
              <label class="ui-field">{{ $t('Username') }}
              <input
                ref="usernameInput"
                v-model="authForm.username"
                type="text"
                placeholder="admin"
                required
                autofocus
                autocomplete="username"
                class="ui-input font-mono"
              />
              </label>
            </div>

            <div v-show="!factorRequired" class="form-group">
              <label class="ui-field">{{ $t('Password') }}
              <input
                v-model="authForm.password"
                type="password"
                autocomplete="current-password"
                placeholder="••••••••••••"
                required
                class="ui-input"
              />
              </label>
            </div>

            <div v-if="factorRequired" class="form-group">
              <label class="ui-field">{{ $t('Authenticator or recovery code') }}
                <input ref="factorInput" v-model="factorCode" class="ui-input" autocomplete="one-time-code"
                       autocapitalize="off" spellcheck="false" maxlength="128" required />
              </label>
            </div>

            <button type="submit" :disabled="authLoading" class="ui-btn ui-btn-primary btn-block" :aria-label="authLoading ? $t('Working…') : undefined">
              <span v-if="authLoading" class="spinner"></span>
              <span v-else>{{ factorRequired ? $t('Verify and sign in') : $t('Sign in') }}</span>
            </button>
            <button v-if="passkeysAvailable && !factorRequired" type="button" class="ui-btn ui-btn-ghost"
                    :disabled="authLoading" @click="handlePasskeyLogin">
              {{ $t('Sign in with a passkey') }}
            </button>
            <button v-if="factorRequired" type="button" class="ui-btn ui-btn-ghost" :disabled="authLoading" @click="resetLogin">
              {{ $t('Back') }}
            </button>
          </form>
          <div v-if="mediaProvider && !factorRequired" class="media-sign-in">
            <button v-if="!mediaAttempt" type="button" class="ui-btn ui-btn-ghost btn-block"
                    :disabled="mediaBusy || authLoading" @click="startMediaSignIn">
              {{ mediaBusy ? $t('Starting sign-in…') : mediaLabel }}
            </button>
            <template v-else>
              <p v-if="mediaAttempt.code">
                {{ $t('Enter this code in Jellyfin under Settings → Quick Connect.') }}
                <strong class="media-code">{{ mediaAttempt.code }}</strong>
              </p>
              <a v-else :href="mediaAttempt.authorize_url" target="_blank" rel="noopener noreferrer"
                 class="ui-btn ui-btn-ghost btn-block">{{ $t('Open Plex to approve') }}</a>
              <div class="media-sign-in-actions">
                <button type="button" class="ui-btn ui-btn-primary" :disabled="mediaBusy" @click="completeMediaSignIn">
                  {{ mediaBusy ? $t('Checking approval…') : $t('Check approval') }}
                </button>
                <button type="button" class="ui-btn ui-btn-ghost" :disabled="mediaBusy"
                        @click="mediaAttempt = null; mediaMessage = ''">{{ $t('Cancel') }}</button>
              </div>
            </template>
            <p v-if="mediaMessage" class="media-message" role="status">{{ mediaMessage }}</p>
          </div>
        </div>
      </section>
</template>

<style scoped>
.media-sign-in { display: grid; gap: .75rem; margin-top: 1rem; padding-top: 1rem; border-top: 1px solid var(--border-subtle); }
.media-sign-in p { margin: 0; }
.media-code { display: block; margin-top: .35rem; font-variant-numeric: tabular-nums; letter-spacing: .12em; }
.media-sign-in-actions { display: flex; flex-wrap: wrap; gap: .5rem; }
</style>
