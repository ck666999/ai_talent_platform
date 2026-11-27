<template>
  <div class="page">
    <div class="page-head">
      <h2 class="page-title">人才档案</h2>
      <div class="page-actions">
        <span class="t-xs t-tertiary">列表不返回身份证与薪资：浏览场景最小必要</span>
        <el-button
          v-if="userStore.hasPerm('talent:import')"
          type="primary"
          size="small"
          @click="router.push('/talent/import')"
        >
          <el-icon><Upload /></el-icon>导入简历
        </el-button>
      </div>
    </div>

    <div class="card">
      <!-- 筛选 -->
      <div class="filters">
        <el-input
          v-model="keyword"
          placeholder="姓名 / 公司 / 岗位"
          clearable
          style="width: 240px"
          @keyup.enter="reload"
          @clear="reload"
        >
          <template #prefix><el-icon><Search /></el-icon></template>
        </el-input>
        <el-select v-model="subjectType" placeholder="主体类型" clearable style="width: 130px" @change="reload">
          <el-option label="员工" value="employee" />
          <el-option label="候选人" value="candidate" />
        </el-select>
        <el-select v-model="status" placeholder="状态" clearable style="width: 130px" @change="reload">
          <el-option v-for="(v, k) in STATUS" :key="k" :label="v" :value="k" />
        </el-select>
        <el-button type="primary" @click="reload">查询</el-button>
        <div class="grow" />
        <span class="t-xs t-tertiary">共 {{ total }} 份</span>
      </div>

      <div class="table-scroll table-scroll--wide">
        <el-table
          v-loading="loading"
          :data="rows"
          style="width: 100%"
          :row-style="{ cursor: 'pointer' }"
          @row-click="open"
        >
          <el-table-column label="姓名" width="140">
            <template #default="{ row }">
              <div class="name-cell">
                <span class="name">{{ row.name }}</span>
                <span class="t-xs t-tertiary">{{ row.phoneMasked }}</span>
              </div>
            </template>
          </el-table-column>
          <el-table-column label="当前公司 / 岗位" min-width="220">
            <template #default="{ row }">
              <div>{{ row.latestCompany || '—' }}</div>
              <div class="t-xs t-tertiary">{{ row.latestPosition || '—' }}</div>
            </template>
          </el-table-column>
          <el-table-column label="学历" width="130">
            <template #default="{ row }">
              <span>{{ row.highestEdu || '—' }}</span>
              <span class="t-xs t-tertiary"> {{ row.major || '' }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="city" label="城市" width="90" />
          <el-table-column label="类型" width="90">
            <template #default="{ row }">
              <el-tag size="small" effect="plain" :type="row.subjectType === 'employee' ? '' : 'info'">
                {{ row.subjectType === 'employee' ? '员工' : '候选人' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="状态" width="100">
            <template #default="{ row }">
              <el-tag size="small" :type="statusType(row.status)" effect="light">
                {{ STATUS[row.status] || row.status }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="更新时间" width="120">
            <template #default="{ row }">
              <span class="t-xs t-tertiary">{{ fmt(row.updatedAt) }}</span>
            </template>
          </el-table-column>
          <el-table-column
            v-if="userStore.hasPerm('talent:write')"
            label=""
            width="86"
          >
            <template #default="{ row }">
              <el-button
                size="small"
                link
                type="primary"
                :disabled="row.status === 'merged'"
                @click.stop="openDuplicate(row)"
              >
                查重
              </el-button>
            </template>
          </el-table-column>
          <el-table-column label="" width="60">
            <template #default>
              <el-icon class="arrow"><ArrowRight /></el-icon>
            </template>
          </el-table-column>
        </el-table>
      </div>

      <div v-if="!loading && !rows.length" class="empty-block">
        <el-icon :size="26"><User /></el-icon>
        <div>没有符合条件的档案</div>
        <div v-if="userStore.hasPerm('talent:import')" class="t-xs">换个关键词，或先导入一批简历</div>
        <div v-else class="t-xs">当前账号仅可查看授权范围内的档案，如需查看请联系 HR</div>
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

    <DuplicateDialog
      v-model="dupVisible"
      :profile="dupProfile"
      @merged="load"
    />
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { listTalent, type TalentListItem } from '@/api/talent'
import { useUserStore } from '@/stores/user'
import DuplicateDialog from './DuplicateDialog.vue'

const userStore = useUserStore()
const router = useRouter()

const dupVisible = ref(false)
const dupProfile = ref<TalentListItem | null>(null)

function openDuplicate(row: TalentListItem) {
  dupProfile.value = row
  dupVisible.value = true
}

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

const rows = ref<TalentListItem[]>([])
const loading = ref(false)
const keyword = ref('')
const subjectType = ref('')
const status = ref('')
const page = ref(1)
const pageSize = 20
const total = ref(0)

const statusType = (s: string) => {
  if (s === 'active') return 'success'
  if (s === 'incomplete' || s === 'pending_confirm') return 'warning'
  if (s === 'failed') return 'danger'
  return 'info'
}

function fmt(s: string | null) {
  if (!s) return '—'
  const d = new Date(s)
  return `${d.getMonth() + 1}-${String(d.getDate()).padStart(2, '0')}`
}

async function load() {
  loading.value = true
  try {
    const res = await listTalent({
      page: page.value,
      pageSize,
      keyword: keyword.value || undefined,
      subjectType: subjectType.value || undefined,
      status: status.value || undefined,
    })
    rows.value = res.data.list
    total.value = res.data.total
  } catch {
    rows.value = []
  } finally {
    loading.value = false
  }
}

function reload() {
  page.value = 1
  load()
}

function onPage(p: number) {
  page.value = p
  load()
}

function open(row: TalentListItem) {
  router.push(`/talent/${row.id}`)
}

onMounted(load)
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
.filters {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--border-light);
}
.grow {
  flex: 1;
}
.name-cell {
  display: flex;
  flex-direction: column;
  line-height: 1.35;
}
.name {
  font-weight: 600;
  color: var(--text-primary);
}
.arrow {
  color: var(--text-tertiary);
}
.pager {
  display: flex;
  justify-content: flex-end;
  padding: 12px 16px;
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
