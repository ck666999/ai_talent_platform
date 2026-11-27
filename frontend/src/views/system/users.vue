<template>
  <div class="user-list-page">
    <!-- 标题栏 -->
    <div class="page-header">
      <h1 class="page-title">用户与角色</h1>
      <div class="page-actions">
        <el-button type="primary" @click="openCreateDialog">新建用户</el-button>
      </div>
    </div>

    <!-- 搜索栏 -->
    <el-card class="search-card">
      <el-form :model="searchForm" label-width="90px" inline>
        <el-form-item label="关键词">
          <el-input v-model="searchForm.keyword" placeholder="姓名或账号" @keydown.enter="search" style="width: 180px" />
        </el-form-item>
        <el-form-item label="部门">
          <el-input v-model="searchForm.dept_id" placeholder="部门ID" style="width: 150px" />
        </el-form-item>
        <el-form-item label="状态">
          <el-select v-model="searchForm.status" placeholder="全部" style="width: 140px">
            <el-option value="active">启用</el-option>
            <el-option value="disabled">禁用</el-option>
            <el-option value="locked">锁定</el-option>
          </el-select>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="search">搜索</el-button>
          <el-button @click="resetSearch">重置</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <!-- 用户列表 -->
    <el-card class="table-card">
      <div class="table-scroll table-scroll--wide">
        <el-table :data="tableData" size="default" stripe>
          <el-table-column prop="username" label="账号" width="150" />
          <el-table-column prop="real_name" label="姓名" width="120" />
          <el-table-column prop="phone" label="手机号" width="160" />
          <el-table-column prop="email" label="邮箱" width="180" />
          <el-table-column prop="dept_name" label="部门" width="140" />
          <el-table-column prop="profile_name" label="关联档案" width="140">
            <template #default="scope">
              <span v-if="scope.row.profile_id">{{ scope.row.profile_name || `#${scope.row.profile_id}` }}</span>
              <span v-else class="t-tertiary">未绑定</span>
            </template>
          </el-table-column>
          <el-table-column prop="roles" label="角色" width="160">
            <template #default="scope">
              <el-tag
                v-for="role in scope.row.roles"
                :key="role.code"
                :type="role.code === 'sys_admin' ? 'danger' : 'primary'"
                size="small"
                effect="plain"
              >
                {{ role.name }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="status" label="状态" width="100">
            <template #default="scope">
              <el-tag :type="scope.row.status === 'active' ? 'success' : 'danger'" size="small">
                {{ scope.row.status === 'active' ? '启用' : scope.row.status === 'disabled' ? '禁用' : '锁定' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="last_login_at" label="最后登录时间" width="180">
            <template #default="scope">
              {{ scope.row.last_login_at || '-' }}
            </template>
          </el-table-column>
          <el-table-column label="操作" width="260" fixed="right">
            <template #default="scope">
              <el-button link size="small" @click="editUser(scope.row)" style="margin-right: 8px">编辑</el-button>
              <el-button link size="small" @click="toggleStatus(scope.row)" style="margin-right: 8px">切换状态</el-button>
              <el-button link size="small" type="danger" @click="deleteUser(scope.row)">删除</el-button>
            </template>
          </el-table-column>
        </el-table>
      </div>

      <div class="table-pagination">
        <el-pagination
          @size-change="handleSizeChange"
          @current-change="handleCurrentChange"
          :current-page="searchForm.page"
          :page-size="searchForm.page_size"
          :total="total"
          :page-sizes="[10, 20, 50, 100]"
          layout="total, sizes, prev, pager, next, jumper"
        />
      </div>
    </el-card>

    <!-- 新建/编辑用户弹窗 -->
    <el-dialog
      v-model="dialogVisible"
      :title="dialogMode === 'create' ? '新建用户' : '编辑用户'"
      width="480px"
      :close-on-click-modal="false"
      @closed="resetForm"
    >
      <el-form :model="form" label-width="90px">
        <el-form-item label="账号" required>
          <el-input
            v-model="form.username"
            placeholder="至少 4 位，唯一"
            :disabled="dialogMode === 'edit'"
          />
          <div v-if="dialogMode === 'edit'" class="form-hint">账号创建后不可修改</div>
        </el-form-item>
        <el-form-item label="姓名" required>
          <el-input v-model="form.real_name" placeholder="真实姓名" />
        </el-form-item>
        <el-form-item label="手机号">
          <el-input v-model="form.phone" placeholder="选填" />
        </el-form-item>
        <el-form-item label="邮箱">
          <el-input v-model="form.email" placeholder="选填" />
        </el-form-item>
        <el-form-item label="部门ID">
          <el-input v-model="form.dept_id" placeholder="选填" />
        </el-form-item>
        <el-form-item label="关联档案">
          <el-select
            v-model="form.profile_id"
            clearable
            filterable
            placeholder="选填，一个档案只能绑一个账号"
            style="width: 100%"
            :loading="bindableLoading"
          >
            <el-option
              v-for="p in bindableProfiles"
              :key="p.id"
              :label="`${p.name}（#${p.id}${p.company ? ' · ' + p.company : ''}）`"
              :value="p.id"
              :disabled="p.bound"
            >
              <span>{{ p.name }} <span class="t-tertiary">#{{ p.id }}</span></span>
              <span class="t-tertiary" style="float:right">
                {{ p.bound ? '已绑定' : (p.subject_type === 'employee' ? '员工' : '候选人') }}
              </span>
            </el-option>
          </el-select>
          <div class="form-hint">仅管理员可绑定；已被其他账号占用的档案不可选</div>
        </el-form-item>
        <el-form-item label="角色" required>
          <el-checkbox-group v-model="form.role_codes">
            <el-checkbox v-for="r in roles" :key="r.code" :value="r.code" :label="r.code">
              {{ r.name }}
            </el-checkbox>
          </el-checkbox-group>
        </el-form-item>
        <el-form-item v-if="dialogMode === 'create'" label="初始口令">
          <el-input v-model="form.init_password" placeholder="选填，≥8 位且含字母和数字" />
          <div class="form-hint">不填则系统使用默认口令并展示，请提醒用户尽快修改</div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveUser">保存</el-button>
      </template>
    </el-dialog>

    <!-- 新建成功：展示初始口令（仅此一次） -->
    <el-dialog v-model="pwdDialogVisible" title="用户已创建" width="420px" :close-on-click-modal="false">
      <p class="pwd-tip">请复制初始口令并安全转交给该用户，关闭后不再展示：</p>
      <div class="pwd-box">{{ createdPassword }}</div>
      <template #footer>
        <el-button type="primary" @click="pwdDialogVisible = false">我已记录</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { listUsers, createUser, updateUser, deleteUser as deleteUserApi, listBindableProfiles, type UserItem, type BindableProfile } from '@/api/user'
import { useUserStore } from '@/stores/user'

const userStore = useUserStore()

// 表单
const searchForm = reactive({
  page: 1,
  page_size: 20,
  keyword: '',
  dept_id: '',
  role_code: '',
  status: '',
})

const form = reactive({
  username: '',
  real_name: '',
  phone: '',
  email: '',
  dept_id: '',
  profile_id: '' as string,
  role_codes: [] as string[],
  init_password: '',
})

// 表格数据
const tableData = ref<UserItem[]>([])
const total = ref(0)
const loading = ref(false)
const saving = ref(false)

// 编辑/创建对话框
const dialogVisible = ref(false)
const dialogMode = ref<'create' | 'edit'>('create')
const editingId = ref<string | null>(null)
const pwdDialogVisible = ref(false)
const createdPassword = ref('')

// 档案绑定：可绑定档案下拉（仅管理员接口）
const bindableProfiles = ref<BindableProfile[]>([])
const bindableLoading = ref(false)
async function loadBindableProfiles() {
  bindableLoading.value = true
  try {
    const res = await listBindableProfiles()
    if (res.code === 0) bindableProfiles.value = res.data.list || []
  } catch (e: any) {
    // 非管理员无 user:write 时会 403，静默处理：下拉为空，不影响其他字段编辑
    bindableProfiles.value = []
  } finally {
    bindableLoading.value = false
  }
}

function resetForm() {
  editingId.value = null
  form.init_password = ''
}

const roles = [
  { code: 'sys_admin', name: '系统管理员' },
  { code: 'hr_lead', name: 'HR 负责人' },
  { code: 'hr_specialist', name: 'HR 专员' },
  { code: 'biz_lead', name: '业务负责人' },
  { code: 'employee', name: '员工' },
]

// 获取列表
async function search() {
  searchForm.page = 1
  await fetchUsers()
}

async function fetchUsers() {
  loading.value = true
  try {
    const res = await listUsers(searchForm)
    if (res.code === 0) {
      tableData.value = res.data.list
      total.value = res.data.total
    }
  } catch (e: any) {
    ElMessage.error(e.message || '获取失败')
  } finally {
    loading.value = false
  }
}

function resetSearch() {
  searchForm.keyword = ''
  searchForm.dept_id = ''
  searchForm.role_code = ''
  searchForm.status = ''
  search()
}

function handleSizeChange(val: number) {
  searchForm.page_size = val
  search()
}

function handleCurrentChange(val: number) {
  searchForm.page = val
  search()
}

onMounted(() => {
  search()
})

// 操作
function openCreateDialog() {
  dialogMode.value = 'create'
  editingId.value = null
  form.username = ''
  form.real_name = ''
  form.phone = ''
  form.email = ''
  form.dept_id = ''
  form.profile_id = ''
  form.role_codes = []
  form.init_password = ''
  dialogVisible.value = true
  loadBindableProfiles()
}

function editUser(row: any) {
  dialogMode.value = 'edit'
  editingId.value = String(row.id)
  form.username = row.username
  form.real_name = row.real_name
  form.phone = row.phone || ''
  form.email = row.email || ''
  form.dept_id = row.dept_id || ''
  form.profile_id = row.profile_id || ''
  form.role_codes = row.roles.map((r: any) => r.code)
  form.init_password = ''
  dialogVisible.value = true
  loadBindableProfiles()
}

async function saveUser() {
  if (!form.real_name?.trim()) {
    ElMessage.warning('请填写姓名')
    return
  }
  if (!form.role_codes.length) {
    ElMessage.warning('请至少选择一个角色')
    return
  }
  if (dialogMode.value === 'create') {
    if (form.username.trim().length < 4) {
      ElMessage.warning('账号至少 4 位')
      return
    }
    saving.value = true
    try {
      const res = await createUser({
        username: form.username.trim(),
        real_name: form.real_name.trim(),
        phone: form.phone || undefined,
        email: form.email || undefined,
        dept_id: form.dept_id || '',
        profile_id: form.profile_id || undefined,
        role_codes: form.role_codes,
        init_password: form.init_password || undefined,
      })
      dialogVisible.value = false
      createdPassword.value = res.data?.init_password || '（系统生成）'
      pwdDialogVisible.value = true
      search()
    } catch (e: any) {
      ElMessage.error(e.message || '新建失败')
    } finally {
      saving.value = false
    }
  } else {
    if (!editingId.value) return
    saving.value = true
    try {
      await updateUser(editingId.value, {
        real_name: form.real_name.trim(),
        phone: form.phone || undefined,
        email: form.email || undefined,
        dept_id: form.dept_id || undefined,
        profile_id: form.profile_id || null,
        role_codes: form.role_codes,
      })
      ElMessage.success('保存成功')
      dialogVisible.value = false
      search()
    } catch (e: any) {
      ElMessage.error(e.message || '保存失败')
    } finally {
      saving.value = false
    }
  }
}

async function toggleStatus(row: any) {
  const newStatus = row.status === 'active' ? 'disabled' : 'active'
  try {
    await updateUser(row.id, { status: newStatus })
    ElMessage.success(`已${newStatus === 'active' ? '启用' : '禁用'}用户`)
    search()
  } catch (e: any) {
    ElMessage.error(e.message || '操作失败')
  }
}

async function deleteUser(row: any) {
  if (!confirm(`确定删除用户「${row.username}（${row.real_name}）」吗？\n删除后账号立即停用、从列表移除，且不可恢复。`)) return
  try {
    const res = await deleteUserApi(row.id)
    ElMessage.success(`已删除用户「${res.data?.username || row.username}」`)
    // 删掉当前页最后一条时回退一页，避免停在空列表
    if (tableData.value.length === 1 && searchForm.page > 1) {
      searchForm.page -= 1
    }
    await fetchUsers()
  } catch {
    // 4xx/5xx 的后端提示已由 api/index.ts 响应拦截器统一弹出，避免重复提示
  }
}
</script>

<style scoped>
.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 20px;
}

.page-title {
  font-size: var(--font-xl);
  font-weight: 600;
  margin: 0;
  color: #1f2d3d;
}

.page-actions {
  display: flex;
  gap: 10px;
}

.search-card {
  margin-bottom: 20px;
}

.table-card {
  margin-bottom: 20px;
}

.table-pagination {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}
.form-hint {
  margin-top: 4px;
  color: var(--text-tertiary, #909399);
  font-size: var(--font-xs, 12px);
  line-height: 1.4;
}
.pwd-tip {
  margin: 0 0 12px;
  color: var(--text-secondary, #606266);
  font-size: var(--font-sm, 13px);
}
.pwd-box {
  padding: 12px 16px;
  border: 1px dashed var(--border-base, #dcdfe6);
  border-radius: 6px;
  background: var(--bg-soft, #f5f7fa);
  font-family: monospace;
  font-size: 16px;
  font-weight: 600;
  letter-spacing: 1px;
  user-select: all;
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