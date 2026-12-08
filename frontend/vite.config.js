import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// Ensure React loads development build (with React.act) even when OS NODE_ENV=production.
if (process.env.VITEST) {
  process.env.NODE_ENV = 'test'
}

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: process.env.VITEST
    ? { conditions: ['development', 'browser'] }
    : undefined,
  server: {
    port: 5173,
    strictPort: true, // backend CORS allow-list expects http://localhost:5173
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: './src/test/setup.js',
    include: ['src/{components,pages,services}/**/*.test.{js,jsx}'],
    testTimeout: 15000,
    env: {
      NODE_ENV: 'test',
    },
  },
})
