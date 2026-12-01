<template>
  <div class="page">
    <div class="page-head">
      <h2 class="page-title">导出中心</h2>
      <div class="page-actions">
        <span class="t-xs t-tertiary">预检 → 确认 → 异步生成 → 下载 · 身份证 / 薪资 / 详细住址永不导出</span>
      </div>
    </div>

    <div class="card">
      <!-- 类型与筛选 -->
      <div class="new-section">
        <div class="type-row">
          <el-radio-group v-model="exportType" size="small" @change="resetPrep">
            <el-radio-button value="talent">人才档案</el-radio-button>
            <el-radio-button
              v-if="userStore.hasPerm('log:export')"
              value="log"
            >
              操作日志
            </el-radio-button>
          </el-radio-group>
        </div>

        <div class="filters">
          <template v-if="exportType === 'talent'">
            <el-input
              v-model="talentFilter.keyword"
              placeholder="姓名 / 公司 / 岗位"
              clearable
              style="width: 200px"
            />
            <el-select v-model="talentFilter.status" placeholder="状态" clearable style="width: 120px">
              <el-option label="正常" value="active" />
              <el-option label="待补全" value="incomplete" />
              <el-option label="待确认" value="pending_confirm" />
            </el-select>
            <el-select v-model="talentFilter.subjectType" placeholder="类型" clearable style="width: 110px">
              <el-option label="员工" value="employee" />
              <el-option label="候选人" value="candidate" />
            </el-select>
          </template>
          <template v-else>
            <el-select v-model="logFilter.module" placeholder="模块" clearable style="width: 130px">
              <el-option v-for="m in MODULES" :key="m.value" :label="m.label" :value="m.value" />
            </el-select>
            <el-select v-model="logFilter.action" placeholder="动作" clearable style="width: 110px">
              <el-option label="修改" value="update" />
              <el-option label="查询" value="read" />
              <el-option label="新增" value="create" />
              <el-option label="导出" value="export" />
            </el-select>
          </template>
          <el-button type="primary" :loading="preparing" @click="onPrepare">预检</el-button>
        </div>

        <!-- 预检结果：字段清单 + 行数 + 确认 -->
        <div v-if="prep" class="prep">
          <div class="prep-row">
            <span class="prep-label">预计导出</span>
            <b class="num">{{ prep.row_estimate }}</b> 行
            <span class="t-xs t-tertiary">（超过 5 万行会被拒绝，请加筛选条件）</span>
          </div>
          <div class="prep-row">
            <span class="prep-label">导出字段</span>
            <div class="field-tags">
              <el-tag v-for="f in prep.fields" :key="f" size="small" effect="plain">{{ FIELD_LABELS[f] || f }}</el-tag>
            </div>
          </div>
          <div class="prep-row">
            <span class="prep-label">不导出</span>
            <div class="field-tags">
              <el-tag v-for="f in prep.excluded_fields" :key="f" size="small" type="danger" effect="plain">
                {{ FIELD_LABELS[f] || f }}
              </el-tag>
            </div>
          </div>
          <div class="prep-row">
            <el-button type="primary" :loading="submitting" @click="onSubmit">
              确认导出（{{ FIELD_LABELS[exportType === 'talent' ? 'talent' : 'log'] }}）
            </el-button>
            <span class="t-xs t-tertiary">预检凭证 {{ Math.floor(prep.expires_in / 60) }} 分钟内有效，导出行为会记入操作日志</span>
          </div>
        </div>
      </div>

      <!-- 我的导出记录 -->
      <div class="table-scroll table-scroll--wide">
        <el-table v-loading="loading" :data="rows" style="width: 100%">
          <el-table-column label="任务号" width="100">
            <template #default="{ row }">
              <span class="mono">#{{ row.exportId }}</span>
            </template>
          </el-table-column>
          <el-table-column label="类型" width="110">
            <template #default="{ row }">
              <el-tag size="small" :type="row.exportType === 'talent' ? '' : 'info'" effect="plain">
                {{ row.exportType === 'talent' ? '人才档案' : '操作日志' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="状态" width="110">
            <template #default="{ row }">
              <el-tag size="small" :type="statusType(row.status)" effect="light">
                {{ STATUS_LABELS[row.status] || row.status }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="行数" width="90">
            <template #default="{ row }">
              <span class="num">{{ row.rowCount ?? '—' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="提交时间" width="150">
            <template #default="{ row }">
              <span class="t-xs t-tertiary">{{ fmtTime(row.createdAt) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="完成时间" width="150">
            <template #default="{ row }">
              <span class="t-xs t-tertiary">{{ fmtTime(row.finishedAt) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="失败原因" min-width="160">
            <template #default="{ row }">
              <span class="t-xs" style="color: var(--color-danger)">{{ row.lastError || '' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="110" align="right">
            <template #default="{ row }">
              <el-button
                v-if="row.status === 'pending' || row.status === 'running'"
                size="small"
                link
                type="primary"
                @click="refreshOne(row)"
              >
                刷新
              </el-button>
              <el-button
                v-else-if="row.downloadUrl"
                size="small"
                link
                type="primary"
                @click="download(row)"
              >
                下载 CSV
              </el-button>
            </template>
          </el-table-column>
        </el-table>
      </div>

      <div v-if="!loading && !rows.length" class="empty-block">
        <el-icon :size="26"><Download /></el-icon>
        <div>还没有导出记录</div>
        <div class="t-xs">在上方选择类型、设置筛选后点「预检」</div>
      </div>

      <div v-if="total > pageSize" class="pager">
        <el-pagination
          layout="prev, pager, next, total"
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
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Download } from '@element-plus/icons-vue'
import {
  prepareExport,
  submitTalentExport,
  submitLogExport,
  getExportStatus,
  listMyExports,
  type ExportPrepareData,
  type MyExportItem,
} from '@/api/export'
import { useUserStore } from '@/stores/user'

const userStore = useUserStore()

const MODULES = [
  { value: 'm1', label: 'M1 权限组织' },
  { value: 'm2', label: 'M2 人才档案' },
  { value: 'm3', label: 'M3 知识库' },
  { value: 'm4', label: 'M4 问数' },
  { value: 'm5', label: 'M5 测评' },
  { value: 'm6', label: 'M6 岗位培训' },
  { value: 'm7', label: 'M7 编排' },
  { value: 'm8', label: 'M8 工作台' },
]
const STATUS_LABELS: Record<string, string> = {
  pending: '排队中',
  running: '生成中',
  done: '已完成',
  failed: '失败',
  expired: '已过期',
}
const FIELD_LABELS: Record<string, string> = {
  name: '姓名', city: '城市', latest_company: '当前公司', latest_position: '当前职位',
  highest_edu: '最高学历', major: '专业', work_years: '工作年限', expect_position: '期望职位',
  phone: '手机号', email: '邮箱', phone_masked: '手机号(脱敏)',
  id_card: '身份证', current_salary: '当前薪资', expect_salary: '期望薪资', address_detail: '详细住址',
  time: '时间', user: '操作人', role: '角色', action: '动作', module: '模块',
  target: '对象', result: '结果', ip: 'IP',
  talent: '人才档案', log: '操作日志',
}

const exportType = ref('talent')
const talentFilter = ref<{ keyword: string; status: string; subjectType: string }>({
  keyword: '', status: '', subjectType: '',
})
const logFilter = ref<{ module: string; action: string }>({ module: '', action: '' })

const prep = ref<ExportPrepareData | null>(null)
const preparing = ref(false)
const submitting = ref(false)

const rows = ref<MyExportItem[]>([])
const loading = ref(false)
const page = ref(1)
const pageSize = 20
const total = ref(0)
let pollTimer: number | null = null

const currentQuery = computed(() =>
  exportType.value === 'talent'
    ? Object.fromEntries(Object.entries(talentFilter.value).filter(([, v]) => v))
    : Object.fromEntries(Object.entries(logFilter.value).filter(([, v]) => v))
)

function resetPrep() {
  prep.value = null
}

function statusType(s: string) {
  if (s === 'done') return 'success'
  if (s === 'failed') return 'danger'
  if (s === 'pending' || s === 'running') return 'warning'
  return 'info'
}

function fmtTime(s: string | null) {
  if (!s) return '—'
  const d = new Date(s)
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getMonth() + 1}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`
}

async function onPrepare() {
  preparing.value = true
  try {
    const res = await prepareExport(exportType.value, currentQuery.value)
    prep.value = res.data
  } finally {
    preparing.value = false
  }
}

async function onSubmit() {
  if (!prep.value) return
  submitting.value = true
  try {
    const submit = exportType.value === 'talent' ? submitTalentExport : submitLogExport
    const res = await submit(prep.value.confirm_token, currentQuery.value)
    ElMessage.success(`导出任务 #${res.data.export_id} 已提交，生成完成后可下载`)
    prep.value = null
    page.value = 1
    load()
  } finally {
    submitting.value = false
  }
}

async function load() {
  loading.value = true
  try {
    const res = await listMyExports({ page: page.value, pageSize })
    rows.value = res.data.list
    total.value = res.data.total
    // 存在未完成任务时自动轮询，全部完成后停止
    const hasActive = rows.value.some((r) => r.status === 'pending' || r.status === 'running')
    if (hasActive && !pollTimer) {
      pollTimer = window.setInterval(() => {
        load()
      }, 5000)
    } else if (!hasActive && pollTimer) {
      window.clearInterval(pollTimer)
      pollTimer = null
    }
  } finally {
    loading.value = false
  }
}

async function refreshOne(row: MyExportItem) {
  const res = await getExportStatus(row.exportId)
  row.status = res.data.status
  row.rowCount = res.data.row_count
  row.downloadUrl = res.data.download_url
  if (row.status === 'done' || row.status === 'failed') {
    ElMessage.success(`任务 #${row.exportId} ${STATUS_LABELS[row.status]}`)
    load()
  }
}

async function download(row: MyExportItem) {
  if (!row.downloadUrl) return
  const { default: request } = await import('@/api/index')
  // downloadUrl 形如 /api/v1/files/1，而 request 实例 baseURL 已是 /api/v1，需剥掉前缀避免双拼
  const path = row.downloadUrl.replace(/^\/api\/v1/, '')
  const res = await request.get(path, { responseType: 'blob' })
  const url = URL.createObjectURL(res as unknown as Blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `export_${row.exportId}.csv`
  a.click()
  URL.revokeObjectURL(url)
}

function onPage(p: number) {
  page.value = p
  load()
}

onMounted(load)
onBeforeUnmount(() => {
  if (pollTimer) window.clearInterval(pollTimer)
})
</script>

<style scoped>
.page {
  max-width: var(--page-max);
}
.page-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: var(--space-4, 16px);
}
.page-title {
  margin: 0;
  font-size: var(--font-xl, 20px);
  font-weight: 700;
}
.new-section {
  padding: 14px 16px;
  border-bottom: 1px solid var(--border-light, #e5e7eb);
}
.type-row {
  margin-bottom: 12px;
}
.filters {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.prep {
  margin-top: 14px;
  padding: 12px 14px;
  background: var(--bg-page, #f9fafb);
  border-radius: var(--radius-md, 8px);
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.prep-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.prep-label {
  flex: 0 0 70px;
  font-size: var(--font-xs, 12px);
  color: var(--text-tertiary, #6b7280);
}
.field-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.pager {
  display: flex;
  justify-content: flex-end;
  padding: 12px 16px;
}
@media (max-width: 768px) {
  .prep-row {
    flex-direction: column;
    align-items: flex-start;
  }
}
</style>
