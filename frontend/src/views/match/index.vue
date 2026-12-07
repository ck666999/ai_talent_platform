<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">岗位匹配</h2>
        <div class="t-xs t-tertiary">顶部选择岗位，下方查看候选人匹配结果</div>
      </div>
      <el-button v-if="canCreatePosition" type="primary" @click="router.push('/positions/new')">
        <el-icon><Plus /></el-icon>新建岗位
      </el-button>
    </div>

    <!-- 岗位切换：横向 Chip 条（方案 B） -->
    <div class="job-strip">
      <div class="job-strip-head">
        <span class="job-strip-title">岗位</span>
        <div v-if="posLoading" class="job-chips">
          <div v-for="i in 3" :key="i" class="job-chip">
            <div class="skeleton" style="height: 14px; width: 120px"></div>
            <div class="skeleton" style="height: 10px; width: 88px; margin-top: 6px"></div>
          </div>
        </div>
        <div v-else class="job-chips">
          <div
            v-for="p in positions"
            :key="p.id"
            class="job-chip"
            :class="{ active: current?.id === p.id }"
            @click="selectPosition(p)"
          >
            <div class="chip-name">{{ p.name }}</div>
            <div class="chip-meta">{{ p.deptName || '—' }} · 已匹配 {{ p.matchedCount }}</div>
          </div>
        </div>
      </div>
      <div v-if="!posLoading && !positions.length" class="job-empty">
        <span>还没有已发布的岗位，草稿需由 HR 发布后才会出现在这里。</span>
        <el-button v-if="canCreatePosition" size="small" type="primary" plain @click="router.push('/positions/new')">
          新建岗位
        </el-button>
      </div>
    </div>

    <!-- 匹配结果：全宽 -->
    <div class="card result-card">
        <div class="card-head">
          <span class="card-title">
            {{ current ? current.name + ' · 匹配结果' : '匹配结果' }}
          </span>
          <div v-if="canCompute" class="row gap-8">
            <el-select v-model="gradeBand" size="small" placeholder="全部档位" clearable style="width: 120px" @change="loadMatches">
              <el-option label="高度匹配" value="high" />
              <el-option label="较匹配" value="medium" />
              <el-option label="一般" value="normal" />
              <el-option label="较低" value="low" />
            </el-select>
            <el-tooltip content="只看期望岗位与当前岗位对应的人；匹配本身是能力适配度，不等于本人应聘" placement="bottom">
              <el-checkbox v-model="onlyApplicants" size="small" @change="loadMatches">
                仅看应聘本岗位
              </el-checkbox>
            </el-tooltip>
            <el-button v-if="current" size="small" type="primary" :loading="computing" @click="recompute">
              重新计算
            </el-button>
          </div>
        </div>

        <div v-if="!current" class="empty-block">
          <el-icon :size="26"><Aim /></el-icon>
          <div>从上方选择岗位查看匹配结果</div>
        </div>

        <!-- 按已有权限展示：无 match:compute 不发匹配请求、不渲染结果区，给出只读说明 -->
        <div v-else-if="!canCompute" class="empty-block">
          <el-icon :size="26"><Aim /></el-icon>
          <div>当前账号可查看岗位列表</div>
          <div class="t-xs">匹配结果与重新计算需「执行匹配」权限，如需查看请联系管理员</div>
        </div>

        <template v-else>
          <!-- 口径说明：降级为表格上方说明行，不与"重新计算"按钮争注意力 -->
          <div class="rule-note t-xs t-tertiary">
            口径：总分 = 能力分 × 0.9 + 技能加分，封顶 100 · 缺口项 0 = 无硬性技能缺口
          </div>
          <div class="table-scroll table-scroll--wide">
            <el-table
              v-loading="matchLoading"
              :data="matches"
              :row-style="{ cursor: 'pointer' }"
              @row-click="openDetail"
            >
              <el-table-column label="姓名" width="120">
                <template #default="{ row }">
                  <span class="t-bold">{{ row.name }}</span>
                </template>
              </el-table-column>
              <el-table-column label="匹配度" width="150">
                <template #default="{ row }">
                  <div class="match-cell">
                    <span class="band" :class="row.gradeBand">{{ BAND[row.gradeBand] || row.gradeBand }}</span>
                    <div class="match-bar" :title="BAND[row.gradeBand] || row.gradeBand">
                      <i :style="{ width: bandPercent(row.gradeBand) + '%' }"></i>
                    </div>
                  </div>
                </template>
              </el-table-column>
              <el-table-column label="缺口项" width="90" align="center">
                <template #default="{ row }">
                  <span class="gap-chip" :class="row.shortfallCount > 0 ? 'warn' : 'ok'">{{ row.shortfallCount }}</span>
                </template>
              </el-table-column>
              <el-table-column label="当前公司" min-width="200">
                <template #default="{ row }">
                  <div>{{ row.latestCompany || '—' }}</div>
                  <div class="t-xs t-tertiary">{{ row.highestEdu || '' }} {{ row.city || '' }}</div>
                </template>
              </el-table-column>
              <el-table-column label="期望岗位" min-width="150">
                <template #default="{ row }">
                  <div v-if="row.expectPosition" class="row gap-4" style="flex-wrap: wrap">
                    <span>{{ row.expectPosition }}</span>
                    <span v-if="row.expectMatches" class="expect-tag ok">对口</span>
                    <span v-else class="expect-tag off">不对口</span>
                  </div>
                  <span v-else class="t-xs t-tertiary">未填写</span>
                </template>
              </el-table-column>
              <el-table-column label="数据时效" width="110">
                <template #default="{ row }">
                  <span
                    class="t-xs t-tertiary"
                    :class="{ stale: isStale(row.dataAsOf) }"
                    :title="row.dataAsOf || ''"
                  >{{ relTime(row.dataAsOf) }}</span>
                </template>
              </el-table-column>
              <el-table-column label="" width="50">
                <template #default><el-icon class="t-tertiary"><ArrowRight /></el-icon></template>
              </el-table-column>
            </el-table>
          </div>

          <div class="result-foot t-xs t-tertiary">
            <span>另有 {{ excludedCount }} 人因硬性条件或能力数据缺失被排除（未被淘汰，仅未出分）</span>
            <span v-if="current"> · 本岗位期望对口 {{ applicantCount }} 人</span>
            <span> · 匹配分是能力适配度，不等于本人应聘</span>
          </div>
        </template>
      </div>

    <!-- 可解释详情抽屉 -->
    <el-drawer v-model="drawer" size="560px" :title="detail ? '匹配详情 · ' + detail.positionName : '匹配详情'">
      <div v-if="detail" class="drawer-body">
        <div class="score-row">
          <div>
            <div class="t-xs t-tertiary">总分</div>
            <div class="score num">{{ detail.totalScore.toFixed(2) }}</div>
          </div>
          <span class="band" :class="detail.gradeBand">{{ BAND[detail.gradeBand] || detail.gradeBand }}</span>
          <div class="t-xs t-tertiary">权重版本 {{ detail.weightVersion }}</div>
        </div>

        <div class="block">
          <div class="block-title">硬性门槛</div>
          <div v-for="(g, i) in detail.hardGates" :key="i" class="gate-row">
            <el-icon :class="g.passed ? 'ok' : 'no'">
              <component :is="g.passed ? 'CircleCheck' : 'CircleClose'" />
            </el-icon>
            <span class="gate-item">{{ g.item }}</span>
            <span class="t-xs t-tertiary">要求 {{ g.required || '—' }} · 实际 {{ g.actual || '—' }}</span>
            <span v-if="g.note" class="t-xs t-tertiary">（{{ g.note }}）</span>
          </div>
        </div>

        <div class="block">
          <div class="block-title">能力拆解</div>
          <table class="dim-table">
            <thead>
              <tr>
                <th>维度</th>
                <th class="r">实际</th>
                <th class="r">期望</th>
                <th class="r">权重</th>
                <th class="r">贡献</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="d in detail.dimensions" :key="d.dimCode">
                <td>{{ d.dimName }}</td>
                <td class="r num">{{ d.actual }}</td>
                <td class="r num">{{ d.expect }}</td>
                <td class="r num">{{ d.weight }}%</td>
                <td class="r num t-bold">{{ d.contribution }}</td>
              </tr>
            </tbody>
          </table>
          <div class="formula t-xs t-tertiary">{{ detail.formula }}</div>
          <div class="formula t-xs t-tertiary">
            技能加分 {{ detail.skillBonus }} · 数据时效
            {{ detail.dimensions?.[0]?.dataAgeDays ?? '—' }} 天前
          </div>
        </div>

        <div class="block">
          <div class="block-title">缺口（低于期望的维度）</div>
          <div v-if="!detail.shortfalls.length" class="t-sm t-tertiary">没有低于期望的维度</div>
          <div v-for="s in detail.shortfalls" :key="s.dimCode" class="short-row">
            <span class="short-name">{{ s.dimName }}</span>
            <span class="t-xs t-tertiary">差 {{ s.delta }}</span>
            <el-tag size="small" :type="gapType(s.level)" effect="light">{{ gapText(s.level) }}</el-tag>
          </div>
        </div>

        <div class="note t-xs t-tertiary">
          分数只是排序参考，最终用人决策由人做；缺口仅用于培训与发展规划，不作为绩效依据。
        </div>
      </div>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Plus } from '@element-plus/icons-vue'
import {
  computeMatch,
  getMatchDetail,
  listMatches,
  listPositions,
  type MatchDetail,
  type MatchListItem,
  type Position,
} from '@/api/match'
import { useUserStore } from '@/stores/user'

const router = useRouter()
const userStore = useUserStore()
// 新建岗位为契约 3.2 的 position:write（业务负责人/管理员）
const canCreatePosition = computed(() => userStore.hasPerm('position:write'))
// 匹配列表/详情/计算接口统一要求 match:compute（match.py:27/47/61）
// 无此权限时只展示岗位列表，不发起受限请求，避免 403 弹窗
const canCompute = computed(() => userStore.hasPerm('match:compute'))

const BAND: Record<string, string> = {
  high: '高度匹配',
  medium: '较匹配',
  normal: '一般',
  low: '较低',
}

// 仅按档位映射展示宽度；列表接口不返回 totalScore，不造数字
const BAND_PERCENT: Record<string, number> = {
  high: 90,
  medium: 75,
  normal: 55,
  low: 35,
}
const bandPercent = (band: string) => BAND_PERCENT[band] ?? 0

const positions = ref<Position[]>([])
const posLoading = ref(true)
const current = ref<Position | null>(null)
const matches = ref<MatchListItem[]>([])
const matchLoading = ref(false)
const computing = ref(false)
const gradeBand = ref('')
const excludedCount = ref(0)
// B 方案：仅看期望岗位与当前岗位对应的候选人（默认开启，进入页面即按期望岗位过滤）
const onlyApplicants = ref(true)
const applicantCount = ref(0)

const drawer = ref(false)
const detail = ref<MatchDetail | null>(null)

async function loadPositions() {
  posLoading.value = true
  try {
    const res = await listPositions({ pageSize: 50, status: 'published' })
    positions.value = res.data.list
    if (positions.value.length) selectPosition(positions.value[0])
  } catch {
    positions.value = []
  } finally {
    posLoading.value = false
  }
}

function selectPosition(p: Position) {
  current.value = p
  gradeBand.value = ''
  loadMatches()
}

async function loadMatches() {
  if (!current.value || !canCompute.value) return
  matchLoading.value = true
  try {
    const res = await listMatches(current.value.id, {
      pageSize: 50,
      gradeBand: gradeBand.value || undefined,
      onlyApplicants: onlyApplicants.value || undefined,
    })
    matches.value = res.data.list
    excludedCount.value = res.data.excludedCount
    applicantCount.value = res.data.applicantCount ?? 0
  } catch {
    matches.value = []
  } finally {
    matchLoading.value = false
  }
}

async function recompute() {
  if (!current.value || !canCompute.value) return
  computing.value = true
  try {
    await computeMatch(current.value.id)
    ElMessage.success('已重新计算')
    await loadMatches()
    await loadPositionsQuiet()
  } catch {
    /* 拦截器已提示 */
  } finally {
    computing.value = false
  }
}

async function loadPositionsQuiet() {
  try {
    const res = await listPositions({ pageSize: 50, status: 'published' })
    const cur = positions.value.find((p) => p.id === current.value?.id)
    positions.value = res.data.list
    if (cur) current.value = positions.value.find((p) => p.id === cur.id) || cur
  } catch {
    /* 忽略 */
  }
}

// 数据时效：相对时间；悬浮显示绝对日期（title），超 90 天琥珀警示
function parseAsOf(s?: string) {
  if (!s) return null
  const d = new Date(s.replace(/-/g, '/'))
  return isNaN(d.getTime()) ? null : d
}
function relTime(s?: string) {
  const d = parseAsOf(s)
  if (!d) return '—'
  const days = Math.floor((Date.now() - d.getTime()) / 86400000)
  if (days < 0) return s
  if (days === 0) return '今天'
  if (days < 30) return `${days} 天前`
  const months = Math.floor(days / 30)
  if (months < 12) return `${months} 个月前`
  return `${Math.floor(months / 12)} 年前`
}
function isStale(s?: string) {
  const d = parseAsOf(s)
  if (!d) return false
  return (Date.now() - d.getTime()) / 86400000 > 90
}

async function openDetail(row: MatchListItem) {  try {
    const res = await getMatchDetail(row.matchId)
    detail.value = res.data
    drawer.value = true
  } catch {
    /* 拦截器已提示 */
  }
}

const GAP_TEXT: Record<string, string> = {
  severe: '严重',
  obvious: '明显',
  slight: '轻微',
}
const gapText = (l: string) => GAP_TEXT[l] || l
const gapType = (l: string) => (l === 'severe' ? 'danger' : l === 'obvious' ? 'warning' : 'primary')

onMounted(loadPositions)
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

.job-strip {
  background: #fff;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-md);
  padding: 10px 14px 12px;
  margin-bottom: 12px;
}
.job-strip-head {
  display: flex;
  align-items: center;
  gap: 12px;
}
.job-strip-title {
  flex: 0 0 auto;
  font-size: var(--font-sm);
  font-weight: 600;
  color: var(--text-secondary);
}
.job-chips {
  display: flex;
  gap: 8px;
  overflow-x: auto;
  padding: 2px 0 4px;
  min-width: 0;
}
.job-chip {
  flex: 0 0 auto;
  min-width: 180px;
  max-width: 230px;
  padding: 8px 12px;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-md);
  background: #fff;
  cursor: pointer;
}
.job-chip:hover {
  background: var(--bg-hover);
}
.job-chip.active {
  background: var(--color-primary-light);
  border-color: var(--color-primary-border);
  box-shadow: inset 0 -2px 0 var(--color-primary);
}
.chip-name {
  font-size: var(--font-sm);
  font-weight: 600;
  color: var(--text-primary);
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.job-chip.active .chip-name {
  color: var(--color-primary);
}
.chip-meta {
  margin-top: 2px;
  font-size: var(--font-xs);
  color: var(--text-tertiary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.job-empty {
  display: flex;
  align-items: center;
  gap: 12px;
  padding-top: 8px;
  font-size: var(--font-sm);
  color: var(--text-tertiary);
}

/* 口径说明行：表格上方辅助信息 */
.rule-note {
  padding: 0 16px 8px;
  margin: 4px 16px 8px;
  border-left: 2px solid #d1d5db;
  line-height: 18px;
}

/* 缺口项徽标：0=绿 / ≥1=黄绿（匹配是接近程度，不用红） */
.gap-chip {
  display: inline-block;
  min-width: 24px;
  padding: 1px 8px;
  border-radius: 999px;
  font-size: var(--font-xs);
  font-variant-numeric: tabular-nums;
  text-align: center;
}
.gap-chip.ok {
  background: #f0fdf4;
  color: #15803d;
  border: 1px solid #bbf7d0;
}
.gap-chip.warn {
  background: #f7fee7;
  color: #4d7c0f;
  border: 1px solid #d9f99d;
}

/* 数据时效：超 90 天琥珀警示 */
.stale {
  color: #d97706;
  cursor: help;
}
.match-cell {
  display: flex;
  align-items: center;
  gap: 8px;
}
.match-bar {
  flex: 1;
  min-width: 44px;
  height: 5px;
  border-radius: 999px;
  background: var(--border-light);
  overflow: hidden;
}
.match-bar i {
  display: block;
  height: 100%;
  border-radius: 999px;
  background: var(--color-primary);
}

.band {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: var(--font-xs);
}
/* 同色系渐进：匹配是「接近程度」不是「好坏」，不用红绿对立 */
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

.result-foot {
  padding: 10px 16px;
  border-top: 1px solid var(--border-light);
}
/* 期望岗位对口标记：对口同色系绿、不对口中性灰，不用红（不是错误） */
.expect-tag {
  display: inline-block;
  padding: 0 6px;
  border-radius: 999px;
  font-size: var(--font-xs);
  line-height: 16px;
}
.expect-tag.ok {
  background: #f0fdf4;
  color: #15803d;
  border: 1px solid #bbf7d0;
}
.expect-tag.off {
  background: var(--secondary);
  color: var(--muted-foreground);
  border: 1px solid var(--border-light);
}
.t-danger {
  color: var(--color-danger);
}

.drawer-body {
  padding: 0 4px;
}
.score-row {
  display: flex;
  align-items: center;
  gap: 14px;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--border-light);
}
.score {
  font-size: 32px;
  font-weight: 600;
  line-height: 1.1;
  color: var(--text-primary);
}
.block {
  padding: 14px 0;
  border-bottom: 1px solid var(--border-light);
}
.block-title {
  font-size: var(--font-sm);
  font-weight: 600;
  color: var(--text-primary);
  margin-bottom: 10px;
}
.gate-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 0;
  font-size: var(--font-sm);
}
.ok {
  color: var(--color-success);
}
.no {
  color: var(--color-danger);
}
.gate-item {
  width: 72px;
  color: var(--text-secondary);
}

.dim-table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--font-sm);
}
.dim-table th,
.dim-table td {
  padding: 6px 8px;
  border-bottom: 1px solid var(--border-light);
  text-align: left;
}
.dim-table th {
  font-weight: 500;
  color: var(--text-tertiary);
  font-size: var(--font-xs);
}
.dim-table .r {
  text-align: right;
}
.formula {
  margin-top: 8px;
  line-height: 1.6;
}

.short-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 6px 0;
  font-size: var(--font-sm);
}
.short-name {
  width: 90px;
  color: var(--text-secondary);
}
.note {
  margin-top: 14px;
  line-height: 1.6;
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
