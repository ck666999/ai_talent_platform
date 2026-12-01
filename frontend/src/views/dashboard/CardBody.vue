<template>
  <!-- 卡片正文：按 key 分派。缺数据一律走 empty-block，不显示 0 -->
  <div class="card-body-inner">
    <!-- 加载中：骨架，避免闪一下「无数据」 -->
    <div v-if="loading" class="sk">
      <div class="skeleton" style="height: 28px; width: 60%"></div>
      <div class="skeleton" style="height: 12px; width: 40%; margin-top: 10px"></div>
    </div>

    <!-- 单卡超时/失败降级（M8.5 必做项） -->
    <div v-else-if="error" class="empty-block">
      <el-icon :size="22"><WarningFilled /></el-icon>
      <div>{{ error }}</div>
      <el-button size="small" @click="$emit('retry')">点击重试</el-button>
    </div>

    <!-- 数据不可用（缺数据源，不是 0） -->
    <div v-else-if="data && data.available === false" class="empty-block">
      <el-icon :size="22"><InfoFilled /></el-icon>
      <div>{{ data.reason || card?.emptyState?.text }}</div>
      <el-button v-if="action" size="small" type="primary" plain @click="go(action.url)">
        {{ action.text }}
      </el-button>
    </div>

    <!-- 空集合 -->
    <div v-else-if="data && data.empty" class="empty-block">
      <div>{{ card?.emptyState?.text || data.emptyState?.text }}</div>
      <el-button
        v-if="emptyAction"
        size="small"
        type="primary"
        plain
        @click="go(emptyAction.url)"
      >
        {{ emptyAction.text }}
      </el-button>
    </div>

    <template v-else-if="data">
      <!-- ---------- 单值指标 ---------- -->
      <div v-if="isMetric" class="metric">
        <div class="metric-value num">
          {{ data.value }}<span class="metric-unit">{{ card?.unit || '' }}</span>
        </div>
        <div class="metric-sub t-xs t-tertiary">{{ metricSub }}</div>
      </div>

      <!-- ---------- 学习进度 ---------- -->
      <div v-else-if="card?.key === 'learning_progress'" class="metric">
        <div class="metric-value num">
          {{ data.confirmed }}<span class="metric-unit">/ {{ data.records }} 条已确认</span>
        </div>
        <div class="metric-sub t-xs t-tertiary">
          申报 {{ data.declaredHours }} 学时 · 已校验 {{ data.verifiedHours }} 学时（两者不混算）
        </div>
      </div>

      <!-- ---------- 缺口热力图 ---------- -->
      <div v-else-if="card?.key === 'gap_heatmap'" class="heat">
        <div v-for="d in data.dimensions" :key="d.dimCode" class="heat-row">
          <div class="heat-label">{{ d.dimName }}</div>
          <div class="heat-bar">
            <span
              v-for="lv in levels"
              :key="lv.key"
              class="heat-seg"
              :style="{ flex: d[lv.key] || 0, background: lv.color }"
              :title="`${lv.text} ${d[lv.key] || 0} 人`"
            />
          </div>
          <div class="heat-count t-xs t-tertiary">
            {{ (d.severe || 0) + (d.obvious || 0) }} 严重
          </div>
        </div>
        <div class="legend t-xs t-tertiary">
          <span v-for="lv in levels" :key="lv.key"><i :style="{ background: lv.color }" />{{ lv.text }}</span>
          <span class="legend-note">有数据 {{ data.headcountWithData }} 人 · 无数据 {{ data.headcountNoData }} 人</span>
        </div>
      </div>

      <!-- ---------- 缺口 TOP3 / 我的缺口 ---------- -->
      <div v-else-if="card?.key === 'team_gap_top3' || card?.key === 'my_gap_top3'" class="list">
        <div v-for="(it, i) in data.items" :key="it.dimCode" class="list-row">
          <span class="rank">{{ i + 1 }}</span>
          <span class="list-name">{{ it.dimName }}</span>
          <template v-if="card?.key === 'team_gap_top3'">
            <span class="t-xs t-tertiary">
              严重 {{ it.severe }} · 明显 {{ it.obvious }} · 轻微 {{ it.slight }}
            </span>
          </template>
          <el-tag v-else size="small" :type="gapTagType(it.level)" effect="light">
            {{ gapText(it.level) }}
          </el-tag>
        </div>
        <div v-if="card?.key === 'my_gap_top3'" class="note t-xs t-tertiary">
          只显示分级，不显示分差 —— 缺口用于培训规划，不作为绩效依据
        </div>
      </div>

      <!-- ---------- 能力雷达（六维横条） ---------- -->
      <div v-else-if="card?.key === 'ability_radar'" class="radar">
        <div v-for="d in data.dimensions" :key="d.dimCode" class="radar-row">
          <div class="radar-label">{{ d.dimName }}</div>
          <div class="radar-track">
            <div class="radar-fill" :style="{ width: (d.score / 5) * 100 + '%' }" />
          </div>
          <div class="radar-score num">{{ d.score.toFixed(1) }}</div>
        </div>
        <div class="note t-xs t-tertiary">
          评级 {{ data.rating?.grade || '—' }} · 测评日期 {{ data.measuredAt || '—' }}
        </div>
      </div>

      <!-- ---------- 兜底：直接展示 JSON 里的主要标量 ---------- -->
      <pre v-else class="raw">{{ data }}</pre>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import type { CardData } from '@/api/workbench'

const props = defineProps<{
  card: any
  data: Record<string, any> | null
  loading: boolean
  error: string | null
}>()
defineEmits<{ retry: [] }>()

const router = useRouter()

const METRICS = [
  'headcount',
  'attrition',
  'exam_coverage',
  'dept_headcount',
  'queue_count',
  'month_onboard',
  'pending_training',
]
const isMetric = computed(() => METRICS.includes(props.card?.key))

const action = computed(() => props.data?.emptyState?.action || null)
const emptyAction = computed(() => props.card?.emptyState?.action || props.data?.emptyState?.action || null)

const metricSub = computed(() => {
  const d = props.data || {}
  switch (props.card?.key) {
    case 'headcount':
      return `本月新增 ${d.monthNew ?? 0} · 候选人在库 ${d.candidateCount ?? 0}${d.note ? ' · ' + d.note : ''}`
    case 'exam_coverage':
      return `${d.period || ''}已覆盖 ${d.covered ?? 0} / ${d.total ?? 0} 人`
    case 'dept_headcount':
      return `在职 ${d.onDuty ?? 0} · 候选人 ${d.candidate ?? 0}`
    case 'queue_count':
      return `待补录 ${d.incomplete ?? 0} · 解析中 ${d.parsing ?? 0}`
    case 'month_onboard':
      return '本月新入职员工'
    case 'pending_training':
      return '等待确认的培训记录'
    default:
      return ''
  }
})

const levels = [
  { key: 'severe', text: '严重', color: '#dc2626' },
  { key: 'obvious', text: '明显', color: '#d97706' },
  { key: 'slight', text: '轻微', color: '#2563eb' },
  { key: 'none', text: '达标', color: '#e5e7eb' },
]

const GAP_TEXT: Record<string, string> = {
  severe: '严重',
  obvious: '明显',
  slight: '轻微',
  none: '达标',
}
const gapText = (l: string) => GAP_TEXT[l] || l
const gapTagType = (l: string) => (l === 'severe' ? 'danger' : l === 'obvious' ? 'warning' : 'primary')

function go(url?: string) {
  if (url) router.push(url)
}
</script>

<style scoped>
.card-body-inner {
  min-height: 84px;
}
.sk {
  padding: 4px 0;
}

.metric-value {
  font-size: 28px;
  font-weight: 600;
  line-height: 1.1;
  color: var(--text-primary);
}
.metric-unit {
  font-size: 13px;
  font-weight: 400;
  color: var(--text-tertiary);
  margin-left: 4px;
}
.metric-sub {
  margin-top: 6px;
}

/* 热力图：用分段条而不是真热力图，四档人数一眼能比 */
.heat-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 4px 0;
}
.heat-label {
  width: 68px;
  font-size: 12px;
  color: var(--text-secondary);
}
.heat-bar {
  flex: 1;
  display: flex;
  height: 10px;
  border-radius: 999px;
  overflow: hidden;
  background: var(--border-light);
}
.heat-seg {
  display: block;
  height: 100%;
}
.heat-count {
  width: 56px;
  text-align: right;
}
.legend {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-top: 10px;
  padding-top: 8px;
  border-top: 1px solid var(--border-light);
}
.legend i {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 2px;
  margin-right: 4px;
}
.legend-note {
  margin-left: auto;
}

.list-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 7px 0;
  border-bottom: 1px solid var(--border-light);
}
.list-row:last-child {
  border-bottom: none;
}
.rank {
  width: 18px;
  height: 18px;
  border-radius: 50%;
  background: var(--bg-hover);
  color: var(--text-secondary);
  font-size: 11px;
  display: flex;
  align-items: center;
  justify-content: center;
}
.list-name {
  flex: 1;
  font-size: var(--font-sm);
}
.note {
  margin-top: 8px;
}

.radar-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 4px 0;
}
.radar-label {
  width: 68px;
  font-size: 12px;
  color: var(--text-secondary);
}
.radar-track {
  flex: 1;
  height: 8px;
  background: var(--border-light);
  border-radius: 999px;
  overflow: hidden;
}
.radar-fill {
  height: 100%;
  background: var(--color-primary);
  border-radius: 999px;
}
.radar-score {
  width: 30px;
  text-align: right;
  font-size: 12px;
  color: var(--text-secondary);
}

.raw {
  font-size: 12px;
  color: var(--text-tertiary);
  white-space: pre-wrap;
  margin: 0;
}
</style>
