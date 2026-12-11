/** Browser push helpers shared by the administrator and media-account notification settings. */
import { isIosDevice, isStandaloneDisplay } from './pwaInstall.js'

export const pushSupported =
  typeof window !== 'undefined' &&
  window.isSecureContext &&
  'serviceWorker' in navigator &&
  'PushManager' in window &&
  'Notification' in window

/** iPhone and iPad only allow push from the dashboard added to the Home Screen. */
export const iosNeedsInstall = isIosDevice() && !isStandaloneDisplay()

export function notificationPermission() {
  return typeof Notification !== 'undefined' ? Notification.permission : 'default'
}

export function keyBytes(base64url) {
  const padded = (base64url + '='.repeat((4 - (base64url.length % 4)) % 4))
    .replace(/-/g, '+')
    .replace(/_/g, '/')
  return Uint8Array.from(atob(padded), (c) => c.charCodeAt(0))
}

function sameBytes(a, b) {
  return a.length === b.length && a.every((value, i) => value === b[i])
}

/** The device id the server derives from a subscription endpoint. */
export async function idFor(endpoint) {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(endpoint))
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0'))
    .join('')
    .slice(0, 12)
}

export function deviceLabel(t) {
  const ua = navigator.userAgent
  const os = /iphone/i.test(ua)
    ? 'iPhone'
    : /ipad/i.test(ua)
      ? 'iPad'
      : /android/i.test(ua)
        ? 'Android'
        : /mac os/i.test(ua)
          ? 'Mac'
          : /windows/i.test(ua)
            ? 'Windows'
            : /linux/i.test(ua)
              ? 'Linux'
              : ''
  const browser = /edg\//i.test(ua)
    ? 'Edge'
    : /firefox\//i.test(ua)
      ? 'Firefox'
      : /chrome\//i.test(ua)
        ? 'Chrome'
        : /safari\//i.test(ua)
          ? 'Safari'
          : ''
  const name = browser && os ? t('{browser} on {os}', { browser, os }) : browser || os || t('Browser')
  return isStandaloneDisplay() ? t('{name} (app)', { name }) : name
}

export async function currentSubscription() {
  if (!pushSupported) return null
  const registration = await navigator.serviceWorker.getRegistration()
  return registration ? registration.pushManager.getSubscription() : null
}

/**
 * Asks for permission and returns a subscription for `publicKey`. Returns null when the
 * user did not allow notifications.
 */
export async function subscribePush(publicKey) {
  if ((await Notification.requestPermission()) !== 'granted') return null
  const registration = await navigator.serviceWorker.ready
  const serverKey = keyBytes(publicKey)
  let sub = await registration.pushManager.getSubscription()
  // A subscription made with another server key cannot receive our pushes.
  const oldKey = sub?.options?.applicationServerKey
  if (sub && !(oldKey && sameBytes(new Uint8Array(oldKey), serverKey))) {
    await sub.unsubscribe()
    sub = null
  }
  return sub || registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: serverKey })
}
