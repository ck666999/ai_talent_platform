<template>
  <div class="page">
    <div class="page-head">
      <h2 class="page-title">待办</h2>
      <div class="row gap-8">
        <el-radio-group v-model="status" size="small" @change="reload">
          <el-radio-button label="open">待处理</el-radio-button>
          <el-radio-button label="done">已处理</el-radio-button>
        </el-radio-group>
        <el-switch
          v-model="grouped"
          size="small"
          active-text="按来源分组"
          @change="reload"
        />
      </div>
    </div>

    <!-- 四桶汇总 -->
    <div class="buckets">
      <div class="bucket danger" :class="{ zero: !summary.overdue }">
        <div class="bucket-label">逾期</div>
        <div class="bucket-value num">{{ summary.overdue }}</div>
        <div class="bucket-hint">超时未处理</div>
      </div>
      <div class="bucket warn" :class="{ zero: !summary.today }">
        <div class="bucket-label">今日</div>
        <div class="bucket-value num">{{ summary.today }}</div>
        <div class="bucket-hint">今天到期</div>
      </div>
      <div class="bucket" :class="{ zero: !summary.thisWeek }">
        <div class="bucket-label">本周</div>
        <div class="bucket-value num">{{ summary.thisWeek }}</div>
        <div class="bucket-hint">本周内</div>
      </div>
      <div class="bucket" :class="{ zero: !summary.later }">
        <div class="bucket-label">以后</div>
        <div class="bucket-value num">{{ summary.later }}</div>
        <div class="bucket-hint">无硬性时限</div>
      </div>
    </div>

    <!-- 来源筛选 -->
    <div class="filters">
      <div
        v-for="f in sourceFilters"
        :key="f.value"
        class="filter"
        :class="{ active: source === f.value }"
        @click="pickSource(f.value)"
      >
        {{ f.label }}
      </div>
    </div>

    <div class="card">
      <div v-if="loading" class="card-body">
        <div v-for="i in 5" :key="i" class="skeleton" style="height: 52px; margin-bottom: 10px"></div>
      </div>
      <div v-else-if="!rows.length" class="empty-block">
        <el-icon :size="26"><CircleCheck /></el-icon>
        <div>{{ status === 'open' ? '没有待处理事项' : '还没有已处理的记录' }}</div>
      </div>

      <!-- 分组视图 -->
      <template v-else-if="grouped">
        <div v-for="g in groups" :key="g.source" class="group">
          <div class="group-head">
            <span class="group-name">{{ g.sourceName }}</span>
            <span class="t-xs t-tertiary">{{ g.count }} 项</span>
          </div>
          <ul class="todo-list">
            <TodoRow
              v-for="t in g.list"
              :key="t.id"
              :todo="t"
              :busy="handling === t.id"
              @handle="onHandle"
              @jump="onJump"
            />
          </ul>
        </div>
      </template>

      <!-- 平铺视图 -->
      <ul v-else class="todo-list">
        <TodoRow
          v-for="t in rows"
          :key="t.id"
          :todo="t"
          :busy="handling === t.id"
          @handle="onHandle"
          @jump="onJump"
        />
      </ul>

      <div v-if="notConnected.length" class="not-connected t-xs t-tertiary">
        <span class="t-bold">未接入：</span>
        <span v-for="n in notConnected" :key="n.source">{{ n.sourceName }}（{{ n.reason }}）</span>
      </div>

      <div v-if="total > pageSize" class="pager">
        <el-pagination
          layout="prev, pager, next"
          :total="total"
          :page-size="pageSize"
          :current-page="page"
          @current-change="onPage"
        />
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { handleTodo, listTodos, type TodoItem, type TodoSummary } from '@/api/todo'
import TodoRow from './TodoRow.vue'

const router = useRouter()

const status = ref<'open' | 'done'>('open')
const source = ref('')
const grouped = ref(false)
const loading = ref(true)
const handling = ref('')
const rows = ref<TodoItem[]>([])
const groups = ref<Array<{ source: string; sourceName: string; count: number; list: TodoItem[] }>>([])
const summary = ref<TodoSummary>({ overdue: 0, today: 0, thisWeek: 0, later: 0, total: 0 })
const notConnected = ref<Array<{ source: string; sourceName: string; reason: string }>>([])
const page = ref(1)
const pageSize = 20
const total = ref(0)

const sourceFilters = [
  { label: '全部来源', value: '' },
  { label: '人才档案', value: 'm2_file' },
  { label: '知识库', value: 'm3_kb' },
  { label: '智能测评', value: 'm5_exam' },
  { label: '匹配培训', value: 'm6_match' },
  { label: '智能编排', value: 'm7_orch' },
]

async function reload() {
  loading.value = true
  page.value = 1
  await load()
}

async function load(silent = false) {
  if (!silent) loading.value = true
  try {
    const res = await listTodos({
      status: status.value,
      source: source.value || undefined,
      groupBy: grouped.value ? 'source' : undefined,
      page: page.value,
      pageSize,
    })
    rows.value = res.data.list
    groups.value = res.data.groups || []
    summary.value = res.data.summary
    total.value = res.data.total
    notConnected.value = status.value === 'open' ? res.data.notConnected : []
  } catch {
    rows.value = []
  } finally {
    loading.value = false
  }
}

function pickSource(v: string) {
  source.value = v
  reload()
}

function onPage(p: number) {
  page.value = p
  load()
}

function onJump(t: TodoItem) {
  if (t.jumpUrl) router.push(t.jumpUrl)
}

async function onHandle(t: TodoItem) {
  const labels: Record<string, string> = {
    confirm_fields: '确认该档案的低置信字段？',
    confirm_training: '确认这条培训记录？',
    confirm_rating: '确认评级将沿用系统评级，确认提交？',
  }
  try {
    await ElMessageBox.confirm(labels[t.inlineAction || ''] || '确认处理？', '就地处理', {
      type: 'info',
    })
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
    ElMessage[res.data.closed ? 'success' : 'info'](
      res.data.closed ? '已处理' : '已处理部分，剩余项仍在待办中'
    )
    await load()
  } catch {
    /* 拦截器已提示 */
  } finally {
    handling.value = ''
  }
}

onMounted(load)

// 与侧边栏角标同频轮询：待办池惰性同步会随时新增/关闭条目，
// 列表若只在挂载时取数，会出现「角标 9、列表 7」的快照陈旧观感
let pollTimer: number | undefined
onMounted(() => {
  pollTimer = window.setInterval(() => load(true), 60000)
})
onUnmounted(() => window.clearInterval(pollTimer))
</script>

<style scoped>
.page {
  max-width: var(--page-max);
}
.page-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  flex-wrap: wrap;
  margin-bottom: 14px;
}
.page-title {
  margin: 0;
  font-size: var(--font-xl);
  font-weight: 600;
}

.buckets {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 14px;
}
.bucket {
  background: #fff;
  border: 1px solid var(--border-base);
  border-left: 3px solid var(--color-primary);
  border-radius: var(--radius-md);
  padding: 12px 14px;
  transition: box-shadow var(--dur-base) ease;
}
.bucket:hover {
  box-shadow: var(--shadow-card);
}
.bucket.danger {
  border-left-color: var(--color-danger);
}
.bucket.warn {
  border-left-color: var(--color-warning);
}
.bucket.zero {
  opacity: 0.6;
}
.bucket-label {
  font-size: var(--font-xs);
  color: var(--text-tertiary);
}
.bucket-value {
  font-size: 26px;
  font-weight: 600;
  color: var(--text-primary);
  line-height: 1.2;
}
.bucket-hint {
  font-size: 11px;
  color: var(--text-tertiary);
}

.filters {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
  margin-bottom: 12px;
}
.filter {
  padding: 5px 12px;
  border-radius: 999px;
  border: 1px solid var(--border-base);
  background: #fff;
  font-size: var(--font-xs);
  color: var(--text-secondary);
  cursor: pointer;
  transition: all var(--dur-fast) ease;
}
.filter:hover {
  border-color: var(--color-primary-border);
  color: var(--color-primary);
}
.filter.active {
  background: var(--color-primary-light);
  border-color: var(--color-primary-border);
  color: var(--color-primary);
  font-weight: 600;
}

.todo-list {
  list-style: none;
  margin: 0;
  padding: 0;
}
.group + .group {
  border-top: 8px solid var(--bg-page);
}
.group-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  padding: 10px var(--space-4);
  background: var(--bg-page);
}
.group-name {
  font-size: var(--font-sm);
  font-weight: 600;
  color: var(--text-secondary);
}

.not-connected {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
  padding: 10px var(--space-4);
  border-top: 1px solid var(--border-light);
  background: var(--color-warning-light);
  color: var(--color-warning-deep);
}
.pager {
  display: flex;
  justify-content: flex-end;
  padding: 10px var(--space-4);
  overflow-x: auto;
}

@media (max-width: 768px) {
  .page-head {
    align-items: flex-start;
    flex-direction: column;
  }
  /* 2×2 而不是 4 列挤成一排：数字是这页的主要信息，不能压到 60px 宽 */
  .buckets {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .bucket {
    padding: 10px 12px;
  }
  .bucket-value {
    font-size: 22px;
  }
  .pager {
    justify-content: center;
  }
}
</style>
