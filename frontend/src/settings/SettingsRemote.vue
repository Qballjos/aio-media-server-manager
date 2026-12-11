<script setup>
import { computed, inject } from 'vue'

const { form, saving, remote } = inject('settings')
const {
  tunnelLive,
  hostnameRoutes,
  apiTokenConfigured,
  hostnameBusy,
  accessEmails,
  accessIdps,
  accessIdpError,
  hostnameMeta,
  publicTunnelChip,
  saveCloudflare,
  saveHostnames,
  clearCloudflareApiToken,
  publishHostnames,
  addCloudflareAccess,
  previewHostnameUrl,
} = remote
// Only installed apps are listed. An uninstalled app that was still exposed is switched off on save.
const shownRoutes = computed(() => hostnameRoutes.value.filter((row) => row.installed))
</script>

<template>
  <div class="glass-card settings-card">
    <div class="settings-card-head">
      <h3>Cloudflare Tunnel</h3>
      <p>
        {{ $t('In Cloudflare: Networking → Tunnels → create a Cloudflared tunnel → copy only the') }}
        <code>eyJ…</code>
        {{
          $t(
            'token from the install command (do not run that command on this NAS). Paste it below, enable the tunnel, and Save. Token is stored on disk and never shown again. Full walkthrough: project file',
          )
        }}
        <code>deploy/CLOUDFLARE.md</code>.
      </p>
    </div>
    <div class="setting-status" aria-live="polite">
      <span class="setting-chip" :class="tunnelLive.enabled ? 'is-on' : 'is-off'">
        {{ tunnelLive.enabled ? $t('Enabled') : $t('Off') }}
      </span>
      <span
        class="setting-chip"
        :class="
          tunnelLive.token_saved || tunnelLive.token_present
            ? 'is-on'
            : tunnelLive.enabled
              ? 'is-bad'
              : 'is-warn'
        "
      >
        {{ tunnelLive.token_saved || tunnelLive.token_present ? $t('Token saved') : $t('No token') }}
      </span>
      <span
        class="setting-chip"
        :class="
          tunnelLive.connected
            ? 'is-on'
            : tunnelLive.enabled
              ? tunnelLive.running
                ? 'is-warn'
                : 'is-bad'
              : 'is-off'
        "
      >
        {{
          tunnelLive.connected ? $t('Tunnel up') : tunnelLive.running ? $t('Connecting…') : $t('Tunnel down')
        }}
      </span>
      <span class="setting-chip" :class="tunnelLive.binary_present ? 'is-on' : 'is-bad'">
        {{ tunnelLive.binary_present ? $t('cloudflared ready') : $t('cloudflared missing') }}
      </span>
    </div>
    <p class="ui-alert ui-alert-warning">
      {{
        $t(
          'Run a tunnel token on one server only. If another server (say, the one this replaces) still runs it, Cloudflare splits visitors between both and every login ends in "Session expired". Give a new server its own tunnel.',
        )
      }}
    </p>
    <p class="share-meta">{{ tunnelLive.summary || $t('Connection status will appear here.') }}</p>
    <p v-if="tunnelLive.token_saved || tunnelLive.token_present" class="share-meta font-mono">
      {{ $t('Stored at') }} {{ tunnelLive.token_file || '/config/cloudflare/tunnel.token' }}
    </p>
    <form class="form-stack" @submit.prevent="saveCloudflare">
      <div class="ui-switch-row">
        <div class="ui-switch-copy">
          <strong>{{ $t('Enable tunnel') }}</strong>
          <span>{{ $t('Requires cloudflared in the image and a tunnel token.') }}</span>
        </div>
        <button
          type="button"
          class="ui-switch"
          role="switch"
          :aria-checked="form.cloudflare_tunnel_enabled ? 'true' : 'false'"
          @click="form.cloudflare_tunnel_enabled = !form.cloudflare_tunnel_enabled"
        >
          <span class="ui-switch-thumb"></span>
        </button>
      </div>
      <div class="ui-switch-row">
        <div class="ui-switch-copy">
          <strong>{{ $t('Keep cloudflared up to date') }}</strong>
          <span>{{
            $t('Checks once a day at the update time. A new version briefly restarts the tunnel.')
          }}</span>
          <span v-if="tunnelLive.version">{{
            $t('Version {version}', { version: tunnelLive.version })
          }}</span>
        </div>
        <button
          type="button"
          class="ui-switch"
          role="switch"
          :aria-label="$t('Keep cloudflared up to date')"
          :aria-checked="form.cloudflared_auto_update ? 'true' : 'false'"
          @click="form.cloudflared_auto_update = !form.cloudflared_auto_update"
        >
          <span class="ui-switch-thumb"></span>
        </button>
      </div>
      <label class="ui-field">
        {{ $t('Tunnel token') }}
        <span class="ui-field-hint">
          {{
            tunnelLive.token_saved || tunnelLive.token_present
              ? $t(
                  'A token is already saved. Leave blank to keep it, or paste a new eyJ… token to replace it.',
                )
              : $t(
                  'Paste the eyJ… connector token from Cloudflare (base64 credentials, not your API token). Stored on disk and never shown again.',
                )
          }}
        </span>
        <input
          v-model="form.cloudflare_tunnel_token"
          type="password"
          class="ui-input font-mono"
          autocomplete="off"
          :placeholder="
            tunnelLive.token_saved || tunnelLive.token_present
              ? $t('•••• token saved — paste to replace')
              : 'eyJ…'
          "
        />
      </label>
      <label class="ui-field"
        >{{ $t('Trusted reverse-proxy IPs') }}
        <span class="ui-field-hint">
          {{
            $t(
              'Leave empty for LAN-only or Cloudflare Tunnel (tunnel auto-trusts 127.0.0.1). Only list IPs/CIDRs of a reverse proxy you run in front of this app (nginx, Caddy, …). Comma-separated. Do not use Cloudflare edge IPs here.',
            )
          }}
        </span>
        <input
          v-model="form.trusted_proxies"
          class="ui-input font-mono"
          placeholder="172.17.0.1,10.0.0.0/8"
        />
      </label>
      <label class="ui-field"
        >{{ $t('Public app domain (Open UI over tunnel)') }}
        <span class="ui-field-hint">
          {{ $t('DNS zone for Catalog Open UI when you use HTTPS / Cloudflare, e.g.') }}
          <code>example.com</code> {{ $t('or') }} <code>example.co.uk</code> {{ $t('→ links become') }}
          <code>https://sonarr.example.com</code>{{ $t('. Leave empty to derive from the current host (')
          }}<code>media.example.com</code> → <code>example.com</code>, <code>media.example.co.uk</code> →
          <code>example.co.uk</code>{{ $t('). LAN IP access still uses') }} <code>http://nas-ip:port</code>.
        </span>
        <input
          v-model="form.public_app_base_domain"
          class="ui-input font-mono"
          placeholder="example.com"
          autocomplete="off"
        />
      </label>
      <button type="submit" class="ui-btn ui-btn-primary" :disabled="saving">{{ $t('Save') }}</button>
    </form>
  </div>
  <div class="glass-card settings-card">
    <div class="settings-card-head">
      <h3>{{ $t('Public subdomains') }}</h3>
      <p>
        {{ $t('Choose a subdomain per app for Catalog') }} <strong>{{ $t('Open UI') }}</strong>
        {{ $t('and Home widget links (for example') }} <code>tv</code> → <code>https://tv.example.com</code
        >{{ $t('). With a Cloudflare API token,') }} <strong>{{ $t('Publish to Cloudflare') }}</strong>
        {{ $t('creates the published application (hostname →') }} <code>http://127.0.0.1:port</code
        >{{ $t(') and DNS CNAME for you.') }}
      </p>
    </div>
    <div class="setting-status" aria-live="polite">
      <span class="setting-chip" :class="apiTokenConfigured ? 'is-on' : 'is-warn'">
        {{ apiTokenConfigured ? $t('API token saved') : $t('API token needed to publish') }}
      </span>
      <span class="setting-chip" :class="publicTunnelChip.cls">
        {{ $t(publicTunnelChip.label) }}
      </span>
    </div>
    <p v-if="hostnameMeta.tunnel_decode_error" class="share-meta">{{ hostnameMeta.tunnel_decode_error }}</p>
    <p v-else-if="publicTunnelChip.label === 'Cloudflare tunnel needed'" class="share-meta">
      {{ $t('Enable') }} <strong>Cloudflare Tunnel</strong> {{ $t('above and paste the') }} <code>eyJ…</code>
      {{ $t('connector token (not the API token). Publish needs a running tunnel plus an API token.') }}
    </p>
    <form class="form-stack" @submit.prevent="saveHostnames">
      <label class="ui-field">
        {{ $t('Cloudflare API token') }}
        <span class="ui-field-hint">
          {{
            $t(
              'Publish to Cloudflare uses a separate API token. Keep the tunnel connector token in the tunnel settings.',
            )
          }}
          <a
            href="https://developers.cloudflare.com/fundamentals/api/get-started/create-token/"
            target="_blank"
            rel="noopener noreferrer"
            >{{ $t('Cloudflare token setup') }}</a
          >
          <br />
          {{
            $t(
              'Open My Profile → API Tokens or Manage Account → API Tokens. Select Create Token and start from scratch.',
            )
          }}
          <br />
          {{ $t('For your Cloudflare account, add Cloudflare One Connector: cloudflared → Edit.') }}
          <br />
          {{ $t('For the domain you publish, add DNS → Edit and Zone → Read under the Zone policy.') }}
          <br />
          {{
            $t(
              'Select Continue to summary, then Create Token. Paste the new token here to replace a saved token, or leave this field blank to keep it.',
            )
          }}
        </span>
        <input
          v-model="form.cloudflare_api_token"
          type="password"
          class="ui-input font-mono"
          autocomplete="new-password"
          data-1p-ignore
          data-lpignore="true"
          :placeholder="
            apiTokenConfigured ? $t('•••• token saved — paste to replace') : $t('Cloudflare API token')
          "
        />
      </label>
      <div class="hostname-table-wrap">
        <table class="storage-table hostname-table">
          <thead>
            <tr>
              <th>{{ $t('Expose') }}</th>
              <th>{{ $t('App') }}</th>
              <th>{{ $t('Subdomain') }}</th>
              <th>{{ $t('Public URL') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in shownRoutes" :key="row.name">
              <td>
                <button
                  type="button"
                  class="ui-switch"
                  role="switch"
                  :aria-checked="row.enabled ? 'true' : 'false'"
                  :aria-label="$t('Expose {name}', { name: row.display_name })"
                  @click="row.enabled = !row.enabled"
                >
                  <span class="ui-switch-thumb"></span>
                </button>
              </td>
              <td>
                <strong>{{ row.display_name }}</strong>
                <span class="path-line"
                  >{{ row.name }} {{ $t('· port') }} {{ row.port
                  }}{{ row.installed ? '' : $t(' · not installed')
                  }}{{ row.access_gate ? ' · ' + $t('Cloudflare Access') : ' · ' + $t('Own login') }}</span
                >
              </td>
              <td>
                <input
                  v-model="row.subdomain"
                  class="ui-input font-mono"
                  :placeholder="row.default_subdomain"
                  autocomplete="off"
                />
              </td>
              <td class="font-mono hostname-preview">{{ previewHostnameUrl(row) }}</td>
            </tr>
            <tr v-if="!shownRoutes.length">
              <td colspan="4" class="share-idle">
                {{ $t('No apps listed yet — reload Settings or check Catalog.') }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="share-row">
        <button type="submit" class="ui-btn ui-btn-primary" :disabled="saving || hostnameBusy">
          {{ $t('Save subdomains') }}
        </button>
        <button
          type="button"
          class="ui-btn ui-btn-primary"
          :disabled="saving || hostnameBusy || (!apiTokenConfigured && !form.cloudflare_api_token)"
          @click="publishHostnames"
        >
          {{ $t('Publish to Cloudflare') }}
        </button>
        <button
          v-if="apiTokenConfigured"
          type="button"
          class="ui-btn ui-btn-ghost"
          :disabled="saving || hostnameBusy"
          @click="clearCloudflareApiToken"
        >
          {{ $t('Clear API token') }}
        </button>
      </div>
      <label class="ui-field">
        {{ $t('Cloudflare Access emails') }}
        <span class="ui-field-hint">
          {{
            $t(
              'Add Cloudflare Access puts a login gate on the exposed *Arr apps, download clients, Seerr, and NeutArr, using a login method you already created in Zero Trust. Jellyfin, Plex, and this dashboard keep their own login. List the email addresses that may enter, separated by commas or new lines. Leave this empty only when the only login method is Cloudflare with Restrict to account members.',
            )
          }}
          <span v-if="accessIdps.length">
            {{ $t('Login methods found:') }}
            {{ accessIdps.map((row) => row.name || row.type).join(', ') }}.
          </span>
          <span v-else-if="accessIdpError">{{ accessIdpError }}</span>
        </span>
        <textarea
          v-model="accessEmails"
          class="ui-input font-mono"
          rows="3"
          autocomplete="off"
          placeholder="name@example.com"
        ></textarea>
      </label>
      <div class="share-row">
        <button
          type="button"
          class="ui-btn ui-btn-primary"
          :disabled="saving || hostnameBusy || (!apiTokenConfigured && !form.cloudflare_api_token)"
          @click="addCloudflareAccess"
        >
          {{ $t('Add Cloudflare Access') }}
        </button>
      </div>
      <p class="share-meta">
        {{
          $t(
            'The API token also needs Access: Apps and Policies Write, and Access: Organizations, Identity Providers, and Groups Read. Publish the tunnel before adding Access. AIO does not create the login method itself.',
          )
        }}
      </p>
      <p class="share-meta">
        <strong>{{ $t('Save') }}</strong> {{ $t('updates Catalog Open UI and Home widget links in AIO.') }}
        <strong>{{ $t('Publish to Cloudflare') }}</strong>
        {{
          $t(
            'writes enabled hostnames into your tunnel (published applications) and creates proxied DNS CNAMEs under the public app domain. Changing an exposed app’s listen port updates the tunnel service when an API token is saved. Disabling an app and publishing removes its ingress hostname; the DNS CNAME may remain (tunnel 404). LAN browsing still uses',
          )
        }}
        <code>http://nas-ip:port</code>{{ $t('. For zones like') }} <code>example.co.uk</code
        >{{ $t(', set Public app domain to that full zone. Secure public hostnames with') }}
        <code>deploy/CLOUDFLARE_ACCESS.md</code>.
      </p>
    </form>
  </div>
</template>

<style scoped src="../settingsPanel.css"></style>
<style scoped src="./settingsForms.css"></style>
