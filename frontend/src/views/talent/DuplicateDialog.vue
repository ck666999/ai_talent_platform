<template>
  <el-dialog
    :model-value="modelValue"
    title="查重检测"
    width="640px"
    :close-on-click-modal="false"
    @update:model-value="(v: boolean) => emit('update:modelValue', v)"
    @closed="reset"
  >
    <!-- 目标档案 -->
    <div class="target">
      <el-icon><User /></el-icon>
      <b>{{ profile?.name }}</b>
      <span class="t-xs t-tertiary">{{ profile?.latestCompany || '—' }} · {{ profile?.phoneMasked || '' }}</span>
    </div>

    <div v-loading="checking" class="result" style="min-height: 120px">
      <!-- 未检测 / 无重复 -->
      <el-empty
        v-if="!checking && result && result.level === 'none'"
        description="未发现重复档案"
        :image-size="72"
      />

      <!-- 检测结果 -->
      <template v-if="!checking && result && result.level !== 'none'">
        <div class="level-row">
          <span class="t-xs t-tertiary">判定通道：</span>
          <el-tag size="small" :type="levelTagType" effect="light">{{ levelLabel }}</el-tag>
          <span class="t-xs t-tertiary">{{ channelLabel }}</span>
        </div>

        <div v-for="c in result.candidates" :key="c.profileId" class="cand">
          <div class="cand-main">
            <div class="cand-name">
              <b>{{ c.name }}</b>
              <el-tag size="small" effect="plain" type="info">#{{ c.profileId }}</el-tag>
              <el-tag size="small" :type="c.similarity >= 1 ? 'danger' : 'warning'" effect="light">
                相似度 {{ Math.round(c.similarity * 100) }}%
              </el-tag>
            </div>
            <div class="t-xs t-tertiary">{{ c.reason }}</div>
          </div>
          <div class="cand-actions">
            <el-button size="small" @click="onNotDuplicate(c)">非重复</el-button>
            <el-button
              v-if="userStore.hasPerm('talent:merge')"
              size="small"
              type="primary"
              @click="openMerge(c)"
            >
              合并…
            </el-button>
          </div>
        </div>
        <div v-if="!userStore.hasPerm('talent:merge')" class="t-xs t-tertiary perm-hint">
          合并与撤销需要「合并档案」权限（HR 负责人 / 管理员）
        </div>
      </template>

      <!-- 合并成功回执 -->
      <template v-if="merged">
        <el-alert type="success" :closable="false" class="merge-ok">
          <template #title>
            已合并 #{{ merged.mergedId }} → #{{ profile?.id }}，{{ fmtDeadline(merged.undoDeadline) }} 前可撤销
          </template>
        </el-alert>
        <div class="undo-row">
          <el-button size="small" type="warning" plain :loading="undoing" @click="onUndo">
            撤销合并
          </el-button>
          <span class="t-xs t-tertiary">撤销后两份档案恢复独立</span>
        </div>
      </template>
    </div>

    <!-- 合并确认：字段来源选择 -->
    <el-dialog
      v-model="mergeVisible"
      title="合并确认"
      width="560px"
      append-to-body
      :close-on-click-modal="false"
    >
      <el-alert
        type="warning"
        :closable="false"
        show-icon
        class="merge-warn"
        title="合并后 #被合并档案 将标记为「已合并」并保留 24 小时撤销窗口；工作经历、教育、技能、标签会迁移到主档案。"
      />
      <div class="merge-heads">
        <span class="t-xs t-tertiary">字段（仅列出两份不一致的）</span>
        <span class="t-xs">主档案 #{{ profile?.id }} {{ profile?.name }}</span>
        <span class="t-xs">被合并 #{{ mergeTarget?.profileId }} {{ mergeTarget?.name }}</span>
      </div>
      <div v-for="f in diffFields" :key="f.key" class="diff-row">
        <span class="diff-name">{{ f.label }}</span>
        <el-radio-group v-model="f.source" size="small">
          <el-radio value="main">{{ fmtVal(f.main) }}</el-radio>
          <el-radio value="other">{{ fmtVal(f.other) }}</el-radio>
        </el-radio-group>
      </div>
      <div v-if="!diffFields.length" class="t-sm t-tertiary" style="padding: 8px 0">
        两份档案的基础字段一致，将直接迁移子表数据。
      </div>
      <template #footer>
        <el-button @click="mergeVisible = false">取消</el-button>
        <el-button type="primary" :loading="merging" @click="doMerge">确认合并</el-button>
      </template>
    </el-dialog>

    <template #footer>
      <el-button @click="emit('update:modelValue', false)">关闭</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { User } from '@element-plus/icons-vue'
import {
  checkDuplicate,
  markNotDuplicate,
  mergeProfiles,
  undoMerge,
  getTalent,
  type DuplicateCheckData,
  type DuplicateCandidate,
  type MergeResultData,
  type TalentListItem,
} from '@/api/talent'
import { useUserStore } from '@/stores/user'

const props = defineProps<{ modelValue: boolean; profile: TalentListItem | null }>()
const emit = defineEmits<{
  (e: 'update:modelValue', v: boolean): void
  (e: 'merged'): void
}>()

const userStore = useUserStore()

const checking = ref(false)
const result = ref<DuplicateCheckData | null>(null)
const merged = ref<MergeResultData & { mergedId: string } | null>(null)
const undoing = ref(false)

const mergeVisible = ref(false)
const mergeTarget = ref<DuplicateCandidate | null>(null)
const merging = ref(false)
const diffFields = ref<{ key: string; label: string; main: any; other: any; source: 'main' | 'other' }[]>([])

const levelLabel = computed(() => {
  const map: Record<string, string> = { strong: '高度疑似', medium: '中度疑似', weak: '弱疑似' }
  return map[result.value?.level || ''] || result.value?.level || ''
})
const levelTagType = computed(() => {
  const map: Record<string, string> = { strong: 'danger', medium: 'warning', weak: 'info' }
  return (map[result.value?.level || ''] || 'info') as 'danger' | 'warning' | 'info'
})
const channelLabel = computed(() => {
  const map: Record<string, string> = { phone: '手机号 / 邮箱通道', name_company: '姓名 + 公司通道' }
  return map[result.value?.channel || ''] || ''
})

watch(
  () => props.modelValue,
  (v) => {
    if (v && props.profile) runCheck()
  }
)

function reset() {
  result.value = null
  merged.value = null
  mergeVisible.value = false
  mergeTarget.value = null
  diffFields.value = []
}

async function runCheck() {
  if (!props.profile) return
  checking.value = true
  merged.value = null
  try {
    const res = await checkDuplicate({ profileId: props.profile.id })
    result.value = res.data
  } catch {
    result.value = { level: 'none', channel: null, candidates: [] }
  } finally {
    checking.value = false
  }
}

async function onNotDuplicate(c: DuplicateCandidate) {
  if (!props.profile) return
  try {
    await ElMessageBox.confirm(
      `确认将「${props.profile.name}」与「${c.name}」标记为非重复？之后查重不再互相提示。`,
      '标记非重复',
      { type: 'info', confirmButtonText: '确认', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  await markNotDuplicate(props.profile.id, c.profileId)
  ElMessage.success('已标记为非重复')
  runCheck()
}

// ---------- 合并 ----------
const FIELD_DEFS: { key: string; label: string; pick: (d: any) => any }[] = [
  { key: 'phone', label: '手机号', pick: (d) => d.basic?.phone ?? d.basic?.phoneMasked ?? null },
  { key: 'email', label: '邮箱', pick: (d) => d.basic?.email ?? d.basic?.emailMasked ?? null },
  { key: 'latest_company', label: '当前公司', pick: (d) => d.work?.latestCompany ?? null },
  { key: 'latest_position', label: '当前职位', pick: (d) => d.work?.latestPosition ?? null },
  { key: 'highest_edu', label: '最高学历', pick: (d) => d.education?.highestEdu ?? null },
  { key: 'major', label: '专业', pick: (d) => d.education?.major ?? null },
  { key: 'city', label: '城市', pick: (d) => d.basic?.city ?? null },
]

async function openMerge(c: DuplicateCandidate) {
  if (!props.profile) return
  mergeTarget.value = c
  const [mainRes, otherRes] = await Promise.all([getTalent(props.profile.id), getTalent(c.profileId)])
  const main = mainRes.data
  const other = otherRes.data
  diffFields.value = FIELD_DEFS.map((def) => {
    const mainVal = def.pick(main)
    const otherVal = def.pick(other)
    return {
      key: def.key,
      label: def.label,
      main: mainVal,
      other: otherVal,
      source: 'main' as const,
    }
  }).filter((f) => String(f.main ?? '') !== String(f.other ?? '') && (f.main != null || f.other != null))
  mergeVisible.value = true
}

async function doMerge() {
  if (!props.profile || !mergeTarget.value) return
  merging.value = true
  try {
    const overrides: Record<string, string> = {}
    for (const f of diffFields.value) {
      if (f.source === 'other') overrides[f.key] = mergeTarget.value.profileId
    }
    const res = await mergeProfiles({
      mainProfileId: props.profile.id,
      mergedProfileId: mergeTarget.value.profileId,
      fieldOverrides: Object.keys(overrides).length ? overrides : undefined,
    })
    merged.value = { ...res.data, mergedId: mergeTarget.value.profileId }
    mergeVisible.value = false
    ElMessage.success('合并完成')
    emit('merged')
  } finally {
    merging.value = false
  }
}

async function onUndo() {
  if (!props.profile || !merged.value) return
  undoing.value = true
  try {
    await undoMerge(props.profile.id)
    ElMessage.success('已撤销合并，档案恢复')
    merged.value = null
    emit('merged')
  } finally {
    undoing.value = false
  }
}

function fmtVal(v: any) {
  if (v === null || v === undefined || v === '') return '（空）'
  return String(v).length > 14 ? String(v).slice(0, 14) + '…' : String(v)
}

function fmtDeadline(iso: string) {
  const d = new Date(iso)
  const h = Math.max(0, Math.round((d.getTime() - Date.now()) / 3600000))
  return `${d.getMonth() + 1}-${String(d.getDate()).padStart(2, '0')} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}（约 ${h} 小时后）`
}
</script>

<style scoped>
.target {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  background: var(--bg-page, #f9fafb);
  border-radius: var(--radius-md, 8px);
  margin-bottom: 12px;
}
.level-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
}
.cand {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 12px;
  border: 1px solid var(--border-light, #e5e7eb);
  border-radius: var(--radius-md, 8px);
  margin-bottom: 8px;
}
.cand-name {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 2px;
}
.cand-actions {
  flex: 0 0 auto;
  display: flex;
  gap: 6px;
}
.perm-hint {
  margin-top: 4px;
}
.merge-ok {
  margin-top: 8px;
}
.undo-row {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 10px;
}
.merge-warn {
  margin-bottom: 12px;
}
.merge-heads {
  display: grid;
  grid-template-columns: 90px 1fr 1fr;
  gap: 8px;
  padding: 6px 0;
  border-bottom: 1px solid var(--border-light, #e5e7eb);
  margin-bottom: 4px;
}
.diff-row {
  display: grid;
  grid-template-columns: 90px 1fr;
  align-items: center;
  gap: 8px;
  padding: 6px 0;
}
.diff-name {
  font-size: var(--font-sm, 13px);
  color: var(--text-secondary, #4b5563);
}
</style>
