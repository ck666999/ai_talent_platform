<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">发起测评</h2>
        <div class="t-xs t-tertiary">选择试卷与员工，生成测评任务，员工凭一次性链接作答</div>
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
        <div class="t-xs">点击「发起新测评」为员工创建测评任务</div>
      </div>
      <div class="table-scroll table-scroll--wide" v-else>
        <el-table :data="tasks" style="width: 100%">
          <el-table-column label="任务号" width="150">
            <template #default="{ row }">{{ row.taskNo }}</template>
          </el-table-column>
          <el-table-column label="批次" min-width="160">
            <template #default="{ row }">{{ row.batchName }}</template>
          </el-table-column>
          <el-table-column label="员工" width="120">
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
    <el-dialog v-model="dialogVisible" :title="`发起${dialogMode === 'create' ? '' : '编辑'}测评`" width="560px">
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
          <el-form-item label="选择员工" prop="profileIds">
            <el-select
              v-model="form.profileIds"
              multiple
              filterable
              clearable
              collapse-tags
              :collapse-tags-tooltip="true"
              :loading="employeesLoading"
              placeholder="输入姓名搜索并选择员工"
              style="width: 100%"
            >
              <el-option
                v-for="emp in employeeOptions"
                :key="emp.id"
                :label="emp.name"
                :value="emp.id"
              >
                <div class="emp-option">
                  <span class="emp-name">{{ emp.name }}</span>
                  <span class="emp-meta">{{ emp.latestCompany || '未填公司' }} · {{ emp.city || '未填城市' }}</span>
                </div>
              </el-option>
            </el-select>
            <div class="t-xs t-tertiary">仅显示员工类型的档案，可多选；列表按当前账号数据权限加载</div>
          </el-form-item>
        <el-form-item label="截止日期">
          <el-date-picker v-model="form.deadlineAt" type="datetime" placeholder="选择截止时间" />
        </el-form-item>
        <el-form-item label="强制发起">
          <el-switch v-model="form.force" active-text="是" inactive-text="否" />
          <div class="t-xs t-tertiary">是：跳过 90 天冷却期（HR 指派场景）</div>
        </el-form-item>
        <template #footer>
          <el-button @click="dialogVisible = false">取消</el-button>
          <el-button type="primary" :loading="creating" @click="doCreate">发起测评</el-button>
        </template>
      </el-form>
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

const employeeOptions = ref<Array<{ id: string; name: string; latestCompany: string | null; city: string | null }>>([])
const employeesLoading = ref(false)
const rules = {
  batchName: [{ required: true, message: '请输入批次名称', trigger: 'blur' }],
  profileIds: [{ required: true, type: 'array', min: 1, message: '请至少选择一名员工', trigger: 'change' }],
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
  dialogVisible.value = true
  loadEmployeeOptions()
}

async function loadEmployeeOptions() {
  employeesLoading.value = true
  try {
    const res = await listTalent({ subjectType: 'employee', page: 1, pageSize: 100 })
    employeeOptions.value = res.data.list.map((p) => ({
      id: p.id,
      name: p.name,
      latestCompany: p.latestCompany,
      city: p.city,
    }))
  } catch {
    employeeOptions.value = []
    ElMessage.warning('员工列表加载失败，请稍后重试')
  } finally {
    employeesLoading.value = false
  }
}

async function doCreate() {
  if (!form.batchName.trim()) {
    ElMessage.warning('请输入批次名称')
    return
  }
  if (!form.profileIds || form.profileIds.length === 0) {
    ElMessage.warning('请至少选择一名员工')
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
.emp-meta {
  font-size: 12px;
  color: var(--color-text-secondary);
}
</style>
