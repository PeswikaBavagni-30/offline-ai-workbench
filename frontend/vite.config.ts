import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  return {
    plugins: [react()],
    server: {
      // Same-origin API in development: /api/* is forwarded to the backend, so the
      // HttpOnly session cookie works exactly like behind Caddy in production.
      proxy: {
        '/api': {
          target: env.VITE_PROXY_TARGET || 'http://127.0.0.1:8000',
          changeOrigin: true,
          rewrite: (path) => path.replace(/^\/api/, ''),
        },
      },
    },
    build: {
      // The Monaco editor is bundled on purpose (instead of loaded from a CDN)
      // so the workbench keeps working without an internet connection.
      chunkSizeWarningLimit: 3500,
    },
  }
})
