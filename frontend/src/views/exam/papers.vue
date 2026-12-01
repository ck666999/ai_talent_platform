<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">规则组卷</h2>
        <div class="t-xs t-tertiary">按难度比例自动抽题（默认 5:3:2），可包含/排除主观题</div>
      </div>
    </div>

    <div class="card">
      <div class="card-head"><span class="card-title">组卷参数</span></div>
      <div class="card-body">
        <el-form :model="form" label-width="120px" class="paper-form">
          <el-form-item label="题目类别">
            <el-select v-model="form.category">
              <el-option label="技术类" value="tech" />
              <el-option label="销售类" value="sales" />
              <el-option label="职能类" value="function" />
              <el-option label="管理类" value="management" />
            </el-select>
          </el-form-item>
          <el-form-item label="试卷名称">
            <el-input v-model="form.name" placeholder="如：2026 年技术能力测评卷" />
          </el-form-item>
          <el-form-item label="题目数量">
            <el-input-number v-model="form.questionCount" :min="3" :max="100" :step="1" />
          </el-form-item>
          <el-form-item label="难度比例">
            <div class="ratio-row">
              <div class="ratio-col">
                <el-input-number v-model="form.easyRatio" :min="0" :max="1" :step="0.1" :controls-position="''" />
                <div class="ratio-label">易 50%</div>
              </div>
              <div class="ratio-col">
                <el-input-number v-model="form.mediumRatio" :min="0" :max="1" :step="0.1" :controls-position="''" />
                <div class="ratio-label">中 30%</div>
              </div>
              <div class="ratio-col">
                <el-input-number v-model="form.hardRatio" :min="0" :max="1" :step="0.1" :controls-position="''" />
                <div class="ratio-label">难 20%</div>
              </div>
            </div>
            <div class="ratio-tip t-xs t-tertiary">三项之和应为 1，易/中/难默认 0.5/0.3/0.2</div>
          </el-form-item>
          <el-form-item label="是否包含主观题">
            <el-switch v-model="form.includeSubjective" active-text="包含" inactive-text="不包含" />
            <div class="t-xs t-tertiary">包含主观题后，答卷需人工复核才能出最终分数</div>
          </el-form-item>
          <el-form-item>
            <el-button type="primary" :loading="generating" @click="doGenerate">生成试卷</el-button>
          </el-form-item>
        </el-form>
      </div>
    </div>

    <!-- 组卷结果 -->
    <div v-if="result" class="card result-card">
      <div class="card-head">
        <span class="card-title">组卷结果</span>
        <el-button size="small" @click="useResult">使用此试卷发起测评</el-button>
      </div>
      <div class="card-body">
        <div class="result-summary">
          <span class="t-bold">试卷 ID：</span>
          <div class="paper-id-wrap">
            <span class="mono paper-id">{{ result.paperId }}</span>
            <el-button size="small" @click="copyPaperId" class="copy-btn">复制</el-button>
          </div>
          <span class="t-bold">名称：</span>{{ result.name }}
          <span class="t-bold">题目数：</span>{{ result.questionCount }} 题
        </div>
        <div class="result-table-wrap table-scroll">
          <el-table :data="result.questions" style="width: 100%">
            <el-table-column label="#" width="50">
              <template #default="{ $index }">{{ $index + 1 }}</template>
            </el-table-column>
            <el-table-column label="题干" min-width="300">
              <template #default="{ row }">{{ row.stem }}</template>
            </el-table-column>
            <el-table-column label="题型" width="90">
              <template #default="{ row }">{{ qtypeLabel(row.qtype) }}</template>
            </el-table-column>
            <el-table-column label="难度" width="90">
              <template #default="{ row }">{{ difficultyLabel(row.difficulty) }}</template>
            </el-table-column>
            <el-table-column label="维度" width="100">
              <template #default="{ row }">{{ row.dimCode || '-' }}</template>
            </el-table-column>
            <el-table-column label="分数" width="80">
              <template #default="{ row }">{{ row.score }} 分</template>
            </el-table-column>
          </el-table>
        </div>
      </div>
    </div>
    <!-- 已生成试卷列表（刷新后仍可查，解决「生成的试卷找不到」） -->
    <div class="card list-card">
      <div class="card-head">
        <span class="card-title">已生成的试卷（{{ paperTotal }}）</span>
        <div class="row gap-8">
          <el-input
            v-model="paperKeyword"
            placeholder="搜索试卷名称"
            clearable
            style="width: 200px"
            @keyup.enter="loadPapers"
            @clear="loadPapers"
          />
          <el-button @click="loadPapers">刷新</el-button>
        </div>
      </div>
      <div v-if="paperLoading" class="card-body">
        <div v-for="i in 3" :key="i" class="skeleton" style="height: 44px; margin-bottom: 8px"></div>
      </div>
      <div v-else-if="!papers.length" class="card-body empty-block">
        <el-icon :size="26"><Document /></el-icon>
        <div>还没有生成过试卷</div>
        <div class="t-xs">在上方设置参数后点「生成试卷」</div>
      </div>
      <div v-else class="table-scroll">
        <el-table :data="papers" style="width: 100%">
          <el-table-column label="试卷 ID" width="110">
            <template #default="{ row }">
              <span class="mono paper-id">{{ row.paperId }}</span>
            </template>
          </el-table-column>
          <el-table-column label="试卷名称" min-width="240">
            <template #default="{ row }">{{ row.name }}</template>
          </el-table-column>
          <el-table-column label="类别" width="100">
            <template #default="{ row }">{{ categoryLabel(row.category) }}</template>
          </el-table-column>
          <el-table-column label="题数" width="80">
            <template #default="{ row }">{{ row.questionCount }} 题</template>
          </el-table-column>
          <el-table-column label="总分" width="80">
            <template #default="{ row }">{{ row.totalScore ?? '-' }}</template>
          </el-table-column>
          <el-table-column label="生成时间" width="160">
            <template #default="{ row }">{{ fmtTime(row.createdAt) }}</template>
          </el-table-column>
          <el-table-column label="操作" width="180" fixed="right">
            <template #default="{ row }">
              <el-button link size="small" @click="copyId(row.paperId)">复制 ID</el-button>
              <el-button link size="small" type="primary" @click="goCreateTask(row.paperId)">
                去发起测评
              </el-button>
            </template>
          </el-table-column>
        </el-table>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, watch, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  generatePaper,
  listPapers,
  type PaperGenerateData,
  type PaperGenerateRequest,
  type PaperItem,
} from '@/api/exam'

const router = useRouter()

const CATEGORY_LABELS: Record<string, string> = {
  tech: '技术类',
  sales: '销售类',
  function: '职能类',
  management: '管理类',
}
const categoryLabel = (c: string) => CATEGORY_LABELS[c] || c

function fmtTime(s: string | null) {
  if (!s) return '-'
  const d = new Date(s)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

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
const difficultyLabel = (d: string) => DIFFICULTY_LABELS[d] || d

const generating = ref(false)
const result = ref<PaperGenerateData | null>(null)

// 已生成试卷列表
const papers = ref<PaperItem[]>([])
const paperTotal = ref(0)
const paperLoading = ref(true)
const paperKeyword = ref('')

async function loadPapers() {
  paperLoading.value = true
  try {
    const res = await listPapers({
      page: 1,
      pageSize: 50,
      keyword: paperKeyword.value || undefined,
    })
    papers.value = res.data.list
    paperTotal.value = res.data.total
  } catch {
    papers.value = []
  } finally {
    paperLoading.value = false
  }
}

function copyId(id: string) {
  navigator.clipboard.writeText(id).then(() => ElMessage.success('试卷 ID 已复制：' + id))
}

function goCreateTask(paperId: string) {
  router.push({ path: '/exam/tasks', query: { paperId } })
}

/** 表单本地类型：三档比例必填数值（API 类型里是可选） */
interface PaperForm {
  category: string
  name: string
  questionCount: number
  easyRatio: number
  mediumRatio: number
  hardRatio: number
  includeSubjective: boolean
}

const form = reactive<PaperForm>({
  category: 'tech',
  name: '',
  questionCount: 10,
  easyRatio: 0.5,
  mediumRatio: 0.3,
  hardRatio: 0.2,
  includeSubjective: true,
})

// 确保三项之和为 1
watch(
  () => [form.easyRatio, form.mediumRatio, form.hardRatio],
  () => {
    const sum = form.easyRatio + form.mediumRatio + form.hardRatio
    if (Math.abs(sum - 1) > 0.001) {
      // 自动归一化
      form.easyRatio = +(form.easyRatio / sum).toFixed(2)
      form.mediumRatio = +(form.mediumRatio / sum).toFixed(2)
      form.hardRatio = +(form.hardRatio / sum).toFixed(2)
    }
  },
  { deep: true }
)

async function doGenerate() {
  generating.value = true
  try {
    const res = await generatePaper({
      category: form.category,
      questionCount: form.questionCount,
      name: form.name,
      easyRatio: form.easyRatio,
      mediumRatio: form.mediumRatio,
      hardRatio: form.hardRatio,
      includeSubjective: form.includeSubjective,
    })
    result.value = res.data
    ElMessage.success(`组卷成功，共 ${res.data.questionCount} 题，试卷 ID：${res.data.paperId}`)
    // 生成后立刻刷新列表，让试卷在「已生成的试卷」里可见
    await loadPapers()
  } catch {
    /* 拦截器已提示 */
  } finally {
    generating.value = false
  }
}

function useResult() {
  if (!result.value) return
  // 跳转到发起测评页，并预填 paperId
  router.push({ path: '/exam/tasks', query: { paperId: result.value!.paperId } })
}

function copyPaperId() {
  const paperId = result.value?.paperId
  if (!paperId) return
  navigator.clipboard.writeText(paperId).then(() => {
    ElMessage.success('试卷 ID 已复制：' + paperId)
  })
}

onMounted(loadPapers)
</script>

<style scoped>
.page {
  max-width: var(--page-max);
}
.paper-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.ratio-row {
  display: flex;
  gap: 16px;
  align-items: flex-start;
}
.ratio-col {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.ratio-col :deep(.el-input-number) {
  width: 120px;
}
.ratio-label {
  font-size: var(--font-xs);
  color: var(--text-tertiary);
}
.ratio-tip {
  margin-top: 6px;
}
.result-card {
  margin-top: 14px;
}
.list-card {
  margin-top: 14px;
}
.result-summary {
  margin-bottom: 10px;
  font-size: var(--font-sm);
  color: var(--text-secondary);
  display: flex;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
}
.result-summary .t-bold {
  color: var(--text-primary);
}
.paper-id-wrap {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.paper-id {
  font-family: ui-monospace, monospace;
  font-size: var(--font-xs);
  background: var(--bg-fill);
  padding: 2px 6px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-base);
}
.copy-btn {
  padding: 2px 8px;
}
.result-table-wrap {
  margin-top: 8px;
}
.mono {
  font-family: ui-monospace, monospace;
  font-size: var(--font-xs);
}
</style>
