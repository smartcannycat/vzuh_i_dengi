import tailwindcss from '@tailwindcss/vite'
import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [vue(), tailwindcss()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': { target: 'http://api:8000', changeOrigin: true },
      '/admin': { target: 'http://api:8000', changeOrigin: true },
      '/static': { target: 'http://api:8000', changeOrigin: true },
    },
  },
})
