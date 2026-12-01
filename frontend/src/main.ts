/**
 * 前端入口 - Vue 3 + Element Plus + Pinia + Router
 */
import { createApp } from 'vue'
import { createPinia } from 'pinia'
import ElementPlus from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import 'element-plus/dist/index.css'
import * as ElementPlusIconsVue from '@element-plus/icons-vue'
import App from './App.vue'
import router from '@/router'
import '@/styles/index.css'

const app = createApp(App)

// 注册所有 Element Plus 图标（Element Plus 2 已不支持字符串图标名，
// 只能注册成组件用 <el-icon><User /></el-icon>）
for (const [key, component] of Object.entries(ElementPlusIconsVue)) {
  app.component(key, component)
}

app.use(createPinia())
app.use(router)
app.use(ElementPlus, { locale: zhCn })

app.mount('#app')
