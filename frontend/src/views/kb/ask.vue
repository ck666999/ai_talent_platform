<template>
  <div class="page">
    <div class="page-head">
      <h2 class="page-title">知识问答</h2>
      <div class="t-xs t-tertiary">基于已入库制度文档回答，答案均附条款级引用，可溯源</div>
    </div>

    <div class="flow">
      <!-- 输入区：常驻顶部 -->
      <div class="card input-card">
        <div class="card-body">
          <el-input
            v-model="question"
            type="textarea"
            :rows="3"
            placeholder="例如：试用期可以延长几次？年假没休完能折现吗？"
            @keyup.enter="doAsk"
          />
          <div class="input-row">
            <span class="hint t-xs t-tertiary">🔒 涉及个人档案数据（工资、手机号、身份证等）的问题，将引导至「人才档案」模块</span>
            <el-button type="primary" :loading="asking" @click="doAsk">提问</el-button>
          </div>
          <!-- 空态：示例问题，点击即问 -->
          <div v-if="turns.length === 0 && !asking" class="examples">
            <span class="t-xs t-tertiary">试着问：</span>
            <span v-for="q in EXAMPLES" :key="q" class="example-chip" @click="askExample(q)">{{ q }}</span>
          </div>
        </div>
      </div>

      <!-- 会话时间线：问右答左，一轮一组 -->
      <div v-for="(t, i) in turns" :key="i" class="turn" :ref="el => setTurnRef(el, i)">
        <div class="q-bubble">{{ t.question }}</div>

        <!-- 加载中（最后一轮） -->
        <div v-if="t.loading" class="a-card">
          <div class="skeleton sk-line" style="width: 60%"></div>
          <div class="skeleton sk-line" style="width: 100%"></div>
          <div class="skeleton sk-line" style="width: 86%"></div>
        </div>

        <!-- 请求失败 -->
        <div v-else-if="t.error" class="a-card error-card">
          <el-icon :size="16"><WarningFilled /></el-icon>
          <span>{{ t.errorMsg || '本次提问失败，请稍后重试。' }}</span>
        </div>

        <template v-else-if="t.data">
          <!-- 引导去人才档案 -->
          <div v-if="t.data.guideToTalent" class="a-card guide-card">
            <el-icon :size="26"><User /></el-icon>
            <div class="block-title">{{ t.data.answer }}</div>
            <div class="t-xs t-tertiary">点击下方按钮前往人才档案模块查询个人数据</div>
            <el-button size="small" type="primary" @click="router.push('/talent')">去人才档案</el-button>
          </div>

          <!-- 未命中 -->
          <div v-else-if="!t.data.hit" class="a-card miss-card">
            <div class="miss-title">{{ t.data.answer }}</div>
            <div v-if="t.data.approximateClauses?.length" class="approx-section">
              <div class="sec-label">最接近的条款：</div>
              <div v-for="(c, j) in t.data.approximateClauses" :key="j" class="approx-item">
                <div class="approx-doc">{{ c.docTitle }}</div>
                <div class="approx-chapter t-xs t-tertiary">{{ c.chapterPath }}</div>
                <div class="approx-content">{{ c.content }}</div>
              </div>
            </div>
            <div class="miss-suggestion t-xs t-tertiary">{{ t.data.suggestion || '建议咨询 HR 或补充相关制度文档。' }}</div>
          </div>

          <!-- 命中 -->
          <div v-else class="a-card hit-card">
            <div class="hit-content" v-html="formatAnswer(t.data.answer)"></div>
            <div v-if="t.data.conflict" class="conflict-tip">
              <el-icon :size="16"><WarningFilled /></el-icon>
              <span>不同文档对此条款的表述存在不一致，建议咨询 HR 确认最终执行标准。</span>
            </div>
            <div class="citations">
              <div class="sec-label">引用来源（{{ t.data.citations.length }} 条）：</div>
              <div v-for="(c, j) in t.data.citations" :key="j" class="citation-card">
                <div class="citation-head">
                  <span class="citation-doc">{{ c.docTitle }}</span>
                  <span class="citation-chapter t-xs t-tertiary">{{ c.chapterPath }}</span>
                </div>
                <div class="citation-content">{{ c.content }}</div>
              </div>
            </div>
            <div class="meta t-xs t-tertiary">
              置信度：{{ (t.data.confidence * 100).toFixed(0) }}% · 答案来自已入库文档，未使用通用模型知识
            </div>
          </div>
        </template>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { nextTick, ref } from 'vue'
import { useRouter } from 'vue-router'
import { kbAsk } from '@/api/kb'

const router = useRouter()

const EXAMPLES = ['年假没休完能折现吗？', '迟到超过60分钟怎么处理？', '试用期考核不合格怎么办？']

const question = ref('')
const asking = ref(false)
// 会话轮次：{ question, data: 完整回答对象 | null, loading, error }
const turns = ref<any[]>([])
const turnRefs = ref<any[]>([])

const setTurnRef = (el: any, i: number) => {
  if (el) turnRefs.value[i] = el
}

const formatAnswer = (text: string) => {
  // 简单的换行处理
  return text.replace(/\n/g, '<br>')
}

async function scrollToTurn(i: number) {
  await nextTick()
  const el = turnRefs.value[i]
  el?.scrollIntoView?.({ behavior: 'smooth', block: 'start' })
}

async function doAsk() {
  const q = question.value.trim()
  if (!q) return
  question.value = ''
  turns.value.push({ question: q, data: null, loading: true, error: false })
  const idx = turns.value.length - 1
  asking.value = true
  scrollToTurn(idx)
  try {
    const res = await kbAsk(q)
    turns.value[idx].data = res.data
    turns.value[idx].loading = false
  } catch (e: any) {
    turns.value[idx].loading = false
    turns.value[idx].error = true
    // 区分超时 / 服务端异常 / 网络中断，便于定位而非笼统提示
    turns.value[idx].errorMsg = e?.code === 'ECONNABORTED' || /timeout/i.test(e?.message || '')
      ? '本次提问超时：模型或向量库首次加载较慢，请稍后重试。'
      : e?.response
        ? `服务端返回异常（${e.response.status}），请稍后重试。`
        : '网络异常，请检查后端服务后重试。'
  } finally {
    asking.value = false
    scrollToTurn(idx)
  }
}

function askExample(q: string) {
  question.value = q
  doAsk()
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

/* 单列会话流：860px 居中 */
.flow {
  max-width: 860px;
  margin: 0 auto;
}

/* 输入卡 */
.input-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-top: 8px;
}
.hint {
  line-height: 1.6;
}
.examples {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 10px;
}
.example-chip {
  display: inline-block;
  padding: 4px 14px;
  border: 1px solid var(--color-primary-border);
  background: var(--color-primary-light);
  color: var(--color-primary);
  border-radius: 999px;
  font-size: var(--font-sm);
  cursor: pointer;
  transition: all var(--dur-fast) ease;
}
.example-chip:hover {
  background: var(--color-primary);
  color: #fff;
}

/* 轮次：问右答左 */
.turn {
  margin-top: 24px;
}
.q-bubble {
  margin-left: 64px;
  margin-bottom: 8px;
  padding: 8px 14px;
  background: var(--color-primary-light);
  border: 1px solid var(--color-primary-border);
  border-radius: 10px 10px 2px 10px;
  font-size: var(--font-sm);
  color: var(--text-secondary);
  width: fit-content;
  max-width: 80%;
}
.a-card {
  margin-right: 40px;
  padding: 12px 16px;
  background: #fff;
  border: 1px solid var(--border-base);
  border-left: 3px solid var(--color-primary);
  border-radius: 4px 10px 10px 4px;
  font-size: var(--font-sm);
  color: var(--text-secondary);
}

/* 骨架 */
.skeleton {
  background: linear-gradient(90deg, #f3f4f6 25%, #e9eaec 50%, #f3f4f6 75%);
  background-size: 400% 100%;
  animation: sk 1.4s ease infinite;
  border-radius: 4px;
  height: 14px;
}
.sk-line {
  margin-bottom: 8px;
}
@keyframes sk {
  0% { background-position: 100% 0; }
  100% { background-position: 0 0; }
}

/* 引导卡 */
.guide-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  text-align: center;
  padding: 20px;
}
.block-title {
  font-weight: 600;
  color: var(--text-primary);
}

/* 未命中 */
.miss-title {
  font-weight: 600;
  color: var(--text-primary);
  margin-bottom: 8px;
}
.sec-label {
  font-size: var(--font-xs);
  font-weight: 600;
  color: var(--text-secondary);
  margin-bottom: 6px;
}
.approx-section {
  margin-top: 10px;
  border-top: 1px solid var(--border-light);
  padding-top: 8px;
}
.approx-item {
  padding: 8px 10px;
  background: var(--bg-hover);
  border-radius: var(--radius-sm);
  margin-bottom: 6px;
}
.approx-doc {
  font-weight: 600;
  font-size: var(--font-sm);
  color: var(--text-primary);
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

/* 命中 */
.hit-content {
  line-height: 1.7;
  font-size: 14px;
  white-space: pre-wrap;
  color: var(--text-primary);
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
.citation-card {
  padding: 10px 12px;
  border: 1px solid var(--border-base);
  border-radius: var(--radius-md);
  margin-bottom: 8px;
  background: var(--bg-hover);
}
.citation-head {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 6px;
}
.citation-doc {
  font-weight: 600;
  color: var(--text-primary);
}
.citation-content {
  font-size: var(--font-sm);
  color: var(--text-secondary);
  white-space: pre-wrap;
}
.meta {
  margin-top: 8px;
  font-variant-numeric: tabular-nums;
}

/* 失败 */
.error-card {
  display: flex;
  align-items: center;
  gap: 8px;
  border-left-color: var(--color-danger);
  color: var(--text-tertiary);
}

@media (max-width: 768px) {
  .page-head,
  .page-header {
    align-items: flex-start;
    flex-direction: column;
    gap: var(--space-2);
  }
  .q-bubble {
    margin-left: 16px;
  }
  .a-card {
    margin-right: 8px;
  }
}
</style>
