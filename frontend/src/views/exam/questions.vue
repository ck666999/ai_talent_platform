<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">题库管理</h2>
        <div class="t-xs t-tertiary">支持单选 / 多选 / 判断 / 主观题，带维度与分数，用于能力画像</div>
      </div>
      <el-button type="primary" @click="openCreateDialog">
        <el-icon><Plus /></el-icon>新增题目
      </el-button>
    </div>

    <!-- 搜索筛选 -->
    <div class="filters">
      <el-input v-model="searchForm.keyword" placeholder="搜索题干" clearable style="width: 220px" @keyup.enter="reload" />
      <el-select v-model="searchForm.category" placeholder="类别" clearable style="width: 140px" @change="reload">
        <el-option label="全部" value="" />
        <el-option label="技术类" value="tech" />
        <el-option label="销售类" value="sales" />
        <el-option label="职能类" value="function" />
        <el-option label="管理类" value="management" />
      </el-select>
      <el-select v-model="searchForm.qtype" placeholder="题型" clearable style="width: 120px" @change="reload">
        <el-option label="全部" value="" />
        <el-option label="单选" value="single" />
        <el-option label="多选" value="multiple" />
        <el-option label="判断" value="judge" />
        <el-option label="主观" value="subjective" />
      </el-select>
      <el-select v-model="searchForm.difficulty" placeholder="难度" clearable style="width: 120px" @change="reload">
        <el-option label="全部" value="" />
        <el-option label="易" value="easy" />
        <el-option label="中" value="medium" />
        <el-option label="难" value="hard" />
      </el-select>
      <el-button type="primary" @click="reload">刷新</el-button>
    </div>

    <!-- 题库列表 -->
    <div class="card list-card">
      <div v-if="loading" class="card-body">
        <div v-for="i in 5" :key="i" class="skeleton" style="height: 52px; margin-bottom: 10px"></div>
      </div>
      <div v-else-if="!questions.length" class="card-body empty-block">
        <el-icon :size="26"><Edit /></el-icon>
        <div>暂无题目</div>
        <div class="t-xs">点击「新增题目」录入第一条题库数据</div>
      </div>
      <div class="table-scroll table-scroll--wide" v-else>
        <el-table :data="questions" style="width: 100%">
          <el-table-column label="题干" min-width="260">
            <template #default="{ row }">{{ row.stem }}</template>
          </el-table-column>
          <el-table-column label="类别" width="100">
            <template #default="{ row }">{{ categoryLabel(row.category) }}</template>
          </el-table-column>
          <el-table-column label="题型" width="90">
            <template #default="{ row }">{{ qtypeLabel(row.qtype) }}</template>
          </el-table-column>
          <el-table-column label="难度" width="80">
            <template #default="{ row }">
              <el-tag size="small" :type="difficultyType(row.difficulty)" effect="plain">
                {{ difficultyLabel(row.difficulty) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="维度" width="100">
            <template #default="{ row }">{{ row.dimCode || '-' }}</template>
          </el-table-column>
          <el-table-column label="分数" width="80">
            <template #default="{ row }">{{ row.score }} 分</template>
          </el-table-column>
          <el-table-column label="操作" width="160" fixed="right">
            <template #default="scope">
              <el-button link size="small" @click="editQuestion(scope.row)">编辑</el-button>
              <el-button link size="small" type="danger" @click="deleteQuestion(scope.row.id)">删除</el-button>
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

    <!-- 新增/编辑题目对话框 -->
    <el-dialog v-model="dialogVisible" :title="dialogMode === 'create' ? '新增题目' : '编辑题目'" width="620px">
      <el-form :model="form" label-width="100px" :rules="rules">
        <el-form-item label="类别" prop="category">
          <el-select v-model="form.category" placeholder="请选择类别">
            <el-option label="技术类" value="tech" />
            <el-option label="销售类" value="sales" />
            <el-option label="职能类" value="function" />
            <el-option label="管理类" value="management" />
          </el-select>
        </el-form-item>
        <el-form-item label="题型" prop="qtype">
          <el-select v-model="form.qtype" placeholder="请选择题型" @change="onQtypeChange">
            <el-option label="单选" value="single" />
            <el-option label="多选" value="multiple" />
            <el-option label="判断" value="judge" />
            <el-option label="主观" value="subjective" />
          </el-select>
        </el-form-item>
        <el-form-item label="难度" prop="difficulty">
          <el-select v-model="form.difficulty" placeholder="请选择难度">
            <el-option label="易" value="easy" />
            <el-option label="中" value="medium" />
            <el-option label="难" value="hard" />
          </el-select>
        </el-form-item>
        <el-form-item label="题干" prop="stem">
          <el-input v-model="form.stem" type="textarea" :rows="3" placeholder="请输入题目内容" />
        </el-form-item>
        <el-form-item label="参考答案" prop="answer">
          <el-input v-model="form.answer" type="textarea" :rows="2" :placeholder="answerPlaceholder" />
        </el-form-item>
        <el-form-item label="能力维度" prop="dimCode">
          <el-input v-model="form.dimCode" placeholder="如 knowledge, analysis, communication 等" />
          <div class="t-xs t-tertiary">必填才能纳入能力画像计算</div>
        </el-form-item>
        <el-form-item label="分数" prop="score">
          <el-input-number v-model="form.score" :min="0" :max="100" :step="1" />
        </el-form-item>
        <el-form-item v-if="form.qtype === 'single' || form.qtype === 'multiple'" label="选项">
          <div class="options-editor">
            <div
              v-for="(opt, idx) in form.options"
              :key="idx"
              class="option-row"
            >
              <el-input v-model="opt.key" placeholder="A/B/C/D" style="width: 60px" />
              <el-input v-model="opt.content" placeholder="选项内容" style="flex: 1" />
              <el-button size="small" type="danger" @click="removeOption(idx)">-</el-button>
            </div>
            <el-button size="small" type="primary" @click="addOption">+ 添加选项</el-button>
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveQuestion">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { reactive, ref, onMounted, computed } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { listQuestions, createQuestion, getQuestion, updateQuestion, deleteQuestion as apiDeleteQuestion, type QuestionCreateRequest } from '@/api/exam'

const CATEGORY_LABELS: Record<string, string> = {
  tech: '技术类',
  sales: '销售类',
  function: '职能类',
  management: '管理类',
}
const categoryLabel = (c: string) => CATEGORY_LABELS[c] || c

const QTYPE_LABELS: Record<string, string> = {
  single: '单选',
  multiple: '多选',
  judge: '判断',
  subjective: '主观',
}
const qtypeLabel = (t: string) => QTYPE_LABELS[t] || t

const DIFFICULTY_LABELS: Record<string, string> = {
  easy: '易',
  medium: '中',
  hard: '难',
}
const DIFFICULTY_TYPES: Record<string, string> = {
  easy: 'success',
  medium: 'warning',
  hard: 'danger',
}
const difficultyLabel = (d: string) => DIFFICULTY_LABELS[d] || d
const difficultyType = (d: string) => DIFFICULTY_TYPES[d] || 'info'

const page = ref(1)
const pageSize = ref(20)
const total = ref(0)
const loading = ref(true)
const questions = ref<any[]>([])

const searchForm = reactive({
  keyword: '',
  category: '',
  qtype: '',
  difficulty: '',
})

const dialogVisible = ref(false)
const dialogMode = ref<'create' | 'edit'>('create')
const saving = ref(false)
const editingId = ref<string | null>(null)

const form = reactive<QuestionCreateRequest>({
  category: 'tech',
  qtype: 'single',
  difficulty: 'medium',
  stem: '',
  answer: '',
  dimCode: '',
  score: 5,
  options: [],
})

const rules = {
  category: [{ required: true, message: '请选择类别', trigger: 'change' }],
  qtype: [{ required: true, message: '请选择题型', trigger: 'change' }],
  difficulty: [{ required: true, message: '请选择难度', trigger: 'change' }],
  stem: [{ required: true, message: '请输入题干', trigger: 'blur' }],
  score: [{ required: true, message: '请输入分数', trigger: 'change' }],
}

const answerPlaceholder = computed(() => {
  if (form.qtype === 'single') return '如：A'
  if (form.qtype === 'multiple') return '如：A,C'
  if (form.qtype === 'judge') return '如：正确/错误'
  return '参考答案'
})

async function reload() {
  loading.value = true
  try {
    const res = await listQuestions({
      page: page.value,
      pageSize: pageSize.value,
      keyword: searchForm.keyword || undefined,
      category: searchForm.category || undefined,
      qtype: searchForm.qtype || undefined,
      difficulty: searchForm.difficulty || undefined,
    })
    questions.value = res.data.list
    total.value = res.data.total
  } catch {
    questions.value = []
  } finally {
    loading.value = false
  }
}

function onPage(p: number) {
  page.value = p
  reload()
}

function onQtypeChange() {
  form.options = []
  form.answer = ''
}

function addOption() {
  const nextKey = String.fromCharCode(65 + form.options.length)
  form.options.push({ key: nextKey, content: '' })
}

function removeOption(idx: number) {
  form.options.splice(idx, 1)
}

function openCreateDialog() {
  dialogMode.value = 'create'
  editingId.value = null
  form.category = 'tech'
  form.qtype = 'single'
  form.difficulty = 'medium'
  form.stem = ''
  form.answer = ''
  form.dimCode = ''
  form.score = 5
  form.options = []
  dialogVisible.value = true
}

async function editQuestion(row: any) {
  dialogMode.value = 'edit'
  editingId.value = String(row.id)
  // 列表不返回答案/选项（答题页契约），编辑需先取详情回填
  form.stem = row.stem
  form.category = row.category
  form.qtype = row.qtype
  form.difficulty = row.difficulty
  form.dimCode = row.dimCode || ''
  form.score = row.score
  form.options = []
  form.answer = ''
  dialogVisible.value = true
  try {
    const res = await getQuestion(String(row.id))
    const d = res.data
    form.stem = d.stem
    form.category = d.category
    form.qtype = d.qtype
    form.difficulty = d.difficulty
    form.answer = d.answer || ''
    form.dimCode = d.dimCode || ''
    form.score = d.score ?? 5
    form.options = (d.options || []).map((o: any) => ({ key: o.key, content: o.content }))
  } catch {
    ElMessage.warning('题目详情加载失败，请重试')
  }
}

async function saveQuestion() {
  // 简单校验
  if ((form.qtype === 'single' || form.qtype === 'multiple') && form.options.length === 0) {
    ElMessage.warning('请至少添加一个选项')
    return
  }
  saving.value = true
  try {
    const payload: QuestionCreateRequest = { ...form }
    if (dialogMode.value === 'create') {
      await createQuestion(payload)
      ElMessage.success('新增成功')
    } else {
      if (!editingId.value) return
      await updateQuestion(editingId.value, payload)
      ElMessage.success('更新成功')
    }
    dialogVisible.value = false
    await reload()
  } catch {
    /* 拦截器已提示 */
  } finally {
    saving.value = false
  }
}

async function deleteQuestion(id: string) {
  try {
    await ElMessageBox.confirm('确定删除该题目吗？', '删除题目', { type: 'warning' })
  } catch {
    return
  }
  try {
    await apiDeleteQuestion(id)
    ElMessage.success('已删除')
    await reload()
  } catch {
    /* 拦截器已提示 */
  }
}

onMounted(reload)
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
.filters {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
  margin-bottom: 12px;
  align-items: center;
}
.pager {
  display: flex;
  justify-content: flex-end;
  padding: 10px var(--space-4);
}
.options-editor {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.option-row {
  display: flex;
  gap: 8px;
  align-items: center;
}
</style>
