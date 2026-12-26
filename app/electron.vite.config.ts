import react from '@vitejs/plugin-react'
import { defineConfig } from 'electron-vite'

// Default entries: src/main/index.ts, src/preload/index.ts, src/renderer/index.html.
export default defineConfig({
  main: {},
  preload: {},
  renderer: {
    plugins: [react()],
    // Never inline assets as data: URIs. The renderer CSP (index.html) allows fonts and images from 'self' only, so an
    // inlined font would be blocked; bundled files are served from the app itself.
    build: { assetsInlineLimit: 0 }
  }
})
