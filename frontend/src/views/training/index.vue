<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">培训履历</h2>
        <div class="t-xs t-tertiary">
          员工自填 → HR/上级确认生效。学时分「申报」与「已校验」两类，报表不混算（M6.7）
        </div>
      </div>
      <el-button v-if="canSubmit" type="primary" @click="openCreate">
        <el-icon><Plus /></el-icon>提交培训记录
      </el-button>
    </div>

    <!-- 汇总条：两类学时分开统计，混算会让数据不可比 -->
    <div class="stat-grid">
      <div class="stat-tile">
        <span class="stat-tile-label">记录总数</span>
        <b class="stat-tile-value">{{ total }}</b>
      </div>
      <div class="stat-tile">
        <span class="stat-tile-label">待确认</span>
        <b class="stat-tile-value is-warn">{{ pendingCount }}</b>
      </div>
      <div class="stat-tile">
        <span class="stat-tile-label">已生效</span>
        <b class="stat-tile-value is-ok">{{ activeCount }}</b>
      </div>
      <div class="stat-tile">
        <span class="stat-tile-label">申报学时 / 已校验学时</span>
        <b class="stat-tile-value">
          {{ sumDeclared }}<span class="sum-sep"> / </span>{{ sumVerified }}
        </b>
        <span class="stat-tile-hint">两者不混算</span>
      </div>
    </div>

    <!-- 筛选 -->
    <div class="filters">
      <el-input
        v-model="filterProfileId"
        placeholder="按员工档案 ID 筛选"
        clearable
        style="width: 200px"
        @keyup.enter="reload"
        @clear="reload"
      />
      <el-select v-model="filterStatus" placeholder="状态" clearable style="width: 140px" @change="onFilterStatus">
        <el-option label="全部" value="" />
        <el-option label="待确认" value="pending" />
        <el-option label="已生效" value="active" />
        <el-option label="已撤销" value="revoked" />
      </el-select>
      <el-button type="primary" @click="reload">查询</el-button>
    </div>

    <div class="card">
      <div v-if="loading" class="card-body">
        <div v-for="i in 5" :key="i" class="skeleton" style="height: 52px; margin-bottom: 10px"></div>
      </div>
      <div v-else-if="!rows.length" class="card-body empty-block">
        <el-icon :size="26"><Reading /></el-icon>
        <div>暂无培训记录</div>
        <div class="t-xs">员工提交培训履历后，会出现在这里等待确认</div>
      </div>
      <div v-else class="table-scroll table-scroll--wide">
        <el-table :data="rows" style="width: 100%">
          <el-table-column label="培训名称" min-width="200">
            <template #default="{ row }">
              <div class="rec-name">{{ row.name }}</div>
              <div v-if="row.provider" class="t-xs t-tertiary">{{ row.provider }}</div>
            </template>
          </el-table-column>
          <el-table-column label="员工" width="110">
            <template #default="{ row }">
              {{ row.profileName || `档案 ${row.profileId}` }}
            </template>
          </el-table-column>
          <el-table-column label="培训期间" width="200">
            <template #default="{ row }">
              <span class="t-xs">{{ fmtRange(row.startDate, row.endDate) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="申报学时" width="100" align="right">
            <template #default="{ row }">
              <span class="num">{{ row.declaredHours ?? '—' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="已验证学时" width="110" align="right">
            <template #default="{ row }">
              <span class="num">{{ row.verifiedHours ?? '—' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="能力维度" width="110">
            <template #default="{ row }">
              {{ dimLabel(row.dimCode) }}
            </template>
          </el-table-column>
          <el-table-column label="状态" width="100">
            <template #default="{ row }">
              <el-tag size="small" :type="statusType(row.status)" effect="plain">
                {{ statusLabel(row.status) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="170" fixed="right">
            <template #default="{ row }">
              <template v-if="canConfirm">
                <el-button
                  v-if="row.status !== 'active'"
                  link
                  size="small"
                  type="primary"
                  @click="doConfirm(row, 'active')"
                >确认生效</el-button>
                <el-button
                  v-if="row.status !== 'revoked'"
                  link
                  size="small"
                  type="danger"
                  @click="doConfirm(row, 'revoked')"
                >撤销</el-button>
              </template>
              <span v-else class="t-xs t-tertiary">—</span>
            </template>
          </el-table-column>
        </el-table>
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

    <!-- 提交培训记录 -->
    <el-dialog v-model="createVisible" title="提交培训记录" width="540px">
      <el-form :model="form" label-width="100px">
        <el-form-item label="培训名称" required>
          <el-input v-model="form.name" placeholder="如：ISO9001 内审员培训" />
        </el-form-item>
        <el-form-item label="培训机构">
          <el-input v-model="form.provider" placeholder="如：市质量协会 / 内部培训" />
        </el-form-item>
        <el-form-item label="开始日期">
          <el-date-picker v-model="form.startDate" type="date" value-format="YYYY-MM-DD" placeholder="选择日期" />
        </el-form-item>
        <el-form-item label="结束日期">
          <el-date-picker v-model="form.endDate" type="date" value-format="YYYY-MM-DD" placeholder="选择日期" />
        </el-form-item>
        <el-form-item label="申报学时">
          <el-input-number v-model="form.hours" :min="0" :max="9999" :step="0.5" :precision="1" />
          <div class="t-xs t-tertiary">
            外链/线下培训需人工核验；「已校验学时」由系统内嵌播放器上报，员工不可自填
          </div>
        </el-form-item>
        <el-form-item label="能力维度">
          <el-select v-model="form.dimCode" placeholder="选填，用于对应到能力画像" clearable style="width: 100%">
            <el-option v-for="(v, k) in DIM_NAMES" :key="k" :label="v" :value="k" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="createVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="doCreate">提交</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  confirmTrainingRecord,
  createTrainingRecord,
  listTrainingRecords,
  type TrainingRecordItem,
} from '@/api/training'
import { useUserStore } from '@/stores/user'

const userStore = useUserStore()

// 六维能力（与后端 ability_service.DIM_NAMES 对齐）
const DIM_NAMES: Record<string, string> = {
  knowledge: '专业知识',
  analysis: '分析思维',
  communication: '沟通协作',
  experience: '实践经验',
  potential: '发展潜力',
  management: '管理能力',
}
const dimLabel = (c: string | null) => (c ? DIM_NAMES[c] || c : '—')

const STATUS_LABELS: Record<string, string> = {
  pending: '待确认',
  active: '已生效',
  revoked: '已撤销',
}
const statusLabel = (s: string) => STATUS_LABELS[s] || s
const statusType = (s: string) => (s === 'active' ? 'success' : s === 'revoked' ? 'danger' : 'warning')

const canSubmit = computed(() => userStore.hasPerm('training:self'))
const canConfirm = computed(() => userStore.hasPerm('training:confirm'))

const page = ref(1)
const pageSize = ref(20)
const total = ref(0)
const loading = ref(true)
const rows = ref<TrainingRecordItem[]>([])
const filterProfileId = ref('')
const filterStatus = ref('')

const createVisible = ref(false)
const saving = ref(false)
const form = reactive({
  name: '',
  provider: '',
  startDate: '',
  endDate: '',
  hours: 0,
  dimCode: '',
})

// 汇总（当前页数据；翻页只反映本页，故标注在界面上）
const pendingCount = computed(() => rows.value.filter((r) => r.status === 'pending').length)
const activeCount = computed(() => rows.value.filter((r) => r.status === 'active').length)
const sumDeclared = computed(() =>
  rows.value.reduce((a, r) => a + (r.declaredHours || 0), 0).toFixed(1)
)
const sumVerified = computed(() =>
  rows.value.reduce((a, r) => a + (r.verifiedHours || 0), 0).toFixed(1)
)

function fmtRange(s: string | null, e: string | null) {
  if (!s && !e) return '—'
  return `${s || '?'} ~ ${e || '?'}`
}

async function reload() {
  loading.value = true
  try {
    const res = await listTrainingRecords({
      page: page.value,
      pageSize: pageSize.value,
      profileId: filterProfileId.value.trim() || undefined,
    })
    let list = res.data.list
    // 后端未提供 status 过滤参数，这里本地筛（数据量小，可接受）
    if (filterStatus.value) list = list.filter((r) => r.status === filterStatus.value)
    rows.value = list
    total.value = res.data.total
  } catch {
    rows.value = []
  } finally {
    loading.value = false
  }
}

function onPage(p: number) {
  page.value = p
  reload()
}

function onFilterStatus() {
  page.value = 1
  reload()
}

function openCreate() {
  form.name = ''
  form.provider = ''
  form.startDate = ''
  form.endDate = ''
  form.hours = 0
  form.dimCode = ''
  createVisible.value = true
}

async function doCreate() {
  if (!form.name.trim()) {
    ElMessage.warning('请填写培训名称')
    return
  }
  if (form.startDate && form.endDate && form.startDate > form.endDate) {
    ElMessage.warning('结束日期不能早于开始日期')
    return
  }
  saving.value = true
  try {
    await createTrainingRecord({
      name: form.name.trim(),
      provider: form.provider || undefined,
      startDate: form.startDate || undefined,
      endDate: form.endDate || undefined,
      hours: form.hours || undefined,
      dimCode: form.dimCode || undefined,
    })
    ElMessage.success('培训记录已提交，等待确认生效')
    createVisible.value = false
    await reload()
  } catch {
    /* 拦截器已提示 */
  } finally {
    saving.value = false
  }
}

async function doConfirm(row: TrainingRecordItem, status: 'active' | 'revoked') {
  const label = status === 'active' ? '确认生效' : '撤销'
  try {
    await ElMessageBox.confirm(`确定${label}「${row.name}」这条培训记录吗？`, label, {
      type: 'warning',
      confirmButtonText: label,
    })
  } catch {
    return
  }
  try {
    await confirmTrainingRecord(row.id, status)
    ElMessage.success(`已${label}`)
    await reload()
  } catch {
    /* 拦截器已提示 */
  }
}

onMounted(reload)
</script>

<style scoped>
/* ===== [样张 A · 无卡画布流] 仅本页生效：去卡片外壳 + 连续白底画布 =====
   回退方式：删除本段带「样张 A」注释的规则即可恢复原卡片样式。 */
.page {
  max-width: none;
  margin: calc(var(--content-pad) * -1);
  padding: var(--content-pad) calc(var(--content-pad) + 8px) 32px;
  min-height: calc(100vh - var(--header-h) - var(--content-pad));
  background: #fff;
}
.page-head {
  margin-bottom: 0;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--border-light);
}

/* 样张 A：统计块去壳，改为一条浅色带内用竖线分栏 */
.page :deep(.stat-grid) {
  gap: 0;
  margin: 16px 0;
  padding: 14px 0;
  border-bottom: 1px solid var(--border-light);
}
.page :deep(.stat-tile) {
  background: transparent;
  border: none;
  border-radius: 0;
  padding: 0 var(--space-4);
  box-shadow: none;
}
.page :deep(.stat-tile:first-child) {
  padding-left: 0;
}
.page :deep(.stat-tile + .stat-tile) {
  border-left: 1px solid var(--border-light);
}

/* 样张 A：表格卡去壳，靠上方筛选区分区 */
.page :deep(.card) {
  background: transparent;
  border: none;
  border-radius: 0;
  box-shadow: none;
}
.page :deep(.card-body) {
  padding: 0;
}

.page-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: var(--space-3);
  flex-wrap: wrap;
}

.sum-sep {
  color: var(--text-disabled);
  font-weight: 400;
}

.filters {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
  align-items: center;
  margin-bottom: 14px; /* 样张 A：与表格区拉开呼吸 */
}

.rec-name {
  font-weight: 600;
  color: var(--text-primary);
}

.pager {
  display: flex;
  justify-content: flex-end;
  padding: 10px var(--space-4);
}

@media (max-width: 768px) {
  .page-head {
    align-items: flex-start;
    flex-direction: column;
  }
}
</style>
