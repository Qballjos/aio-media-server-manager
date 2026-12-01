import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vite'
import locales from './vite-plugin-locales.js'

const apiTarget = process.env.VITE_API_TARGET || 'http://127.0.0.1:8080'

// https://vite.dev/config/
export default defineConfig({
  plugins: [vue(), locales()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: apiTarget,
        changeOrigin: true,
      },
      '/health': {
        target: apiTarget,
        changeOrigin: true,
      },
    },
  },
})
