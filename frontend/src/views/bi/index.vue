<template>
  <div class="page">
    <div class="page-head">
      <h2 class="page-title">智能问数</h2>
      <div class="t-xs t-tertiary">自然语言提问，基于预置指标口径返回表格与图表</div>
    </div>

    <div class="cols">
      <!-- 左侧：指标清单 -->
      <div class="card metrics-card">
        <div class="card-head"><span class="card-title">预置指标</span></div>
        <div class="card-body metrics-body">
          <div v-for="g in metricGroups" :key="g.groupCode" class="metric-group">
            <div class="group-title">{{ groupLabel(g.groupCode) }}</div>
            <div class="metric-items">
              <div
                v-for="m in g.metrics"
                :key="m.code"
                class="metric-item"
                :class="{ active: selectedMetric?.code === m.code }"
                @click="selectMetric(m)"
              >
                <span class="metric-name">{{ m.name }}</span>
                <span class="metric-scope t-xs t-tertiary">{{ scopeLabel(m.visibleScope) }}</span>
              </div>
            </div>
          </div>
          <div v-if="metricGroups.length === 0" class="t-xs t-tertiary">暂无可见指标</div>
        </div>
      </div>

      <!-- 中间：问数与结果 -->
      <div class="ask-card">
        <div class="card-head">
          <span class="card-title">提问</span>
          <div class="t-xs t-tertiary">一次一问，支持追问（最近3轮上下文）</div>
        </div>
        <div class="card-body">
          <el-input
            v-model="question"
            type="textarea"
            :rows="3"
            placeholder="例如：在职人数、本月流失率、学历分布"
            @keyup.enter="doAsk"
          />
          <div class="ask-actions">
            <el-button type="primary" :loading="asking" @click="doAsk">提问</el-button>
            <el-button @click="clearQuestion">清空</el-button>
          </div>

          <!-- 快捷指标 -->
          <div v-if="selectedMetric" class="quick-chip">
            <span class="t-xs t-tertiary">快捷：</span>
            <el-tag size="small" type="primary" @click="useMetric(selectedMetric)">{{ selectedMetric.name }}</el-tag>
          </div>

          <!-- 结果区 -->
          <div v-if="askResult" class="result-area">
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

          <!-- 问数历史 -->
          <div v-if="history.length" class="history-area">
            <div class="history-title">本次会话</div>
            <div class="history-list">
              <div
                v-for="(h, i) in history"
                :key="i"
                class="history-item"
                :class="{ refused: h.refused }"
                @click="reask(h.question)"
              >
                <div class="history-q">{{ h.question }}</div>
                <div class="history-a t-xs t-secondary">{{ truncate(h.message || '', 60) }}</div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  listMetrics,
  biAsk,
  type BiMetric,
  type BiAskData,
} from '@/api/bi'

const question = ref('')
const asking = ref(false)
const askResult = ref<BiAskData | null>(null)
const history = ref<any[]>([])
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

function selectMetric(m: BiMetric) {
  selectedMetric.value = m
  question.value = m.name
}

async function useMetric(m: BiMetric) {
  selectedMetric.value = m
  question.value = m.name
  await doAsk()
}

async function useMetricByCode(code: string) {
  const m = metrics.value.find(x => x.code === code)
  if (m) {
    selectedMetric.value = m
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
    const res = await biAsk(q)
    askResult.value = res.data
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
    cols.push({ prop: key, label: key, width: key.length * 14 + 60 })
  }
  tableColumns.value = cols
}

function clearQuestion() {
  question.value = ''
  askResult.value = null
  tableColumns.value = []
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
.cols {
  display: grid;
  grid-template-columns: 260px minmax(0, 1fr);
  gap: 12px;
  align-items: start;
}
@media (max-width: 1000px) {
  .cols {
    grid-template-columns: 1fr;
  }
}

/* 指标清单 */
.metrics-body {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.metric-group {
  margin-bottom: 6px;
}
.group-title {
  font-size: var(--font-xs);
  font-weight: 600;
  color: var(--text-tertiary);
  padding: 6px 12px;
  background: var(--bg-hover);
  border-radius: var(--radius-sm);
}
.metric-items {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
  gap: 8px;
  padding: 4px 12px 8px;
}
.metric-item {
  display: flex;
  flex-direction: column;
  justify-content: flex-start;
  align-items: flex-start;
  padding: 8px 10px;
  border: 1px solid var(--border-base);
  border-radius: var(--radius-sm);
  cursor: pointer;
  font-size: var(--font-sm);
  color: var(--text-secondary);
  background: #fff;
  transition: all var(--dur-fast) ease;
}
.metric-item:hover {
  border-color: var(--color-primary-border);
  color: var(--color-primary);
  box-shadow: var(--shadow-card);
}
.metric-item.active {
  background: var(--color-primary);
  border-color: var(--color-primary);
  color: #fff;
}
.metric-item.active .metric-scope {
  color: rgba(255, 255, 255, 0.8);
}
.metric-name {
  font-weight: 600;
  overflow-wrap: anywhere;
}
.metric-scope {
  font-size: 10px;
  opacity: 0.85;
  margin-top: 4px;
  overflow-wrap: anywhere;
}

/* 问数卡 */
.ask-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.el-input__textarea {
  font-size: var(--font-sm);
}
.ask-actions {
  display: flex;
  gap: 8px;
  margin-top: 6px;
}
.quick-chip {
  margin-top: 8px;
  padding: 6px 12px;
  background: var(--color-primary-light);
  border-radius: var(--radius-md);
  font-size: var(--font-xs);
  color: var(--color-primary);
}

/* 结果区 */
.result-area {
  margin-top: 10px;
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
.refuse-block el-button {
  font-size: var(--font-xs);
}
.result-table-wrap {
  margin-top: 8px;
}
.result-meta {
  margin-top: 6px;
}

/* 历史 */
.history-area {
  margin-top: 12px;
  border-top: 1px solid var(--border-light);
  padding-top: 10px;
}
.history-title {
  font-size: var(--font-sm);
  font-weight: 600;
  color: var(--text-secondary);
  margin-bottom: 6px;
}
.history-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.history-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 8px 12px;
  border: 1px solid var(--border-base);
  border-radius: var(--radius-md);
  cursor: pointer;
  font-size: var(--font-sm);
}
.history-item:hover {
  background: #fcfcfd;
}
.history-item.refused {
  border-left: 3px solid var(--color-danger);
  opacity: 0.85;
}
.history-q {
  font-weight: 600;
  color: var(--text-primary);
}
.history-a {
  color: var(--text-tertiary);
  white-space: pre-wrap;
}

@media (max-width: 768px) {
  /* 页头纵向堆叠：标题与操作按钮并排会互相挤压 */
  .page-head,
  .page-header {
    align-items: flex-start;
    flex-direction: column;
    gap: var(--space-2);
  }
  .page-actions {
    width: 100%;
    justify-content: flex-end;
  }
}
</style>
