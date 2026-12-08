import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// Component tests only. The production build keeps using electron.vite.config.ts; this file is read by `npm test`.
export default defineConfig({
  plugins: [react()],
  test: {
    environment: 'jsdom',
    setupFiles: './src/renderer/src/test/setup.ts',
    include: ['src/**/*.test.{ts,tsx}'],
    css: false
  }
})
