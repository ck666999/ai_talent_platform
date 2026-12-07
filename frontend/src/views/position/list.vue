<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">岗位管理</h2>
        <div class="t-xs t-tertiary">
          查看全部岗位及其状态；草稿需由 HR 负责人发布后，才会出现在「岗位匹配」页并可发起匹配
        </div>
      </div>
      <el-button v-if="canCreate" type="primary" @click="router.push('/positions/new')">
        <el-icon><Plus /></el-icon>新建岗位
      </el-button>
    </div>

    <!-- 有发布权限的人才会看到待发布提示：这是本页要解决的核心断点 -->
    <el-alert
      v-if="canPublish"
      class="hint-bar"
      type="info"
      :closable="false"
      show-icon
      :title="`当前有 ${draftTotal} 个草稿岗位待发布；发布后岗位匹配页即可选用`"
    />

    <div class="filters">
      <el-select v-model="statusFilter" placeholder="全部状态" clearable style="width: 150px" @change="reload">
        <el-option v-for="(label, key) in STATUS" :key="key" :label="label" :value="key" />
      </el-select>
      <el-input
        v-model="keyword"
        placeholder="搜索岗位名称 / JD"
        clearable
        style="width: 260px"
        @keyup.enter="reload"
        @clear="reload"
      />
      <el-button type="primary" plain @click="reload">查询</el-button>
      <el-button @click="resetFilter">重置</el-button>
      <span class="t-xs t-tertiary filter-tip">共 {{ total }} 个岗位</span>
    </div>

    <div class="card">
      <div v-if="loading" class="card-body">
        <div v-for="i in 5" :key="i" class="skeleton" style="height: 46px; margin-bottom: 8px"></div>
      </div>

      <div v-else-if="!rows.length" class="empty-block">
        <el-icon :size="26"><Document /></el-icon>
        <div>{{ hasFilter ? '没有符合条件的岗位' : '还没有岗位' }}</div>
        <div class="t-xs">{{ hasFilter ? '换个状态或清空关键词再试' : '点击右上角「新建岗位」创建第一份岗位模型' }}</div>
      </div>

      <div v-else class="table-scroll">
        <el-table :data="rows" style="width: 100%">
          <el-table-column label="岗位名称" min-width="210">
            <template #default="{ row }">
              <div class="pos-name">{{ row.name }}</div>
              <div class="t-xs t-tertiary pos-sub">
                #{{ row.id }} · {{ CATEGORY[row.category] || row.category }} · {{ row.weightVersion }}
              </div>
            </template>
          </el-table-column>
          <el-table-column label="部门" min-width="120">
            <template #default="{ row }">
              <span class="t-sm">{{ row.deptName || '—' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="职级" width="80">
            <template #default="{ row }">
              <span class="t-sm">{{ row.level || '—' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="状态" width="100">
            <template #default="{ row }">
              <el-tag size="small" :type="statusType(row.status)" effect="light">
                {{ STATUS[row.status] || row.status }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="已匹配" width="90" align="center">
            <template #default="{ row }">
              <span class="t-sm">{{ row.matchedCount }}</span>
            </template>
          </el-table-column>
          <el-table-column label="版本" width="80" align="center">
            <template #default="{ row }">
              <span class="t-xs t-tertiary">v{{ row.version }}</span>
            </template>
          </el-table-column>
          <el-table-column label="发布时间" min-width="155">
            <template #default="{ row }">
              <span class="t-xs t-tertiary">{{ fmt(row.publishedAt) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="更新时间" min-width="155">
            <template #default="{ row }">
              <span class="t-xs t-tertiary">{{ fmt(row.updatedAt) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="130" fixed="right">
            <template #default="{ row }">
              <el-button
                v-if="canPublish && row.status === 'draft'"
                type="primary"
                link
                :loading="publishingId === row.id"
                @click="confirmPublish(row)"
              >
                发布
              </el-button>
              <span v-else-if="row.status === 'draft'" class="t-xs t-tertiary">待 HR 发布</span>
              <el-button v-else link title="前往岗位匹配页查看候选人与发起匹配" @click="router.push('/match')">
                岗位匹配页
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
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Document, Plus } from '@element-plus/icons-vue'
import { listPositions, publishPosition, type Position } from '@/api/match'
import { useUserStore } from '@/stores/user'

const router = useRouter()
const userStore = useUserStore()

// 页面内按权限点显隐：新建需 position:write，发布需 position:publish。
// 后端仍是真正的拦截方，这里只是避免无权限的人点到后弹 403。
const canCreate = computed(() => userStore.hasPerm('position:write'))
const canPublish = computed(() => userStore.hasPerm('position:publish'))

// 状态字典取自后端模型 position_model.status 的注释（draft|reviewing|published|archived）
const STATUS: Record<string, string> = {
  draft: '草稿',
  reviewing: '审批中',
  published: '已发布',
  archived: '已归档',
}
const CATEGORY: Record<string, string> = {
  tech: '技术',
  sales: '销售',
  function: '职能',
  management: '管理',
}
const TAG_TYPE: Record<string, 'success' | 'info' | 'warning' | 'danger'> = {
  draft: 'info',
  reviewing: 'warning',
  published: 'success',
  archived: 'info',
}
const statusType = (s: string) => TAG_TYPE[s] || 'info'

const rows = ref<Position[]>([])
const loading = ref(true)
const total = ref(0)
const page = ref(1)
const pageSize = 20
const statusFilter = ref('')
const keyword = ref('')
const draftTotal = ref(0)
const publishingId = ref<string | null>(null)

const hasFilter = computed(() => !!statusFilter.value || !!keyword.value.trim())

function fmt(s: string | null) {
  if (!s) return '—'
  const d = new Date(s)
  if (isNaN(d.getTime())) return s
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`
}

async function load() {
  loading.value = true
  try {
    const res = await listPositions({
      page: page.value,
      pageSize,
      status: statusFilter.value || undefined,
      keyword: keyword.value.trim() || undefined,
    })
    rows.value = res.data.list
    total.value = res.data.total
  } catch {
    // 拦截器已提示；清空避免展示上一次的残留数据
    rows.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

/** 草稿数单独取一次：只给有发布权限的人看，且不影响主列表的分页口径 */
async function loadDraftTotal() {
  if (!canPublish.value) return
  try {
    const res = await listPositions({ page: 1, pageSize: 1, status: 'draft' })
    draftTotal.value = res.data.total
  } catch {
    draftTotal.value = 0
  }
}

function reload() {
  page.value = 1
  load()
  loadDraftTotal()
}

function resetFilter() {
  statusFilter.value = ''
  keyword.value = ''
  reload()
}

function onPage(p: number) {
  page.value = p
  load()
}

async function confirmPublish(row: Position) {
  try {
    await ElMessageBox.confirm(
      `确认发布岗位「${row.name}」？发布后该岗位将出现在「岗位匹配」页，可发起候选人匹配。`,
      '发布岗位',
      { type: 'warning', confirmButtonText: '确认发布', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  publishingId.value = row.id
  try {
    await publishPosition(row.id)
    ElMessage.success(`已发布「${row.name}」`)
    await load()
    await loadDraftTotal()
  } catch {
    // 拦截器已提示（如岗位模型不完整、无权限）
  } finally {
    publishingId.value = null
  }
}

onMounted(() => {
  load()
  loadDraftTotal()
})
</script>

<style scoped>
.filters {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}
.filter-tip {
  margin-left: auto;
}
.hint-bar {
  margin-bottom: 12px;
}
.pager {
  display: flex;
  justify-content: flex-end;
  padding: 12px 16px;
}
.pos-name {
  font-weight: 500;
  color: var(--text-primary);
  line-height: 1.4;
}
.pos-sub {
  margin-top: 2px;
}
</style>
