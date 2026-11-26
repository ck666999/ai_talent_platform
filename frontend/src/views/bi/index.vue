<template>
  <div class="page">
    <div class="page-head">
      <h2 class="page-title">智能问数</h2>
      <div class="t-xs t-tertiary">自然语言提问，基于预置指标口径返回表格与图表</div>
    </div>

    <!-- ① 预置指标带：点击填入输入框，可组合 -->
    <div class="card metric-band">
      <div class="card-body metric-band-body">
        <div v-for="g in metricGroups" :key="g.groupCode" class="band-row">
          <span class="band-label">{{ groupLabel(g.groupCode) }}</span>
          <div class="band-chips">
            <span
              v-for="m in g.metrics"
              :key="m.code"
              class="metric-chip"
              :class="{ active: selectedName === m.name }"
              :title="'适用范围：' + scopeLabel(m.visibleScope)"
              @click="clickMetric(m)"
            >{{ m.name }}</span>
          </div>
        </div>
        <div v-if="metricGroups.length === 0" class="t-xs t-tertiary">暂无可见指标</div>
      </div>
    </div>

    <!-- ② 提问区：首屏主视觉 -->
    <div class="card ask-card">
      <div class="card-body">
        <el-input
          v-model="question"
          type="textarea"
          :rows="3"
          placeholder="例如：在职人数、本月流失率、学历分布（可点击上方指标直接填入）"
          @keyup.enter="doAsk"
          @input="onQuestionInput"
        />
        <div class="ask-actions">
          <span class="t-xs t-tertiary hint-text">一次一问，支持追问（最近3轮上下文）</span>
          <el-button @click="clearQuestion">清空</el-button>
          <el-button type="primary" :loading="asking" @click="doAsk">提问</el-button>
        </div>
      </div>
    </div>

    <!-- ③ 结果区：全宽承载 -->
    <div v-if="askResult" class="card result-card">
      <div class="card-body">
        <div class="result-head">
          <span class="result-title">{{ askResult.metricName || '问数结果' }}</span>
          <span v-if="askResult.refused" class="refuse-badge">已拒答</span>
        </div>

        <!-- 拒答提示 -->
        <div v-if="askResult.refused" class="refuse-block">
          <el-icon :size="20"><WarningFilled /></el-icon>
          <span>{{ askResult.message || '无法回答' }}</span>
          <el-button v-if="askResult.metricCode" size="small" @click="useMetricByCode(askResult.metricCode)">查看该指标口径</el-button>
        </div>

        <!-- 表格结果 -->
        <div v-else-if="askResult.data && askResult.data.length" class="result-table-wrap">
          <div class="table-scroll">
            <el-table :data="askResult.data" style="width: 100%" size="small">
              <el-table-column
                v-for="(col, idx) in tableColumns"
                :key="idx"
                :prop="col.prop"
                :label="col.label"
                :width="col.width"
                :align="col.numeric ? 'right' : 'left'"
              />
            </el-table>
          </div>
          <div class="result-meta t-xs t-tertiary">
            行数：{{ askResult.rowCount }} · 耗时：{{ askResult.latencyMs }}ms ·
            {{ askResult.groupBy ? '分组查询' : '标量查询' }}
          </div>
        </div>

        <!-- 空结果 -->
        <div v-else-if="!askResult.refused" class="empty-block">
          <el-icon :size="24"><ChatLineRound /></el-icon>
          <div>暂无结果</div>
        </div>
      </div>
    </div>

    <!-- 问数历史：紧凑 chip 行，点击重问 -->
    <div v-if="history.length" class="history-bar">
      <span class="t-xs t-tertiary">本次会话：</span>
      <span
        v-for="(h, i) in history"
        :key="i"
        class="history-chip"
        :class="{ refused: h.refused }"
        :title="(h.message || '') + '（点击重新提问）'"
        @click="reask(h.question)"
      >{{ truncate(h.question, 18) }}</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  listMetrics,
  biAsk,
  biFollowup,
  type BiMetric,
  type BiAskData,
} from '@/api/bi'

const question = ref('')
const asking = ref(false)
const askResult = ref<BiAskData | null>(null)
const history = ref<any[]>([])
// 会话 ID：首次问数由后端生成，后续追问复用同一 ID（契约 1.14 最近 3 轮上下文）
const sessionId = ref<string | null>(null)
const selectedMetric = ref<BiMetric | null>(null)
const metrics = ref<BiMetric[]>([])
const metricGroups = ref<any[]>([])

const GROUP_LABELS: Record<string, string> = {
  scale: '人力规模',
  flow: '流动',
  structure: '结构',
  salary: '薪酬',
  recruit: '招聘',
}

const groupLabel = (code: string) => GROUP_LABELS[code] || code

const SCOPE_LABELS: Record<string, string> = {
  mgmt: '管理层',
  hr_lead: 'HR负责人',
  biz_lead: '业务负责人',
  all: '全员',
}
const scopeLabel = (s: string) => {
  return s.split(',').map(x => SCOPE_LABELS[x.trim()] || x).join('、')
}

const NUMERIC_HINTS = ['率', '数', '比', '分', '额', '占比', '周期', 'count', 'rate', 'avg', 'sum']

const tableColumns = ref<any[]>([])

async function loadMetrics() {
  try {
    const res = await listMetrics()
    metrics.value = res.data.metrics
    metricGroups.value = res.data.groups
  } catch {
    /* 拦截器已提示 */
  }
}

// 指标 chip 单选替换：点击=输入框替换为该指标；再点同一个=取消；
// 手动编辑输入框时，仅当内容恰为某指标名时保持高亮
const selectedName = ref<string>('')

function onQuestionInput() {
  const q = question.value.trim()
  selectedName.value = metrics.value.find((m) => m.name === q)?.name || ''
}

function clickMetric(m: BiMetric) {
  if (selectedName.value === m.name) {
    selectedName.value = ''
    question.value = ''
  } else {
    selectedName.value = m.name
    question.value = m.name
  }
}

async function useMetric(m: BiMetric) {
  selectedMetric.value = m
  selectedName.value = m.name
  question.value = m.name
  await doAsk()
}

async function useMetricByCode(code: string) {
  const m = metrics.value.find(x => x.code === code)
  if (m) {
    selectedMetric.value = m
    selectedName.value = m.name
    question.value = m.name
    await doAsk()
  }
}

async function doAsk() {
  const q = question.value.trim()
  if (!q) {
    ElMessage.warning('请输入问题')
    return
  }
  asking.value = true
  try {
    // 首次问数走 /bi/ask；已有 sessionId 则走追问接口，保持会话上下文连续
    const res = sessionId.value
      ? await biFollowup(sessionId.value, q)
      : await biAsk(q)
    askResult.value = res.data
    if (res.data.sessionId) sessionId.value = res.data.sessionId
    if (res.data.data && res.data.data.length) {
      buildColumns(res.data.data[0])
    }
    // 相同问题去重：移除旧条目，最新一次置顶（会话上限仍为 10）
    history.value = history.value.filter((h) => h.question !== q)
    history.value.unshift({
      question: q,
      message: askResult.value.message || '',
      refused: askResult.value.refused,
    })
    if (history.value.length > 10) history.value.pop()
  } catch {
    /* 拦截器已提示 */
  } finally {
    asking.value = false
  }
}

function buildColumns(firstRow: any) {
  const cols: any[] = []
  for (const key of Object.keys(firstRow)) {
    const numeric = typeof firstRow[key] === 'number' || NUMERIC_HINTS.some((h) => key.includes(h))
    cols.push({ prop: key, label: key, width: key.length * 14 + 60, numeric })
  }
  tableColumns.value = cols
}

function clearQuestion() {
  question.value = ''
  selectedName.value = ''
  askResult.value = null
  tableColumns.value = []
  sessionId.value = null // 清空即开启新会话，下一次问数重新生成 sessionId
}

function reask(q: string) {
  question.value = q
  doAsk()
}

function truncate(s: string, n: number) {
  return s.length > n ? s.slice(0, n) + '…' : s
}

onMounted(loadMetrics)
</script>

<style scoped>
.page {
  max-width: var(--page-max);
}
.page-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: 14px;
}
.page-title {
  margin: 0;
  font-size: var(--font-xl);
  font-weight: 600;
}

/* ① 指标带：分组名与 chips 基线对齐，分组间 12px */
.metric-band-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.band-row {
  display: flex;
  align-items: baseline;
  gap: 12px;
}
.band-label {
  flex: 0 0 64px;
  font-size: var(--font-xs);
  color: var(--text-tertiary);
  text-align: right;
}
.band-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  min-width: 0;
}
.metric-chip {
  display: inline-block;
  padding: 4px 14px;
  border: 1px solid var(--color-primary-border);
  background: var(--color-primary-light);
  color: var(--color-primary);
  border-radius: 999px;
  font-size: var(--font-sm);
  cursor: pointer;
  transition: all var(--dur-fast) ease;
  white-space: nowrap;
}
.metric-chip:hover {
  background: var(--color-primary);
  border-color: var(--color-primary);
  color: #fff;
}
.metric-chip.active {
  background: var(--color-primary);
  border-color: var(--color-primary);
  color: #fff;
  font-weight: 600;
}

/* ② 提问区：主视觉，按钮右对齐与输入框右缘对齐 */
.ask-card {
  margin-top: 12px;
}
.ask-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 8px;
}
.hint-text {
  margin-right: auto;
}

/* ③ 结果区：全宽 */
.result-card {
  margin-top: 16px;
}
.result-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 8px;
}
.result-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
}
.refuse-badge {
  font-size: 11px;
  padding: 2px 6px;
  border-radius: 4px;
  background: var(--color-danger-light);
  color: var(--color-danger);
}
.refuse-block {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px;
  background: #fef2f2;
  border: 1px solid #fecaca;
  border-radius: var(--radius-md);
  color: #991b1b;
  font-size: var(--font-sm);
}
.result-table-wrap {
  margin-top: 8px;
}
.result-meta {
  margin-top: 6px;
  font-variant-numeric: tabular-nums;
}

/* 历史：紧凑 chip 行 */
.history-bar {
  margin-top: 16px;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.history-chip {
  display: inline-block;
  padding: 3px 12px;
  border: 1px solid var(--border-base);
  border-radius: 999px;
  background: #fff;
  font-size: var(--font-xs);
  color: var(--text-secondary);
  cursor: pointer;
  transition: all var(--dur-fast) ease;
}
.history-chip:hover {
  border-color: var(--color-primary-border);
  color: var(--color-primary);
  background: var(--color-primary-light);
}
.history-chip.refused {
  border-left: 3px solid var(--color-danger);
  opacity: 0.85;
}

.empty-block {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  color: var(--text-tertiary);
  padding: 24px 0;
}

@media (max-width: 768px) {
  /* 页头纵向堆叠：标题与操作按钮并排会互相挤压 */
  .page-head,
  .page-header {
    align-items: flex-start;
    flex-direction: column;
    gap: var(--space-2);
  }
  .band-row {
    flex-direction: column;
    gap: 6px;
  }
  .band-label {
    text-align: left;
  }
}
</style>
