<template>
  <div class="page">
    <div class="back">
      <el-button link @click="router.back()">
        <el-icon><ArrowLeft /></el-icon>返回
      </el-button>
    </div>

    <div v-if="loading" class="card card-body">
      <div class="skeleton" style="height: 28px; width: 200px"></div>
      <div class="skeleton" style="height: 14px; width: 320px; margin-top: 12px"></div>
    </div>

    <div v-else-if="!p" class="card">
      <div class="empty-block">
        <el-icon :size="26"><WarningFilled /></el-icon>
        <div>档案不存在，或你没有查看权限</div>
        <div class="t-xs">无权限的档案按「不存在」返回，避免泄露存在性</div>
      </div>
    </div>

    <template v-else>
      <!-- 头部 -->
      <div class="card head-card">
        <div class="head-left">
          <div class="avatar">{{ p.name?.slice(0, 1) }}</div>
          <div>
            <div class="name-line">
              <span class="name">{{ p.name }}</span>
              <el-tag size="small" effect="light" :type="statusType(p.status)">
                {{ STATUS[p.status] || p.status }}
              </el-tag>
              <el-tag size="small" effect="plain" type="info">
                {{ p.subjectType === 'employee' ? '员工' : '候选人' }}
              </el-tag>
              <el-button
                v-if="canInvite"
                size="small"
                type="primary"
                plain
                @click="openInviteDialog"
              >
                发送 H5 邀请
              </el-button>
            </div>
            <div class="sub t-sm t-tertiary">
              {{ p.work?.latestCompany || '—' }} · {{ p.work?.latestPosition || '—' }}
              <template v-if="p.work?.workYears"> · {{ p.work.workYears }} 年经验</template>
            </div>
          </div>
        </div>
        <div class="head-right">
          <div class="metric">
            <div class="metric-label">完整度</div>
            <div class="metric-value num">{{ pct(p.completeness) }}</div>
          </div>
          <div class="metric">
            <div class="metric-label">解析置信</div>
            <div class="metric-value num">{{ pct(p.parseConfidence) }}</div>
          </div>
          <div class="metric">
            <div class="metric-label">数据时效</div>
            <div class="metric-value num">{{ p.dataAsOf?.slice(0, 10) || '—' }}</div>
          </div>
        </div>
      </div>

      <!-- 低置信字段横幅：可确认的直接就地处理 -->
      <div v-if="lowFields.length" class="low-banner">
        <div>
          <span class="t-bold">{{ lowFields.length }} 个字段置信度偏低</span>
          <span class="t-xs">（{{ lowFields.join('、') }}）建议核对后再用</span>
        </div>
        <el-button
          v-if="canWrite"
          size="small"
          type="primary"
          :loading="confirming"
          @click="acceptHighConfidence"
        >
          接受置信度 ≥0.9 的字段
        </el-button>
      </div>

      <div class="cols">
        <div class="col">
          <!-- 基本信息 -->
          <div class="card">
            <div class="card-head"><span class="card-title">基本信息</span></div>
            <div class="card-body">
              <dl class="kv">
                <div><dt>性别</dt><dd>{{ p.basic?.gender || '—' }}</dd></div>
                <div><dt>出生年月</dt><dd>{{ p.basic?.birthMonth || '—' }}</dd></div>
                <div>
                  <dt>手机</dt>
                  <dd>
                    <span v-if="p.basic?.phone">{{ p.basic.phone }}</span>
                    <span v-else-if="p.basic?.phoneMasked" class="t-tertiary">
                      {{ p.basic.phoneMasked }} <span class="t-xs">（脱敏）</span>
                    </span>
                    <span v-else class="t-tertiary">无权限查看</span>
                  </dd>
                </div>
                <div>
                  <dt>邮箱</dt>
                  <dd>
                    <span v-if="p.basic?.email">{{ p.basic.email }}</span>
                    <span v-else-if="p.basic?.emailMasked" class="t-tertiary">{{ p.basic.emailMasked }}</span>
                    <span v-else class="t-tertiary">无权限查看</span>
                  </dd>
                </div>
                <div v-if="p.basic?.idCard"><dt>身份证</dt><dd>{{ p.basic.idCard }}</dd></div>
                <div><dt>城市</dt><dd>{{ p.basic?.city || '—' }}</dd></div>
                <div>
                  <dt>住址</dt>
                  <dd>
                    {{ p.address?.city || '—' }} {{ p.address?.district || '' }}
                    <span v-if="p.address?.detail"> · {{ p.address.detail }}</span>
                  </dd>
                </div>
              </dl>
            </div>
          </div>

          <!-- 教育 -->
          <div class="card">
            <div class="card-head"><span class="card-title">教育背景</span></div>
            <div class="card-body">
              <div class="edu-top">
                <span class="t-bold">{{ p.education?.highestEdu || '—' }}</span>
                <span class="t-sm t-secondary">{{ p.education?.major || '' }}</span>
                <span class="t-xs t-tertiary">{{ p.education?.gradMonth || '' }}</span>
              </div>
              <ul class="timeline">
                <li v-for="(e, i) in p.education?.schools || []" :key="i">
                  <div class="tl-title">{{ e.school }}</div>
                  <div class="t-xs t-tertiary">
                    {{ e.major }} · {{ e.degree }} · {{ e.startMonth }} ~ {{ e.endMonth }}
                  </div>
                </li>
              </ul>
              <div v-if="!(p.education?.schools || []).length" class="t-sm t-tertiary">无教育经历记录</div>
            </div>
          </div>

          <!-- 工作经历 -->
          <div class="card">
            <div class="card-head"><span class="card-title">工作经历</span></div>
            <div class="card-body">
              <ul class="timeline">
                <li v-for="(w, i) in p.work?.experiences || []" :key="i">
                  <div class="tl-title">
                    {{ w.company }}
                    <el-tag v-if="w.isCurrent" size="small" type="success" effect="light">在职</el-tag>
                  </div>
                  <div class="t-xs t-tertiary">
                    {{ w.position }} · {{ w.startMonth }} ~ {{ w.isCurrent ? '至今' : w.endMonth }}
                  </div>
                  <div v-if="w.description" class="tl-desc t-sm t-secondary">{{ w.description }}</div>
                </li>
              </ul>
              <div v-if="!(p.work?.experiences || []).length" class="t-sm t-tertiary">无工作经历记录</div>
            </div>
          </div>
        </div>

        <div class="col narrow">
          <!-- 期望 -->
          <div class="card">
            <div class="card-head"><span class="card-title">求职期望</span></div>
            <div class="card-body">
              <dl class="kv">
                <div><dt>期望岗位</dt><dd>{{ p.expectation?.position || '—' }}</dd></div>
                <div><dt>期望城市</dt><dd>{{ p.expectation?.city || '—' }}</dd></div>
                <div>
                  <dt>期望薪资</dt>
                  <dd>
                    <span v-if="p.expectation?.salaryMin">
                      {{ p.expectation.salaryMin }} ~ {{ p.expectation.salaryMax }}
                    </span>
                    <span v-else class="t-tertiary">无权限查看</span>
                  </dd>
                </div>
                <div v-if="p.expectation?.currentSalary">
                  <dt>当前薪资</dt>
                  <dd>{{ p.expectation.currentSalary }}</dd>
                </div>
                <div><dt>到岗时间</dt><dd>{{ p.expectation?.availableDate || '—' }}</dd></div>
              </dl>
            </div>
          </div>

          <!-- 标签 -->
          <div class="card">
            <div class="card-head"><span class="card-title">标签</span></div>
            <div class="card-body">
              <div v-if="(p.tags || []).length" class="tags">
                <el-tag v-for="(t, i) in p.tags" :key="i" size="small" effect="light">
                  {{ tagName(t) }}
                </el-tag>
              </div>
              <div v-else class="t-sm t-tertiary">暂无标签</div>
            </div>
          </div>

          <!-- 字段置信度 -->
          <div class="card">
            <div class="card-head"><span class="card-title">字段置信度</span></div>
            <div class="card-body">
              <div v-for="(v, k) in p.fieldConfidence || {}" :key="k" class="conf-row">
                <span class="conf-key t-xs">{{ k }}</span>
                <div class="conf-track">
                  <div
                    class="conf-fill"
                    :class="{ low: v < 0.7 }"
                    :style="{ width: Math.min(100, v * 100) + '%' }"
                  />
                </div>
                <span class="conf-val t-xs num">{{ (v * 100).toFixed(0) }}</span>
              </div>
              <div v-if="!Object.keys(p.fieldConfidence || {}).length" class="t-sm t-tertiary">
                暂无字段级置信度
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- 档案问答：只答档案内事实，带引用 -->
      <div class="card qa-card">
        <div class="card-head">
          <span class="card-title">档案问答</span>
          <span class="t-xs t-tertiary">仅回答本档案内已记录的事实，不支持跨档案比较与评价性判断</span>
        </div>
        <div class="card-body">
          <div class="qa-input">
            <el-input
              v-model="qaQuestion"
              placeholder="例如：他有什么项目经验 / 现居哪个城市"
              maxlength="200"
              :disabled="qaLoading"
              @keyup.enter="askQa"
            />
            <el-button type="primary" :loading="qaLoading" :disabled="!qaQuestion.trim()" @click="askQa">
              提问
            </el-button>
          </div>

          <div v-if="qaList.length" class="qa-list">
            <div v-for="(item, i) in qaList" :key="i" class="qa-item" :class="{ refused: item.refused }">
              <div class="qa-q">
                <span class="qa-role">问</span>
                <span>{{ item.question }}</span>
              </div>
              <div class="qa-a">
                <span class="qa-role ans">答</span>
                <div class="qa-a-body">
                  <div>{{ item.answer }}</div>
                  <div v-if="item.refused && item.reasonLabel && item.reasonLabel !== item.answer" class="t-xs t-tertiary qa-reason">
                    {{ item.reasonLabel }}
                  </div>
                  <div v-else-if="item.citations.length" class="qa-cites">
                    <el-tag v-for="(c, ci) in item.citations" :key="ci" size="small" effect="plain" type="info">
                      引用：{{ c.section }} · {{ c.snippet.slice(0, 24) }}{{ c.snippet.length > 24 ? '…' : '' }}
                    </el-tag>
                  </div>
                  <div v-if="item.confidence !== null" class="t-xs t-tertiary">
                    置信度 {{ (item.confidence * 100).toFixed(0) }}%
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- 变更历史 -->
      <div class="card chg-card">
        <div class="card-head">
          <span class="card-title">变更历史</span>
          <span class="t-xs t-tertiary">共 {{ historyTotal }} 条变更记录</span>
        </div>
        <div class="card-body">
          <div v-if="historyList.length" class="chg-list">
            <div v-for="(h, i) in historyList" :key="i" class="chg-item">
              <div class="chg-field">
                <span class="chg-name">{{ h.fieldName }}</span>
                <el-tag size="small" effect="light" :type="sourceType(h.source)">
                  {{ SOURCE[h.source] || h.source || '未知' }}
                </el-tag>
              </div>
              <div class="chg-values">
                <span class="chg-old">{{ h.oldValue ?? '（空）' }}</span>
                <el-icon class="chg-arrow"><ArrowRight /></el-icon>
                <span class="chg-new">{{ h.newValue ?? '（空）' }}</span>
              </div>
              <div class="t-xs t-tertiary chg-meta">
                {{ h.changedAt?.slice(0, 19).replace('T', ' ') || '—' }}
                <template v-if="h.changedBy"> · 操作人 #{{ h.changedBy }}</template>
              </div>
            </div>
          </div>
          <div v-else class="t-sm t-tertiary">暂无变更记录</div>
          <div v-if="historyList.length < historyTotal" class="chg-more">
            <el-button size="small" link :loading="historyLoading" @click="loadHistory(true)">
              加载更多（{{ historyTotal - historyList.length }} 条）
            </el-button>
          </div>
        </div>
      </div>
    </template>

    <!-- H5 邀请弹窗（契约 2.15） -->
    <el-dialog v-model="inviteVisible" title="发送 H5 邀请链接" width="520px" :close-on-click-modal="false">
      <!-- 第一步：选择用途并确认 -->
      <template v-if="!inviteResult">
        <el-alert
          type="info"
          :closable="false"
          show-icon
          title="链接为一次性使用：候选人用手机号 + 验证码兑换后即失效；重发会立即作废所有旧链接。"
          style="margin-bottom: 14px"
        />
        <div class="invite-form-row">
          <span class="invite-label">邀请用途</span>
          <el-radio-group v-model="invitePurpose">
            <el-radio value="fill_profile">补全档案信息</el-radio>
            <el-radio value="upload_resume">上传简历文件</el-radio>
          </el-radio-group>
        </div>
        <div class="invite-form-row">
          <span class="invite-label">绑定手机</span>
          <span>{{ p?.basic?.phone || p?.basic?.phoneMasked || '（缺手机号，无法发送）' }}</span>
        </div>
        <div class="invite-form-row">
          <span class="invite-label">有效期</span>
          <span>7 天（过期自动失效）</span>
        </div>
      </template>

      <!-- 第二步：展示一次性链接（明文只出现这一次） -->
      <template v-else>
        <el-alert
          type="warning"
          :closable="false"
          show-icon
          title="请立即复制并发送给候选人：明文链接仅本次显示，关闭弹窗后任何接口都无法再次查询。"
          style="margin-bottom: 14px"
        />
        <div class="invite-link-row">
          <el-input :model-value="inviteResult.inviteUrl" readonly />
          <el-button type="primary" @click="copyInviteUrl">复制链接</el-button>
        </div>
        <dl class="kv invite-meta">
          <div><dt>候选人</dt><dd>{{ inviteResult.name }}（{{ inviteResult.phone }}）</dd></div>
          <div><dt>用途</dt><dd>{{ PURPOSE[inviteResult.purpose] || inviteResult.purpose }}</dd></div>
          <div><dt>有效期至</dt><dd>{{ inviteResult.expiresAt.slice(0, 19).replace('T', ' ') }}</dd></div>
        </dl>
      </template>

      <template #footer>
        <template v-if="!inviteResult">
          <el-button @click="inviteVisible = false">取消</el-button>
          <el-button type="primary" :loading="inviting" :disabled="!profilePhone" @click="submitInvite">
            {{ inviting ? '生成中…' : '生成邀请链接' }}
          </el-button>
        </template>
        <template v-else>
          <el-button type="primary" @click="closeInviteDialog">我已保存，关闭</el-button>
        </template>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ArrowLeft, ArrowRight } from '@element-plus/icons-vue'
import { askTalentQa, confirmFields, createInvite, getTalent, getTalentHistory } from '@/api/talent'
import type { InviteCreateData } from '@/api/talent'
import { useUserStore } from '@/stores/user'

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()

const STATUS: Record<string, string> = {
  pending_parse: '待解析',
  parsing: '解析中',
  pending_confirm: '待确认',
  active: '正常',
  incomplete: '待补全',
  expired: '已过期',
  merged: '已合并',
  failed: '解析失败',
}

const p = ref<Record<string, any> | null>(null)
const loading = ref(true)
const confirming = ref(false)

const canWrite = computed(() => userStore.hasPerm('talent:write'))

const lowFields = computed(() => {
  const fc = p.value?.fieldConfidence || {}
  return Object.entries(fc)
    .filter(([, v]) => typeof v === 'number' && v < 0.7)
    .map(([k]) => k)
})

const statusType = (s: string) => {
  if (s === 'active') return 'success'
  if (s === 'incomplete' || s === 'pending_confirm') return 'warning'
  if (s === 'failed') return 'danger'
  return 'info'
}

const pct = (v: number | null) => (v === null || v === undefined ? '—' : `${(v * 100).toFixed(0)}%`)

const tagName = (t: any) => (typeof t === 'string' ? t : t?.name || t?.code || '—')

async function load() {
  loading.value = true
  try {
    const res = await getTalent(route.params.id as string)
    p.value = res.data
  } catch {
    p.value = null
  } finally {
    loading.value = false
  }
}

async function acceptHighConfidence() {
  confirming.value = true
  try {
    await confirmFields(route.params.id as string, { acceptAllAbove: 0.9 })
    ElMessage.success('已接受高置信字段，剩余低置信字段仍需人工核对')
    await load()
  } catch {
    /* 拦截器已提示 */
  } finally {
    confirming.value = false
  }
}

// ============================================================
// 档案问答（契约 2.14）
// ============================================================
interface QaEntry {
  question: string
  answer: string
  refused: boolean
  reasonLabel: string
  citations: any[]
  confidence: number | null
}

const qaQuestion = ref('')
const qaLoading = ref(false)
const qaList = ref<QaEntry[]>([])

const REFUSED_LABEL: Record<string, string> = {
  not_supported_cross_profile: '不支持跨档案比较',
  not_evaluative: '不做评价性判断',
  not_in_profile: '档案内未找到该信息',
}

async function askQa() {
  const question = qaQuestion.value.trim()
  if (!question || qaLoading.value) return
  qaLoading.value = true
  try {
    const res = await askTalentQa(route.params.id as string, question)
    const d = res.data
    qaList.value.unshift({
      question,
      answer: d.answer,
      refused: !!d.refused,
      reasonLabel: REFUSED_LABEL[d.reason || ''] || '',
      citations: d.citations || [],
      confidence: d.confidence ?? null,
    })
    qaQuestion.value = ''
  } catch (e: any) {
    // 契约：拒答 → HTTP 200 + code 60002，拦截器 reject。
    // 视为拒答结果展示，文案取后端 message（区分跨档案/评价性/未找到）
    const msg = e?.message || '档案内未找到该信息。'
    qaList.value.unshift({
      question,
      answer: msg,
      refused: true,
      reasonLabel: msg,
      citations: [],
      confidence: null,
    })
    qaQuestion.value = ''
  } finally {
    qaLoading.value = false
  }
}

// ============================================================
// 变更历史（契约 2.12）
// ============================================================
const SOURCE: Record<string, string> = {
  manual: '人工修改',
  parse: '解析回填',
  tag_rule: '标签规则',
  tag_model: '标签模型',
  merge: '档案合并',
}

const sourceType = (s: string | null) => {
  if (s === 'manual') return 'primary'
  if (s === 'parse') return 'warning'
  return 'info'
}

const historyList = ref<any[]>([])
const historyTotal = ref(0)
const historyPage = ref(1)
const historyLoading = ref(false)

async function loadHistory(more = false) {
  if (historyLoading.value) return
  historyLoading.value = true
  try {
    if (!more) {
      historyPage.value = 1
      historyList.value = []
    }
    const res = await getTalentHistory(route.params.id as string, {
      page: historyPage.value,
      pageSize: 10,
    })
    historyList.value.push(...res.data.list)
    historyTotal.value = res.data.total
    historyPage.value += 1
  } catch {
    /* 拦截器已提示 */
  } finally {
    historyLoading.value = false
  }
}

// ============================================================
// H5 邀请（契约 2.15）：仅候选人 + talent:write；明文链接只显示一次
// ============================================================
const PURPOSE: Record<string, string> = {
  fill_profile: '补全档案信息',
  upload_resume: '上传简历文件',
}

const inviteVisible = ref(false)
const invitePurpose = ref('fill_profile')
const inviting = ref(false)
const inviteResult = ref<InviteCreateData | null>(null)

const canInvite = computed(() => canWrite.value && p.value?.subjectType === 'candidate')
const profilePhone = computed(() => !!(p.value?.basic?.phone || p.value?.basic?.phoneMasked))

function openInviteDialog() {
  inviteResult.value = null
  invitePurpose.value = 'fill_profile'
  inviteVisible.value = true
}

async function submitInvite() {
  inviting.value = true
  try {
    const res = await createInvite(route.params.id as string, invitePurpose.value)
    inviteResult.value = res.data
  } catch {
    /* 拦截器已提示（如缺手机号、仅候选人等） */
  } finally {
    inviting.value = false
  }
}

async function copyInviteUrl() {
  try {
    await navigator.clipboard.writeText(inviteResult.value!.inviteUrl)
    ElMessage.success('链接已复制')
  } catch {
    ElMessage.warning('复制失败，请手动选中输入框内容复制')
  }
}

function closeInviteDialog() {
  inviteVisible.value = false
  inviteResult.value = null
}

onMounted(() => {
  load()
  loadHistory()
})
</script>

<style scoped>
.page {
  max-width: var(--page-max);
}
.back {
  margin-bottom: 8px;
}
.head-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 16px 18px;
  margin-bottom: 12px;
}
.head-left {
  display: flex;
  align-items: center;
  gap: 14px;
}
.avatar {
  width: 46px;
  height: 46px;
  border-radius: 50%;
  background: var(--color-primary-light);
  color: var(--color-primary);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 18px;
  font-weight: 600;
}
.name-line {
  display: flex;
  align-items: center;
  gap: 8px;
}
.name {
  font-size: 18px;
  font-weight: 600;
  color: var(--text-primary);
}
.sub {
  margin-top: 4px;
}
.head-right {
  display: flex;
  gap: 26px;
}
.metric {
  text-align: right;
}
.metric-label {
  font-size: 11px;
  color: var(--text-tertiary);
}
.metric-value {
  font-size: 16px;
  font-weight: 600;
  color: var(--text-primary);
}

.low-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 16px;
  margin-bottom: 12px;
  background: var(--color-warning-light);
  border: 1px solid #fde68a;
  border-radius: var(--radius-md);
  font-size: var(--font-sm);
  color: #92400e;
}
.low-banner .t-xs {
  margin-left: 6px;
  color: #b45309;
}

.cols {
  display: grid;
  grid-template-columns: minmax(0, 1.6fr) minmax(0, 1fr);
  gap: 12px;
  align-items: start;
}
@media (max-width: 1000px) {
  .cols {
    grid-template-columns: 1fr;
  }
}
.col {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.kv {
  margin: 0;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px 20px;
}
.kv > div {
  display: flex;
  gap: 8px;
  font-size: var(--font-sm);
}
.kv dt {
  flex: 0 0 68px;
  color: var(--text-tertiary);
}
.kv dd {
  margin: 0;
  color: var(--text-primary);
  word-break: break-all;
}

.edu-top {
  display: flex;
  align-items: baseline;
  gap: 10px;
  margin-bottom: 10px;
}
.timeline {
  list-style: none;
  margin: 0;
  padding: 0;
}
.timeline li {
  padding: 8px 0 8px 14px;
  border-left: 2px solid var(--border-light);
  position: relative;
}
.timeline li::before {
  content: '';
  position: absolute;
  left: -4px;
  top: 14px;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--color-primary-border);
}
.tl-title {
  font-size: var(--font-sm);
  font-weight: 600;
  color: var(--text-primary);
  display: flex;
  align-items: center;
  gap: 6px;
}
.tl-desc {
  margin-top: 4px;
  line-height: 1.6;
}

.tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.conf-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 0;
}
.conf-key {
  width: 108px;
  color: var(--text-secondary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.conf-track {
  flex: 1;
  height: 6px;
  background: var(--border-light);
  border-radius: 999px;
  overflow: hidden;
}
.conf-fill {
  height: 100%;
  background: var(--color-primary);
}
.conf-fill.low {
  background: var(--color-warning);
}
.conf-val {
  width: 28px;
  text-align: right;
  color: var(--text-tertiary);
}

/* 档案问答 */
.qa-card {
  margin-top: 12px;
}
.qa-card .card-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
}
.qa-input {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
}
.qa-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.qa-item {
  padding: 10px 12px;
  background: #fafbfc;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-md);
}
.qa-item.refused {
  background: var(--color-warning-light, #fffbeb);
  border-color: #fde68a;
}
.qa-q,
.qa-a {
  display: flex;
  gap: 8px;
  font-size: var(--font-sm);
  line-height: 1.6;
}
.qa-a {
  margin-top: 6px;
}
.qa-role {
  flex: 0 0 20px;
  height: 20px;
  border-radius: 4px;
  background: var(--color-primary);
  color: #fff;
  font-size: 12px;
  display: flex;
  align-items: center;
  justify-content: center;
}
.qa-role.ans {
  background: #64748b;
}
.qa-a-body {
  flex: 1;
  min-width: 0;
  color: var(--text-primary);
}
.qa-reason {
  margin-top: 2px;
}
.qa-cites {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 6px;
}

/* 变更历史 */
.chg-card {
  margin-top: 12px;
}
.chg-list {
  display: flex;
  flex-direction: column;
}
.chg-item {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 10px 4px;
  border-bottom: 1px solid var(--border-light);
  flex-wrap: wrap;
}
.chg-item:last-child {
  border-bottom: none;
}
.chg-field {
  flex: 0 0 180px;
  display: flex;
  align-items: center;
  gap: 8px;
}
.chg-name {
  font-size: var(--font-sm);
  font-weight: 600;
  color: var(--text-primary);
}
.chg-values {
  flex: 1;
  min-width: 220px;
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: var(--font-sm);
}
.chg-old {
  color: var(--text-tertiary);
  text-decoration: line-through;
  word-break: break-all;
}
.chg-new {
  color: var(--text-primary);
  word-break: break-all;
}
.chg-arrow {
  flex: 0 0 auto;
  color: var(--text-tertiary);
}
.chg-meta {
  flex-basis: 100%;
}
.chg-more {
  text-align: center;
  padding-top: 8px;
}

/* H5 邀请弹窗 */
.invite-form-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 6px 0;
  font-size: var(--font-sm);
}
.invite-label {
  flex: 0 0 68px;
  color: var(--text-tertiary);
}
.invite-link-row {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
}
.invite-meta {
  margin: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.invite-meta > div {
  display: flex;
  gap: 8px;
  font-size: var(--font-sm);
}
.invite-meta dt {
  flex: 0 0 68px;
  color: var(--text-tertiary);
}
.invite-meta dd {
  margin: 0;
  color: var(--text-primary);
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
