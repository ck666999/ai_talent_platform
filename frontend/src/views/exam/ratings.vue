<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">评级确认</h2>
        <div class="t-xs t-tertiary">
          系统自动评级，HR 负责人确认后生效；与系统评级不同时须填写理由（M5.5 双轨评级）
        </div>
      </div>
    </div>

    <div class="card list-card">
      <div v-if="loading" class="card-body">
        <div v-for="i in 5" :key="i" class="skeleton" style="height: 52px; margin-bottom: 10px"></div>
      </div>
      <div v-else-if="!ratings.length" class="card-body empty-block">
        <el-icon :size="26"><Medal /></el-icon>
        <div>暂无评级记录</div>
        <div class="t-xs">复核完成后，系统会自动生成评级，在此确认</div>
      </div>
      <div class="table-scroll table-scroll--wide" v-else>
        <el-table :data="ratings" style="width: 100%">
          <el-table-column label="员工" width="120">
            <template #default="{ row }">{{ row.name || '-' }}</template>
          </el-table-column>
          <el-table-column label="批次" min-width="150">
            <template #default="{ row }">{{ row.batchName }}</template>
          </el-table-column>
          <el-table-column label="总分" width="90">
            <template #default="{ row }">
              <span class="num">{{ row.totalScore ?? '-' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="系统评级" width="110">
            <template #default="{ row }">
              <el-tag size="small" :type="gradeType(row.sysGrade)" effect="plain">
                {{ row.sysGrade || '-' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="确认评级" width="110">
            <template #default="{ row }">
              <el-tag v-if="row.confirmed" size="small" :type="gradeType(row.finalGrade)" effect="dark">
                {{ row.finalGrade }}
              </el-tag>
              <span v-else class="t-tertiary t-xs">未确认</span>
            </template>
          </el-table-column>
          <el-table-column label="状态" width="100">
            <template #default="{ row }">
              <el-tag size="small" :type="row.confirmed ? 'success' : 'warning'" effect="plain">
                {{ row.confirmed ? '已确认' : '待确认' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="测评时间" width="150">
            <template #default="{ row }">{{ fmtTime(row.measuredAt) }}</template>
          </el-table-column>
          <el-table-column label="操作" width="130" fixed="right">
            <template #default="{ row }">
              <el-button
                link
                size="small"
                type="primary"
                :disabled="row.confirmed"
                @click="openConfirmDialog(row)"
              >
                确认评级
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

    <!-- 确认评级对话框 -->
    <el-dialog v-model="dialogVisible" title="确认评级" width="520px">
      <div class="confirm-body">
        <div class="cf-row">
          <span class="cf-label">员工</span>
          <span class="cf-value">{{ current?.name }}</span>
        </div>
        <div class="cf-row">
          <span class="cf-label">批次</span>
          <span class="cf-value">{{ current?.batchName }}</span>
        </div>
        <div class="cf-row">
          <span class="cf-label">总分</span>
          <span class="cf-value num">{{ current?.totalScore }}</span>
        </div>
        <div class="cf-row">
          <span class="cf-label">系统评级</span>
          <el-tag size="small" :type="gradeType(current?.sysGrade)" effect="plain">
            {{ current?.sysGrade }}
          </el-tag>
        </div>
        <div class="cf-row">
          <span class="cf-label">确认评级</span>
          <el-select v-model="form.grade" style="width: 140px">
            <el-option label="S" value="S" />
            <el-option label="A" value="A" />
            <el-option label="B" value="B" />
            <el-option label="C" value="C" />
            <el-option label="D" value="D" />
          </el-select>
        </div>
        <div class="cf-row cf-col">
          <span class="cf-label">
            理由
            <span v-if="isOverride" class="t-xs" style="color: var(--color-danger)">
              （与系统评级不同，必填）
            </span>
          </span>
          <el-input
            v-model="form.reason"
            type="textarea"
            :rows="3"
            placeholder="确认说明；若调整评级请说明依据"
          />
        </div>
      </div>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="doConfirm">确认</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { listRatings, confirmRating, type RatingItem } from '@/api/exam'

const GRADE_TYPES: Record<string, string> = {
  S: 'success',
  A: 'success',
  B: 'primary',
  C: 'warning',
  D: 'danger',
}
const gradeType = (g?: string | null) => (g ? GRADE_TYPES[g] || 'info' : 'info')

const page = ref(1)
const pageSize = ref(20)
const total = ref(0)
const loading = ref(true)
const ratings = ref<RatingItem[]>([])

const dialogVisible = ref(false)
const saving = ref(false)
const current = ref<RatingItem | null>(null)

const form = reactive({ grade: '', reason: '' })

const isOverride = computed(
  () => !!current.value && form.grade !== current.value.sysGrade
)

function fmtTime(s: string | null) {
  if (!s) return '-'
  const d = new Date(s)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

async function reload() {
  loading.value = true
  try {
    const res = await listRatings({ page: page.value, pageSize: pageSize.value })
    ratings.value = res.data.list
    total.value = res.data.total
  } catch {
    ratings.value = []
  } finally {
    loading.value = false
  }
}

function onPage(p: number) {
  page.value = p
  reload()
}

function openConfirmDialog(row: RatingItem) {
  current.value = row
  form.grade = row.sysGrade || ''
  form.reason = ''
  dialogVisible.value = true
}

async function doConfirm() {
  if (!current.value) return
  if (isOverride.value && !form.reason.trim()) {
    ElMessage.warning('与系统评级不同时必须填写理由')
    return
  }
  saving.value = true
  try {
    await confirmRating(current.value.id, {
      grade: form.grade || undefined,
      reason: form.reason || undefined,
    })
    ElMessage.success('评级已确认')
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
  margin-bottom: 14px;
}
.pager {
  display: flex;
  justify-content: flex-end;
  padding: 10px var(--space-4);
}

.confirm-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.cf-row {
  display: flex;
  align-items: center;
  gap: 12px;
}
.cf-row.cf-col {
  flex-direction: column;
  align-items: flex-start;
  gap: 6px;
}
.cf-label {
  width: 80px;
  flex: 0 0 80px;
  font-size: var(--font-sm);
  color: var(--text-tertiary);
}
.cf-value {
  font-size: var(--font-sm);
  color: var(--text-primary);
}

@media (max-width: 768px) {
  .page-head {
    align-items: flex-start;
    flex-direction: column;
  }
}
</style>
