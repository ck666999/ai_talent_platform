<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">待复核列表</h2>
        <div class="t-xs t-tertiary">超 48 小时未复核的主观题答卷标红，供 HR 负责人评分</div>
      </div>
      <el-switch
        v-model="onlyOverdue"
        size="small"
        active-text="仅显示超时"
        inactive-text="显示全部"
        @change="reload"
      />
    </div>

    <div class="card list-card">
      <div v-if="loading" class="card-body">
        <div v-for="i in 5" :key="i" class="skeleton" style="height: 52px; margin-bottom: 10px"></div>
      </div>
      <div v-else-if="!reviews.length" class="card-body empty-block">
        <el-icon :size="26"><ChatLineRound /></el-icon>
        <div>暂无待复核答卷</div>
        <div class="t-xs">员工提交含主观题的答卷后，会出现在这里等待复核</div>
      </div>
      <div class="table-scroll table-scroll--wide" v-else>
        <el-table :data="reviews" style="width: 100%">
          <el-table-column label="任务号" min-width="100">
            <template #default="{ row }">
              <span class="mono">ET{{ String(row.taskId).padStart(6, '0') }}</span>
            </template>
          </el-table-column>
          <el-table-column label="员工" min-width="80" show-overflow-tooltip>
            <template #default="{ row }">{{ row.name || '-' }}</template>
          </el-table-column>
          <el-table-column label="批次" min-width="110" show-overflow-tooltip>
            <template #default="{ row }">{{ row.batchName }}</template>
          </el-table-column>
          <el-table-column label="主观题" min-width="80">
            <template #default="{ row }">
              <el-tag size="small" type="warning" effect="plain">
                {{ row.subjectiveCount }} 题
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="AI 初评分" min-width="90">
            <template #default="{ row }">
              <span class="num">{{ row.aiDraftScore ?? '-' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="切屏" min-width="68">
            <template #default="{ row }">
              <span class="num">{{ row.switchCount ?? 0 }} 次</span>
            </template>
          </el-table-column>
          <el-table-column label="提交时间" min-width="140">
            <template #default="{ row }">{{ fmtTime(row.submittedAt) }}</template>
          </el-table-column>
          <el-table-column label="等待" min-width="115">
            <template #default="{ row }">
              <el-tag v-if="row.overdue" size="small" type="danger" effect="plain">
                超时 {{ row.reviewWaitHours }} 小时
              </el-tag>
              <span v-else class="t-xs t-tertiary">{{ row.reviewWaitHours }} 小时</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" min-width="80" align="right">
            <template #default="{ row }">
              <el-button link size="small" type="primary" @click="openReviewDialog(row)">
                去复核
              </el-button>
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

    <!-- 复核对话框 -->
    <el-drawer v-model="dialogVisible" size="620px" :title="`复核 · ${detail?.profileName || ''}`">
      <div v-if="detailLoading" class="card-body">
        <div v-for="i in 3" :key="i" class="skeleton" style="height: 64px; margin-bottom: 10px"></div>
      </div>
      <div v-else-if="detail" class="review-body">
        <div class="rv-head">
          <span class="rv-meta">{{ detail.batchName }} · 客观题得分 <b class="num">{{ detail.objectiveScore }}</b> 分</span>
          <span class="t-xs t-tertiary">共 {{ detail.subjectiveQuestions.length }} 道主观题待评分</span>
        </div>

        <div v-for="(q, i) in detail.subjectiveQuestions" :key="q.questionId" class="rv-q">
          <div class="rv-q-head">
            <span class="rv-no num">{{ i + 1 }}</span>
            <span class="rv-full-score">满分 {{ q.fullScore }} 分</span>
          </div>
          <div class="rv-stem">{{ q.stem }}</div>

          <div class="rv-label">考生作答</div>
          <div class="rv-answer">{{ q.answer || '（未作答）' }}</div>

          <div v-if="q.aiDraftScore !== null" class="rv-label">
            AI 初评分：<b class="num">{{ q.aiDraftScore }}</b> 分
            <span class="t-xs t-tertiary">（仅供参考，人工复核为准）</span>
          </div>

          <div class="rv-score-row">
            <span class="rv-label">评分</span>
            <el-input-number
              v-model="scores[q.questionId].score"
              :min="0"
              :max="q.fullScore"
              :step="0.5"
              :precision="1"
            />
            <span class="t-xs t-tertiary">/ {{ q.fullScore }} 分</span>
          </div>
          <el-input
            v-model="scores[q.questionId].reason"
            placeholder="评分理由（可选，便于复核追溯）"
            style="margin-top: 8px"
          />
        </div>

        <div class="rv-footer">
          <el-input
            v-model="overallReason"
            type="textarea"
            :rows="2"
            placeholder="整体复核说明（必填）"
          />
          <div class="rv-actions">
            <el-button @click="dialogVisible = false">取消</el-button>
            <el-button type="primary" :loading="saving" @click="doSubmit">提交复核</el-button>
          </div>
        </div>
      </div>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { reactive, ref, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  listReviews,
  reviewDetail,
  submitReview,
  type ReviewItem,
  type ReviewDetail,
} from '@/api/exam'

const page = ref(1)
const pageSize = ref(20)
const total = ref(0)
const loading = ref(true)
const reviews = ref<ReviewItem[]>([])
const onlyOverdue = ref(false)

const dialogVisible = ref(false)
const detailLoading = ref(false)
const detail = ref<ReviewDetail | null>(null)
const saving = ref(false)
const scores = reactive<Record<string, { score: number; reason: string }>>({})
const overallReason = ref('')

function fmtTime(s: string | null) {
  if (!s) return '-'
  const d = new Date(s)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

async function reload() {
  loading.value = true
  try {
    const res = await listReviews({
      page: page.value,
      pageSize: pageSize.value,
      onlyOverdue: onlyOverdue.value,
    })
    reviews.value = res.data.list
    total.value = res.data.total
  } catch {
    reviews.value = []
  } finally {
    loading.value = false
  }
}

function onPage(p: number) {
  page.value = p
  reload()
}

async function openReviewDialog(row: ReviewItem) {
  dialogVisible.value = true
  detailLoading.value = true
  detail.value = null
  overallReason.value = ''
  Object.keys(scores).forEach((k) => delete scores[k])
  try {
    const res = await reviewDetail(row.taskId)
    detail.value = res.data
    res.data.subjectiveQuestions.forEach((q) => {
      scores[q.questionId] = {
        score: q.reviewScore ?? q.aiDraftScore ?? 0,
        reason: '',
      }
    })
  } catch {
    dialogVisible.value = false
  } finally {
    detailLoading.value = false
  }
}

async function doSubmit() {
  if (!detail.value) return
  if (!overallReason.value.trim()) {
    ElMessage.warning('请填写整体复核说明')
    return
  }
  try {
    await ElMessageBox.confirm('提交复核分数后将生成系统评级，确定提交吗？', '确认复核', {
      type: 'warning',
      confirmButtonText: '提交',
    })
  } catch {
    return
  }
  saving.value = true
  try {
    await submitReview(detail.value.taskId, {
      scores: detail.value.subjectiveQuestions.map((q) => ({
        questionId: q.questionId,
        score: scores[q.questionId]?.score ?? 0,
        reason: scores[q.questionId]?.reason || undefined,
      })),
      reason: overallReason.value,
    })
    ElMessage.success('复核已提交，系统评级已生成')
    dialogVisible.value = false
    await reload()
  } catch {
    /* 拦截器已提示 */
  } finally {
    saving.value = false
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
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  flex-wrap: wrap;
  margin-bottom: var(--space-5);
}
/* 卡片圆角要能裁住表格，窄屏横向滚动时不出方角 */
.list-card {
  overflow: hidden;
}
.pager {
  display: flex;
  justify-content: flex-end;
  padding: 12px var(--space-4);
  border-top: 1px solid var(--border-light);
}
.mono {
  font-family: ui-monospace, monospace;
  font-size: var(--font-xs);
}

.review-body {
  padding: 0 4px 20px;
}
.rv-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--space-3);
  flex-wrap: wrap;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--border-light);
  margin-bottom: 14px;
}
.rv-meta {
  font-size: var(--font-sm);
  color: var(--text-secondary);
}
.rv-q {
  padding: 14px;
  border: 1px solid var(--border-base);
  border-radius: var(--radius-md);
  margin-bottom: 12px;
  background: var(--bg-card);
}
.rv-q-head {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 8px;
}
.rv-no {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  background: var(--color-primary-light);
  color: var(--color-primary);
  font-size: var(--font-xs);
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.rv-full-score {
  font-size: var(--font-xs);
  color: var(--text-tertiary);
}
.rv-stem {
  font-size: var(--font-base);
  line-height: 1.6;
  color: var(--text-primary);
  margin-bottom: 10px;
}
.rv-label {
  font-size: var(--font-xs);
  color: var(--text-tertiary);
  margin-bottom: 4px;
}
.rv-answer {
  font-size: var(--font-sm);
  line-height: 1.7;
  color: var(--text-secondary);
  background: var(--bg-page);
  border-radius: var(--radius-sm);
  padding: 10px 12px;
  margin-bottom: 10px;
  white-space: pre-wrap;
  max-height: 200px;
  overflow: auto;
}
.rv-score-row {
  display: flex;
  align-items: center;
  gap: 8px;
}
.rv-footer {
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px solid var(--border-base);
}
.rv-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 12px;
}

@media (max-width: 768px) {
  .page-head {
    align-items: flex-start;
    flex-direction: column;
  }
}
</style>
