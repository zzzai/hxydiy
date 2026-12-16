import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import path from 'node:path'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  base: '/admin/manager-v9/',
  build: {
    outDir: '../admin-react/public/manager-v9',
    emptyOutDir: true,
  },
  server: {
    host: '127.0.0.1',
    port: 4176,
    proxy: {
      '/api': {
        target: 'https://diy.hexiaoyue.com',
        changeOrigin: true,
      },
    },
  },
  resolve: {
    alias: {
      '@': path.resolve(import.meta.dirname, './src'),
    },
  },
})
