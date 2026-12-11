<script setup>
import { computed, ref } from 'vue'
import UiSelect from './UiSelect.vue'
import { openvpnNeedsLogin } from './vpnLogin.js'

const props = defineProps({
  protocol: { type: String, default: 'wireguard' },
  path: { type: String, default: '' },
  text: { type: String, default: '' },
  hasConfig: { type: Boolean, default: false },
  username: { type: String, default: '' },
  password: { type: String, default: '' },
  loginRequired: { type: Boolean, default: false },
  loginSaved: { type: Boolean, default: false },
})
const emit = defineEmits([
  'update:protocol',
  'update:path',
  'update:text',
  'update:username',
  'update:password',
])

// A pasted/uploaded profile wins over the saved one when deciding whether a login is needed.
const needsLogin = computed(
  () => props.protocol === 'openvpn' && (props.text ? openvpnNeedsLogin(props.text) : props.loginRequired),
)
const loginMissing = computed(
  () => needsLogin.value && !props.loginSaved && !(props.username && props.password),
)

const fileInput = ref(null)
const fileError = ref('')

function onFile(event) {
  fileError.value = ''
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file) return
  if (file.size > 256 * 1024) {
    fileError.value = 'Config file must be 256 KB or smaller.'
    return
  }
  const name = String(file.name || '').toLowerCase()
  if (name.endsWith('.ovpn')) emit('update:protocol', 'openvpn')
  const reader = new FileReader()
  reader.onload = () => {
    emit('update:text', String(reader.result || ''))
  }
  reader.onerror = () => {
    fileError.value = 'Could not read that file.'
  }
  reader.readAsText(file)
}
</script>

<template>
  <div class="vpn-config-fields">
    <label class="ui-field">
      <span>{{ $t('Protocol') }}</span>
      <UiSelect
        :model-value="protocol"
        :options="[
          { value: 'wireguard', label: $t('WireGuard') },
          { value: 'openvpn', label: $t('OpenVPN') },
        ]"
        @update:model-value="emit('update:protocol', $event)"
      />
    </label>
    <p class="vpn-hint">
      {{ $t('Upload a provider profile or paste it. It is stored as') }}
      {{ protocol === 'openvpn' ? 'client.ovpn' : 'wg0.conf' }}
      {{ $t('under the config VPN folder unless you set a path.') }}
    </p>
    <p v-if="hasConfig" class="vpn-hint">
      {{ $t('A config file is already saved') }}{{ path ? $t(' at {path}', { path }) : '' }}.
    </p>
    <label class="ui-field">
      <span>{{ $t('Upload config') }}</span>
      <input
        ref="fileInput"
        class="vpn-file"
        type="file"
        accept=".conf,.ovpn,.txt,text/plain"
        @change="onFile"
      />
    </label>
    <p v-if="fileError" class="vpn-hint">{{ fileError }}</p>
    <label class="ui-field">
      <span>{{ $t('Paste config') }}</span>
      <textarea
        class="ui-input font-mono"
        rows="8"
        :value="text"
        :placeholder="
          hasConfig
            ? $t('Leave blank to keep the saved file')
            : protocol === 'openvpn'
              ? 'client\ndev tun\nremote …'
              : '[Interface]\nPrivateKey = …\nAddress = …\n\n[Peer]\n…'
        "
        @input="emit('update:text', $event.target.value)"
      />
    </label>
    <label class="ui-field">
      <span>{{ $t('Save as (optional)') }}</span>
      <input
        class="ui-input font-mono"
        :value="path"
        :placeholder="protocol === 'openvpn' ? '/config/vpn/client.ovpn' : '/config/vpn/wg0.conf'"
        @input="emit('update:path', $event.target.value)"
      />
    </label>
    <template v-if="protocol === 'openvpn'">
      <p v-if="loginMissing" class="vpn-warn" role="alert">
        {{
          $t(
            'This OpenVPN profile asks for a username and password. Enter the login from your VPN provider (often a separate service login, not your account password).',
          )
        }}
      </p>
      <p v-else-if="needsLogin && loginSaved" class="vpn-hint">
        {{ $t('A VPN login is saved. Leave the fields blank to keep it.') }}
      </p>
      <label class="ui-field">
        <span>{{ $t('VPN username') }}</span>
        <input
          class="ui-input"
          autocomplete="off"
          :value="username"
          :placeholder="loginSaved ? $t('Saved') : ''"
          @input="emit('update:username', $event.target.value)"
        />
      </label>
      <label class="ui-field">
        <span>{{ $t('VPN password') }}</span>
        <input
          class="ui-input"
          type="password"
          autocomplete="new-password"
          :value="password"
          :placeholder="loginSaved ? $t('Saved') : ''"
          @input="emit('update:password', $event.target.value)"
        />
      </label>
    </template>
  </div>
</template>

<style scoped>
.vpn-config-fields {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}
.vpn-file {
  color: var(--text-main);
  font-size: var(--text-body);
}
.vpn-warn {
  margin: 0;
  color: var(--color-warning);
  font-size: var(--text-body);
  line-height: 1.4;
}
.vpn-hint {
  margin: 0;
  color: var(--text-muted);
  font-size: var(--text-body);
  line-height: 1.4;
}
</style>
