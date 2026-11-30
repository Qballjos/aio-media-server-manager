// Regenerates the reference screenshots in docs/screenshots/{light,dark}.
// Run with `npm run screenshots`; uses only the demo account seeded by
// `scripts/e2e_server.py --preview`.
import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { test, expect } from '@playwright/test'

const here = dirname(fileURLToPath(import.meta.url))
const outRoot = resolve(here, '../../docs/screenshots')
const serverSource = readFileSync(resolve(here, '../../scripts/e2e_server.py'), 'utf8')
const demo = serverSource.match(/create_admin\(\s*"([^"]+)",\s*"([^"]+)"/)
if (!demo) throw new Error('Demo credentials not found in scripts/e2e_server.py')
const [, username, password] = demo

const SETTINGS = {
  settings: 'account',
  'settings-about': 'about',
  'settings-backups': 'backups',
  'settings-diagnostics': 'diagnostics',
  'settings-homepage': 'homepage',
  'settings-integrations': 'integrations',
  'settings-network': 'vpn',
  'settings-notifications': 'notifications',
  'settings-remote': 'remote',
  'settings-system': 'system',
  'settings-updates': 'updates',
  'settings-usenet': 'usenet',
  'settings-visuals': 'visuals',
}

async function settle(page) {
  await page.waitForLoadState('networkidle').catch(() => {})
  await page.evaluate(() => document.fonts.ready)
  await page.waitForTimeout(800)
}

async function shot(page, theme, name, options = {}) {
  await settle(page)
  await page.screenshot({ path: resolve(outRoot, theme, `${name}.png`), animations: 'disabled', caret: 'hide', ...options })
}

for (const theme of ['light', 'dark']) {
  test(`capture ${theme} screenshots`, async ({ browser }) => {
    const context = await browser.newContext({ colorScheme: theme, viewport: { width: 1024, height: 928 } })
    const page = await context.newPage()

    // The sign-in page follows the OS theme.
    await page.goto('/')
    await expect(page.getByRole('button', { name: 'Sign in', exact: true })).toBeVisible({ timeout: 30000 })
    await shot(page, theme, 'login')

    await page.getByLabel('Username', { exact: true }).fill(username)
    await page.getByLabel('Password', { exact: true }).fill(password)
    await page.getByRole('button', { name: 'Sign in', exact: true }).click()
    await expect(page.getByRole('link', { name: 'Settings', exact: true })).toBeVisible({ timeout: 30000 })

    // After sign-in the profile theme wins, so store the wanted theme there.
    const status = await page.evaluate(async (wanted) => {
      const cookie = document.cookie.split(';').map(p => p.trim()).find(p => p.startsWith('amm_csrf='))
      const csrf = cookie ? decodeURIComponent(cookie.slice(9)) : (sessionStorage.getItem('amm_csrf') || '')
      localStorage.setItem('amm-theme', wanted)
      const res = await fetch('/api/auth/visuals', {
        method: 'PATCH',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf, Authorization: `Bearer ${localStorage.getItem('amm_token') || ''}` },
        body: JSON.stringify({ theme: wanted }),
      })
      return res.status
    }, theme)
    expect(status).toBe(200)

    await page.setViewportSize({ width: 1280, height: 720 })
    await page.goto('/#/home')
    await page.reload()
    await expect(page.locator('html')).toHaveAttribute('data-theme', theme)
    await expect(page.getByRole('searchbox').first()).toBeVisible({ timeout: 30000 })
    // Grow the viewport to the page height instead of fullPage, so the fixed
    // wallpaper and dock render as on a tall screen and lazy posters load.
    await settle(page)
    const height = await page.evaluate(() => document.documentElement.scrollHeight)
    await page.setViewportSize({ width: 1280, height })
    await settle(page)
    const fullHeight = await page.evaluate(() => document.documentElement.scrollHeight)
    await page.setViewportSize({ width: 1280, height: fullHeight })
    await shot(page, theme, 'home')
    await shot(page, theme, 'dashboard')
    await page.setViewportSize({ width: 1280, height: 720 })

    await page.goto('/#/catalog')
    const qbit = page.getByRole('button', { name: 'Settings for qBittorrent', exact: true })
    await expect(qbit).toBeVisible({ timeout: 30000 })
    await shot(page, theme, 'catalog')
    await qbit.click()
    await expect(page.getByRole('heading', { name: /Settings for qBittorrent/ })).toBeVisible()
    await shot(page, theme, 'catalog-settings')
    await page.keyboard.press('Escape')

    for (const [name, section] of Object.entries(SETTINGS)) {
      await page.goto(`/#/settings/${section}`)
      await expect(page).toHaveURL(new RegExp(`#/settings/${section}$`))
      await shot(page, theme, name)
    }
    await context.close()
  })
}
