import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath, URL } from 'node:url'

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  build: {
    // 主包过大会拖慢首屏：把稳定的三方依赖拆成独立 chunk，
    // 业务代码改动时这些 chunk 命中浏览器缓存不失效。
    chunkSizeWarningLimit: 600,
    rollupOptions: {
      output: {
        manualChunks: {
          vue: ['vue', 'vue-router', 'pinia'],
          'element-plus': ['element-plus', '@element-plus/icons-vue'],
          axios: ['axios'],
        },
      },
    },
  },
  server: {
    port: 5173,
    // host: true 绑定 0.0.0.0（IPv4）：Node 17+ 默认只绑 [::1]（IPv6），
    // 导致后端生成的邀请链接用 127.0.0.1:5173 时 ERR_CONNECTION_REFUSED
    host: true,
    // 开发环境直连本机后端（后端在 8011，前端 baseURL 用相对路径 /api/v1 走代理，
    // 这样不需要在前端写死后端地址，也避开浏览器 CORS 预检）
    // 注：8010 已被另一个项目的 mock ERP 服务占用，故本平台改用 8011
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8011',
        changeOrigin: true,
      },
    },
  },
})
