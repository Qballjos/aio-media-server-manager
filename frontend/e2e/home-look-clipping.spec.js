import { test, expect } from '@playwright/test'
import { WIDGETS } from '../src/homeGrid.js'

// Every Home media look, at its minimum, default and maximum size: no artwork may be cut off vertically.
// Runs on the desktop WebKit project only (the grid is 12 columns there).
test.use({ serviceWorkers: 'block', reducedMotion: 'reduce', viewport: { width: 1440, height: 900 } })

const LOOKS = [
  'newCarousel', 'newBillboard', 'newPosters', 'newBanners', 'newSpotlight',
  'trendTop', 'trendTopTv', 'trendMosaic', 'trendSpotlight',
  'calWeek', 'calNext', 'reqTiles',
]
const SIZE_NAMES = ['min', 'default', 'max']
// Tiles whose picture and title are both checked in the rendered DOM.
const TILES = {
  calWeek: { selector: '.hl-day-item', img: true },
  trendMosaic: { selector: '.hm-mtile', img: true },
  newCarousel: { selector: '.hm-cv', img: true },
  trendTop: { selector: '.hm-tp', img: true },
  trendTopTv: { selector: '.hm-tp', img: true },
}

// Upcoming releases and requests for the arr-fed looks. Dates are relative to now, so the week strip has items.
const DAY = 86400000
const upcoming = Array.from({ length: 7 }, (_, index) => {
  const n = index + 1
  return {
    name: `Soon ${n}`,
    date: new Date(Date.now() + (index % 5 + 1) * DAY + 18 * 3600000).toISOString(),
    poster: `/poster-fixture/${n}.svg`,
    image: `/poster-fixture/${n}-wide.svg`,
    season: 1,
    episode: n,
    kind: 'episode',
    open_url: '',
    open_app: 'sonarr',
    state: 'upcoming',
  }
})
const requests = Array.from({ length: 6 }, (_, index) => {
  const n = index + 1
  return {
    id: `ask-${n}`,
    name: `Asked ${n}`,
    state: 'asked',
    state_label: 'Waiting for approval',
    asked_by: 'member',
    poster: `/poster-fixture/${n}.svg`,
    progress: null,
    open_url: '',
    open_app: 'seerr',
  }
})

const svg = (w, h) =>
  `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}"><rect width="${w}" height="${h}" fill="#345"/></svg>`

const rows = (count) =>
  Array.from({ length: count }, (_, index) => {
    const n = index + 1
    return {
      title: `Title ${n}`,
      detail: `Detail ${n}`,
      mediaType: 'movie',
      mediaId: n,
      status: 'unknown',
      url: '',
      source: 'jellyfin',
      when: new Date().toISOString(),
      poster: `/poster-fixture/${n}.svg`,
      backdrop: `/poster-fixture/${n}-wide.svg`,
      banner: `/poster-fixture/${n}-wide.svg`,
      hero: `/poster-fixture/${n}-wide.svg`,
    }
  })

test.beforeEach(async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'desktop-webkit', 'desktop grid only')
  await page.route('**/poster-fixture/**', async (route) => {
    const wide = route.request().url().includes('-wide')
    await route.fulfill({ contentType: 'image/svg+xml', body: wide ? svg(320, 180) : svg(200, 300) })
  })
  const apps = [
    { name: 'jellyfin', display_name: 'Jellyfin', state: 'running', installed: true, daemon: true, port: 8096 },
    { name: 'seerr', display_name: 'Seerr', state: 'running', installed: true, daemon: true, port: 5055 },
    { name: 'sonarr', display_name: 'Sonarr', state: 'running', installed: true, daemon: true, port: 8989 },
  ]
  const data = rows(14)
  await page.route('**/api/**', async (route) => {
    const path = new URL(route.request().url()).pathname
    let json = {}
    if (['/api/auth/status', '/api/auth/visuals', '/api/auth/me'].includes(path)) {
      json = { authenticated: true, setup_required: false, username: 'fixture', locale: 'en', theme: 'dark', wallpaper: 'aurora' }
    } else if (path === '/api/wizard/status') json = { completed: true }
    else if (path === '/api/catalog' || path === '/api/applications') json = { applications: apps }
    else if (path === '/api/homepage') {
      json = { apps, recent: data, requests: [], trending: data, downloads: [], widgets: [], waiting: [], seerr: { available: true }, calendar: [] }
    } else if (path === '/api/homepage/trending/top') json = { movie: data, tv: data }
    else if (path === '/api/homepage/trending' || path === '/api/homepage/recent') json = { items: data }
    else if (path === '/api/homepage/downloads') json = { downloads: [] }
    else if (path === '/api/homepage/arrs') json = { new: [], soon: upcoming, asks: requests, waiting: 0, links: {}, queue: [], counts: {}, agenda: [] }
    else if (path === '/api/homepage/holyarrs') json = { new: [], soon: [], asks: [], waiting: 0 }
    await route.fulfill({ json })
  })
})

for (const id of LOOKS) {
  const spec = WIDGETS[id]
  const sizes = { min: spec.min, default: spec.size.desktop, max: spec.max }
  for (const sizeName of SIZE_NAMES) {
    const [w, h] = sizes[sizeName]
    test(`${id} at ${sizeName} size (${w}x${h}) shows its artwork in full height`, async ({ page }) => {
      // Only this widget on the desktop grid, at the size under test. Saved sizes are clamped to min and max on load.
      await page.addInitScript(
        ([layout]) => window.localStorage.setItem('amm-home-grid', JSON.stringify({ desktop: layout })),
        [[{ id, x: 0, y: 0, w, h }]],
      )
      await page.goto('/#/home')
      const card = page.locator(`[data-widget="${id}"] [data-look]`)
      await expect(card).toBeVisible()
      await expect.poll(() => card.locator('img').count()).toBeGreaterThan(0)
      await expect
        .poll(() => card.locator('img').first().evaluate((img) => img.complete && img.naturalWidth > 0))
        .toBe(true)
      await card.evaluate((root) => root.scrollIntoView({ block: 'start' }))
      // The mosaic draws two columns until it has measured its box.
      if (id === 'trendMosaic') {
        await expect
          .poll(() => card.evaluate((root) => {
            const wanted = Math.max(2, Math.round(root.querySelector('.hm-body').clientWidth / 120))
            return root.querySelectorAll('.hm-mcol').length - wanted
          }))
          .toBe(0)
      }

      const problems = await card.evaluate((root) => {
        const found = []
        // The mosaic is a wall with ragged columns: when it scrolls, tiles cross its bottom edge by design.
        const wall = root.querySelector('.hm-mosaic')
        const scrolls = !!wall && wall.scrollHeight > wall.clientHeight + 1
        for (const img of root.querySelectorAll('img')) {
          const r = img.getBoundingClientRect()
          if (r.width < 1 || r.height < 1) continue
          // 1. Vertical cut: the artwork is partly visible only because an ancestor clips it (a card, a scroll area or
          // a tile). Rows that sit wholly below a scroll area are content, and rails may run off the right edge.
          let top = r.top
          let bottom = r.bottom
          let node = img.parentElement
          while (node && node !== root.parentElement) {
            const style = getComputedStyle(node)
            if (['hidden', 'clip', 'auto', 'scroll'].includes(style.overflowY)) {
              const box = node.getBoundingClientRect()
              top = Math.max(top, box.top)
              bottom = Math.min(bottom, box.bottom)
            }
            node = node.parentElement
          }
          const belowFold = scrolls && bottom >= wall.getBoundingClientRect().bottom - 1
          if (bottom - top > 1 && (top > r.top + 1 || (bottom < r.bottom - 1 && !belowFold))) {
            found.push(`${img.getAttribute('src')} cut vertically (${Math.round(top)}-${Math.round(bottom)} of ${Math.round(r.top)}-${Math.round(r.bottom)})`)
          }
          // 2. object-fit: cover crops the artwork itself when its box is not the artwork's shape.
          const fit = getComputedStyle(img).objectFit
          if (fit === 'cover' && img.naturalWidth && img.naturalHeight) {
            const scale = Math.max(r.width / img.naturalWidth, r.height / img.naturalHeight)
            if (img.naturalHeight * scale > r.height + 1) {
              found.push(`${img.getAttribute('src')} cropped vertically by object-fit: cover`)
            }
          }
        }
        return found
      })
      expect(problems).toEqual([])
      // The week strip keys each day by its local date, year-month-day with a 1-based, zero-padded month.
      if (id === 'calWeek') {
        const days = await card.evaluate((root) => Array.from(root.querySelectorAll('[data-day]'), (el) => el.dataset.day))
        const today = new Date()
        const expected = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`
        expect(days[0]).toBe(expected)
        for (const day of days) expect(day).toMatch(/^\d{4}-\d{2}-\d{2}$/)
      }
      // Tiles that are art only would be unidentifiable: each tile shows a loaded picture and a visible title.
      const tileSel = TILES[id]
      if (tileSel) {
        const tiles = await card.evaluate(
          (root, sel) =>
            Array.from(root.querySelectorAll(sel)).map((tile) => {
              const img = tile.querySelector('img')
              const box = tile.getBoundingClientRect()
              const area = root.getBoundingClientRect()
              // Lazy pictures load when a tile scrolls into view; only the visible ones are checked for a loaded picture.
              const inView = box.right > area.left && box.left < area.right && box.bottom > area.top && box.top < area.bottom
              return {
                title: tile.querySelector('.hl-day-title, .hm-tt strong')?.textContent.trim() || '',
                src: !!img?.getAttribute('src'),
                inView,
                img: !!img && img.naturalWidth > 0,
              }
            }),
          tileSel.selector,
        )
        expect(tiles.length).toBeGreaterThan(0)
        for (const tile of tiles) {
          expect(tile.title, 'tile title').not.toBe('')
          expect(tile.src, `tile "${tile.title}" picture source`).toBe(true)
          if (tileSel.img && tile.inView) expect(tile.img, `tile "${tile.title}" picture`).toBe(true)
        }
      }
      expect(await card.evaluate((root) => root.scrollTop)).toBe(0)
    })
  }
}
