import { fileURLToPath, URL } from 'node:url'

import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url))
    }
  },
  server: {
    port: 5173,
    proxy: {
      // 后端统一前缀，代理到本地 8000 端口
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true
      },
      // FastAPI 交互式文档（Swagger UI 自身会请求 /openapi.json）
      '/docs': {
        target: 'http://localhost:8000',
        changeOrigin: true
      },
      '/openapi.json': {
        target: 'http://localhost:8000',
        changeOrigin: true
      }
    }
  }
})
