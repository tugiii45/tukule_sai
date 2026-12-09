import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// The dev server forwards /api to Django, so the browser only ever talks to one
// origin. `host: true` lets phones on the same Wi-Fi open the site, and
// `changeOrigin` makes Django see "localhost" as the host, so it accepts those requests.
export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    proxy: {
      '/api': { target: 'http://localhost:8000', changeOrigin: true },
    },
  },
})
