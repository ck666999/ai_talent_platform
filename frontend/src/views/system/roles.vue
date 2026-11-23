<template>
  <div class="page">
    <div class="page-head">
      <h2 class="page-title">角色权限</h2>
      <div class="page-actions">
        <span class="t-xs t-tertiary">保存后该角色所有用户的权限缓存立即失效并重新加载</span>
      </div>
    </div>

    <div class="card">
      <el-table v-loading="loading" :data="roles" style="width: 100%">
        <el-table-column label="角色" width="200">
          <template #default="{ row }">
            <div class="role-cell">
              <b>{{ row.name }}</b>
              <span class="t-xs t-tertiary mono">{{ row.code }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="类型" width="110">
          <template #default="{ row }">
            <el-tag size="small" :type="(row.isBuiltin ?? row.is_builtin) ? 'info' : ''" effect="plain">
              {{ (row.isBuiltin ?? row.is_builtin) ? '内置' : '自定义' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="用户数" width="90">
          <template #default="{ row }">
            <span class="num">{{ row.userCount ?? row.user_count ?? 0 }}</span>
          </template>
        </el-table-column>
        <el-table-column label="数据范围" width="150">
          <template #default="{ row }">
            <span>{{ scopeLabel(row) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="权限点" min-width="200">
          <template #default="{ row }">
            <span class="t-xs t-tertiary">{{ permSummary(row) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="110" align="right">
          <template #default="{ row }">
            <el-button
              v-if="userStore.hasPerm('role:write')"
              size="small"
              link
              type="primary"
              @click="openEdit(row)"
            >
              配置权限
            </el-button>
          </template>
        </el-table-column>
      </el-table>
      <div v-if="!loading && !roles.length" class="empty-block">
        <el-icon :size="26"><Lock /></el-icon>
        <div>暂无角色数据</div>
      </div>
    </div>

    <!-- 权限矩阵编辑 -->
    <el-dialog
      v-model="editVisible"
      :title="`配置权限 · ${editing?.name || ''}`"
      width="720px"
      :close-on-click-modal="false"
      @closed="resetEdit"
    >
      <div v-loading="detailLoading" style="min-height: 220px">
        <!-- 数据范围 -->
        <div class="scope-section">
          <div class="scope-title">数据范围</div>
          <div class="scope-row">
            <el-radio-group v-model="form.scopeType" size="small">
              <el-radio value="all">全部数据</el-radio>
              <el-radio value="dept">本部门</el-radio>
              <el-radio value="self">仅本人</el-radio>
            </el-radio-group>
            <el-checkbox-group v-model="form.subjectTypes" size="small">
              <el-checkbox value="employee">员工</el-checkbox>
              <el-checkbox value="candidate">候选人</el-checkbox>
            </el-checkbox-group>
          </div>
        </div>

        <!-- 权限矩阵 -->
        <div class="matrix-head">
          <span>权限点（按模块）</span>
          <div>
            <el-button size="small" link type="primary" @click="checkAll">全选</el-button>
            <el-button size="small" link @click="form.permCodes = []">清空</el-button>
          </div>
        </div>
        <div v-for="m in permModules" :key="m.module" class="matrix-module">
          <div class="matrix-name">
            {{ m.moduleName }}
            <span class="t-xs t-tertiary">{{ m.module }}</span>
          </div>
          <el-checkbox-group v-model="form.permCodes" class="matrix-perms">
            <el-checkbox
              v-for="p in m.perms"
              :key="p.code"
              :value="p.code"
              class="matrix-item"
            >
              <span class="matrix-item-name">{{ p.name }}</span>
              <span class="matrix-item-code mono">{{ p.code }}</span>
            </el-checkbox>
          </el-checkbox-group>
        </div>
      </div>

      <template #footer>
        <span v-if="affectedHint" class="t-xs t-tertiary" style="margin-right: 12px">
          保存后将影响 {{ affectedHint }} 个用户
        </span>
        <el-button @click="editVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Lock } from '@element-plus/icons-vue'
import {
  listRoles,
  getAllPerms,
  getRoleDetail,
  configureRolePerms,
  type RoleItem,
  type PermModule,
} from '@/api/role'
import { useUserStore } from '@/stores/user'

const userStore = useUserStore()

const roles = ref<RoleItem[]>([])
const loading = ref(false)
const permModules = ref<PermModule[]>([])

const editVisible = ref(false)
const detailLoading = ref(false)
const saving = ref(false)
const editing = ref<RoleItem | null>(null)
const form = ref({
  permCodes: [] as string[],
  scopeType: 'dept',
  subjectTypes: ['employee'] as string[],
})

const SCOPE_LABELS: Record<string, string> = { all: '全部数据', dept: '本部门', self: '仅本人' }
const affectedHint = computed(() => {
  if (!editing.value) return ''
  const n = editing.value.userCount ?? editing.value.user_count
  return n != null ? String(n) : ''
})

function scopeLabel(row: RoleItem) {
  const ds = row.dataScope ?? row.data_scope
  if (!ds) return '—'
  // 后端契约 snake_case（scope_type/subject_types）；旧缓存可能是 camelCase，二者都兼容
  const types: string[] = ((ds as any).subjectTypes ?? (ds as any).subject_types ?? []) as string[]
  const scopeKey = ((ds as any).scopeType ?? (ds as any).scope_type) as string | undefined
  const typeText = types
    .map((t) => (t === 'employee' ? '员工' : t === 'candidate' ? '候选人' : t))
    .join('/')
  return `${SCOPE_LABELS[scopeKey as string] || scopeKey || '—'} · ${typeText || '—'}`
}

/** 列表接口不返回每个角色的权限明细，这里只显示缓存过的勾选数（编辑时会拉全量） */
function permSummary(_row: RoleItem) {
  return '点击「配置权限」查看与编辑'
}

async function load() {
  loading.value = true
  try {
    const res = await listRoles({ page: 1, pageSize: 50 })
    roles.value = res.data.list
  } finally {
    loading.value = false
  }
}

async function loadPerms() {
  if (permModules.value.length) return
  const res = await getAllPerms()
  permModules.value = res.data.modules
}

async function openEdit(row: RoleItem) {
  editing.value = row
  editVisible.value = true
  detailLoading.value = true
  try {
    await loadPerms()
    const detail = await getRoleDetail(row.id)
    form.value.permCodes = [...detail.data.permCodes]
    const ds = detail.data.dataScope
    form.value.scopeType = ds?.scopeType || 'dept'
    form.value.subjectTypes = ds?.subjectTypes?.length ? [...ds.subjectTypes] : ['employee']
  } finally {
    detailLoading.value = false
  }
}

function checkAll() {
  const all: string[] = []
  for (const m of permModules.value) for (const p of m.perms) all.push(p.code)
  form.value.permCodes = all
}

async function save() {
  if (!editing.value) return
  if (!form.value.permCodes.length) {
    ElMessage.warning('至少保留一个权限点，否则该角色用户将无法访问任何功能')
    return
  }
  saving.value = true
  try {
    const res = await configureRolePerms(editing.value.id, {
      permCodes: form.value.permCodes,
      dataScope: {
        scopeType: form.value.scopeType,
        subjectTypes: form.value.subjectTypes,
      },
    })
    ElMessage.success(`已保存，影响 ${res.data.affected_users} 个用户（权限缓存已清除）`)
    editVisible.value = false
    load()
  } finally {
    saving.value = false
  }
}

function resetEdit() {
  editing.value = null
  form.value = { permCodes: [], scopeType: 'dept', subjectTypes: ['employee'] }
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
  margin-bottom: var(--space-4, 16px);
}
.page-title {
  margin: 0;
  font-size: var(--font-xl, 20px);
  font-weight: 700;
}
.role-cell {
  display: flex;
  flex-direction: column;
  line-height: 1.35;
}
.scope-section {
  padding: 10px 12px;
  background: var(--bg-page, #f9fafb);
  border-radius: var(--radius-md, 8px);
  margin-bottom: 14px;
}
.scope-title {
  font-size: var(--font-sm, 13px);
  font-weight: 600;
  color: var(--text-secondary, #4b5563);
  margin-bottom: 8px;
}
.scope-row {
  display: flex;
  align-items: center;
  gap: 18px;
  flex-wrap: wrap;
}
.matrix-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: var(--font-sm, 13px);
  font-weight: 600;
  color: var(--text-secondary, #4b5563);
  padding: 6px 0;
  border-bottom: 1px solid var(--border-light, #e5e7eb);
}
.matrix-module {
  display: grid;
  grid-template-columns: 120px 1fr;
  gap: 10px;
  padding: 10px 0;
  border-bottom: 1px dashed var(--border-light, #e5e7eb);
}
.matrix-module:last-child {
  border-bottom: none;
}
.matrix-name {
  font-size: var(--font-sm, 13px);
  font-weight: 600;
  color: var(--text-primary, #111827);
}
.matrix-perms {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 2px 14px;
}
.matrix-item {
  margin-right: 0;
}
.matrix-item :deep(.el-checkbox__label) {
  display: inline-flex;
  flex-direction: column;
  line-height: 1.3;
}
.matrix-item-code {
  font-size: 11px;
  color: var(--text-tertiary, #9ca3af);
}
@media (max-width: 768px) {
  .matrix-perms {
    grid-template-columns: minmax(0, 1fr);
  }
  .matrix-module {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
