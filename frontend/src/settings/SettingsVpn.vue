<script setup>
import { inject } from 'vue'
import UiSelect from '../UiSelect.vue'
import VpnConfigFields from '../VpnConfigFields.vue'

const { form, saving, vpnLive, vpn } = inject('settings')
const { vpnBusy, toggleVpn, saveVpn, controlVpn } = vpn
</script>

<template>
  <div class="glass-card settings-card">
    <div class="settings-card-head">
      <h3>{{ $t('VPN') }}</h3>
      <p>
        {{ $t('qBittorrent, Prowlarr, Flaresolverr, and Shelfmark. Usenet always bypasses the tunnel.') }}
      </p>
    </div>
    <p class="share-meta">
      {{ vpnLive.enabled ? $t('VPN is on') : $t('VPN is off')
      }}{{ vpnLive.provider ? ` · ${vpnLive.provider}` : ''
      }}{{ vpnLive.protocol ? ` · ${vpnLive.protocol}` : '' }}
    </p>
    <div class="setting-status">
      <span class="setting-chip" :class="vpnLive.enabled ? 'is-on' : 'is-off'">{{
        vpnLive.enabled ? $t('Enabled') : $t('Off')
      }}</span>
      <span class="setting-chip" :class="vpnLive.config_present ? 'is-on' : 'is-warn'">{{
        vpnLive.config_present ? $t('Config saved') : $t('No config')
      }}</span>
      <span
        class="setting-chip"
        :class="vpnLive.tunnel_up ? 'is-on' : vpnLive.enabled ? 'is-bad' : 'is-off'"
        >{{ vpnLive.tunnel_up ? $t('Tunnel up') : $t('Tunnel down') }}</span
      >
    </div>
    <p v-if="vpnLive.config_present" class="share-meta font-mono">{{ vpnLive.config_path }}</p>
    <div class="share-row" style="margin: 0.75rem 0 1rem">
      <button
        type="button"
        class="ui-btn ui-btn-primary"
        :disabled="saving || vpnBusy || !vpnLive.config_present || !!vpnLive.tunnel_up"
        @click="controlVpn('start')"
      >
        {{ vpnBusy ? $t('Working…') : $t('Start') }}
      </button>
      <button
        type="button"
        class="ui-btn ui-btn-ghost"
        :disabled="saving || vpnBusy || (!vpnLive.tunnel_up && !vpnLive.enabled)"
        @click="controlVpn('stop')"
      >
        {{ $t('Stop') }}
      </button>
      <button
        type="button"
        class="ui-btn ui-btn-ghost"
        :disabled="saving || vpnBusy || !vpnLive.config_present"
        @click="controlVpn('restart')"
      >
        {{ $t('Restart') }}
      </button>
    </div>
    <form class="form-stack" @submit.prevent="saveVpn">
      <div class="ui-switch-row">
        <div class="ui-switch-copy">
          <strong>{{ $t('Enable VPN') }}</strong>
          <span>{{
            $t(
              'On: kill switch — qBittorrent, Prowlarr, Flaresolverr, and Shelfmark only run when the tunnel is up. Off: those apps can start on the house network. Use Start / Stop / Restart for the tunnel.',
            )
          }}</span>
        </div>
        <button
          type="button"
          class="ui-switch"
          role="switch"
          :aria-checked="form.vpn_enabled ? 'true' : 'false'"
          :disabled="saving || vpnBusy"
          @click="toggleVpn"
        >
          <span class="ui-switch-thumb"></span>
        </button>
      </div>
      <label class="ui-field"
        >{{ $t('Provider') }}
        <UiSelect
          v-model="form.vpn_provider"
          :options="
            (vpnLive.supported_providers || ['privadovpn', 'custom']).map((p) => ({ value: p, label: p }))
          "
        />
      </label>
      <VpnConfigFields
        v-model:protocol="form.vpn_protocol"
        v-model:path="form.vpn_config_path"
        v-model:text="form.vpn_config_text"
        v-model:username="form.vpn_username"
        v-model:password="form.vpn_password"
        :has-config="!!vpnLive.config_present"
        :login-required="!!vpnLive.openvpn_credentials_required"
        :login-saved="!!vpnLive.openvpn_credentials_saved"
      />
      <button type="submit" class="ui-btn ui-btn-primary" :disabled="saving">{{ $t('Save VPN') }}</button>
    </form>
  </div>
</template>

<style scoped src="../settingsPanel.css"></style>
<style scoped src="./settingsForms.css"></style>
