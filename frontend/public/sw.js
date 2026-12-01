/* Pass-through worker so Chromium can offer Install app, plus Web Push. API traffic is never cached. */
self.addEventListener('install', () => {
  self.skipWaiting()
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    (async () => {
      const keys = await caches.keys()
      await Promise.all(keys.map((key) => caches.delete(key)))
      await self.clients.claim()
    })()
  )
})

self.addEventListener('fetch', (event) => {
  event.respondWith(fetch(event.request))
})

// Web Push (admin alerts and members' own). The payload is JSON: { title, body, level?, tag, url? }.
self.addEventListener('push', (event) => {
  let data = {}
  try {
    data = event.data ? event.data.json() : {}
  } catch (_) {
    data = { body: event.data ? event.data.text() : '' }
  }
  event.waitUntil(
    self.registration.showNotification(data.title || 'AIO Media Server Manager', {
      body: data.body || '',
      icon: '/pwa-192.png',
      badge: '/pwa-192.png',
      tag: data.tag || undefined,
      data: { url: sameOrigin(data.url) },
    })
  )
})

// Only links into this app are followed; anything else opens the app itself.
function sameOrigin(url) {
  try {
    const target = new URL(url || '', self.registration.scope)
    if (target.origin === self.location.origin) return target.href
  } catch (_) {
    /* fall through */
  }
  return self.registration.scope
}

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const target = sameOrigin(event.notification.data?.url)
  event.waitUntil(
    (async () => {
      const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
      const open = windows.find((client) => client.url.startsWith(self.registration.scope))
      if (open) {
        try {
          if (open.url !== target && 'navigate' in open) await open.navigate(target)
        } catch (_) {
          /* uncontrolled windows cannot be navigated; focusing is enough */
        }
        return open.focus()
      }
      return self.clients.openWindow(target)
    })()
  )
})
