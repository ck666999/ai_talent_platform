import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath, URL } from 'node:url'

// 后端端口可能被同机的其他项目占用，允许用 frontend/.env.local 的 VITE_API_TARGET 覆盖；
// 默认仍是 8012，其他人/其他环境无需任何改动。
const env = loadEnv(process.env.NODE_ENV || 'development', process.cwd(), '')
const apiTarget = env.VITE_API_TARGET || 'http://127.0.0.1:8012'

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
    // 开发环境直连本机后端（后端在 8012，前端 baseURL 用相对路径 /api/v1 走代理，
    // 这样不需要在前端写死后端地址，也避开浏览器 CORS 预检）
    // 注：8010 是 mock ERP、8011 及 8012 都可能被另一个 Replenishment Agent 项目占用，
    // 端口冲突时在 frontend/.env.local 写 VITE_API_TARGET=http://127.0.0.1:<端口> 即可切换（默认 8012）
    proxy: {
      '/api': {
        target: apiTarget,
        changeOrigin: true,
      },
    },
  },
})
