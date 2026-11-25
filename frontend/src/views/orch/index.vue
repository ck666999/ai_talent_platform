<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">任务编排</h2>
        <div class="t-xs t-tertiary">
          三条固定工作流：入职包 / 推荐包 / 季度盘点。结果须人工确认后才下发
        </div>
      </div>
      <el-button type="primary" @click="openCreate">
        <el-icon><Plus /></el-icon>新建任务
      </el-button>
    </div>

    <!-- 筛选 -->
    <div class="filters">
      <el-select v-model="filterType" placeholder="任务类型" clearable style="width: 160px" @change="reload">
        <el-option v-for="(v, k) in TYPE_NAMES" :key="k" :label="v" :value="k" />
      </el-select>
      <el-select v-model="filterStatus" placeholder="状态" clearable style="width: 140px" @change="reload">
        <el-option v-for="(v, k) in STATUS_NAMES" :key="k" :label="v" :value="k" />
      </el-select>
      <el-button @click="reload">刷新</el-button>
      <!-- [OR-1] 已取消任务默认隐藏（仅影响当前展示，数据与分页口径不变） -->
      <el-checkbox v-model="hideCancelled" size="small">隐藏已取消任务</el-checkbox>
    </div>

    <div class="card">
      <div v-if="loading" class="card-body">
        <div v-for="i in 4" :key="i" class="skeleton" style="height: 46px; margin-bottom: 8px"></div>
      </div>
      <div v-else-if="!rows.length" class="empty-block">
        <el-icon :size="26"><Connection /></el-icon>
        <div>还没有编排任务</div>
        <div class="t-xs">点击右上角「新建任务」，为员工生成入职包或为岗位生成推荐包</div>
      </div>
      <div class="table-scroll table-scroll--wide" v-else>
        <el-table :data="displayRows" style="width: 100%" :row-style="{ cursor: 'pointer' }" @row-click="openDetail">
          <el-table-column label="任务号" width="170">
            <template #default="{ row }"><span class="mono">{{ row.taskNo }}</span></template>
          </el-table-column>
          <el-table-column label="类型" width="140">
            <template #default="{ row }">{{ row.typeName }}</template>
          </el-table-column>
          <el-table-column label="对象" min-width="150">
            <template #default="{ row }">
              <!-- [GA-1] 业务名为主，原始 target_id 悬浮 chip 保留可追溯 -->
              <span :title="'对象 id：' + row.targetId">
                <b>{{ row.targetName || ('#' + row.targetId) }}</b>
                <span v-if="row.targetName" class="t-xs t-tertiary">#{{ row.targetId }}</span>
              </span>
            </template>
          </el-table-column>
          <el-table-column label="状态" width="120">
            <template #default="{ row }">
              <el-tag size="small" :type="statusType(row.status)" effect="light">
                {{ STATUS_NAMES[row.status] || row.status }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="创建人" width="110" prop="createdBy" />
          <el-table-column label="耗时" width="90">
            <template #default="{ row }">
              <span class="t-xs t-tertiary">{{ row.costMs ? (row.costMs / 1000).toFixed(1) + 's' : '—' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="创建时间" min-width="150">
            <template #default="{ row }">
              <span class="t-xs t-tertiary">{{ fmt(row.createdAt) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="" width="50">
            <template #default><el-icon class="t-tertiary"><ArrowRight /></el-icon></template>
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

    <!-- 新建 -->
    <el-dialog v-model="createVisible" title="新建编排任务" width="520px">
      <el-form :model="form" label-width="96px">
        <el-form-item label="任务类型">
          <el-select v-model="form.type" style="width: 100%" @change="onTypeChange">
            <el-option v-for="(v, k) in TYPE_NAMES" :key="k" :label="v" :value="k" />
          </el-select>
        </el-form-item>
        <el-form-item :label="targetLabel">
          <el-input v-model="form.targetId" :placeholder="targetPlaceholder" />
        </el-form-item>
        <el-form-item v-if="form.type === 'onboarding_package'" label="目标岗位">
          <el-input v-model="form.positionId" placeholder="岗位 ID，如 1" />
        </el-form-item>
        <el-alert
          type="info"
          :closable="false"
          show-icon
          :title="typeHint"
          style="margin-bottom: 6px"
        />
      </el-form>
      <template #footer>
        <el-button @click="createVisible = false">取消</el-button>
        <el-button type="primary" :loading="creating" @click="doCreate">创建并执行</el-button>
      </template>
    </el-dialog>

    <!-- 详情 -->
    <el-drawer v-model="detailVisible" size="640px" :title="detail ? detail.typeName + ' · ' + detail.taskNo : '任务详情'">
      <div v-if="detail" class="detail">
        <div class="detail-head">
          <el-tag :type="statusType(detail.status)" effect="light">{{ STATUS_NAMES[detail.status] }}</el-tag>
          <span class="t-xs t-tertiary">对象 {{ detail.targetName || '#' + detail.targetId }}
            <span v-if="detail.targetName" :title="'对象 id：' + detail.targetId">#{{ detail.targetId }}</span>
          </span>
          <span v-if="detail.costMs" class="t-xs t-tertiary">耗时 {{ (detail.costMs / 1000).toFixed(1) }}s</span>
        </div>

        <!-- 节点轨迹 -->
        <div class="block">
          <div class="block-title">节点轨迹</div>
          <div v-for="n in detail.nodes" :key="n.nodeKey" class="node-row">
            <span class="node-dot" :class="n.status" />
            <div class="node-main">
              <div class="node-name">
                {{ nodeLabel(n.nodeKey) }}
                <span class="node-seq t-xs t-tertiary">第 {{ n.seq }} 步</span>
              </div>
              <div v-if="n.errorMsg" class="node-err t-xs">{{ n.errorMsg }}</div>
              <div v-else-if="n.summary" class="node-summary t-xs t-tertiary">
                {{ summarize(n.summary) }}
              </div>
            </div>
            <span class="node-status t-xs" :class="n.status">{{ NODE_STATUS[n.status] || n.status }}</span>
          </div>
        </div>

        <!-- 结果 -->
        <div v-if="detail.result" class="block">
          <div class="block-title">执行结果</div>
          <!-- [OR-2] summary 可能是字符串（T3 盘点 todoTitle）：v-for 对字符串会逐字符迭代，必须按类型分流 -->
          <div v-if="summaryText" class="result-box">
            <div v-if="detail.result.period" class="res-row">
              <span class="res-key">盘点周期</span>
              <span class="res-val">{{ detail.result.period }}</span>
            </div>
            <div class="summary-text">{{ summaryText }}</div>
          </div>
          <div v-else-if="summaryRows.length" class="result-box">
            <div v-for="r in summaryRows" :key="r.k" class="res-row">
              <span class="res-key">{{ r.k }}</span>
              <span class="res-val">{{ r.v }}</span>
            </div>
          </div>
          <!-- T3：评级分布（S/A/B/C/D，与评级确认页同色系） -->
          <div v-if="gradeRows.length" class="dist">
            <div class="t-xs t-tertiary">评级分布：</div>
            <div class="dist-row">
              <span v-for="r in gradeRows" :key="r.k" class="dist-item">
                <el-tag size="small" :type="gradeTagType(r.k)" effect="light">{{ r.k }}</el-tag>
                {{ r.v }} 人
              </span>
            </div>
          </div>
          <!-- T3：缺口分布 -->
          <div v-if="gapRows.length" class="dist">
            <div class="t-xs t-tertiary">缺口分布：</div>
            <div class="dist-row">
              <span v-for="r in gapRows" :key="r.k" class="dist-item">
                <span class="gap-tag" :class="r.k">{{ GAP_NAMES[r.k] || r.k }}</span> {{ r.v }} 项
              </span>
            </div>
          </div>
          <!-- T3：维度缺口概览（热力图数据） -->
          <div v-if="dimRows.length" class="cands">
            <div class="t-xs t-tertiary">维度缺口概览：</div>
            <table class="dim-table">
              <thead>
                <tr><th>维度</th><th>严重</th><th>明显</th><th>轻微</th><th>无</th></tr>
              </thead>
              <tbody>
                <tr v-for="d in dimRows" :key="d.dimCode">
                  <td>{{ d.dimName || d.dimCode }}</td>
                  <td>{{ d.severe ?? 0 }}</td>
                  <td>{{ d.obvious ?? 0 }}</td>
                  <td>{{ d.slight ?? 0 }}</td>
                  <td>{{ d.none ?? 0 }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-if="detail.result.suggestedActions?.length" class="actions">
            <div class="t-xs t-tertiary">建议动作（需人工确认后执行）：</div>
            <div v-for="(a, i) in detail.result.suggestedActions" :key="i" class="action-item">· {{ a }}</div>
          </div>
          <div v-if="detail.result.topCandidates?.length" class="cands">
            <div class="t-xs t-tertiary">候选对比：</div>
            <div v-for="(c, i) in detail.result.topCandidates" :key="i" class="cand-row">
              <span class="cand-rank">{{ i + 1 }}</span>
              <span class="cand-name">{{ c.name }}</span>
              <span class="band" :class="c.gradeBand">{{ c.gradeBand }}</span>
              <span class="num">{{ c.totalScore }}</span>
            </div>
          </div>
        </div>

        <el-alert
          v-if="detail.status === 'pending_confirm'"
          type="warning"
          :closable="false"
          show-icon
          title="结果尚未下发。确认后才会生成待办通知相关人，AI 不直接改业务数据"
        />

        <div class="detail-actions">
          <el-button
            v-if="detail.canConfirm"
            type="primary"
            :loading="acting"
            @click="doAct('confirm')"
          >确认下发</el-button>
          <el-button v-if="detail.canResume" :loading="acting" @click="doAct('resume')">从失败节点续跑</el-button>
          <el-button v-if="detail.canCancel" :loading="acting" @click="doAct('cancel')">取消任务</el-button>
        </div>
      </div>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  cancelOrchTask,
  confirmOrchTask,
  createOrchTask,
  getOrchTask,
  listOrchTasks,
  resumeOrchTask,
  type OrchTaskDetail,
  type OrchTaskItem,
} from '@/api/orch'

const TYPE_NAMES: Record<string, string> = {
  onboarding_package: '新员工入职包',
  recommend_package: '候选人推荐包',
  quarterly_review: '季度能力盘点',
}
const STATUS_NAMES: Record<string, string> = {
  pending: '待执行',
  running: '执行中',
  pending_confirm: '待确认',
  done: '已完成',
  failed: '失败',
  cancelled: '已取消',
  interrupted: '已中断',
}
const NODE_STATUS: Record<string, string> = {
  pending: '待执行',
  running: '执行中',
  success: '成功',
  failed: '失败',
  skipped: '跳过',
}
const NODE_LABELS: Record<string, string> = {
  check_profile: '校验档案完整性',
  ability_baseline: '生成能力基线',
  match_position: '匹配目标岗位',
  gap_summary: '汇总能力缺口',
  package_list: '生成入职包清单',
  load_position: '读取岗位要求',
  search_candidates: '检索候选池',
  rank_candidates: '匹配排序',
  compare_summary: '生成对比摘要',
  collect_ratings: '拉取确认评级',
  aggregate_gaps: '聚合能力缺口',
  heatmap_data: '生成热力图数据',
  hr_todo: '生成 HR 待办',
}
const nodeLabel = (k: string) => NODE_LABELS[k] || k

const rows = ref<OrchTaskItem[]>([])
const loading = ref(true)
const filterType = ref('')
const filterStatus = ref('')
/** [OR-1] 已取消任务默认隐藏：纯展示层过滤，刷新/分页/详情等行为不变 */
const hideCancelled = ref(true)
const displayRows = computed(() =>
  hideCancelled.value ? rows.value.filter(r => r.status !== 'cancelled') : rows.value
)
const page = ref(1)
const pageSize = 20
const total = ref(0)

const createVisible = ref(false)
const creating = ref(false)
const form = ref({ type: 'onboarding_package', targetId: '', positionId: '' })

const detailVisible = ref(false)
const detail = ref<OrchTaskDetail | null>(null)
const acting = ref(false)

const statusType = (s: string) => {
  if (s === 'done') return 'success'
  if (s === 'pending_confirm') return 'warning'
  if (s === 'failed') return 'danger'
  if (s === 'running') return 'primary'
  return 'info'
}

const targetLabel = computed(() =>
  form.value.type === 'onboarding_package' ? '员工档案ID'
    : form.value.type === 'recommend_package' ? '岗位ID' : '盘点范围'
)
const targetPlaceholder = computed(() =>
  form.value.type === 'quarterly_review' ? '0 表示全公司，或填部门ID' : '请输入 ID'
)
const typeHint = ref('T1：档案 → 能力基线 → 匹配 → 缺口 → 入职包清单（需确认后下发）')

function onTypeChange() {
  form.value.targetId = ''
  form.value.positionId = ''
  typeHint.value =
    form.value.type === 'onboarding_package'
      ? 'T1：档案 → 能力基线 → 匹配 → 缺口 → 入职包清单（需确认后下发）'
      : form.value.type === 'recommend_package'
        ? 'T2：岗位 → 候选池（按你的数据权限）→ 排序 → 对比摘要（需确认后下发）'
        : 'T3：评级 → 缺口聚合 → 热力图 → HR 待办（结果进待办，不自动下发员工）'
}

function fmt(s: string | null) {
  if (!s) return '—'
  const d = new Date(s)
  return `${d.getMonth() + 1}-${String(d.getDate()).padStart(2, '0')} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

function summarize(summary: Record<string, any>) {
  const keys = Object.keys(summary).slice(0, 3)
  return keys.map((k) => {
    const v = summary[k]
    if (Array.isArray(v)) return `${k} ${v.length} 项`
    if (v && typeof v === 'object') return `${k} …`
    return `${k} ${v}`
  }).join(' · ')
}

// [OR-2] T3 的 result.summary 是字符串（todoTitle），按类型分流：字符串整段展示，对象才走 key-value 行
const summaryText = computed(() => {
  const s = detail.value?.result?.summary
  return typeof s === 'string' && s ? s : ''
})
const summaryRows = computed(() => {
  const s = detail.value?.result?.summary
  if (!s || typeof s !== 'object') return []
  return Object.entries(s).map(([k, v]) => ({
    k,
    v: v === null || v === undefined || v === '' ? '—' : String(v),
  }))
})
// 与评级确认页 ratings.vue 同一套档位色
const GRADE_TAG_TYPES: Record<string, string> = {
  S: 'success', A: 'success', B: 'primary', C: 'warning', D: 'danger',
}
const gradeTagType = (g: string) => GRADE_TAG_TYPES[g] || 'info'
const GAP_NAMES: Record<string, string> = { severe: '严重', obvious: '明显', slight: '轻微', none: '无缺口' }
const gradeRows = computed(() => {
  const d = detail.value?.result?.gradeDistribution
  return d && typeof d === 'object'
    ? Object.entries(d).map(([k, v]) => ({ k, v }))
    : []
})
const gapRows = computed(() => {
  const d = detail.value?.result?.gapDistribution
  return d && typeof d === 'object'
    ? Object.entries(d).map(([k, v]) => ({ k, v }))
    : []
})
const dimRows = computed<any[]>(() => {
  const d = detail.value?.result?.dimensions
  return Array.isArray(d) ? d : []
})

async function reload() {
  loading.value = true
  try {
    const res = await listOrchTasks({
      page: page.value,
      pageSize,
      type: filterType.value || undefined,
      status: filterStatus.value || undefined,
    })
    rows.value = res.data.list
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

function openCreate() {
  form.value = { type: 'onboarding_package', targetId: '', positionId: '' }
  onTypeChange()
  createVisible.value = true
}

async function doCreate() {
  if (!form.value.targetId) {
    ElMessage.warning('请填写对象 ID')
    return
  }
  if (form.value.type === 'onboarding_package' && !form.value.positionId) {
    ElMessage.warning('T1 需要目标岗位 ID')
    return
  }
  creating.value = true
  try {
    const params: Record<string, any> = {}
    if (form.value.positionId) params.positionId = form.value.positionId
    const res = await createOrchTask({
      type: form.value.type,
      targetId: form.value.targetId,
      params,
    })
    const d = res.data
    if (d.status === 'failed') {
      ElMessage.warning('任务中断，请查看详情并按提示补数据后续跑')
    } else {
      ElMessage.success('任务已执行，结果待确认')
    }
    createVisible.value = false
    await reload()
    if (d.id) openDetailById(String(d.id))
  } catch {
    /* 拦截器已提示 */
  } finally {
    creating.value = false
  }
}

function openDetail(row: OrchTaskItem) {
  openDetailById(row.id)
}

async function openDetailById(id: string) {
  try {
    const res = await getOrchTask(id)
    detail.value = res.data
    detailVisible.value = true
  } catch {
    /* 拦截器已提示 */
  }
}

async function doAct(action: 'confirm' | 'resume' | 'cancel') {
  if (!detail.value) return
  const labels = { confirm: '确认下发', resume: '从失败节点续跑', cancel: '取消任务' }
  try {
    await ElMessageBox.confirm(`确定${labels[action]}？`, labels[action], { type: 'warning' })
  } catch {
    return
  }
  acting.value = true
  try {
    if (action === 'confirm') await confirmOrchTask(detail.value.id)
    else if (action === 'resume') await resumeOrchTask(detail.value.id)
    else await cancelOrchTask(detail.value.id)
    ElMessage.success('操作成功')
    await openDetailById(detail.value.id)
    await reload()
  } catch {
    /* 拦截器已提示 */
  } finally {
    acting.value = false
  }
}

onMounted(reload)

// 从待办「去处理」跳转而来（/orchestrate/tasks/{id}）时直接打开该任务详情
const route = useRoute()
onMounted(() => {
  const id = route.params.id
  if (typeof id === 'string' && id) openDetailById(id)
})
</script>

<style scoped>
.page {
  max-width: var(--page-max);
}
.page-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  margin-bottom: 12px;
}
.page-title {
  margin: 0 0 4px;
  font-size: var(--font-xl);
  font-weight: 600;
}
.filters {
  display: flex;
  gap: 10px;
  margin-bottom: 12px;
}
.mono {
  font-family: ui-monospace, monospace;
  font-size: var(--font-xs);
}
.pager {
  display: flex;
  justify-content: flex-end;
  padding: 12px 16px;
}

.detail {
  padding: 0 4px;
}
.detail-head {
  display: flex;
  align-items: center;
  gap: 10px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--border-light);
}
.block {
  padding: 14px 0;
  border-bottom: 1px solid var(--border-light);
}
.block-title {
  font-size: var(--font-sm);
  font-weight: 600;
  margin-bottom: 10px;
  color: var(--text-primary);
}

.node-row {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 7px 0;
}
.node-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  margin-top: 5px;
  flex: 0 0 8px;
  background: var(--border-base);
}
.node-dot.success {
  background: var(--color-success);
}
.node-dot.failed {
  background: var(--color-danger);
}
.node-dot.running {
  background: var(--color-primary);
}
.node-main {
  flex: 1;
  min-width: 0;
}
.node-name {
  font-size: var(--font-sm);
  color: var(--text-primary);
}
.node-seq {
  margin-left: 6px;
}
.node-summary,
.node-err {
  margin-top: 3px;
  line-height: 1.5;
  word-break: break-all;
}
.node-err {
  color: var(--color-danger);
}
.node-status {
  flex: 0 0 auto;
}
.node-status.success {
  color: var(--color-success);
}
.node-status.failed {
  color: var(--color-danger);
}

.result-box {
  background: var(--bg-page);
  border-radius: var(--radius-md);
  padding: 10px 12px;
}
.res-row {
  display: flex;
  justify-content: space-between;
  padding: 4px 0;
  font-size: var(--font-sm);
}
.res-key {
  color: var(--text-tertiary);
}
.res-val {
  color: var(--text-primary);
  font-weight: 500;
}
.summary-text {
  font-size: var(--font-sm);
  color: var(--text-primary);
  line-height: 1.7;
  word-break: break-all;
}
.dist {
  margin-top: 10px;
}
.dist-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 16px;
  padding-top: 6px;
}
.dist-item {
  font-size: var(--font-sm);
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--text-secondary);
}
.gap-tag {
  padding: 1px 8px;
  border-radius: 999px;
  font-size: 11px;
}
.gap-tag.severe {
  background: #fef2f2;
  color: #b91c1c;
}
.gap-tag.obvious {
  background: #fffbeb;
  color: #b45309;
}
.gap-tag.slight {
  background: #eff6ff;
  color: #1d4ed8;
}
.gap-tag.none {
  background: #f0fdf4;
  color: #15803d;
}
.dim-table {
  width: 100%;
  margin-top: 6px;
  border-collapse: collapse;
  font-size: var(--font-xs);
}
.dim-table th,
.dim-table td {
  padding: 5px 8px;
  border-bottom: 1px dashed var(--border-light);
  text-align: left;
}
.dim-table th {
  color: var(--text-tertiary);
  font-weight: 500;
}
.actions {
  margin-top: 10px;
}
.action-item {
  font-size: var(--font-sm);
  color: var(--text-secondary);
  padding: 2px 0;
}
.cands {
  margin-top: 10px;
}
.cand-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 5px 0;
  font-size: var(--font-sm);
  border-bottom: 1px dashed var(--border-light);
}
.cand-rank {
  width: 18px;
  height: 18px;
  border-radius: 50%;
  background: var(--bg-hover);
  color: var(--text-secondary);
  font-size: 11px;
  display: flex;
  align-items: center;
  justify-content: center;
}
.cand-name {
  flex: 1;
}
.band {
  padding: 1px 8px;
  border-radius: 999px;
  font-size: 11px;
}
.band.high {
  background: #f0fdf4;
  color: #15803d;
}
.band.medium {
  background: #ecfeff;
  color: #0e7490;
}
.band.normal {
  background: #eff6ff;
  color: #1d4ed8;
}
.band.low {
  background: #f3f4f6;
  color: #6b7280;
}
.detail-actions {
  display: flex;
  gap: 10px;
  padding-top: 16px;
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
