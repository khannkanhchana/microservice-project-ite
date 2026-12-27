import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Same paths as nginx.conf, so the browser only ever talks to one origin.
const target = (url: string) => ({ target: url, changeOrigin: true })

export default defineConfig({
  plugins: [react()],
  server: {
    port: 3000,
    strictPort: true,
    proxy: {
      '/api/v1/products': target('http://localhost:8085'),
      '/api/v1': target('http://localhost:8000'),
      '/iam': { ...target('http://localhost:9000'), rewrite: (path) => path.replace(/^\/iam/, '') },
    },
  },
})
