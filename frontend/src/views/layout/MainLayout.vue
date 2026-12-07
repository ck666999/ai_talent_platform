<template>
  <div class="layout" :class="{ 'is-collapsed': collapsed && !isMobile }">
    <!-- 顶栏 -->
    <header class="topbar">
      <!-- 导航开关：桌面折叠 / 移动抽屉，同一个按钮两种语义 -->
      <el-tooltip
        :content="isMobile ? '菜单' : collapsed ? '展开侧栏' : '收起侧栏'"
        placement="bottom"
      >
        <button class="nav-toggle" type="button" :aria-label="isMobile ? '打开菜单' : '收起侧栏'" @click="toggleNav">
          <el-icon :size="18">
            <Expand v-if="collapsed && !isMobile" />
            <Fold v-else-if="!isMobile" />
            <Menu v-else />
          </el-icon>
        </button>
      </el-tooltip>

      <div class="brand" @click="router.push('/dashboard')">
        <div class="brand-mark">AI</div>
        <span class="brand-name">数字化人才平台</span>
      </div>

      <!-- 全局搜索（M8.3）：人 / 制度 / 岗位 三类分组 -->
      <div class="search-wrap">
        <el-input
          v-model="keyword"
          class="search-input"
          placeholder="搜索 人 / 制度 / 岗位"
          clearable
          @keyup.enter="doSearch"
          @keyup.esc="closePanel"
          @focus="onFocus"
          @blur="onBlur"
        >
          <template #prefix>
            <el-icon><Search /></el-icon>
          </template>
        </el-input>

        <transition name="fade">
          <div v-if="panelOpen" class="search-panel">
            <div v-if="searching" class="panel-tip">搜索中…</div>
            <template v-else-if="groups.length">
              <div v-for="g in groups" :key="g.type" class="search-group">
                <div class="search-group-head">
                  <span>{{ g.typeName }}</span>
                  <span v-if="g.hasMore" class="t-xs t-tertiary">仅显示前 {{ g.list.length }} 条</span>
                </div>
                <div
                  v-for="item in g.list"
                  :key="g.type + item.id"
                  class="search-item"
                  @mousedown.prevent="goto(item)"
                >
                  <span class="search-item-title">{{ item.title }}</span>
                  <span class="t-xs t-tertiary">{{ item.subtitle }}</span>
                </div>
              </div>
              <div class="panel-note">只搜结构化字段，不搜简历正文</div>
            </template>
            <div v-else class="panel-tip">没有匹配结果</div>
          </div>
        </transition>
      </div>

      <div class="topbar-right">
        <el-tooltip content="通知" placement="bottom">
          <el-badge :value="unread" :hidden="!unread" :max="99">
            <el-button text circle @click="router.push('/notices')">
              <el-icon :size="18"><Bell /></el-icon>
            </el-button>
          </el-badge>
        </el-tooltip>

        <el-dropdown trigger="click" @command="onUserCommand">
          <div class="user-chip">
            <div class="avatar">{{ avatarText }}</div>
            <div class="user-meta">
              <div class="user-name">{{ userStore.displayName }}</div>
              <div class="user-role">{{ userStore.userInfo?.role_name || '—' }}</div>
            </div>
            <el-icon class="user-caret"><ArrowDown /></el-icon>
          </div>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item disabled>{{ userStore.userInfo?.dept_name || '未归属部门' }}</el-dropdown-item>
              <el-dropdown-item divided command="logout">退出登录</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>
    </header>

    <div class="body">
      <!-- 侧栏：按权限点出现，无权限的菜单不渲染（置灰等于告诉用户这里有什么） -->
      <aside class="sidebar" :class="{ open: mobileNavOpen }">
        <el-menu
          :default-active="activeMenu"
          :collapse="collapsed && !isMobile"
          router
          class="side-menu"
          @select="onMenuSelect"
        >
          <el-menu-item index="/dashboard">
            <el-icon><Odometer /></el-icon>
            <template #title>工作台</template>
          </el-menu-item>
          <el-menu-item index="/todos">
            <el-icon><List /></el-icon>
            <template #title>
              <span class="menu-label">
                待办
                <el-badge v-if="todoTotal" :value="todoTotal" :max="99" class="menu-badge" type="danger" />
              </span>
            </template>
          </el-menu-item>
          <el-menu-item v-if="userStore.hasPerm('talent:read')" index="/talent">
            <el-icon><User /></el-icon>
            <template #title>人才档案</template>
          </el-menu-item>
          <el-menu-item v-if="userStore.hasPerm('talent:import')" index="/talent/import">
            <el-icon><Upload /></el-icon>
            <template #title>简历导入</template>
          </el-menu-item>
          <el-menu-item v-if="userStore.hasPerm('position:read')" index="/match">
            <el-icon><Aim /></el-icon>
            <template #title>岗位匹配</template>
          </el-menu-item>
          <!-- 岗位管理：只有能管理岗位的角色才显示，避免只读角色多出一个空菜单 -->
          <el-menu-item v-if="userStore.hasAnyPerm(['position:write', 'position:publish'])" index="/positions">
            <el-icon><Tickets /></el-icon>
            <template #title>岗位管理</template>
          </el-menu-item>
          <el-menu-item v-if="userStore.hasPerm('training:read')" index="/training">
            <el-icon><Reading /></el-icon>
            <template #title>培训履历</template>
          </el-menu-item>
          <el-menu-item index="/notices">
            <el-icon><Bell /></el-icon>
            <template #title>通知</template>
          </el-menu-item>
          <el-menu-item v-if="userStore.hasPerm('auth:apply')" index="/approvals">
            <el-icon><Key /></el-icon>
            <template #title>权限审批</template>
          </el-menu-item>

          <div class="menu-group">知识与决策</div>
          <el-menu-item v-if="userStore.hasPerm('kb:read')" index="/kb/docs">
            <el-icon><Document /></el-icon>
            <template #title>知识库文档</template>
          </el-menu-item>
          <el-menu-item v-if="userStore.hasPerm('kb:ask')" index="/kb/ask">
            <el-icon><ChatLineRound /></el-icon>
            <template #title>知识问答</template>
          </el-menu-item>
          <el-menu-item v-if="userStore.hasPerm('kb:read')" index="/kb/miss">
            <el-icon><ChatLineSquare /></el-icon>
            <template #title>未命中清单</template>
          </el-menu-item>
          <el-menu-item v-if="userStore.hasPerm('bi:ask')" index="/bi">
            <el-icon><DataAnalysis /></el-icon>
            <template #title>智能问数</template>
          </el-menu-item>
          <el-menu-item v-if="userStore.hasPerm('bi:report')" index="/bi/reports">
            <el-icon><DocumentAdd /></el-icon>
            <template #title>月度报告</template>
          </el-menu-item>
          <el-menu-item v-if="userStore.hasPerm('orch:run')" index="/orchestrate">
            <el-icon><Connection /></el-icon>
            <template #title>任务编排</template>
          </el-menu-item>

          <div class="menu-group">智能测评</div>
          <el-menu-item v-if="userStore.hasPerm('exam:question')" index="/exam/questions">
            <el-icon><Edit /></el-icon>
            <template #title>题库管理</template>
          </el-menu-item>
          <el-menu-item v-if="userStore.hasPerm('exam:question')" index="/exam/papers">
            <el-icon><Tickets /></el-icon>
            <template #title>规则组卷</template>
          </el-menu-item>
          <el-menu-item v-if="userStore.hasPerm('exam:task')" index="/exam/tasks">
            <el-icon><Calendar /></el-icon>
            <template #title>发起测评</template>
          </el-menu-item>
          <el-menu-item v-if="userStore.hasPerm('exam:review')" index="/exam/reviews">
            <el-icon><ChatDotSquare /></el-icon>
            <template #title>待复核列表</template>
          </el-menu-item>
          <el-menu-item v-if="userStore.hasPerm('exam:rating')" index="/exam/ratings">
            <el-icon><Rank /></el-icon>
            <template #title>评级确认</template>
          </el-menu-item>

          <template v-if="showSystem">
            <div class="menu-group">系统管理</div>
            <el-menu-item v-if="userStore.hasPerm('user:read')" index="/system/users">
              <el-icon><UserFilled /></el-icon>
              <template #title>用户与角色</template>
            </el-menu-item>
            <el-menu-item v-if="userStore.hasPerm('dept:read')" index="/system/depts">
              <el-icon><OfficeBuilding /></el-icon>
              <template #title>组织架构</template>
            </el-menu-item>
            <el-menu-item v-if="userStore.hasPerm('role:read')" index="/system/roles">
              <el-icon><Key /></el-icon>
              <template #title>角色权限</template>
            </el-menu-item>
            <el-menu-item v-if="userStore.hasPerm('log:read')" index="/system/logs">
              <el-icon><Document /></el-icon>
              <template #title>操作日志</template>
            </el-menu-item>
            <el-menu-item v-if="userStore.hasPerm('sms:read')" index="/system/sms">
              <el-icon><Message /></el-icon>
              <template #title>短信消息</template>
            </el-menu-item>
            <el-menu-item v-if="userStore.hasPerm('talent:read')" index="/system/exports">
              <el-icon><Download /></el-icon>
              <template #title>导出中心</template>
            </el-menu-item>
          </template>
        </el-menu>
      </aside>

      <!-- 移动端遮罩 -->
      <transition name="fade">
        <div v-if="isMobile && mobileNavOpen" class="nav-mask" @click="closeNav" />
      </transition>

      <main ref="contentEl" class="content">
        <router-view v-slot="{ Component }">
          <transition name="fade" mode="out-in">
            <component :is="Component" />
          </transition>
        </router-view>
      </main>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useUserStore } from '@/stores/user'
import { globalSearch, type SearchGroup, type SearchItem } from '@/api/search'
import { listNotices } from '@/api/notice'
import { listTodos } from '@/api/todo'

const userStore = useUserStore()
const route = useRoute()
const router = useRouter()

/** 菜单高亮：取「最长的、且是当前路径前缀」的菜单项。
 *  之前用 path.split('/')[1] 拼，导致 /kb/docs 高亮成不存在的 '/kb'、/talent/1 高亮丢失。 */
const MENU_INDEXES = [
  '/dashboard',
  '/todos',
  '/talent',
  '/talent/import',
  '/match',
  '/positions',
  '/training',
  '/notices',
  '/kb/docs',
  '/kb/ask',
  '/kb/miss',
  '/bi',
  '/bi/reports',
  '/orchestrate',
  '/exam/questions',
  '/exam/papers',
  '/exam/tasks',
  '/exam/take',
  '/exam/reviews',
  '/exam/ratings',
  '/system/users',
  '/system/depts',
]
const activeMenu = computed(() => {
  const p = route.path
  const hit = MENU_INDEXES.filter((m) => p === m || p.startsWith(m + '/')).sort(
    (a, b) => b.length - a.length
  )[0]
  return hit || p
})

const avatarText = computed(() => (userStore.displayName || 'U').slice(0, 1))
// 系统管理分组：任一子菜单权限命中即可显示（原先只看 user:read/dept:read，
// 导致仅有 role:read 或 log:read 的角色看不到对应菜单，与路由 meta 权限不一致）
const showSystem = computed(() =>
  userStore.hasAnyPerm([
    'user:read', 'dept:read', 'role:read', 'log:read', 'talent:read', 'sms:read',
  ])
)

// ---------- 响应式：桌面折叠 / 移动抽屉 ----------
const mql = window.matchMedia('(max-width: 900px)')
const isMobile = ref(mql.matches)
const collapsed = ref(localStorage.getItem('layout:collapsed') === '1')
const mobileNavOpen = ref(false)

function onMediaChange(e: MediaQueryListEvent) {
  isMobile.value = e.matches
  if (!e.matches) mobileNavOpen.value = false
  // 从窄屏回到宽屏时恢复用户偏好；进入窄屏时强制展开（抽屉里折叠无意义）
  if (e.matches) collapsed.value = false
  else collapsed.value = localStorage.getItem('layout:collapsed') === '1'
}

function toggleNav() {
  if (isMobile.value) {
    mobileNavOpen.value = !mobileNavOpen.value
  } else {
    collapsed.value = !collapsed.value
    localStorage.setItem('layout:collapsed', collapsed.value ? '1' : '0')
  }
}
function closeNav() {
  mobileNavOpen.value = false
}
function onMenuSelect() {
  if (isMobile.value) mobileNavOpen.value = false
}

// 路由切换时：关抽屉 + 内容区回顶（否则从上页的滚动位置继续，像是「串页」）
const contentEl = ref<HTMLElement | null>(null)
watch(
  () => route.fullPath,
  () => {
    mobileNavOpen.value = false
    contentEl.value?.scrollTo({ top: 0 })
  }
)

// ---------- 角标 ----------
const unread = ref(0)
const todoTotal = ref(0)
let timer: number | undefined

async function refreshBadges() {
  try {
    const n = await listNotices({ pageSize: 1 })
    unread.value = n.data.unread
  } catch {
    /* 角标失败不影响主流程 */
  }
  try {
    const t = await listTodos({ pageSize: 1 })
    todoTotal.value = t.data.summary.total
  } catch {
    /* 无 todo:read 权限时不显示角标 */
  }
}

onMounted(() => {
  mql.addEventListener('change', onMediaChange)
  refreshBadges()
  // 通知与待办都要实时，60 秒刷一次即可，不必轮询到秒级
  timer = window.setInterval(refreshBadges, 60000)
})
onUnmounted(() => {
  mql.removeEventListener('change', onMediaChange)
  if (timer) window.clearInterval(timer)
})

// ---------- 全局搜索 ----------
const keyword = ref('')
const groups = ref<SearchGroup[]>([])
const searching = ref(false)
const panelOpen = ref(false)
let searchTimer: number | undefined

function onFocus() {
  if (keyword.value.trim()) panelOpen.value = true
}

function onBlur() {
  // 延迟关闭，否则点击结果时面板先消失
  window.setTimeout(() => (panelOpen.value = false), 150)
}

function closePanel() {
  panelOpen.value = false
}

function doSearch() {
  const q = keyword.value.trim()
  if (!q) return
  panelOpen.value = true
  searching.value = true
  window.clearTimeout(searchTimer)
  searchTimer = window.setTimeout(async () => {
    try {
      const res = await globalSearch(q)
      groups.value = res.data.groups.filter((g) => g.total > 0)
    } catch {
      groups.value = []
    } finally {
      searching.value = false
    }
  }, 200)
}

function goto(item: SearchItem) {
  panelOpen.value = false
  keyword.value = ''
  if (item.type === 'person') {
    router.push(`/talent/${item.id}`)
  } else if (item.type === 'position') {
    router.push('/match')
  } else if (item.type === 'doc') {
    // 制度详情页未做，落到列表并把标题带过去做过滤，避免用户二次输入
    router.push({ path: '/kb/docs', query: { kw: item.title } })
  } else {
    ElMessage.info('该类型暂不支持跳转')
  }
}

function onUserCommand(cmd: string) {
  if (cmd === 'logout') {
    userStore.logout()
    router.push('/login')
  }
}
</script>

<style scoped>
/* ============================================================
   内部布局视觉重构 v3 —— 纯样式，模板内所有事件/权限/角标逻辑零改动
   趋势：中性画布 + 分层表面 + 留白 + 微交互
   ============================================================ */
.layout {
  height: 100vh;
  display: flex;
  flex-direction: column;
  background: var(--surface-canvas);
}

/* ---------- 顶栏：半透明白 + 细底边 + 轻柔投影 ---------- */
.topbar {
  height: var(--header-h);
  flex: 0 0 var(--header-h);
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: 0 var(--space-5);
  background: rgba(255, 255, 255, 0.86);
  backdrop-filter: blur(var(--blur-md));
  -webkit-backdrop-filter: blur(var(--blur-md));
  border-bottom: 1px solid var(--border-base);
  box-shadow: 0 1px 3px rgba(16, 24, 40, 0.03);
  z-index: var(--z-header);
}

.nav-toggle {
  flex: 0 0 auto;
  width: 32px;
  height: 32px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 1px solid transparent;
  border-radius: var(--radius-md);
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
  transition: background-color var(--dur-fast) ease, color var(--dur-fast) ease;
}
.nav-toggle:hover {
  background: var(--bg-hover);
  color: var(--text-primary);
}
.nav-toggle:active {
  background: var(--border-light);
}

.brand {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  min-width: 0;
  cursor: pointer;
  user-select: none;
}
.brand-mark {
  flex: 0 0 auto;
  width: 30px;
  height: 30px;
  border-radius: 9px;
  background: var(--grad-brand);
  color: #fff;
  font-size: 13px;
  font-weight: 700;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 3px 10px rgba(37, 99, 235, 0.3);
}
.brand-name {
  font-size: 15px;
  font-weight: 600;
  color: var(--text-primary);
  white-space: nowrap;
}

.search-wrap {
  position: relative;
  flex: 0 1 380px;
  min-width: 160px;
  margin-left: var(--space-2);
}
.search-input :deep(.el-input__wrapper) {
  background: var(--surface-sunken);
  border-radius: 9px;
}
/* 搜索框聚焦时柔和光晕，与全局输入控件一致 */
.search-input :deep(.el-input__wrapper.is-focus) {
  background: #fff;
  box-shadow: var(--ring-focus) inset !important;
}
.search-panel {
  position: absolute;
  top: 44px;
  left: 0;
  right: 0;
  background: rgba(255, 255, 255, 0.97);
  backdrop-filter: blur(var(--blur-md));
  -webkit-backdrop-filter: blur(var(--blur-md));
  border: 1px solid var(--border-base);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-float);
  max-height: min(460px, 60vh);
  overflow: auto;
  padding: 8px 0;
  z-index: var(--z-popover);
}
.panel-tip {
  padding: 16px;
  text-align: center;
  color: var(--text-tertiary);
  font-size: var(--font-sm);
}
.panel-note {
  padding: 8px 14px;
  color: var(--text-tertiary);
  font-size: var(--font-xs);
  border-top: 1px solid var(--border-light);
}
.search-group {
  padding: 4px 0 8px;
}
.search-group-head {
  display: flex;
  justify-content: space-between;
  padding: 6px 14px;
  font-size: var(--font-xs);
  color: var(--text-tertiary);
  background: var(--bg-page);
}
.search-item {
  display: flex;
  align-items: baseline;
  gap: 10px;
  padding: 8px 14px;
  cursor: pointer;
}
.search-item:hover {
  background: var(--color-primary-light);
}
.search-item-title {
  font-size: var(--font-sm);
  color: var(--text-primary);
  font-weight: 500;
}

.topbar-right {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: var(--space-3);
  flex: 0 0 auto;
}

.user-chip {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  cursor: pointer;
  padding: 4px 8px;
  border-radius: var(--radius-md);
  transition: background-color var(--dur-fast) ease;
}
.user-chip:hover {
  background: var(--bg-hover);
}
.avatar {
  flex: 0 0 auto;
  width: 32px;
  height: 32px;
  border-radius: 50%;
  background: var(--grad-brand-soft);
  color: var(--color-primary);
  border: 1px solid var(--color-primary-border);
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 600;
  font-size: var(--font-sm);
}
.user-meta {
  line-height: 1.2;
}
.user-name {
  font-size: var(--font-sm);
  color: var(--text-primary);
}
.user-role {
  font-size: 11px;
  color: var(--text-tertiary);
}

/* ---------- 主体 ---------- */
.body {
  position: relative;
  flex: 1;
  display: flex;
  min-height: 0;
  overflow: hidden;
}

.sidebar {
  width: var(--sidebar-w);
  flex: 0 0 var(--sidebar-w);
  background: var(--surface-raised);
  border-right: 1px solid var(--border-base);
  overflow-x: hidden;
  overflow-y: auto;
  transition: width var(--dur-base) var(--ease-out), flex-basis var(--dur-base) var(--ease-out),
    transform var(--dur-base) var(--ease-out);
}
.is-collapsed .sidebar {
  width: 64px;
  flex-basis: 64px;
}

.side-menu {
  border-right: none;
  padding: var(--space-2) 0 var(--space-4);
}
.side-menu:not(.el-menu--collapse) {
  width: 100%;
}
.side-menu :deep(.el-menu-item) {
  height: 42px;
  line-height: 42px;
  margin: 2px 8px;
  padding-left: 12px !important;
  padding-right: 12px !important;
  border-radius: var(--radius-md);
  font-size: var(--font-sm);
  color: var(--text-secondary);
  transition: background-color var(--dur-fast) ease, color var(--dur-fast) ease,
    transform var(--dur-fast) var(--ease-out);
}
.side-menu :deep(.el-menu-item:hover) {
  background: var(--bg-hover);
  color: var(--text-primary);
  transform: translateX(2px);
}
/* 选中态：渐变浅底 + 左侧主色指示条，替代单一底色，层级更清晰 */
.side-menu :deep(.el-menu-item.is-active) {
  position: relative;
  background: var(--grad-brand-soft);
  color: var(--color-primary);
  font-weight: 600;
}
.side-menu :deep(.el-menu-item.is-active)::before {
  content: '';
  position: absolute;
  left: 0;
  top: 9px;
  bottom: 9px;
  width: 3px;
  border-radius: 0 3px 3px 0;
  background: var(--color-primary);
}
/* 折叠态：图标居中 */
.side-menu.el-menu--collapse :deep(.el-menu-item) {
  padding: 0 !important;
  justify-content: center;
}

.menu-group {
  padding: 16px 20px 6px;
  margin-top: 4px;
  font-size: var(--font-xs);
  font-weight: 600;
  color: var(--text-tertiary);
  letter-spacing: 0.08em;
  white-space: nowrap;
}
/* 分组标题上方细分隔线：让菜单分组在长列表里更易扫读 */
.menu-group:not(:first-child) {
  position: relative;
}
.menu-group:not(:first-child)::before {
  content: '';
  position: absolute;
  top: 6px;
  left: 20px;
  right: 20px;
  height: 1px;
  background: var(--border-light);
}
.is-collapsed .menu-group {
  padding: 12px 0 4px;
  text-align: center;
  overflow: hidden;
  text-overflow: clip;
  font-size: 0;
}
.is-collapsed .menu-group:not(:first-child)::before {
  left: 12px;
  right: 12px;
}
/* 折叠态：选中指示条贴近图标左缘 */
.is-collapsed .side-menu :deep(.el-menu-item.is-active)::before {
  left: 4px;
}
.menu-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.menu-badge {
  /* 角标改为内联显示后必须自己管垂直对齐：
     父级菜单项 line-height 为 42px，若沿用会把角标基线压到行底（实测下沉 12px） */
  display: inline-flex;
  align-items: center;
  line-height: 1;
  vertical-align: middle;
}
.menu-badge :deep(.el-badge__content) {
  position: static;
  transform: none;
  border: none;
  vertical-align: middle;
}

.content {
  flex: 1;
  min-width: 0;
  overflow-y: auto;
  overflow-x: hidden;
  padding: calc(var(--content-pad) + 4px) calc(var(--content-pad) + 8px);
  scroll-behavior: smooth;
  background: var(--surface-canvas);
}

/* ---------- 抽屉遮罩（移动端） ---------- */
.nav-mask {
  position: absolute;
  inset: 0;
  background: rgba(17, 24, 39, 0.45);
  z-index: 35;
}

/* ---------- 断点：平板收窄 ---------- */
@media (max-width: 1180px) {
  /* 变量必须挂在 .layout 上：scoped 样式里的 :root 选择器带不上作用域属性，不生效 */
  .layout {
    --sidebar-w: var(--sidebar-w-narrow);
  }
}
@media (max-width: 1024px) {
  .search-wrap {
    flex-basis: 260px;
  }
  .user-meta {
    display: none;
  }
  .user-caret {
    display: none;
  }
}

/* ---------- 断点：移动端抽屉 ---------- */
@media (max-width: 900px) {
  .sidebar {
    position: absolute;
    top: 0;
    bottom: 0;
    left: 0;
    width: 240px;
    flex-basis: 240px;
    z-index: var(--z-drawer);
    transform: translateX(-100%);
    box-shadow: none;
  }
  .sidebar.open {
    transform: translateX(0);
    box-shadow: var(--shadow-pop);
  }
  .is-collapsed .sidebar {
    width: 240px;
    flex-basis: 240px;
  }
  .nav-toggle {
    margin-left: -4px;
  }
}

@media (max-width: 768px) {
  .topbar {
    padding: 0 var(--space-3);
    gap: var(--space-2);
  }
  .brand-name {
    display: none;
  }
  /* 搜索框独占一行，避免 375px 下被压成 80px 宽的「一条缝」 */
  .search-wrap {
    order: 5;
    flex: 1 0 100%;
    margin: 0 0 var(--space-2);
  }
  .topbar {
    height: auto;
    flex: 0 0 auto;
    min-height: var(--header-h);
    flex-wrap: wrap;
    padding-top: var(--space-2);
  }
  .search-panel {
    top: 40px;
  }
  .content {
    padding: var(--content-pad);
  }
}

@media (max-width: 420px) {
  .topbar-right {
    gap: 6px;
  }
  .avatar {
    width: 26px;
    height: 26px;
  }
}
</style>
