<template>
  <div class="page">
    <div class="page-head">
      <h2 class="page-title">权限审批</h2>
      <el-button v-if="canApply" type="primary" plain @click="openApply">提交权限申请</el-button>
    </div>

    <el-card shadow="never" class="block">
      <template #header>
        <div class="card-head">
          <el-radio-group v-model="scope" @change="reload">
            <el-radio-button value="all" v-if="canApprove">待审批（全部）</el-radio-button>
            <el-radio-button value="mine">我的申请</el-radio-button>
          </el-radio-group>
          <el-select v-model="statusFilter" clearable placeholder="全部状态" style="width: 140px" @change="reload">
            <el-option v-for="(v, k) in STATUS_NAMES" :key="k" :label="v" :value="k" />
          </el-select>
        </div>
      </template>

      <el-table :data="rows" v-loading="loading" style="width: 100%">
        <el-table-column label="申请人" width="110">
          <template #default="{ row }">{{ row.applicantName }}</template>
        </el-table-column>
        <el-table-column label="申请角色" width="150">
          <template #default="{ row }">{{ row.requestRoleName }}</template>
        </el-table-column>
        <el-table-column label="申请理由" min-width="240" show-overflow-tooltip>
          <template #default="{ row }">{{ row.reason }}</template>
        </el-table-column>
        <el-table-column label="状态" width="110">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status)" effect="light">{{ STATUS_NAMES[row.status as ApplicationStatus] || row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="审批人 / 意见" min-width="200" show-overflow-tooltip>
          <template #default="{ row }">
            <span v-if="row.approverName">{{ row.approverName }}：{{ row.opinion || '—' }}</span>
            <span v-else class="t-tertiary">—</span>
          </template>
        </el-table-column>
        <el-table-column label="申请时间" width="160">
          <template #default="{ row }">{{ fmtTime(row.createdAt) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="180" fixed="right">
          <template #default="{ row }">
            <template v-if="row.status === 'pending'">
              <template v-if="canApprove && row.applicantUserId !== myUserId">
                <el-button size="small" type="primary" @click="decide(row, 'approve')">通过</el-button>
                <el-button size="small" type="danger" plain @click="decide(row, 'reject')">驳回</el-button>
              </template>
              <el-button v-if="row.applicantUserId === myUserId" size="small" @click="onCancel(row)">撤销</el-button>
            </template>
            <span v-else class="t-tertiary t-xs">{{ fmtTime(row.decidedAt) }}</span>
          </template>
        </el-table-column>
        <template #empty>暂无申请记录</template>
      </el-table>
    </el-card>

    <!-- 提交申请 -->
    <el-dialog v-model="applyVisible" title="提交权限申请" width="480px">
      <el-form label-width="80px">
        <el-form-item label="申请角色">
          <el-select v-model="applyRoleId" placeholder="选择目标角色" style="width: 100%">
            <el-option
              v-for="r in roleOptions"
              :key="r.id"
              :label="r.name + (ownedCodes.includes(r.code) ? '（已拥有）' : '')"
              :value="r.id"
              :disabled="ownedCodes.includes(r.code)"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="申请理由">
          <el-input v-model="applyReason" type="textarea" :rows="3" maxlength="256" show-word-limit
                    placeholder="说明申请该角色的业务原因（2-256 字）" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="applyVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitApply">提交</el-button>
      </template>
    </el-dialog>

    <!-- 审批意见 -->
    <el-dialog v-model="decideVisible" :title="decideAction === 'approve' ? '通过申请' : '驳回申请'" width="440px">
      <p class="t-sm" style="margin: 0 0 12px">
        {{ decideRow?.applicantName }} 申请「{{ decideRow?.requestRoleName }}」，
        {{ decideAction === 'approve' ? '通过后将立即授予该角色（无需对方重新登录）。' : '请填写驳回意见。' }}
      </p>
      <el-input v-model="decideOpinion" type="textarea" :rows="3" maxlength="256" show-word-limit
                :placeholder="decideAction === 'approve' ? '审批意见（可选）' : '驳回意见（必填）'" />
      <template #footer>
        <el-button @click="decideVisible = false">取消</el-button>
        <el-button :type="decideAction === 'approve' ? 'primary' : 'danger'" :loading="submitting" @click="confirmDecide">
          {{ decideAction === 'approve' ? '确认通过' : '确认驳回' }}
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { authApplicationApi } from '@/api/authApplication'
import type { AuthApplicationItem, ApplicationStatus, RoleOption } from '@/api/authApplication'
import { useUserStore } from '@/stores/user'

const userStore = useUserStore()
// 提交申请=auth:apply（全员）；审批=auth:approve（审批人）。两者权限不同，不可混用。
const canApprove = computed(() => userStore.hasPerm('auth:approve'))
const canApply = computed(() => userStore.hasPerm('auth:apply'))
const myUserId = computed(() => userStore.userInfo?.id ?? '')

const STATUS_NAMES: Record<ApplicationStatus, string> = {
  pending: '待审批',
  approved: '已通过',
  rejected: '已驳回',
  cancelled: '已撤销',
}
const statusType = (s: string) =>
  ({ pending: 'warning', approved: 'success', rejected: 'danger', cancelled: 'info' })[s] || 'info'

const scope = ref<'all' | 'mine'>(canApprove.value ? 'all' : 'mine')
const statusFilter = ref<ApplicationStatus | ''>('')
const loading = ref(false)
const rows = ref<AuthApplicationItem[]>([])

const roleOptions = ref<RoleOption[]>([])
const ownedCodes = computed(() =>
  userStore.userInfo ? [userStore.userInfo.role_code].filter(Boolean) : [],
)

const applyVisible = ref(false)
const applyRoleId = ref('')
const applyReason = ref('')
const submitting = ref(false)

const decideVisible = ref(false)
const decideRow = ref<AuthApplicationItem | null>(null)
const decideAction = ref<'approve' | 'reject'>('approve')
const decideOpinion = ref('')

const fmtTime = (t: string | null) => (t ? t.replace('T', ' ').slice(0, 16).replace(/\+08:00$/, '') : '—')

async function load() {
  loading.value = true
  try {
    const res = await authApplicationApi.list({
      scope: scope.value,
      status: (statusFilter.value || undefined) as ApplicationStatus | undefined,
      page: 1,
      pageSize: 50,
    })
    rows.value = res.data.list
  } finally {
    loading.value = false
  }
}

function reload() {
  load()
}

async function openApply() {
  if (!roleOptions.value.length) {
    const res = await authApplicationApi.selectableRoles()
    roleOptions.value = res.data.list
  }
  applyRoleId.value = ''
  applyReason.value = ''
  applyVisible.value = true
}

async function submitApply() {
  if (!applyRoleId.value) return ElMessage.warning('请选择申请角色')
  if (applyReason.value.trim().length < 2) return ElMessage.warning('请填写申请理由（至少 2 字）')
  submitting.value = true
  try {
    await authApplicationApi.apply(applyRoleId.value, applyReason.value.trim())
    ElMessage.success('申请已提交，等待审批')
    applyVisible.value = false
    scope.value = 'mine'
    reload()
  } finally {
    submitting.value = false
  }
}

function decide(row: AuthApplicationItem, action: 'approve' | 'reject') {
  decideRow.value = row
  decideAction.value = action
  decideOpinion.value = ''
  decideVisible.value = true
}

async function confirmDecide() {
  if (!decideRow.value) return
  if (decideAction.value === 'reject' && !decideOpinion.value.trim()) {
    return ElMessage.warning('驳回必须填写意见')
  }
  submitting.value = true
  try {
    await (decideAction.value === 'approve'
      ? authApplicationApi.approve(decideRow.value.id, decideOpinion.value.trim() || undefined)
      : authApplicationApi.reject(decideRow.value.id, decideOpinion.value.trim()))
    ElMessage.success(decideAction.value === 'approve' ? '已通过并授予角色' : '已驳回')
    decideVisible.value = false
    reload()
  } finally {
    submitting.value = false
  }
}

async function onCancel(row: AuthApplicationItem) {
  await ElMessageBox.confirm('确定撤销这条申请吗？', '撤销申请', { type: 'warning' })
  await authApplicationApi.cancel(row.id)
  ElMessage.success('已撤销')
  reload()
}

onMounted(() => {
  if (!scope.value && canApprove.value) scope.value = 'all'
  load()
})
</script>

<style scoped>
.page-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 14px;
}
.page-title {
  font-size: 18px;
  font-weight: 600;
  margin: 0;
}
.card-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
</style>
