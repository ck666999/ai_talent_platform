<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">发起测评</h2>
        <div class="t-xs t-tertiary">选择试卷与人员（员工或候选人），生成测评任务；被测评者凭一次性链接作答</div>
      </div>
      <el-button type="primary" @click="openCreateDialog">
        <el-icon><Plus /></el-icon>发起新测评
      </el-button>
    </div>

    <!-- 测评任务列表 -->
    <div class="card list-card">
      <div v-if="loading" class="card-body">
        <div v-for="i in 5" :key="i" class="skeleton" style="height: 52px; margin-bottom: 10px"></div>
      </div>
      <div v-else-if="!tasks.length" class="card-body empty-block">
        <el-icon :size="26"><ChatLineRound /></el-icon>
        <div>暂无测评任务</div>
        <div class="t-xs">点击「发起新测评」为人员创建测评任务</div>
      </div>
      <div class="table-scroll table-scroll--wide" v-else>
        <el-table :data="tasks" style="width: 100%">
          <el-table-column label="任务号" width="150">
            <template #default="{ row }">{{ row.taskNo }}</template>
          </el-table-column>
          <el-table-column label="批次" min-width="160">
            <template #default="{ row }">{{ row.batchName }}</template>
          </el-table-column>
          <el-table-column label="人员" width="120">
            <template #default="{ row }">{{ row.profileName }}</template>
          </el-table-column>
          <el-table-column label="状态" width="100">
            <template #default="{ row }">
              <el-tag size="small" :type="statusType(row.status)" effect="light">
                {{ statusLabel(row.status) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="得分" width="90">
            <template #default="{ row }">
              <span v-if="row.score !== undefined">{{ row.score }} 分</span>
              <span v-else>-</span>
            </template>
          </el-table-column>
          <el-table-column label="等级" width="90">
            <template #default="{ row }">
              <span v-if="row.grade">{{ row.grade }}</span>
              <span v-else>-</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="200" fixed="right">
            <template #default="scope">
              <el-button link size="small" @click="copyLink(scope.row)">复制答题链接</el-button>
              <el-button link size="small" type="danger" @click="deleteTask(scope.row.id)">删除</el-button>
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

    <!-- 发起测评对话框 -->
    <el-dialog
      v-model="dialogVisible"
      :title="`发起${dialogMode === 'create' ? '' : '编辑'}测评`"
      width="560px"
      class="exam-task-create-dialog"
    >
      <el-form :model="form" label-width="100px" :rules="rules">
        <el-form-item label="批次名称" prop="batchName">
          <el-input v-model="form.batchName" placeholder="如：2026 Q3 技术能力测评" />
        </el-form-item>
        <el-form-item label="试卷 ID" prop="paperId">
          <el-select
            v-model="form.paperId"
            placeholder="选择已生成的试卷（也可直接填 ID）"
            filterable
            allow-create
            default-first-option
            clearable
            style="width: 100%"
          >
            <el-option
              v-for="p in paperOptions"
              :key="p.paperId"
              :label="`#${p.paperId} ${p.name}（${p.questionCount} 题）`"
              :value="p.paperId"
            />
          </el-select>
          <div class="t-xs t-tertiary">不填则按下方类别自动组卷；去「规则组卷」页可生成并查看试卷</div>
        </el-form-item>
        <el-form-item label="题目类别">
          <el-select v-model="form.category">
            <el-option label="技术类" value="tech" />
            <el-option label="销售类" value="sales" />
            <el-option label="职能类" value="function" />
            <el-option label="管理类" value="management" />
          </el-select>
        </el-form-item>
        <el-form-item label="题目数量">
          <el-input-number v-model="form.questionCount" :min="3" :max="100" :step="1" />
        </el-form-item>
        <el-form-item label="人员类型">
          <el-select v-model="personType" style="width: 100%" @change="onPersonTypeChange">
            <el-option label="全部（员工 + 候选人）" value="all" />
            <el-option label="仅员工" value="employee" />
            <el-option label="仅候选人" value="candidate" />
          </el-select>
        </el-form-item>
        <el-form-item label="选择人员" prop="profileIds">
          <el-select
            v-model="form.profileIds"
            multiple
            filterable
            clearable
            collapse-tags
            :collapse-tags-tooltip="true"
            :loading="personsLoading"
            placeholder="输入姓名搜索并选择人员"
            style="width: 100%"
          >
            <el-option
              v-for="p in personOptions"
              :key="p.id"
              :label="`${p.name}（${p.subjectType === 'candidate' ? '候选人' : '员工'}）`"
              :value="p.id"
            >
              <div class="emp-option">
                <span class="emp-name">{{ p.name }} <small class="emp-type">{{ p.subjectType === 'candidate' ? '候选人' : '员工' }}</small></span>
                <span class="emp-meta">{{ p.latestCompany || '未填公司' }} · {{ p.city || '未填城市' }}</span>
              </div>
            </el-option>
          </el-select>
          <div class="t-xs t-tertiary">默认显示全部类型，可多选；切换类型会清空已选。列表按当前账号数据权限加载</div>
        </el-form-item>
        <el-form-item label="截止日期">
          <!-- 固定输出本地时间字符串，避免 Date 序列化成 UTC ISO 后被后端当时钟时间存库早 8 小时 -->
          <el-date-picker
            v-model="form.deadlineAt"
            type="datetime"
            placeholder="选择截止时间"
            value-format="YYYY-MM-DDTHH:mm:ss"
          />
        </el-form-item>
        <el-form-item label="强制发起">
          <el-switch v-model="form.force" active-text="是" inactive-text="否" />
          <div class="t-xs t-tertiary">是：跳过 90 天冷却期（HR 指派场景）</div>
        </el-form-item>
      </el-form>
      <!-- footer 必须是 el-dialog 的直接子插槽；放在 el-form 内不会被渲染 -->
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="creating" @click="doCreate">发起测评</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { reactive, ref, onMounted, computed } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { createTask, listTasks, listPapers, deleteTask as apiDeleteTask, type TaskCreateRequest, type PaperItem } from '@/api/exam'
import { listTalent } from '@/api/talent'

const route = useRoute()
const paperOptions = ref<PaperItem[]>([])

const STATUS_LABELS: Record<string, string> = {
  pending: '待开始',
  running: '进行中',
  submitted: '已提交',
  reviewed: '已复核',
  rated: '已评级',
  cancelled: '已取消',
}
const statusLabel = (s: string) => STATUS_LABELS[s] || s

const STATUS_TYPES: Record<string, string> = {
  pending: 'info',
  running: 'primary',
  submitted: 'warning',
  reviewed: 'success',
  rated: 'success',
  cancelled: 'danger',
}
const statusType = (s: string) => STATUS_TYPES[s] || 'info'

const page = ref(1)
const pageSize = ref(20)
const total = ref(0)
const loading = ref(true)
const tasks = ref<any[]>([])

const dialogVisible = ref(false)
const dialogMode = ref<'create' | 'edit'>('create')
const creating = ref(false)

const form = reactive<TaskCreateRequest>({
  batchName: '',
  paperId: '',
  category: 'tech',
  questionCount: 10,
  profileIds: [],
  deadlineAt: '',
  force: false,
})

// 选人范围：后端建任务不校验 subject_type，这里只决定弹窗能看到哪些档案
const personType = ref<'all' | 'employee' | 'candidate'>('all')

const personOptions = ref<Array<{ id: string; name: string; subjectType: string; latestCompany: string | null; city: string | null }>>([])
const personsLoading = ref(false)
const rules = {
  batchName: [{ required: true, message: '请输入批次名称', trigger: 'blur' }],
  profileIds: [{ required: true, type: 'array', min: 1, message: '请至少选择一名人员', trigger: 'change' }],
}

async function reload() {
  loading.value = true
  try {
    const res = await listTasks({
      page: page.value,
      pageSize: pageSize.value,
    })
    tasks.value = res.data.list
    total.value = res.data.total
  } catch {
    tasks.value = []
  } finally {
    loading.value = false
  }
}

function onPage(p: number) {
  page.value = p
  reload()
}

function openCreateDialog() {
  dialogMode.value = 'create'
  form.batchName = ''
  form.paperId = ''
  form.category = 'tech'
  form.questionCount = 10
  form.profileIds = []
  form.deadlineAt = ''
  form.force = false
  personType.value = 'all'
  dialogVisible.value = true
  loadPersonOptions()
}

async function loadPersonOptions() {
  personsLoading.value = true
  try {
    const params: { page: number; pageSize: number; subjectType?: string } = { page: 1, pageSize: 100 }
    // 后端 subjectType 不传即返回全部；仅在明确选择单一类型时传参
    if (personType.value !== 'all') params.subjectType = personType.value
    const res = await listTalent(params)
    personOptions.value = res.data.list.map((p) => ({
      id: p.id,
      name: p.name,
      subjectType: p.subjectType,
      latestCompany: p.latestCompany,
      city: p.city,
    }))
  } catch {
    personOptions.value = []
    ElMessage.warning('人员列表加载失败，请稍后重试')
  } finally {
    personsLoading.value = false
  }
}

function onPersonTypeChange() {
  // 已选人员可能不在新类型里，切换时清空，避免“看不见但已选中”
  form.profileIds = []
  loadPersonOptions()
}

async function doCreate() {
  if (!form.batchName.trim()) {
    ElMessage.warning('请输入批次名称')
    return
  }
  if (!form.profileIds || form.profileIds.length === 0) {
    ElMessage.warning('请至少选择一名人员')
    return
  }
  creating.value = true
  try {
    const res = await createTask({ ...form })
    const d = res.data
    const okCount = d.created?.length || 0
    const skipCount = d.skipped?.length || 0
    if (okCount > 0) {
      ElMessage.success(
        skipCount > 0
          ? `已发起 ${okCount} 个测评任务，跳过 ${skipCount} 个（${d.skipped[0].reason}）`
          : `已发起 ${okCount} 个测评任务`
      )
    } else {
      ElMessage.warning(
        skipCount > 0 ? `全部跳过：${d.skipped[0].reason}` : '未创建任何测评任务'
      )
    }
    dialogVisible.value = false
    await reload()
  } catch {
    /* 拦截器已提示 */
  } finally {
    creating.value = false
  }
}

function copyLink(row: any) {
  if (!row.token) {
    ElMessage.warning('该任务尚未生成答题链接')
    return
  }
  // 与后端 /exam/take?token= 保持一致
  const link = `${window.location.origin}/exam/take?token=${row.token}`
  navigator.clipboard.writeText(link).then(() => {
    ElMessage.success('答题链接已复制：' + link)
  })
}

async function deleteTask(id: string) {
  try {
    await ElMessageBox.confirm('确定作废该测评任务吗？未提交的任务将不可继续答题。', '作废任务', { type: 'warning' })
  } catch {
    return
  }
  try {
    await apiDeleteTask(id)
    ElMessage.success('已作废')
    await reload()
  } catch {
    /* 拦截器已提示（已提交任务会被后端拒绝） */
  }
}

async function loadPaperOptions() {
  try {
    const res = await listPapers({ page: 1, pageSize: 50 })
    paperOptions.value = res.data.list
  } catch {
    paperOptions.value = []
  }
}

onMounted(() => {
  // 从「规则组卷」页面跳转过来时，预填试卷 ID
  const paperId = route.query.paperId
  if (paperId && !form.paperId) {
    form.paperId = String(paperId)
    ElMessage.info('已预填试卷 ID：' + paperId)
  }
  loadPaperOptions()
  reload()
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
  flex-wrap: wrap;
  margin-bottom: 14px;
}
.pager {
  display: flex;
  justify-content: flex-end;
  padding: 10px var(--space-4);
}
.emp-option {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.emp-name {
  font-weight: 500;
}
.emp-type {
  margin-left: 4px;
  font-size: 11px;
  font-weight: 400;
  color: var(--color-text-secondary);
}
.emp-meta {
  font-size: 12px;
  color: var(--color-text-secondary);
}
</style>

<!-- 弹窗默认 teleport 到 body，scoped 样式不生效；用独立类名避免污染全局 -->
<style>
.exam-task-create-dialog {
  /* overlay 是 block 布局，弹窗靠 margin auto 水平居中；保留 3vh 顶部间距 */
  max-height: 94vh;
  display: flex;
  flex-direction: column;
  margin: 3vh auto 0 !important;
}
.exam-task-create-dialog .el-dialog__header {
  flex: 0 0 auto;
  padding: 16px 20px 10px;
}
.exam-task-create-dialog .el-dialog__body {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  padding: 6px 20px 10px;
}
.exam-task-create-dialog .el-dialog__footer {
  flex: 0 0 auto;
  border-top: 1px solid var(--color-border-light, #e4e7ed);
  padding: 10px 20px;
  background: var(--color-bg, #fff);
}
</style>
