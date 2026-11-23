<template>
  <div class="take-page">
    <!-- 加载中 -->
    <div v-if="loading" class="center-card">
      <div class="skeleton" style="height: 24px; width: 60%; margin: 0 auto"></div>
      <div class="skeleton" style="height: 14px; width: 40%; margin: 12px auto 0"></div>
    </div>

    <!-- 无 token -->
    <div v-else-if="!token" class="center-card">
      <el-icon :size="34" color="#d97706"><WarningFilled /></el-icon>
      <div class="state-title warn">缺少答题凭证</div>
      <div class="state-sub">
        请通过 HR 提供给你的答题链接访问，链接格式：<br />
        <code>/exam/take?token=xxx</code>
      </div>
    </div>

    <!-- 链接失效 -->
    <div v-else-if="loadError" class="center-card">
      <el-icon :size="34" color="#dc2626"><CircleClose /></el-icon>
      <div class="state-title danger">{{ loadError }}</div>
      <div class="state-sub">如链接已失效，请联系 HR 重新发起测评</div>
    </div>

    <!-- 已提交 -->
    <div v-else-if="paper?.submitted" class="center-card">
      <el-icon :size="34" color="#16a34a"><CircleCheck /></el-icon>
      <div class="state-title success">答卷已提交</div>
      <div class="state-sub">{{ paper.note || '客观题已自动评分，主观题将待人工复核' }}</div>
    </div>

    <!-- 提交成功 -->
    <div v-else-if="submitted" class="center-card">
      <el-icon :size="34" color="#16a34a"><CircleCheck /></el-icon>
      <div class="state-title success">答卷已提交</div>
      <div class="state-sub">
        客观题已自动评分（{{ submitResult?.objectiveScore ?? '-' }} 分）。
        <template v-if="submitResult?.subjectivePending">主观题待人工复核，复核完成后出具最终评级。</template>
      </div>
    </div>

    <!-- 作答 -->
    <div v-else-if="paper" class="exam-wrap">
      <header class="exam-head">
        <div>
          <h2 class="exam-title">{{ paper.paperName }}</h2>
          <div class="exam-meta">
            批次：{{ paper.batchName }}
            <template v-if="paper.profileName"> · 作答人：{{ paper.profileName }}</template>
            <template v-if="paper.deadlineAt"> · 截止：{{ fmtTime(paper.deadlineAt) }}</template>
          </div>
        </div>
        <div class="exam-progress">
          <div class="progress-text num">{{ answeredCount }} / {{ paper.questions.length }} 已答</div>
          <el-progress
            :percentage="Math.round((answeredCount / Math.max(paper.questions.length, 1)) * 100)"
            :stroke-width="6"
            :show-text="false"
          />
        </div>
      </header>

      <div class="q-list">
        <section
          v-for="(q, idx) in paper.questions"
          :key="q.id"
          class="q-card"
          :id="`q-${q.id}`"
        >
          <div class="q-head">
            <span class="q-no num">{{ idx + 1 }}</span>
            <span class="q-type">{{ qtypeLabel(q.qtype) }}</span>
            <span v-if="q.score" class="q-score num">{{ q.score }} 分</span>
          </div>
          <div class="q-stem">{{ q.stem }}</div>

          <!-- 单选 / 判断：单选组 -->
          <el-radio-group
            v-if="q.qtype === 'single' || q.qtype === 'judge'"
            v-model="answers[q.id]"
            class="q-options"
          >
            <el-radio
              v-for="opt in (q.options.length ? q.options : judgeOptions)"
              :key="opt.key"
              :value="opt.key"
              class="q-option"
            >
              <span class="opt-key">{{ opt.key }}</span>
              <span class="opt-text">{{ opt.content }}</span>
            </el-radio>
          </el-radio-group>

          <!-- 多选：复选框，答案拼成 A,C -->
          <el-checkbox-group
            v-else-if="q.qtype === 'multiple'"
            v-model="multiAnswers[q.id]"
            class="q-options"
            @change="(v: string[]) => onMultiChange(q.id, v)"
          >
            <el-checkbox
              v-for="opt in q.options"
              :key="opt.key"
              :value="opt.key"
              class="q-option"
            >
              <span class="opt-key">{{ opt.key }}</span>
              <span class="opt-text">{{ opt.content }}</span>
            </el-checkbox>
          </el-checkbox-group>

          <!-- 主观题 -->
          <el-input
            v-else
            v-model="answers[q.id]"
            type="textarea"
            :rows="5"
            placeholder="请输入你的答案（主观题由 HR 人工复核评分）"
            class="q-subjective"
          />
        </section>
      </div>

      <footer class="exam-foot">
        <div class="foot-tip t-xs">
          提交后不可修改。切屏次数仅记录，不判为无效（M5.6）。
        </div>
        <el-button type="primary" size="large" :loading="submitting" @click="doSubmit">
          提交答卷
        </el-button>
      </footer>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getAnswerPaper, submitTask, type AnswerPaper, type TaskSubmitData } from '@/api/exam'

const route = useRoute()

const token = ref(String(route.query.token || ''))
const loading = ref(true)
const loadError = ref('')
const paper = ref<AnswerPaper | null>(null)
const submitting = ref(false)
const submitted = ref(false)
const submitResult = ref<TaskSubmitData | null>(null)

const answers = reactive<Record<string, string>>({})
const multiAnswers = reactive<Record<string, string[]>>({})

const judgeOptions = [
  { key: '正确', content: '正确' },
  { key: '错误', content: '错误' },
]

const QTYPE_LABELS: Record<string, string> = {
  single: '单选题',
  multiple: '多选题',
  judge: '判断题',
  subjective: '主观题',
}
const qtypeLabel = (t: string) => QTYPE_LABELS[t] || t

const answeredCount = computed(() => {
  if (!paper.value) return 0
  return paper.value.questions.filter((q) => {
    const v = answers[q.id]
    return v !== undefined && v !== null && String(v).trim() !== ''
  }).length
})

function fmtTime(s: string) {
  const d = new Date(s)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

function onMultiChange(qid: string, val: string[]) {
  answers[qid] = [...val].sort().join(',')
}

async function load() {
  if (!token.value) {
    loading.value = false
    return
  }
  try {
    const res = await getAnswerPaper(token.value)
    paper.value = res.data
    // 多选初始化
    res.data.questions.forEach((q) => {
      if (q.qtype === 'multiple') multiAnswers[q.id] = []
    })
  } catch (e: any) {
    loadError.value = e?.message || '链接无效或已失效'
  } finally {
    loading.value = false
  }
}

async function doSubmit() {
  if (!paper.value) return

  const unanswered = paper.value.questions.filter((q) => {
    const v = answers[q.id]
    return v === undefined || v === null || String(v).trim() === ''
  })
  if (unanswered.length > 0) {
    try {
      await ElMessageBox.confirm(
        `还有 ${unanswered.length} 道题未作答，未答题按 0 分计。确定提交吗？`,
        '确认提交',
        { type: 'warning', confirmButtonText: '仍然提交', cancelButtonText: '继续作答' }
      )
    } catch {
      return
    }
  } else {
    try {
      await ElMessageBox.confirm('提交后不可修改，确定提交答卷吗？', '确认提交', {
        type: 'warning',
        confirmButtonText: '提交',
      })
    } catch {
      return
    }
  }

  submitting.value = true
  try {
    const payload = {
      token: token.value,
      answers: paper.value.questions.map((q) => ({
        questionId: q.id,
        answer: answers[q.id] ?? '',
      })),
      switchCount: 0,
    }
    const res = await submitTask(payload)
    submitResult.value = res.data
    submitted.value = true
    ElMessage.success('答卷已提交')
    window.scrollTo({ top: 0, behavior: 'smooth' })
  } catch {
    /* 拦截器已提示 */
  } finally {
    submitting.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.take-page {
  max-width: 860px;
  margin: 0 auto;
  padding: 4px 0 40px;
}

/* 居中状态卡 */
.center-card {
  background: var(--bg-card);
  border: 1px solid var(--border-base);
  border-radius: var(--radius-md);
  box-shadow: var(--shadow-card);
  padding: 56px 24px;
  text-align: center;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
}
.state-title {
  font-size: var(--font-lg);
  font-weight: 600;
  color: var(--text-primary);
}
.state-title.success {
  color: var(--color-success);
}
.state-title.warn {
  color: var(--color-warning);
}
.state-title.danger {
  color: var(--color-danger);
}
.state-sub {
  font-size: var(--font-sm);
  color: var(--text-secondary);
  line-height: 1.7;
  max-width: 520px;
}
.state-sub code {
  font-family: ui-monospace, monospace;
  background: var(--bg-fill);
  padding: 2px 6px;
  border-radius: 4px;
}

/* 作答 */
.exam-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: var(--space-4);
  flex-wrap: wrap;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--border-base);
  margin-bottom: 16px;
}
.exam-title {
  margin: 0 0 6px;
  font-size: var(--font-xl);
  font-weight: 600;
  color: var(--text-primary);
}
.exam-meta {
  font-size: var(--font-sm);
  color: var(--text-tertiary);
}
.exam-progress {
  min-width: 180px;
}
.progress-text {
  font-size: var(--font-sm);
  color: var(--text-secondary);
  margin-bottom: 6px;
  text-align: right;
}

.q-list {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.q-card {
  background: var(--bg-card);
  border: 1px solid var(--border-base);
  border-radius: var(--radius-md);
  box-shadow: var(--shadow-card);
  padding: 18px 20px;
}
.q-head {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 10px;
}
.q-no {
  width: 24px;
  height: 24px;
  border-radius: 50%;
  background: var(--color-primary-light);
  color: var(--color-primary);
  font-size: var(--font-xs);
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.q-type {
  font-size: var(--font-xs);
  color: var(--text-tertiary);
  border: 1px solid var(--border-base);
  border-radius: 999px;
  padding: 1px 8px;
}
.q-score {
  margin-left: auto;
  font-size: var(--font-xs);
  color: var(--text-tertiary);
}
.q-stem {
  font-size: var(--font-base);
  line-height: 1.7;
  color: var(--text-primary);
  margin-bottom: 12px;
  white-space: pre-wrap;
}

.q-options {
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: 100%;
}
.q-option {
  display: flex;
  align-items: flex-start;
  height: auto;
  padding: 10px 12px;
  margin: 0;
  border: 1px solid var(--border-base);
  border-radius: var(--radius-md);
  transition: border-color var(--dur-fast), background-color var(--dur-fast);
  white-space: normal;
}
.q-option:hover {
  border-color: var(--color-primary-border);
  background: var(--color-primary-light);
}
.q-option.is-checked {
  border-color: var(--color-primary);
  background: var(--color-primary-light);
}
.opt-key {
  font-weight: 600;
  margin-right: 8px;
  color: var(--text-primary);
}
.opt-text {
  flex: 1;
  white-space: normal;
  line-height: 1.6;
  font-size: var(--font-base);
}
.q-subjective {
  margin-top: 4px;
}

.exam-foot {
  margin-top: 20px;
  padding: 16px 20px;
  background: var(--bg-card);
  border: 1px solid var(--border-base);
  border-radius: var(--radius-md);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-4);
  flex-wrap: wrap;
  position: sticky;
  bottom: 0;
  box-shadow: var(--shadow-hover);
}
.foot-tip {
  color: var(--text-tertiary);
}

@media (max-width: 768px) {
  .exam-head {
    align-items: flex-start;
    flex-direction: column;
  }
  .exam-progress {
    width: 100%;
  }
  .progress-text {
    text-align: left;
  }
  .q-card {
    padding: 14px;
  }
  .exam-foot {
    flex-direction: column;
    align-items: stretch;
  }
  .exam-foot .el-button {
    width: 100%;
  }
}
</style>
