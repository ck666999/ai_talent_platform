<template>
  <div class="page">
    <div class="page-head">
      <h2 class="page-title">操作日志</h2>
      <div class="page-actions">
        <span class="t-xs t-tertiary">谁在什么时间对什么做了什么 · 仅 HR 负责人与管理员可见</span>
      </div>
    </div>

    <div class="card">
      <!-- 筛选 -->
      <div class="filters">
        <el-date-picker
          v-model="dateRange"
          type="datetimerange"
          range-separator="→"
          start-placeholder="开始时间"
          end-placeholder="结束时间"
          style="width: 360px"
          value-format="YYYY-MM-DDTHH:mm:ss"
          @change="reload"
        />
        <el-select v-model="module" placeholder="模块" clearable style="width: 130px" @change="reload">
          <el-option v-for="m in MODULES" :key="m.value" :label="m.label" :value="m.value" />
        </el-select>
        <el-select v-model="action" placeholder="动作" clearable style="width: 110px" @change="reload">
          <el-option label="查询 read" value="read" />
          <el-option label="查询 query" value="query" />
          <el-option label="新增 create" value="create" />
          <el-option label="修改 update" value="update" />
          <el-option label="删除 delete" value="delete" />
          <el-option label="导出 export" value="export" />
          <el-option label="登录 login" value="login" />
        </el-select>
        <el-select v-model="result" placeholder="结果" clearable style="width: 110px" @change="reload">
          <el-option label="成功" value="success" />
          <el-option label="失败" value="fail" />
        </el-select>
        <el-select
          v-if="userOptions.length"
          v-model="userId"
          placeholder="操作人"
          clearable
          filterable
          style="width: 150px"
          @change="reload"
        >
          <el-option v-for="u in userOptions" :key="u.id" :label="u.name || u.username" :value="u.id" />
        </el-select>
        <el-button type="primary" @click="reload">查询</el-button>
        <div class="grow" />
        <span class="t-xs t-tertiary">共 {{ total }} 条</span>
      </div>

      <div class="table-scroll table-scroll--wide">
        <el-table v-loading="loading" :data="rows" style="width: 100%">
          <el-table-column label="时间" width="160">
            <template #default="{ row }">
              <span class="t-sm">{{ fmtTime(row.createdAt) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="操作人" width="150">
            <template #default="{ row }">
              <div class="user-cell">
                <b>{{ row.userName || row.userId || '—' }}</b>
                <span class="t-xs t-tertiary mono">{{ row.userRole || '' }}</span>
              </div>
            </template>
          </el-table-column>
          <el-table-column label="模块" width="140">
            <template #default="{ row }">
              <el-tag size="small" effect="plain">{{ moduleName(row.module) }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="动作" width="110">
            <template #default="{ row }">
              {{ ACTION_LABELS[row.action] || row.action }}
            </template>
          </el-table-column>
          <el-table-column label="对象" min-width="200">
            <template #default="{ row }">
              <span class="t-sm">{{ targetName(row.targetType) }}</span>
              <span v-if="row.targetId" class="t-xs t-tertiary mono"> #{{ row.targetId }}</span>
            </template>
          </el-table-column>
          <el-table-column label="结果" width="90">
            <template #default="{ row }">
              <el-tag size="small" :type="row.result === 'success' ? 'success' : 'danger'" effect="light">
                {{ row.result === 'success' ? '成功' : '失败' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="IP" width="130">
            <template #default="{ row }">
              <span class="t-xs t-tertiary mono">{{ row.ip || '—' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="追踪号" width="130">
            <template #default="{ row }">
              <span class="t-xs t-tertiary mono">{{ row.traceId || '—' }}</span>
            </template>
          </el-table-column>
        </el-table>
      </div>

      <div v-if="!loading && !rows.length" class="empty-block">
        <el-icon :size="26"><Document /></el-icon>
        <div>没有符合条件的日志</div>
        <div class="t-xs">放宽筛选条件试试</div>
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
import { onMounted, ref } from 'vue'
import { Document } from '@element-plus/icons-vue'
import { listLogs, type OperationLogItem } from '@/api/log'
import { listUsers } from '@/api/user'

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
const ACTION_LABELS: Record<string, string> = {
  read: '查询',
  query: '查询',
  create: '新增',
  update: '修改',
  delete: '删除',
  export: '导出',
  login: '登录',
}
const TARGET_LABELS: Record<string, string> = {
  talent: '人才档案',
  auth: '登录认证',
  'auth-applications': '权限申请',
  positions: '岗位模型',
  kb: '知识库',
  bi: '问数/报告',
  match: '人岗匹配',
  training: '培训任务',
  orchestrate: '任务编排',
  export: '数据导出',
  logs: '操作日志',
  notices: '通知公告',
  h5: 'H5 邀请',
  h5_candidate: '候选人档案',
  parse: '简历解析',
}
function targetName(t: string | null | undefined) {
  if (!t) return '—'
  return TARGET_LABELS[t] || t
}

const rows = ref<OperationLogItem[]>([])
const loading = ref(false)
const total = ref(0)
const page = ref(1)
const pageSize = 20

const dateRange = ref<[string, string] | null>(null)
const module = ref('')
const action = ref('')
const result = ref('')
const userId = ref('')
const userOptions = ref<Array<{ id: string; name?: string; username?: string }>>([])

function moduleName(m: string) {
  return MODULES.find((x) => x.value === m)?.label || m
}

function fmtTime(s: string | null) {
  if (!s) return '—'
  const d = new Date(s)
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getMonth() + 1}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`
}

async function loadUsers() {
  try {
    const res = await listUsers({ page: 1, page_size: 100 })
    userOptions.value = res.data.list || []
  } catch {
    userOptions.value = [] // 无 user:read 权限时静默降级为不带操作人筛选
  }
}

async function load() {
  loading.value = true
  try {
    const res = await listLogs({
      page: page.value,
      pageSize,
      startAt: dateRange.value?.[0] || undefined,
      endAt: dateRange.value?.[1] || undefined,
      userId: userId.value || undefined,
      action: action.value || undefined,
      module: module.value || undefined,
      result: result.value || undefined,
    })
    rows.value = res.data.list
    total.value = res.data.total
  } catch {
    rows.value = []
  } finally {
    loading.value = false
  }
}

function reload() {
  page.value = 1
  load()
}

function onPage(p: number) {
  page.value = p
  load()
}

onMounted(() => {
  load()
  loadUsers()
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
.filters {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--border-light, #e5e7eb);
  flex-wrap: wrap;
}
.grow {
  flex: 1;
}
.user-cell {
  display: flex;
  flex-direction: column;
  line-height: 1.35;
}
.pager {
  display: flex;
  justify-content: flex-end;
  padding: 12px 16px;
}

@media (max-width: 768px) {
  .filters :deep(.el-date-editor) {
    width: 100% !important;
  }
}
</style>
