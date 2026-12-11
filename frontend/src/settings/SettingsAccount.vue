<script setup>
import { inject, ref } from 'vue'
import StreamingSettings from './StreamingSettings.vue'
import { useInstalledApps } from '../composables/useInstalledApps.js'
import TwoFactorSettings from './TwoFactorSettings.vue'
import PasskeySettings from './PasskeySettings.vue'

const { form, saving, account } = inject('settings')
const {
  passwordForm,
  passwordSaving,
  profileAvatar,
  avatarUploading,
  uploadProfileAvatar,
  resetProfileAvatar,
  saveAccount,
  savePassword,
} = account
const passkeyRevision = ref(0)
const installed = useInstalledApps()
</script>

<template>
  <div class="glass-card settings-card settings-profile-card">
    <div class="settings-card-head">
      <span class="accent-badge">{{ $t('ACCOUNT') }}</span>
      <h3>{{ $t('Profile') }}</h3>
      <p>{{ $t('Update your personal details.') }}</p>
    </div>
    <div class="brand-asset-list account-avatar-block">
      <div class="brand-asset-row">
        <div
          class="account-avatar-preview"
          :class="{ 'has-image': profileAvatar.has_avatar && profileAvatar.avatar_url }"
          aria-hidden="true"
        >
          <img
            v-if="profileAvatar.has_avatar && profileAvatar.avatar_url"
            :src="profileAvatar.avatar_url"
            alt=""
          />
          <span v-else>{{ (form.username || 'A').charAt(0).toUpperCase() }}</span>
        </div>
        <div class="brand-asset-copy">
          <strong>{{ $t('Profile image') }}</strong>
          <span>{{ $t('Use a square PNG, JPEG or WebP image, at least 128 × 128 px.') }}</span>
          <span class="brand-asset-size">{{ $t('Recommended: 512 × 512 px') }}</span>
          <span class="share-idle">
            {{ profileAvatar.has_avatar ? $t('Custom image in use.') : $t('Using your username initial.') }}
          </span>
        </div>
        <div class="brand-asset-actions">
          <label class="ui-btn ui-btn-ghost brand-upload-btn">
            {{ avatarUploading ? $t('Uploading…') : $t('Upload') }}
            <input
              type="file"
              accept="image/png,image/jpeg,image/webp,image/gif"
              :disabled="avatarUploading"
              @change="uploadProfileAvatar($event)"
            />
          </label>
          <button
            v-if="profileAvatar.has_avatar"
            type="button"
            class="ui-btn ui-btn-ghost"
            :disabled="avatarUploading"
            @click="resetProfileAvatar"
          >
            {{ $t('Remove') }}
          </button>
        </div>
      </div>
    </div>
    <form class="form-stack profile-form" @submit.prevent="saveAccount">
      <label class="ui-field"
        >{{ $t('Username') }}
        <input v-model="form.username" class="ui-input" required />
      </label>
      <label class="ui-field"
        >{{ $t('First name') }}
        <input v-model="form.first_name" class="ui-input" maxlength="80" autocomplete="given-name" />
      </label>
      <label class="ui-field"
        >{{ $t('Last name') }}
        <input v-model="form.last_name" class="ui-input" maxlength="80" autocomplete="family-name" />
      </label>
      <label class="ui-field"
        >{{ $t('Email') }}
        <input v-model="form.email" type="email" class="ui-input" required />
      </label>
      <button type="submit" class="ui-btn ui-btn-primary" :disabled="saving">
        {{ saving ? $t('Saving…') : $t('Save profile') }}
      </button>
    </form>
  </div>
  <div class="glass-card settings-card">
    <div class="settings-card-head">
      <h3>{{ $t('Change password') }}</h3>
      <p>{{ $t('Enter your current password and choose a new password.') }}</p>
    </div>
    <form class="form-stack profile-form" @submit.prevent="savePassword">
      <label class="ui-field"
        >{{ $t('Current password') }}
        <input
          v-model="passwordForm.current_password"
          type="password"
          class="ui-input"
          required
          autocomplete="current-password"
        />
      </label>
      <label class="ui-field"
        >{{ $t('New password') }}
        <input
          v-model="passwordForm.new_password"
          type="password"
          class="ui-input"
          required
          minlength="8"
          autocomplete="new-password"
        />
      </label>
      <label class="ui-field"
        >{{ $t('Confirm new password') }}
        <input
          v-model="passwordForm.confirm_password"
          type="password"
          class="ui-input"
          required
          minlength="8"
          autocomplete="new-password"
        />
      </label>
      <button type="submit" class="ui-btn ui-btn-primary" :disabled="passwordSaving">
        {{ passwordSaving ? $t('Saving…') : $t('Change password') }}
      </button>
    </form>
  </div>
  <StreamingSettings v-if="!installed('holyarrs') || installed('seerr')" scope="admin" />
  <TwoFactorSettings @changed="passkeyRevision++" />
  <PasskeySettings :key="passkeyRevision" />
</template>

<style scoped src="../settingsPanel.css"></style>
<style scoped src="./settingsForms.css"></style>
