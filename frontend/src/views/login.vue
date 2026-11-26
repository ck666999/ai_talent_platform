<template>
  <div class="login-page">
    <div class="login-left">
      <div class="left-inner">
        <div class="brand-mark">AI</div>
        <h1>数字化人才平台</h1>
        <p class="lead">档案 · 测评 · 匹配 · 工作台，一条链路走完</p>
        <ul class="points">
          <li><span>01</span> 档案导入与解析，低置信字段逐项确认</li>
          <li><span>02</span> 智能测评出能力分，人工复核后才生效</li>
          <li><span>03</span> 三段式岗位匹配，分数可拆解可复核</li>
          <li><span>04</span> 找工作台一屏收口，待办不再跑六个地方</li>
        </ul>
      </div>
    </div>

    <div class="login-right">
      <div class="form-card">
        <h2>登录</h2>
        <p class="sub">使用企业账号登录，权限随角色下发</p>

        <el-form :model="form" @submit.prevent>
          <el-form-item>
            <el-input v-model="form.username" size="large" placeholder="账号" autocomplete="username">
              <template #prefix><el-icon><User /></el-icon></template>
            </el-input>
          </el-form-item>
          <el-form-item>
            <el-input
              v-model="form.password"
              size="large"
              type="password"
              placeholder="密码"
              show-password
              autocomplete="current-password"
              @keyup.enter="submit"
            >
              <template #prefix><el-icon><Lock /></el-icon></template>
            </el-input>
          </el-form-item>
          <el-button type="primary" size="large" class="submit" :loading="loading" @click="submit">
            登录
          </el-button>
        </el-form>

        <!-- 演示账号入口：仅开发/演示环境显示；生产构建自动隐藏，避免暴露演示凭据 -->
        <div v-if="showDemoAccounts" class="demo">
          <div class="demo-title">演示账号（密码均为 {{ demoPassword }}）</div>
          <div class="demo-chips">
            <div
              v-for="a in accounts"
              :key="a.username"
              class="chip"
              :class="{ active: form.username === a.username }"
              @click="pick(a.username)"
            >
              {{ a.label }}
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useUserStore } from '@/stores/user'

const userStore = useUserStore()
const router = useRouter()
const route = useRoute()

// 演示凭据集中在此，便于部署时替换；后端 seed 口令与回归脚本仍用 demo1234
const demoPassword = 'demo1234'
/**
 * 演示账号入口可见性：
 * - 开发/演示构建：默认显示（现有行为不变）
 * - 生产构建（import.meta.env.PROD）：默认隐藏；如需在演示环境保留，显式配置 VITE_SHOW_DEMO_ACCOUNTS=true
 */
const showDemoAccounts = import.meta.env.PROD
  ? import.meta.env.VITE_SHOW_DEMO_ACCOUNTS === 'true'
  : import.meta.env.VITE_SHOW_DEMO_ACCOUNTS !== 'false'

const form = reactive({ username: 'hrlead', password: demoPassword })
const loading = ref(false)

const accounts = [
  { username: 'hrlead', label: 'HR 负责人' },
  { username: 'zhangsan', label: 'HR 专员' },
  { username: 'lihua', label: '业务负责人' },
  { username: 'chenchen', label: '员工' },
  { username: 'admin', label: '系统管理员' },
]

function pick(username: string) {
  form.username = username
  form.password = demoPassword
}

async function submit() {
  if (!form.username || !form.password) {
    ElMessage.warning('请输入账号与密码')
    return
  }
  loading.value = true
  const ok = await userStore.login(form.username, form.password)
  loading.value = false
  if (ok) {
    const redirect = (route.query.redirect as string) || '/dashboard'
    router.replace(redirect)
  }
}
</script>

<style scoped>
.login-page {
  display: flex;
  height: 100vh;
  background: #fff;
}

/* 左侧品牌区：低色域投影下也要能看清，所以用深蓝底 + 白字，不用浅色渐变 */
.login-left {
  flex: 1.1;
  background: linear-gradient(160deg, #1e3a8a 0%, #2563eb 55%, #1d4ed8 100%);
  color: #fff;
  display: flex;
  align-items: center;
  padding: 0 64px;
}
.left-inner {
  max-width: 440px;
}
.brand-mark {
  width: 44px;
  height: 44px;
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.16);
  border: 1px solid rgba(255, 255, 255, 0.3);
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 700;
  margin-bottom: 28px;
}
.login-left h1 {
  font-size: 30px;
  margin: 0 0 12px;
  letter-spacing: 1px;
}
.lead {
  margin: 0 0 36px;
  font-size: 15px;
  color: rgba(255, 255, 255, 0.82);
}
.points {
  list-style: none;
  padding: 0;
  margin: 0;
}
.points li {
  display: flex;
  gap: 12px;
  align-items: baseline;
  padding: 10px 0;
  border-top: 1px solid rgba(255, 255, 255, 0.16);
  font-size: 14px;
  color: rgba(255, 255, 255, 0.9);
}
.points span {
  font-size: 12px;
  color: rgba(255, 255, 255, 0.55);
  font-variant-numeric: tabular-nums;
}

.login-right {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
}
.form-card {
  width: min(360px, 100%);
}
.form-card h2 {
  margin: 0 0 6px;
  font-size: 22px;
  color: var(--text-primary);
}
.sub {
  margin: 0 0 26px;
  font-size: 13px;
  color: var(--text-tertiary);
}
.el-form-item {
  margin-bottom: 16px;
}
.submit {
  width: 100%;
  margin-top: 4px;
}

.demo {
  margin-top: 26px;
  padding-top: 18px;
  border-top: 1px dashed var(--border-base);
}
.demo-title {
  font-size: 12px;
  color: var(--text-tertiary);
  margin-bottom: 10px;
}
.demo-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.chip {
  padding: 5px 12px;
  border: 1px solid var(--border-base);
  border-radius: 999px;
  font-size: 12px;
  color: var(--text-secondary);
  cursor: pointer;
  transition: all 0.15s;
}
.chip:hover {
  border-color: var(--color-primary-border);
  color: var(--color-primary);
}
.chip.active {
  background: var(--color-primary-light);
  border-color: var(--color-primary-border);
  color: var(--color-primary);
  font-weight: 600;
}

@media (max-width: 900px) {
  .login-left {
    display: none;
  }
}

/* 手机竖屏：卡片贴边留 20px，输入框高度 44px 便于点按 */
@media (max-width: 480px) {
  .login-right {
    padding: 20px 16px;
    align-items: flex-start;
    padding-top: 12vh;
  }
  .form-card h2 {
    font-size: var(--font-xl);
  }
  .sub {
    margin-bottom: 20px;
  }
  .demo {
    margin-top: 20px;
    padding-top: 14px;
  }
  .chip {
    padding: 7px 12px;
  }
}
</style>
