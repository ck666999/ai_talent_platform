<template>
  <div class="page">
    <div class="page-head">
      <h2 class="page-title">知识问答</h2>
      <div class="t-xs t-tertiary">基于已入库制度文档回答，答案均附条款级引用，可溯源</div>
    </div>

    <div class="cols">
      <!-- 左侧：提问 -->
      <div class="card ask-card">
        <div class="card-head"><span class="card-title">提问</span></div>
        <div class="card-body">
          <el-input
            v-model="question"
            type="textarea"
            :rows="4"
            placeholder="例如：试用期可以延长几次？年假没休完能折现吗？"
            @keyup.enter.native="doAsk"
          />
          <el-button type="primary" style="margin-top: 10px;" :loading="asking" @click="doAsk">提问</el-button>
          <div class="hint t-xs t-tertiary" style="margin-top: 8px;">
            涉及个人档案数据（工资、手机号、身份证等）的问题，将引导至“人才档案”模块。
          </div>
        </div>
      </div>

      <!-- 右侧：回答 -->
      <div class="card answer-card">
        <div class="card-head"><span class="card-title">回答</span></div>
        <div class="card-body">
          <div v-if="asking" class="card-body">
            <div class="skeleton" style="height: 28px; width: 60%"></div>
            <div class="skeleton" style="height: 14px; width: 100%; margin-top: 10px"></div>
          </div>
          <div v-else-if="!answer" class="empty-block">
            <el-icon :size="26"><ChatLineRound /></el-icon>
            <div>还没有问题，试着问一条制度条款</div>
          </div>
          <div v-else-if="answer.guideToTalent" class="guide-block">
            <el-icon :size="26"><User /></el-icon>
            <div class="guide-title">{{ answer.answer }}</div>
            <div class="t-xs t-tertiary">点击下方按钮前往人才档案模块查询个人数据</div>
            <el-button size="small" type="primary" @click="router.push('/talent')">去人才档案</el-button>
          </div>
          <div v-else-if="!answer.hit" class="miss-block">
            <el-icon :size="26"><InfoFilled /></el-icon>
            <div class="miss-title">{{ answer.answer }}</div>
            <div v-if="answer.approximateClauses?.length" class="approx-section">
              <div class="approx-title">最接近的条款：</div>
              <div v-for="(c, i) in answer.approximateClauses" :key="i" class="approx-item">
                <div class="approx-doc">{{ c.docTitle }}</div>
                <div class="approx-chapter t-xs t-tertiary">{{ c.chapterPath }}</div>
                <div class="approx-content">{{ c.content }}</div>
              </div>
            </div>
            <div class="miss-suggestion t-xs t-tertiary">{{ answer.suggestion || '建议咨询 HR 或补充相关制度文档。' }}</div>
          </div>
          <div v-else class="hit-block">
            <div class="hit-content" v-html="formatAnswer(answer.answer)"></div>
            <div v-if="answer.conflict" class="conflict-tip">
              <el-icon :size="16"><WarningFilled /></el-icon>
              <span>不同文档对此条款的表述存在不一致，建议咨询 HR 确认最终执行标准。</span>
            </div>
            <div class="citations">
              <div class="citations-title">引用来源（{{ answer.citations.length }} 条）：</div>
              <div v-for="(c, i) in answer.citations" :key="i" class="citation-card">
                <div class="citation-head">
                  <span class="citation-doc">{{ c.docTitle }}</span>
                  <span class="citation-chapter t-xs t-tertiary">{{ c.chapterPath }}</span>
                </div>
                <div class="citation-content">{{ c.content }}</div>
              </div>
            </div>
            <div class="meta t-xs t-tertiary">
              置信度：{{ (answer.confidence * 100).toFixed(0) }}% · 答案来自已入库文档，未使用通用模型知识
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- 问答历史 -->
    <div class="card history-card">
      <div class="card-head"><span class="card-title">问答历史（本会话）</span></div>
      <div class="card-body">
        <div v-if="history.length === 0" class="empty-block">
          <div>暂无问答历史</div>
        </div>
        <div v-else class="history-list">
          <div v-for="(h, i) in history" :key="i" class="history-item" :class="{ hit: h.hit }">
            <div class="history-q t-sm t-bold">{{ h.question }}</div>
            <div class="history-a t-sm">{{ h.answer }}</div>
            <div class="history-meta t-xs t-tertiary">
              {{ h.hit ? '命中' : '未命中' }} ·
              {{ h.confidence ? '置信度 ' + (h.confidence * 100).toFixed(0) + '%' : '' }}
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { kbAsk } from '@/api/kb'

const router = useRouter()

const question = ref('')
const asking = ref(false)
const answer = ref<any>(null)
const history = ref<any[]>([])

const formatAnswer = (text: string) => {
  // 简单的换行处理
  return text.replace(/\n/g, '<br>')
}

async function doAsk() {
  const q = question.value.trim()
  if (!q) return
  asking.value = true
  try {
    const res = await kbAsk(q)
    answer.value = res.data
    history.value.unshift({
      question: q,
      answer: res.data.answer,
      hit: res.data.hit,
      confidence: res.data.confidence,
    })
    if (history.value.length > 20) history.value.pop()
  } catch {
    /* 拦截器已提示 */
  } finally {
    asking.value = false
  }
}
</script>

<style scoped>
.page {
  max-width: var(--page-max);
}
.page-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: 14px;
}
.page-title {
  margin: 0;
  font-size: var(--font-xl);
  font-weight: 600;
}
.cols {
  display: grid;
  grid-template-columns: 380px minmax(0, 1fr);
  gap: 12px;
  align-items: start;
}
@media (max-width: 1000px) {
  .cols {
    grid-template-columns: 1fr;
  }
}

/* 提问卡 */
.ask-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.hint {
  margin-top: 6px;
}

/* 回答卡 */
.answer-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.hit-content {
  line-height: 1.7;
  font-size: 14px;
  white-space: pre-wrap;
}
.conflict-tip {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 12px;
  background: #fffbeb;
  border: 1px solid #fde68a;
  border-radius: var(--radius-md);
  font-size: var(--font-sm);
  color: #92400e;
  margin-top: 10px;
}
.citations {
  margin-top: 12px;
  border-top: 1px solid var(--border-light);
  padding-top: 10px;
}
.citations-title {
  font-size: var(--font-xs);
  font-weight: 600;
  color: var(--text-secondary);
  margin-bottom: 8px;
}
.citation-card {
  padding: 10px 12px;
  border: 1px solid var(--border-base);
  border-radius: var(--radius-md);
  margin-bottom: 8px;
  background: #fafafa;
}
.citation-head {
  display: flex;
  justify-content: space-between;
  margin-bottom: 6px;
}
.citation-doc {
  font-weight: 600;
  color: var(--text-primary);
}
.citation-chapter {
  font-size: 11px;
}
.citation-content {
  font-size: var(--font-sm);
  color: var(--text-secondary);
  white-space: pre-wrap;
}
.meta {
  margin-top: 8px;
}

/* 未命中块 */
.miss-block {
  text-align: center;
}
.miss-title {
  font-weight: 600;
  color: var(--text-primary);
  margin-bottom: 8px;
}
.approx-section {
  margin-top: 10px;
  border-top: 1px solid var(--border-light);
  padding-top: 8px;
}
.approx-title {
  font-size: var(--font-xs);
  font-weight: 600;
  color: var(--text-secondary);
  margin-bottom: 6px;
}
.approx-item {
  padding: 8px;
  background: #f3f4f6;
  border-radius: var(--radius-sm);
  margin-bottom: 6px;
}
.approx-doc {
  font-weight: 600;
  font-size: var(--font-sm);
}
.approx-chapter {
  font-size: 11px;
  color: var(--text-tertiary);
}
.approx-content {
  font-size: var(--font-sm);
  color: var(--text-secondary);
  white-space: pre-wrap;
  margin-top: 4px;
}
.miss-suggestion {
  margin-top: 10px;
  line-height: 1.6;
}

/* 引导块 */
.guide-block {
  text-align: center;
  padding: 20px;
}
.guide-title {
  font-weight: 600;
  color: var(--text-primary);
  margin-bottom: 8px;
}

/* 历史 */
.history-card {
  margin-top: 12px;
}
.history-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.history-item {
  padding: 10px 12px;
  border: 1px solid var(--border-base);
  border-radius: var(--radius-md);
  background: #fafafa;
}
.history-item.hit {
  border-left: 3px solid var(--color-success);
}
.history-q {
  margin-bottom: 4px;
}
.history-a {
  margin-bottom: 4px;
  white-space: pre-wrap;
}
.history-meta {
  font-size: 11px;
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
