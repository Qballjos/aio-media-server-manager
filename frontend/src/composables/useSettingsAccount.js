import { ref } from 'vue'
import { apiError, apiRequest as defaultApiRequest, readJson as defaultReadJson } from '../api.js'
import { t } from '../i18n/index.js'

/** Settings → Profile: profile image, personal details and password. */
export function useSettingsAccount({
  form,
  saving,
  error,
  notice,
  emit,
  apiRequest = defaultApiRequest,
  readJson = defaultReadJson,
}) {
  const passwordForm = ref({ current_password: '', new_password: '', confirm_password: '' })
  const passwordSaving = ref(false)
  const profileAvatar = ref({
    avatar_url: null,
    has_avatar: false,
    recommended: '512 × 512 px (square)',
    help: 'Shown in the top bar instead of your username initial.',
  })
  const avatarUploading = ref(false)

  function applyProfileAvatar(data) {
    const payload = data || {}
    profileAvatar.value = {
      avatar_url: payload.avatar_url || null,
      has_avatar: !!payload.has_avatar || !!payload.avatar_url,
      recommended: payload.recommended || '512 × 512 px (square)',
      help: payload.help || 'Shown in the top bar instead of your username initial.',
    }
  }

  async function uploadProfileAvatar(event) {
    const file = event?.target?.files?.[0]
    if (!file) return
    avatarUploading.value = true
    error.value = ''
    notice.value = ''
    try {
      const res = await apiRequest('/api/auth/avatar', {
        method: 'PUT',
        headers: { 'Content-Type': file.type || 'application/octet-stream' },
        body: file,
      })
      const data = await readJson(res)
      if (!res.ok) {
        error.value = apiError(data, t('Could not upload profile image.'))
        return
      }
      applyProfileAvatar(data)
      emit('session', data)
      notice.value = t('Profile image updated.')
    } catch (err) {
      error.value = err.message || t('Could not upload profile image.')
    } finally {
      avatarUploading.value = false
      if (event?.target) event.target.value = ''
    }
  }

  async function resetProfileAvatar() {
    avatarUploading.value = true
    error.value = ''
    notice.value = ''
    try {
      const res = await apiRequest('/api/auth/avatar', { method: 'DELETE' })
      const data = await readJson(res)
      if (!res.ok) {
        error.value = apiError(data, t('Could not remove profile image.'))
        return
      }
      applyProfileAvatar(data)
      emit('session', { ...data, avatar_url: null })
      notice.value = t('Profile image removed.')
    } catch (err) {
      error.value = err.message || t('Could not remove profile image.')
    } finally {
      avatarUploading.value = false
    }
  }

  async function saveAccount() {
    saving.value = true
    error.value = ''
    notice.value = ''
    try {
      const body = {
        username: form.value.username,
        first_name: form.value.first_name,
        last_name: form.value.last_name,
        email: form.value.email,
      }
      const res = await apiRequest('/api/auth/profile', {
        method: 'PATCH',
        body: JSON.stringify(body),
      })
      const data = await readJson(res)
      if (!res.ok) {
        error.value = apiError(data, t('Could not update account.'))
        return
      }
      if (data.avatar_url !== undefined) applyProfileAvatar(data)
      emit('session', data)
      notice.value = t('Account updated.')
    } catch (err) {
      error.value = err.message || t('Could not update account.')
    } finally {
      saving.value = false
    }
  }

  async function savePassword() {
    error.value = ''
    notice.value = ''
    if (passwordForm.value.new_password !== passwordForm.value.confirm_password) {
      error.value = t('New passwords do not match.')
      return
    }
    passwordSaving.value = true
    try {
      const res = await apiRequest('/api/auth/account', {
        method: 'PATCH',
        body: JSON.stringify({
          current_password: passwordForm.value.current_password,
          new_password: passwordForm.value.new_password,
        }),
      })
      const data = await readJson(res)
      if (!res.ok) {
        error.value = apiError(data, t('Could not change password.'))
        return
      }
      passwordForm.value = { current_password: '', new_password: '', confirm_password: '' }
      emit('session', data)
      notice.value = t('Password changed.')
    } catch (err) {
      error.value = err.message || t('Could not change password.')
    } finally {
      passwordSaving.value = false
    }
  }

  return {
    passwordForm,
    passwordSaving,
    profileAvatar,
    avatarUploading,
    applyProfileAvatar,
    uploadProfileAvatar,
    resetProfileAvatar,
    saveAccount,
    savePassword,
  }
}
