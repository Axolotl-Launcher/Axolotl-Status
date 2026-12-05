import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const backend = process.env.AXOLOTL_API ?? 'http://127.0.0.1:8000'

// The dev server proxies the API so the SPA is same-origin with Django:
// session cookies and CSRF work without any CORS configuration.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': { target: backend, changeOrigin: false },
    },
  },
})
