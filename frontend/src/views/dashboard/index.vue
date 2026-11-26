<template>
  <div class="page">
    <!-- 头部：角色 + 待办摘要 -->
    <div class="page-head">
      <div>
        <h2 class="page-title">{{ greeting }}，{{ userStore.displayName }}</h2>
        <div class="page-sub">
          {{ home?.roleName || '—' }}视角 ·
          <span v-if="home">待办 {{ home.todoSummary.total }} 项</span>
          <span v-else class="skeleton" style="display: inline-block; width: 80px; height: 12px"></span>
        </div>
      </div>
      <div v-if="home" class="summary-chips">
        <div class="chip-chip danger" :class="{ muted: !home.todoSummary.overdue }">
          逾期 <b>{{ home.todoSummary.overdue }}</b>
        </div>
        <div class="chip-chip warn" :class="{ muted: !home.todoSummary.today }">
          今日 <b>{{ home.todoSummary.today }}</b>
        </div>
        <div class="chip-chip" :class="{ muted: !home.todoSummary.thisWeek }">
          本周 <b>{{ home.todoSummary.thisWeek }}</b>
        </div>
        <div class="chip-chip" :class="{ muted: !home.todoSummary.later }">
          以后 <b>{{ home.todoSummary.later }}</b>
        </div>
      </div>
    </div>

    <!-- ================= 区一 · 待办 ================= -->
    <section class="section">
      <div class="section-head">
        <div class="section-title">
          待办
          <span class="t-xs t-tertiary">逾期 → 今日 → 本周 → 以后</span>
        </div>
        <el-button link type="primary" @click="router.push('/todos')">
          全部待办<el-icon><ArrowRight /></el-icon>
        </el-button>
      </div>

      <div class="card">
        <div v-if="todoLoading" class="card-body">
          <div v-for="i in 3" :key="i" class="skeleton" style="height: 40px; margin-bottom: 10px"></div>
        </div>
        <div v-else-if="!todos.length" class="empty-block">
          <el-icon :size="26"><CircleCheck /></el-icon>
          <div>当前没有待处理事项</div>
          <div class="t-xs">新任务出现时会自动进入这里</div>
        </div>
        <ul v-else class="todo-list">
          <li v-for="t in todos" :key="t.id" class="todo-item" :class="t.bucket">
            <div class="todo-flag">
              <span v-if="t.bucket === 'overdue'" class="flag danger">逾期</span>
              <span v-else-if="t.bucket === 'today'" class="flag warn">今日</span>
              <span v-else-if="t.bucket === 'thisWeek'" class="flag">本周</span>
              <span v-else class="flag grey">以后</span>
            </div>
            <div class="todo-main">
              <div class="todo-title">
                {{ t.title }}
                <span v-if="t.urgency === 1" class="urgent">紧急</span>
              </div>
              <div class="todo-meta t-xs t-tertiary">
                {{ t.sourceName }} · {{ t.bizLabel }}
                <template v-if="t.overdueHours"> · 已逾期 {{ t.overdueHours }} 小时</template>
                <template v-else-if="t.dueAt"> · 到期 {{ fmtTime(t.dueAt) }}</template>
              </div>
            </div>
            <div class="todo-actions">
              <el-button
                v-if="t.inlineAction"
                size="small"
                type="primary"
                plain
                :loading="handling === t.id"
                @click="handleInline(t)"
              >
                {{ inlineLabel(t.inlineAction) }}
              </el-button>
              <el-button v-else size="small" @click="router.push(t.jumpUrl || '/todos')">
                去处理
              </el-button>
            </div>
          </li>
        </ul>
        <div v-if="notConnected.length" class="not-connected t-xs t-tertiary">
          未接入来源：<span v-for="n in notConnected" :key="n.source">{{ n.sourceName }}（{{ n.reason }}）</span>
        </div>
      </div>
    </section>

    <!-- ================= 区二 · 数据 ================= -->
    <section class="section">
      <div class="section-head">
        <div class="section-title">
          数据
          <span class="t-xs t-tertiary">各卡片独立加载，单卡失败不影响其他</span>
        </div>
        <el-button link @click="reloadCards">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
      </div>

      <div class="grid">
        <div
          v-for="(c, idx) in dataCards"
          :key="c.key"
          class="card data-card"
          :class="[c.size, { wide: idx === 0 && c.size === 'lg' }]"
        >
          <div class="card-head">
            <span class="card-title">{{ c.title }}</span>
            <span v-if="cardState[c.key]?.cached" class="t-xs t-tertiary">缓存</span>
          </div>
          <div class="card-body">
            <CardBody
              :card="c"
              :data="cardState[c.key]?.data ?? null"
              :loading="cardState[c.key]?.loading ?? true"
              :error="cardState[c.key]?.error ?? null"
              @retry="loadCard(c.key)"
            />
          </div>
        </div>
      </div>
    </section>

    <!-- ================= 区三 · 快捷入口 ================= -->
    <section v-if="quickCards.length" class="section">
      <div class="section-head">
        <div class="section-title">快捷入口</div>
      </div>
      <div class="quick">
        <div v-for="q in quickCards" :key="q.key" class="quick-item" @click="router.push(q.url)">
          <el-icon :size="16"><Right /></el-icon>
          <span>{{ q.title }}</span>
        </div>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getCard, getHome, type HomeData } from '@/api/workbench'
import { handleTodo, listTodos, type TodoItem } from '@/api/todo'
import { useUserStore } from '@/stores/user'
import CardBody from './CardBody.vue'

const router = useRouter()
const userStore = useUserStore()

const home = ref<HomeData | null>(null)
const todos = ref<TodoItem[]>([])
const todoLoading = ref(true)
const handling = ref<string>('')
const notConnected = ref<Array<{ source: string; sourceName: string; reason: string }>>([])

const greeting = computed(() => {
  const h = new Date().getHours()
  if (h < 6) return '夜深了'
  if (h < 12) return '早上好'
  if (h < 14) return '中午好'
  if (h < 18) return '下午好'
  return '晚上好'
})

interface CardState {
  loading: boolean
  data: Record<string, any> | null
  error: string | null
  cached: boolean
}
const cardState = reactive<Record<string, CardState>>({})

const dataCards = computed(() => {
  const sec = home.value?.sections.find((s) => s.section === 'data')
  return (sec?.cards || []) as any[]
})
const quickCards = computed(() => {
  const sec = home.value?.sections.find((s) => s.section === 'quick')
  return (sec?.cards || []) as any[]
})

/** 单卡 3 秒超时降级（M8.5：单模块故障不得导致整页白屏） */
const CARD_TIMEOUT = 3000

function loadCard(key: string) {
  cardState[key] = { loading: true, data: null, error: null, cached: false }
  let settled = false
  const timer = window.setTimeout(() => {
    if (!settled) {
      settled = true
      cardState[key] = { ...cardState[key], loading: false, error: '加载超时（3 秒）' }
    }
  }, CARD_TIMEOUT)

  getCard(key)
    .then((res) => {
      if (settled) return
      settled = true
      window.clearTimeout(timer)
      cardState[key] = {
        loading: false,
        data: res.data.data,
        error: null,
        cached: res.data.cached,
      }
    })
    .catch(() => {
      if (settled) return
      settled = true
      window.clearTimeout(timer)
      cardState[key] = { ...cardState[key], loading: false, error: '卡片加载失败' }
    })
}

async function reloadCards() {
  dataCards.value.forEach((c) => loadCard(c.key))
}

function fmtTime(s: string) {
  const d = new Date(s)
  return `${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')} ${String(
    d.getHours()
  ).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

const INLINE_LABEL: Record<string, string> = {
  confirm_fields: '确认字段',
  confirm_training: '确认培训',
  confirm_rating: '确认评级',
  confirm_orch: '确认结果',
}
const inlineLabel = (a: string) => INLINE_LABEL[a] || '处理'

async function loadTodos() {
  todoLoading.value = true
  try {
    const res = await listTodos({ pageSize: 6 })
    todos.value = res.data.list
    notConnected.value = res.data.notConnected || []
  } catch {
    todos.value = []
  } finally {
    todoLoading.value = false
  }
}

async function handleInline(t: TodoItem) {
  const labels: Record<string, string> = {
    confirm_fields: '确认该档案的低置信字段？',
    confirm_training: '确认这条培训记录（申报学时需人工核验）？',
    confirm_rating: '确认评级将沿用系统评级，确认提交？',
  }
  const text = labels[t.inlineAction || ''] || '确认处理该待办？'
  try {
    await ElMessageBox.confirm(text, '就地处理', { type: 'info', confirmButtonText: '确认' })
  } catch {
    return
  }

  handling.value = t.id
  try {
    const payload =
      t.inlineAction === 'confirm_fields'
        ? { acceptAllAbove: 0.9 }
        : t.inlineAction === 'confirm_training'
          ? { status: 'active' }
          : {}
    const res = await handleTodo(t.id, t.inlineAction!, payload)
    if (res.data.closed) ElMessage.success('已处理')
    else ElMessage.info('已处理部分字段，剩余项仍在待办中')
    await Promise.all([loadTodos(), reloadCards()])
    // 摘要随待办变化，重新取一次首页
    const h = await getHome()
    home.value = h.data
  } catch {
    /* 拦截器已提示 */
  } finally {
    handling.value = ''
  }
}

onMounted(async () => {
  try {
    const res = await getHome()
    home.value = res.data
    // 布局骨架先出，再逐卡并发请求——不能在这里串行等所有卡片
    res.data.sections
      .find((s) => s.section === 'data')
      ?.cards?.forEach((c: any) => loadCard(c.key))
  } catch {
    /* 拦截器已提示 */
  }
  loadTodos()
})
</script>

<style scoped>
.page {
  max-width: var(--page-max);
}

.page-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: var(--space-3);
  margin-bottom: var(--space-6);
}
/* 页头样式已提升到全局（index.css 的 .page > .page-head .page-title），
   此处不再重复定义，避免两套规则互相覆盖 */

.summary-chips {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-3);
}
/* 摘要升级为统计卡：数字是这一屏的主信息，必须一眼看到，
   原来是 12px 的小胶囊，数字和标签混在一起看不出层级 */
.chip-chip {
  position: relative;
  min-width: 96px;
  padding: 10px 14px 10px 17px;
  border-radius: var(--radius-lg);
  background: var(--bg-card);
  border: 1px solid var(--border-base);
  box-shadow: var(--shadow-card);
  font-size: var(--font-sm);
  color: var(--text-secondary);
  white-space: nowrap;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  transition: box-shadow var(--dur-base) var(--ease-out),
    transform var(--dur-base) var(--ease-out);
}
.chip-chip::before {
  content: '';
  position: absolute;
  left: 0;
  top: 50%;
  transform: translateY(-50%);
  width: 3px;
  height: 22px;
  border-radius: 0 2px 2px 0;
  background: var(--color-primary);
}
.chip-chip:hover {
  box-shadow: var(--shadow-hover);
  transform: translateY(-1px);
}
.chip-chip b {
  margin-left: 0;
  font-size: 24px;
  font-weight: 700;
  line-height: 1;
  letter-spacing: var(--tracking-tight);
  font-variant-numeric: tabular-nums;
  color: var(--text-primary);
}
.chip-chip.danger::before {
  background: var(--color-danger);
}
.chip-chip.warn::before {
  background: var(--color-warning);
}
.chip-chip.danger b {
  color: var(--color-danger);
}
.chip-chip.warn b {
  color: var(--color-warning);
}
/* 无数据时保留卡片轮廓，只淡化数字；整卡降透明度会让边界消失 */
.chip-chip.muted {
  opacity: 1;
  background: var(--bg-page);
  box-shadow: none;
}
.chip-chip.muted b {
  color: var(--text-disabled);
}
.chip-chip.muted::before {
  background: var(--border-strong);
}

.section {
  margin-bottom: var(--space-6);
}
.section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  margin-bottom: var(--space-3);
}
.section-title {
  position: relative;
  padding-left: 12px;
  font-size: var(--font-lg);
  font-weight: 700;
  letter-spacing: var(--tracking-tight);
  color: var(--text-primary);
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: var(--space-2);
}
/* 与全局 .card-title 同一套主色竖线锚点，让分区标题不再飘在页面上 */
.section-title::before {
  content: '';
  position: absolute;
  left: 0;
  top: 50%;
  transform: translateY(-50%);
  width: 3px;
  height: 15px;
  border-radius: 2px;
  background: var(--color-primary);
}

/* ---------- 待办 ---------- */
/* 卡片圆角要能裁住列表首末行，否则 hover 阴影会溢出方角 */
.section .card {
  overflow: hidden;
}
.todo-list {
  list-style: none;
  margin: 0;
  padding: 0;
}
.todo-item {
  display: flex;
  align-items: center;
  gap: var(--space-4);
  padding: 16px var(--space-5);
  border-bottom: 1px solid var(--border-light);
  transition: background-color var(--dur-fast) ease, box-shadow var(--dur-fast) ease;
}
.todo-item:last-child {
  border-bottom: none;
}
.todo-item:hover {
  background: var(--color-primary-light);
  /* 悬停时给一条主色定位条，不只是淡淡换底色 */
  box-shadow: inset 3px 0 0 var(--color-primary);
}
.todo-flag {
  flex: 0 0 52px;
}
.flag {
  display: inline-block;
  padding: 4px 10px;
  border-radius: 6px;
  font-size: var(--font-xs);
  font-weight: 600;
  background: var(--color-primary-light);
  color: var(--color-primary);
  white-space: nowrap;
}
.flag.danger {
  background: var(--color-danger-light);
  color: var(--color-danger);
}
.flag.warn {
  background: var(--color-warning-light);
  color: var(--color-warning-deep);
}
.flag.grey {
  background: var(--bg-hover);
  color: var(--text-tertiary);
}
.todo-main {
  flex: 1;
  min-width: 0;
}
.todo-title {
  font-size: var(--font-lg);
  font-weight: 500;
  color: var(--text-primary);
  line-height: var(--lh-base);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.urgent {
  display: inline-block;
  vertical-align: 1px;
  margin-left: 6px;
  padding: 2px 6px;
  border-radius: 4px;
  background: var(--color-danger);
  color: #fff;
  font-size: 10px;
  font-weight: 600;
}
.todo-meta {
  margin-top: 6px;
  line-height: var(--lh-base);
}
.todo-actions {
  flex: 0 0 auto;
}
/* 按钮统一圆角与字重；默认「去处理」补上主色悬停反馈，不再是灰扑扑的细描边 */
.todo-actions :deep(.el-button) {
  border-radius: 6px;
  font-weight: 500;
  padding: 0 14px;
}
.todo-actions :deep(.el-button:not(.el-button--primary):not(.is-disabled):hover) {
  border-color: var(--color-primary);
  color: var(--color-primary);
  background: var(--color-primary-light);
}
.not-connected {
  padding: 10px var(--space-5);
  border-top: 1px solid var(--border-light);
  display: flex;
  gap: var(--space-2);
  flex-wrap: wrap;
}

/* ---------- 数据卡片 ---------- */
.grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: var(--space-3);
  /* 画布流：卡片按内容高度自适应，不被同行最高的热力图强行拉平，
     消除数值卡下方的大片空白（align-items 默认 stretch 是空白根因） */
  align-items: start;
}
/* 数值型小卡：内容紧凑居中，不再因等高拉伸留下空盒子感 */
.data-card.sm .card-body,
.data-card.md .card-body {
  padding-top: 16px;
  padding-bottom: 18px;
}
.data-card.sm {
  grid-column: span 1;
}
.data-card.md {
  grid-column: span 2;
}
.data-card.lg {
  grid-column: span 2;
}
.data-card {
  transition: box-shadow var(--dur-base) var(--ease-out),
    border-color var(--dur-fast) ease, transform var(--dur-base) var(--ease-out);
}
.data-card:hover {
  box-shadow: var(--shadow-hover);
  border-color: var(--border-strong);
  transform: translateY(-1px);
}

/* ---------- 快捷入口 ---------- */
.quick {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-3);
}
.quick-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 11px 16px;
  background: var(--bg-card);
  border: 1px solid var(--border-base);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-card);
  font-size: var(--font-sm);
  font-weight: 500;
  color: var(--text-secondary);
  cursor: pointer;
  transition: border-color var(--dur-fast), color var(--dur-fast),
    box-shadow var(--dur-base) var(--ease-out), transform var(--dur-base) var(--ease-out);
}
.quick-item :deep(.el-icon) {
  padding: 4px;
  border-radius: 6px;
  background: var(--color-primary-light);
  color: var(--color-primary);
  box-sizing: content-box;
}
.quick-item:hover {
  border-color: var(--color-primary-border);
  color: var(--color-primary);
  box-shadow: var(--shadow-hover);
  transform: translateY(-1px);
}
.quick-item:active {
  background: var(--color-primary-light);
}

/* ---------- 断点 ---------- */
@media (max-width: 1100px) {
  .grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .data-card.lg,
  .data-card.md {
    grid-column: span 2;
  }
}

@media (max-width: 768px) {
  .page-head {
    align-items: flex-start;
    flex-direction: column;
    margin-bottom: var(--space-4);
  }
  .summary-chips {
    width: 100%;
    gap: var(--space-2);
  }
  /* 手机上把统计卡改成「标签在上、数字在下」，四张仍能等分一行 */
  .chip-chip {
    flex: 1 1 0;
    min-width: 0;
    padding: 10px 8px 10px 12px;
    flex-direction: column;
    gap: 2px;
    text-align: center;
  }
  .chip-chip b {
    font-size: 20px;
  }
  .grid {
    grid-template-columns: minmax(0, 1fr);
  }
  .data-card.sm,
  .data-card.md,
  .data-card.lg {
    grid-column: span 1;
  }
  /* 待办行改为两行：标题占满，操作按钮下移右对齐，避免按钮把标题压成省略号 */
  .todo-item {
    flex-wrap: wrap;
    padding: 14px var(--space-3);
    gap: var(--space-2);
  }
  .todo-title {
    font-size: var(--font-base);
  }
  .todo-main {
    flex: 1 1 calc(100% - 60px);
  }
  .todo-actions {
    flex: 1 0 100%;
    display: flex;
    justify-content: flex-end;
    gap: var(--space-2);
  }
  .not-connected {
    padding: 10px var(--space-3);
  }
  .section-title .t-xs {
    display: none;
  }
}
</style>
