<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">月度数据报告</h2>
        <div class="t-xs t-tertiary">
          固定模板 + 一键生成。只做数据陈述与客观归因提示，不做决策建议；每条结论附口径来源（M4.4）
        </div>
      </div>
    </div>

    <!-- 生成区 -->
    <div class="card gen-card">
      <div class="card-head"><span class="card-title">生成月报</span></div>
      <div class="card-body">
        <div class="gen-row">
          <el-date-picker
            v-model="period"
            type="month"
            value-format="YYYY-MM"
            placeholder="选择报告期间"
            :clearable="false"
            style="width: 180px"
          />
          <el-button type="primary" :loading="generating" @click="doGenerate">
            <el-icon><DocumentAdd /></el-icon>一键生成
          </el-button>
          <span class="t-xs t-tertiary">
            生成时按当前数据快照聚合；仅管理层与 HR 负责人可生成
          </span>
        </div>
      </div>
    </div>

    <!-- 报告历史 -->
    <div class="card">
      <div class="card-head">
        <span class="card-title">报告历史（{{ reports.length }}）</span>
        <el-button size="small" @click="loadReports">刷新</el-button>
      </div>
      <div v-if="loading" class="card-body">
        <div v-for="i in 4" :key="i" class="skeleton" style="height: 48px; margin-bottom: 8px"></div>
      </div>
      <div v-else-if="!reports.length" class="card-body empty-block">
        <el-icon :size="26"><Document /></el-icon>
        <div>还没有生成过月报</div>
        <div class="t-xs">选择报告期间后点「一键生成」</div>
      </div>
      <div v-else class="table-scroll">
        <el-table :data="reports" style="width: 100%">
          <el-table-column label="报告期间" width="130">
            <template #default="{ row }">
              <span class="period-tag">{{ row.period }}</span>
            </template>
          </el-table-column>
          <el-table-column label="报告编号" width="120">
            <template #default="{ row }">
              <span class="mono">RPT{{ String(row.id).padStart(4, '0') }}</span>
            </template>
          </el-table-column>
          <el-table-column label="生成时间" min-width="170">
            <template #default="{ row }">{{ fmtTime(row.createdAt) }}</template>
          </el-table-column>
          <el-table-column label="文件" width="100">
            <template #default="{ row }">
              <el-tag v-if="row.hasFile" size="small" type="success" effect="plain">已归档</el-tag>
              <span v-else class="t-xs t-tertiary">在线查看</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="200" fixed="right">
            <template #default="{ row }">
              <el-button link size="small" type="primary" @click="openReport(row)">
                查看报告
              </el-button>
              <el-button link size="small" @click="doExport(row)">导出</el-button>
            </template>
          </el-table-column>
        </el-table>
      </div>
    </div>

    <!-- 报告详情抽屉 -->
    <el-drawer v-model="drawerVisible" size="720px" :title="`月度报告 · ${detail?.period || ''}`">
      <div v-if="detailLoading" class="card-body">
        <div v-for="i in 3" :key="i" class="skeleton" style="height: 70px; margin-bottom: 10px"></div>
      </div>
      <div v-else-if="detail" class="report-body">
        <!-- 概况：可用 / 待落地分开统计，避免让人误以为「没数据」 -->
        <div class="stat-grid">
          <div class="stat-tile">
            <span class="stat-tile-label">指标总数</span>
            <b class="stat-tile-value">{{ detail.metrics.length }}</b>
          </div>
          <div class="stat-tile">
            <span class="stat-tile-label">已出数</span>
            <b class="stat-tile-value is-ok">{{ availableMetrics.length }}</b>
          </div>
          <div class="stat-tile">
            <span class="stat-tile-label">待补充字段</span>
            <b class="stat-tile-value is-warn">{{ blockedMetrics.length }}</b>
          </div>
          <div class="stat-tile">
            <span class="stat-tile-label">生成时间</span>
            <b class="stat-tile-value ov-time">{{ fmtTime(detail.generatedAt) }}</b>
          </div>
        </div>

        <el-alert
          v-if="blockedMetrics.length"
          type="warning"
          :closable="false"
          show-icon
          class="block-alert"
          title="部分指标因档案缺少入职/离职日期等字段暂无法计算，已在下方标注，不做估算"
        />

        <!-- 按指标组分组 -->
        <div v-for="g in groupedMetrics" :key="g.groupCode" class="group-block">
          <div class="group-head">
            <span class="group-name">{{ groupLabel(g.groupCode) }}</span>
            <span class="t-xs t-tertiary">{{ g.availableCount }} / {{ g.metrics.length }} 项可出数</span>
          </div>
          <div class="metric-grid">
            <div
              v-for="m in g.metrics"
              :key="m.code"
              class="metric-card"
              :class="{ blocked: m.refused }"
            >
              <div class="mc-name">{{ m.name }}</div>
              <div v-if="!m.refused" class="mc-value num">
                {{ fmtValue(m) }}
                <span v-if="m.rowCount > 1" class="mc-rows">{{ m.rowCount }} 行</span>
              </div>
              <div v-else class="mc-blocked">待补充字段</div>
              <div class="mc-caliber t-xs t-tertiary">{{ caliberOf(m.code) }}</div>
            </div>
          </div>
        </div>

        <div class="foot-note t-xs t-tertiary">
          本报告仅呈现数据快照，不含预测与决策建议；指标口径以系统预置为准，口径变更需走需求变更评估（M4.7）。
        </div>
      </div>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  exportReport,
  exportReportXlsx,
  generateReport,
  listMetrics,
  listReports,
  type BiMetric,
  type BiReportItem,
} from '@/api/bi'

const GROUP_LABELS: Record<string, string> = {
  scale: '人力规模',
  flow: '人员流动',
  structure: '结构分布',
  salary: '薪酬',
  recruit: '招聘',
}
const groupLabel = (c: string) => GROUP_LABELS[c] || c

const period = ref(new Date().toISOString().slice(0, 7))
const generating = ref(false)
const loading = ref(true)
const reports = ref<BiReportItem[]>([])

const drawerVisible = ref(false)
const detailLoading = ref(false)
const detail = ref<any>(null)

// 指标元数据（拿口径文案）
const metricMeta = ref<Record<string, BiMetric>>({})

const availableMetrics = computed(() => (detail.value?.metrics || []).filter((m: any) => !m.refused))
const blockedMetrics = computed(() => (detail.value?.metrics || []).filter((m: any) => m.refused))

const groupedMetrics = computed(() => {
  const ms = detail.value?.metrics || []
  const map = new Map<string, any[]>()
  ms.forEach((m: any) => {
    const g = m.groupCode || 'other'
    if (!map.has(g)) map.set(g, [])
    map.get(g)!.push(m)
  })
  return Array.from(map.entries()).map(([groupCode, metrics]) => ({
    groupCode,
    metrics,
    availableCount: metrics.filter((m) => !m.refused).length,
  }))
})

function caliberOf(code: string) {
  return metricMeta.value[code]?.caliber || ''
}

function fmtValue(m: any) {
  const d = m.data
  if (!Array.isArray(d) || !d.length) return '—'
  const first = d[0]
  if (first && typeof first === 'object') {
    const k = Object.keys(first).find((x) => x !== 'label' && x !== 'band')
    if (!k) return '—'
    return String(first[k] ?? '—')
  }
  return String(first)
}

function fmtTime(s: string | null) {
  if (!s) return '—'
  const d = new Date(s)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

async function loadMetricsMeta() {
  try {
    const res = await listMetrics()
    const map: Record<string, BiMetric> = {}
    res.data.metrics.forEach((m) => (map[m.code] = m))
    metricMeta.value = map
  } catch {
    metricMeta.value = {}
  }
}

async function loadReports() {
  loading.value = true
  try {
    const res = await listReports()
    reports.value = res.data.list
  } catch {
    reports.value = []
  } finally {
    loading.value = false
  }
}

async function doGenerate() {
  if (!period.value) {
    ElMessage.warning('请选择报告期间')
    return
  }
  generating.value = true
  try {
    const res = await generateReport(undefined, period.value)
    ElMessage.success(`月报已生成（${res.data.period}）`)
    await loadReports()
    // 生成后直接打开，省掉一次点击
    const created = reports.value.find((r) => r.id === res.data.reportId)
    if (created) openReport(created)
  } catch {
    /* 拦截器已提示 */
  } finally {
    generating.value = false
  }
}

async function openReport(row: BiReportItem) {
  drawerVisible.value = true
  detailLoading.value = true
  detail.value = null
  try {
    const res = await exportReport(Number(row.id))
    detail.value = res.data.content
  } catch {
    drawerVisible.value = false
  } finally {
    detailLoading.value = false
  }
}

/** 导出 Excel：后端 openpyxl 生成 .xlsx（指标总览 + 行对象指标明细 Sheet） */
async function doExport(row: BiReportItem) {
  try {
    const res = await exportReportXlsx(Number(row.id))
    const blob = new Blob([res.data], {
      type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `月报_${row.period}.xlsx`
    a.click()
    URL.revokeObjectURL(url)
    ElMessage.success('报告已导出（Excel）')
  } catch {
    /* 拦截器已提示 */
  }
}

onMounted(() => {
  loadMetricsMeta()
  loadReports()
})
</script>

<style scoped>
.page {
  max-width: var(--page-max);
}
.page-head {
  margin-bottom: 14px;
}

.gen-card {
  margin-bottom: 14px;
}
.gen-row {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.period-tag {
  font-family: ui-monospace, monospace;
  font-size: var(--font-xs);
  background: var(--color-primary-light);
  color: var(--color-primary);
  padding: 2px 8px;
  border-radius: var(--radius-sm);
  font-weight: 600;
}
.mono {
  font-family: ui-monospace, monospace;
  font-size: var(--font-xs);
  color: var(--text-secondary);
}

/* 抽屉 */
.report-body {
  padding: 0 4px 24px;
}
.ov-time {
  font-size: var(--font-sm) !important;
  font-weight: 500;
}

.block-alert {
  margin-bottom: 14px;
}

.group-block {
  margin-bottom: 18px;
}
.group-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--border-light);
  margin-bottom: 10px;
}
.group-name {
  font-size: var(--font-base);
  font-weight: 600;
  color: var(--text-primary);
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(190px, 1fr));
  gap: 10px;
}
.metric-card {
  border: 1px solid var(--border-base);
  border-radius: var(--radius-md);
  padding: 12px;
  background: var(--bg-card);
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.metric-card.blocked {
  background: var(--bg-page);
  border-style: dashed;
}
.mc-name {
  font-size: var(--font-sm);
  color: var(--text-secondary);
}
.mc-value {
  font-size: 22px;
  font-weight: 600;
  color: var(--text-primary);
  line-height: 1.2;
}
.mc-rows {
  font-size: 11px;
  font-weight: 400;
  color: var(--text-tertiary);
  margin-left: 6px;
}
.mc-blocked {
  font-size: var(--font-sm);
  color: var(--text-disabled);
}
.mc-caliber {
  line-height: 1.5;
}

.foot-note {
  margin-top: 8px;
  padding-top: 12px;
  border-top: 1px solid var(--border-light);
  line-height: 1.6;
}

@media (max-width: 768px) {
  .metric-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
