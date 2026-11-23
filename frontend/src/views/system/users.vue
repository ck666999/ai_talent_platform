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
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { listUsers, createUser, updateUser, type UserItem } from '@/api/user'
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
  role_codes: [] as string[],
})

// 表格数据
const tableData = ref<UserItem[]>([])
const total = ref(0)
const loading = ref(false)

// 编辑/创建对话框
const dialogVisible = ref(false)
const dialogMode = ref<'create' | 'edit'>('create')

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
  form.username = ''
  form.real_name = ''
  form.phone = ''
  form.email = ''
  form.dept_id = ''
  form.role_codes = []
  dialogVisible.value = true
}

function editUser(row: any) {
  dialogMode.value = 'edit'
  form.username = row.username
  form.real_name = row.real_name
  form.phone = row.phone || ''
  form.email = row.email || ''
  form.dept_id = row.dept_id || ''
  form.role_codes = row.roles.map((r: any) => r.code)
  dialogVisible.value = true
}

async function saveUser() {
  if (dialogMode.value === 'create') {
    try {
      await createUser(form)
      ElMessage.success('新建成功')
      dialogVisible.value = false
      search()
    } catch (e: any) {
      ElMessage.error(e.message || '新建失败')
    }
  } else {
    // 编辑逻辑
    ElMessage.warning('编辑功能开发中')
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
  if (!confirm('确定删除该用户吗？')) return
  try {
    // DELETE 接口暂未实现，提示
    ElMessage.warning('删除功能开发中，请联系管理员')
  } catch (e: any) {
    ElMessage.error(e.message || '删除失败')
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