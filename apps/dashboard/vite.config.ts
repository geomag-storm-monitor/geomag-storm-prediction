import react from '@vitejs/plugin-react'
import { fileURLToPath } from 'node:url'
import { defineConfig, searchForWorkspaceRoot } from 'vite'

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: { '/api': 'http://127.0.0.1:8000' },
    fs: {
      allow: [searchForWorkspaceRoot('.'), fileURLToPath(new URL('../../packages/contracts/examples/api', import.meta.url))],
    },
  },
})
