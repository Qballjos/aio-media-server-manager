import { resolve } from 'node:path'
import { defineConfig, devices } from '@playwright/test'

// Regenerates docs/screenshots/{light,dark}/*.png from the demo server.
// Kept out of the default config so `npm run test:e2e` never runs it.
const port = process.env.AIO_E2E_PORT || '4173'
export default defineConfig({
  testDir: './e2e',
  testMatch: 'screenshots.capture.js',
  workers: 1,
  retries: 0,
  timeout: 120000,
  reporter: [['list']],
  use: {
    ...devices['Desktop Chrome'],
    baseURL: `http://127.0.0.1:${port}`,
    locale: 'en-US',
    timezoneId: 'Europe/Amsterdam',
    viewport: { width: 1280, height: 720 },
    deviceScaleFactor: 1,
  },
  webServer: {
    command: `${process.env.E2E_PYTHON || resolve('../.venv/bin/python')} ../scripts/e2e_server.py --preview`,
    url: `http://127.0.0.1:${port}/health`,
    env: { AIO_E2E_PORT: port },
    reuseExistingServer: false,
    timeout: 30000,
  },
})
