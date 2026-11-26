<template>
  <div class="login-page">
    <div class="login-left">
      <!-- 纯装饰层：弥散光晕 + 细网格纹理（aria-hidden，无事件、无 Props） -->
      <div class="bg-orbs" aria-hidden="true">
        <span class="orb orb-1"></span>
        <span class="orb orb-2"></span>
        <span class="orb orb-3"></span>
      </div>
      <div class="bg-grid" aria-hidden="true"></div>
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
      <!-- 纯装饰：表单卡片背后的柔和光晕 -->
      <div class="form-glow" aria-hidden="true"></div>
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
/* ============================================================
   登录页视觉重构 v3 —— 纯样式，不触碰任何表单逻辑/ID/事件
   趋势：左侧弥散光影品牌叙事 + 右侧悬浮玻璃表单卡片
   ============================================================ */
.login-page {
  display: flex;
  height: 100vh;
  min-height: 560px;
  background: var(--surface-canvas);
  position: relative;
  overflow: hidden;
}

/* ---------- 左侧品牌区：渐变 + 弥散光晕 + 细网格 ---------- */
.login-left {
  flex: 1.08;
  position: relative;
  isolation: isolate; /* 让内部光晕的 z-index 不越出本层 */
  overflow: hidden;
  background: var(--grad-brand);
  color: #fff;
  display: flex;
  align-items: center;
  padding: 0 clamp(40px, 6vw, 88px);
}
/* 弥散光球：三团不同色相的柔和光晕，营造纵深呼吸感 */
.bg-orbs {
  position: absolute;
  inset: 0;
  z-index: -1;
  overflow: hidden;
}
.orb {
  position: absolute;
  border-radius: 50%;
  filter: blur(48px);
  opacity: 0.72;
  will-change: transform;
}
.orb-1 {
  width: 440px;
  height: 440px;
  left: -120px;
  top: -140px;
  background: var(--glow-cyan);
}
.orb-2 {
  width: 520px;
  height: 520px;
  right: -160px;
  bottom: -200px;
  background: var(--glow-indigo);
}
.orb-3 {
  width: 300px;
  height: 300px;
  left: 30%;
  bottom: -100px;
  background: var(--glow-blue);
  opacity: 0.4;
}
/* 细网格纹理：极低透明度，给纯色渐变一点质感，不干扰文字 */
.bg-grid {
  position: absolute;
  inset: 0;
  z-index: -1;
  opacity: 0.1;
  background-image: linear-gradient(rgba(255, 255, 255, 0.5) 1px, transparent 1px),
    linear-gradient(90deg, rgba(255, 255, 255, 0.5) 1px, transparent 1px);
  background-size: 56px 56px;
  -webkit-mask-image: radial-gradient(ellipse at 30% 40%, #000 0%, transparent 75%);
  mask-image: radial-gradient(ellipse at 30% 40%, #000 0%, transparent 75%);
}
.left-inner {
  position: relative;
  z-index: 1;
  max-width: 440px;
}
/* 品牌锚点：毛玻璃质感 */
.brand-mark {
  width: 52px;
  height: 52px;
  border-radius: 15px;
  background: rgba(255, 255, 255, 0.16);
  border: 1px solid rgba(255, 255, 255, 0.34);
  backdrop-filter: blur(var(--blur-sm));
  -webkit-backdrop-filter: blur(var(--blur-sm));
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 700;
  font-size: 18px;
  letter-spacing: 0.5px;
  margin-bottom: 30px;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.14);
}
.login-left h1 {
  font-size: clamp(28px, 3vw, 38px);
  margin: 0 0 14px;
  letter-spacing: 0.5px;
  font-weight: 700;
  line-height: var(--lh-tight);
}
.lead {
  margin: 0 0 40px;
  font-size: 15px;
  line-height: var(--lh-loose);
  color: rgba(255, 255, 255, 0.82);
}
.points {
  list-style: none;
  padding: 0;
  margin: 0;
}
/* 卖点条目：半透明玻璃条 + 悬停轻推，微交互纯 CSS */
.points li {
  display: flex;
  gap: 14px;
  align-items: center;
  padding: 12px 14px;
  margin-bottom: 6px;
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.06);
  border: 1px solid rgba(255, 255, 255, 0.1);
  backdrop-filter: blur(4px);
  -webkit-backdrop-filter: blur(4px);
  font-size: 14px;
  color: rgba(255, 255, 255, 0.94);
  transition: background-color var(--dur-base) var(--ease-out),
    transform var(--dur-base) var(--ease-out);
}
.points li:hover {
  background: rgba(255, 255, 255, 0.13);
  transform: translateX(4px);
}
.points span {
  flex: 0 0 auto;
  font-size: 12px;
  font-weight: 600;
  color: rgba(255, 255, 255, 0.6);
  font-variant-numeric: tabular-nums;
  letter-spacing: 0.04em;
}

/* ---------- 右侧：悬浮表单卡片 ---------- */
.login-right {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  position: relative;
  isolation: isolate;
}
/* 卡片背后的柔光，让白卡从画布上"浮"起来 */
.form-glow {
  position: absolute;
  width: 460px;
  height: 460px;
  border-radius: 50%;
  background: var(--glow-blue);
  filter: blur(80px);
  opacity: 0.16;
  z-index: -1;
  pointer-events: none;
}
.form-card {
  width: min(400px, 100%);
  position: relative;
  background: var(--surface-raised);
  border: 1px solid var(--border-base);
  border-radius: 18px;
  padding: 40px 36px 32px;
  box-shadow: var(--shadow-float);
  animation: card-in 0.5s var(--ease-out) both;
}
/* 顶部渐变细线：品牌色在白卡上的一处呼应 */
.form-card::before {
  content: '';
  position: absolute;
  top: 0;
  left: 28px;
  right: 28px;
  height: 3px;
  border-radius: 0 0 3px 3px;
  background: var(--grad-brand);
}
@keyframes card-in {
  from {
    opacity: 0;
    transform: translateY(12px) scale(0.985);
  }
  to {
    opacity: 1;
    transform: none;
  }
}
.form-card h2 {
  margin: 0 0 6px;
  font-size: 26px;
  font-weight: 700;
  letter-spacing: var(--tracking-tight);
  color: var(--text-primary);
}
.sub {
  margin: 0 0 28px;
  font-size: 13px;
  color: var(--text-tertiary);
}
.el-form-item {
  margin-bottom: 18px;
}
/* 登录输入框：加大圆角与内边距，focus 光晕由全局令牌统一提供 */
.form-card :deep(.el-input__wrapper) {
  border-radius: 10px;
  padding: 2px 12px;
  box-shadow: 0 0 0 1px var(--border-base) inset;
}
.form-card :deep(.el-input__wrapper.is-focus) {
  box-shadow: var(--ring-focus-strong) inset !important;
}
.submit {
  width: 100%;
  margin-top: 8px;
  height: 46px;
  border-radius: 10px;
  font-size: 15px;
  font-weight: 600;
  letter-spacing: 0.04em;
  border: none;
  background: var(--grad-brand);
  box-shadow: 0 6px 16px rgba(37, 99, 235, 0.26);
}
.submit:not(.is-disabled):hover {
  box-shadow: 0 10px 26px rgba(37, 99, 235, 0.36);
  transform: translateY(-1px);
}

.demo {
  margin-top: 28px;
  padding-top: 20px;
  border-top: 1px dashed var(--border-base);
}
.demo-title {
  font-size: 12px;
  color: var(--text-tertiary);
  margin-bottom: 12px;
}
.demo-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.chip {
  padding: 6px 13px;
  border: 1px solid var(--border-base);
  border-radius: 999px;
  font-size: 12px;
  color: var(--text-secondary);
  cursor: pointer;
  background: var(--surface-sunken);
  user-select: none;
  transition: all var(--dur-base) var(--ease-out);
}
.chip:hover {
  border-color: var(--color-primary-border);
  color: var(--color-primary);
  transform: translateY(-1px);
  box-shadow: var(--shadow-soft);
}
.chip.active {
  background: var(--grad-brand-soft);
  border-color: var(--color-primary-border);
  color: var(--color-primary);
  font-weight: 600;
  box-shadow: var(--ring-focus);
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
  .form-card {
    padding: 32px 22px 26px;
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
