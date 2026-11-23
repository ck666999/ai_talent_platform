<template>
  <div class="page">
    <div class="page-head">
      <h2 class="page-title">知识库</h2>
      <div class="t-xs t-tertiary">制度 / 流程 / 政策 / 手册，条款级引用溯源</div>
    </div>

    <!-- 上传卡片 -->
    <div class="card upload-card">
      <div class="card-head"><span class="card-title">上传文档</span></div>
      <div class="card-body">
        <el-form :model="uploadForm" label-width="90px" class="upload-form">
          <el-form-item label="文件">
            <el-input
              v-model="uploadForm.fileName"
              placeholder="选择文件（PDF / Word / TXT / Markdown）"
              readonly
              clickable
              @click="() => fileInput?.click()"
            >
              <template #prefix><el-icon><Document /></el-icon></template>
            </el-input>
            <input ref="fileInput" type="file" class="hidden-input" @change="onFileSelect" />
          </el-form-item>
          <el-form-item label="类别">
            <el-select v-model="uploadForm.category" placeholder="请选择类别">
              <el-option label="人事制度" value="hr_policy" />
              <el-option label="流程规范" value="process" />
              <el-option label="政策法规" value="regulation" />
              <el-option label="操作手册" value="manual" />
            </el-select>
          </el-form-item>
          <el-form-item label="档位">
            <el-select v-model="uploadForm.accessLevel" placeholder="默认 internal">
              <el-option label="公开（全员）" value="public" />
              <el-option label="内部（员工及以上，默认）" value="internal" />
              <el-option label="受限（系统管理员+HR 负责人）" value="restricted" />
            </el-select>
          </el-form-item>
          <el-form-item>
            <el-button type="primary" :loading="uploading" @click="doUpload">上传入库</el-button>
          </el-form-item>
        </el-form>
      </div>
    </div>

    <!-- 文档列表 -->
    <div class="card list-card">
      <div class="card-head">
        <span class="card-title">文档列表</span>
        <div class="row gap-8">
          <el-input v-model="searchKeyword" placeholder="搜索标题或类别" clearable style="width: 200px" @keyup.enter="reload" />
          <el-select v-model="filterCategory" placeholder="类别" clearable style="width: 140px" @change="reload">
            <el-option label="全部" value="" />
            <el-option label="人事制度" value="hr_policy" />
            <el-option label="流程规范" value="process" />
            <el-option label="政策法规" value="regulation" />
            <el-option label="操作手册" value="manual" />
          </el-select>
          <el-button type="primary" @click="reload">刷新</el-button>
        </div>
      </div>
      <div v-if="loading" class="card-body">
        <div v-for="i in 5" :key="i" class="skeleton" style="height: 52px; margin-bottom: 10px"></div>
      </div>
      <div v-else-if="!docs.length" class="card-body empty-block">
        <el-icon :size="26"><Document /></el-icon>
        <div>暂无文档</div>
        <div class="t-xs">上传第一份制度文档，即可开始知识问答</div>
      </div>
      <div class="table-scroll table-scroll--wide" v-else>
        <el-table :data="docs" style="width: 100%" :row-class-name="tableRowClass">
          <el-table-column label="标题" min-width="180">
            <template #default="{ row }">
              <div class="doc-title">{{ row.title }}</div>
              <div class="doc-category t-xs t-tertiary">{{ categoryLabel(row.category) }}</div>
            </template>
          </el-table-column>
          <el-table-column label="档位" width="140">
            <template #default="{ row }">
              <el-tag size="small" :type="levelType(row.accessLevel)" effect="light">
                {{ levelLabel(row.accessLevel) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="状态" width="100">
            <template #default="{ row }">
              <el-tag size="small" :type="row.status === 'active' ? 'success' : 'info'" effect="plain">
                {{ row.status === 'active' ? '生效' : '处理中' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="切片数" width="100">
            <template #default="{ row }">{{ row.chunkCount || 0 }}</template>
          </el-table-column>
          <el-table-column label="更新时间" width="160">
            <template #default="{ row }">{{ row.updatedAt || '-' }}</template>
          </el-table-column>
          <el-table-column label="操作" width="220" fixed="right">
            <template #default="{ row }">
              <el-button size="small" @click="showVersions(row)">版本历史</el-button>
              <el-button size="small" @click="changeLevel(row)">换档位</el-button>
              <el-button size="small" type="danger" @click="confirmArchive(row)">下架</el-button>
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

    <!-- 版本历史对话框 -->
    <el-dialog v-model="versionDialogVisible" title="版本历史" width="500px">
      <div class="table-scroll table-scroll--wide">
        <el-table :data="versionDialogDoc?.versions || []" style="width: 100%">
          <el-table-column label="版本号" width="100">
            <template #default="{ row }">v{{ row.versionNo }}</template>
          </el-table-column>
          <el-table-column label="状态" width="120">
            <template #default="{ row }">
              <el-tag size="small" :type="row.status === 'active' ? 'success' : 'info'" effect="plain">
                {{ row.status === 'active' ? '生效' : row.status === 'archived' ? '已归档' : '处理中' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="切片数" width="100">
            <template #default="{ row }">{{ row.chunkCount || 0 }}</template>
          </el-table-column>
          <el-table-column label="处理时间" min-width="160">
            <template #default="{ row }">{{ row.processedAt || '-' }}</template>
          </el-table-column>
          <el-table-column label="创建时间" min-width="160">
            <template #default="{ row }">{{ row.createdAt || '-' }}</template>
          </el-table-column>
        </el-table>
      </div>
      <template #footer>
        <span class="dialog-footer">
          当前生效版：<el-tag size="small" type="success">v{{ versionDialogDoc?.versionNo || 1 }}</el-tag>
        </span>
        <el-button @click="versionDialogVisible = false">关闭</el-button>
      </template>
    </el-dialog>

    <!-- 档位修改对话框 -->
    <el-dialog v-model="levelDialogVisible" title="调整档位" width="400px">
      <div class="dialog-body">
        <p class="t-tertiary">{{ levelDialogDoc?.title }}</p>
        <el-select v-model="levelDialogLevel" placeholder="选择档位">
          <el-option label="公开（全员）" value="public" />
          <el-option label="内部（员工及以上）" value="internal" />
          <el-option label="受限（系统管理员+HR 负责人）" value="restricted" />
        </el-select>
      </div>
      <template #footer>
        <el-button @click="levelDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="saveLevel">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  uploadDoc,
  listDocs,
  setDocLevel,
  archiveDoc,
  listVersions,
  type KbDoc,
  type KbVersion,
} from '@/api/kb'

/** 版本对话框展示用：文档 + 版本列表 + 当前生效版本号 */
type KbDocWithVersions = KbDoc & { versions?: KbVersion[]; versionNo?: number }

/** 上传表单：_file 持有选中的文件本体，不参与展示 */
interface UploadForm {
  fileName: string
  category: string
  accessLevel: string
  _file: File | null
}

const docs = ref<KbDoc[]>([])
const loading = ref(true)
const searchKeyword = ref('')
const filterCategory = ref('')
const page = ref(1)
const pageSize = 20
const total = ref(0)
const uploading = ref(false)

const uploadForm = ref<UploadForm>({
  fileName: '',
  category: 'hr_policy',
  accessLevel: 'internal',
  _file: null,
})

const fileInput = ref<HTMLInputElement | null>(null)

const versionDialogVisible = ref(false)
const versionDialogDoc = ref<KbDocWithVersions | null>(null)

const levelDialogVisible = ref(false)
const levelDialogDoc = ref<KbDoc | null>(null)
const levelDialogLevel = ref('')

const CATEGORY_LABELS: Record<string, string> = {
  hr_policy: '人事制度',
  process: '流程规范',
  regulation: '政策法规',
  manual: '操作手册',
}
const categoryLabel = (c: string) => CATEGORY_LABELS[c] || c

const LEVEL_LABELS: Record<string, string> = {
  public: '公开（全员）',
  internal: '内部（员工及以上）',
  restricted: '受限（管理员+HR）',
}
const levelLabel = (l: string) => LEVEL_LABELS[l] || l

const LEVEL_TYPES: Record<string, string> = {
  public: 'success',
  internal: 'info',
  restricted: 'warning',
}
const levelType = (l: string) => LEVEL_TYPES[l] || 'info'

const tableRowClass = (row: KbDoc) => {
  if (row.accessLevel === 'restricted') return 'row-restricted'
  return ''
}

async function reload() {
  loading.value = true
  try {
    const res = await listDocs({
      page: page.value,
      pageSize,
      keyword: searchKeyword.value || undefined,
      category: filterCategory.value || undefined,
    })
    docs.value = res.data.list
    total.value = res.data.total
  } catch {
    docs.value = []
  } finally {
    loading.value = false
  }
}

function onPage(p: number) {
  page.value = p
  reload()
}

function onFileSelect(e: Event) {
  const target = e.target as HTMLInputElement
  const file = target.files?.[0]
  if (!file) return
  uploadForm.value.fileName = file.name
  uploadForm.value._file = file
}

async function doUpload() {
  const file = uploadForm.value._file
  if (!file) {
    ElMessage.warning('请选择文件')
    return
  }
  uploading.value = true
  try {
    await uploadDoc(file, uploadForm.value.category, uploadForm.value.accessLevel)
    ElMessage.success('上传成功，文档已入库并切片')
    uploadForm.value.fileName = ''
    uploadForm.value._file = null
    if (fileInput.value) fileInput.value.value = ''
    await reload()
  } catch {
    /* 拦截器已提示 */
  } finally {
    uploading.value = false
  }
}

async function changeLevel(row: KbDoc) {
  levelDialogDoc.value = row
  levelDialogLevel.value = row.accessLevel
  levelDialogVisible.value = true
}

async function saveLevel() {
  if (!levelDialogDoc.value) return
  try {
    await setDocLevel(levelDialogDoc.value.id, levelDialogLevel.value)
    ElMessage.success('档位已更新')
    levelDialogVisible.value = false
    await reload()
  } catch {
    /* 拦截器已提示 */
  }
}

async function confirmArchive(row: KbDoc) {
  try {
    await ElMessageBox.confirm(`确定下架文档“${row.title}"？`, '下架文档', {
      type: 'warning',
    })
  } catch {
    return
  }
  try {
    await archiveDoc(row.id)
    ElMessage.success('文档已下架')
    await reload()
  } catch {
    /* 拦截器已提示 */
  }
}

function showVersions(row: KbDoc) {
  versionDialogDoc.value = row
  listVersions(row.id).then((res) => {
    // 版本列表按新到旧返回，取首条版本号作为"当前生效版"
    versionDialogDoc.value = {
      ...row,
      versions: res.data.versions,
      versionNo: res.data.versions?.[0]?.versionNo,
    }
  })
  versionDialogVisible.value = true
}

onMounted(reload)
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
.upload-card {
  margin-bottom: 14px;
}
.upload-form {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  align-items: center;
}
.upload-form :deep(.el-form-item) {
  flex: 1 1 200px;
  min-width: 0;
  margin-bottom: 0;
}
.upload-form :deep(.el-form-item__label) {
  width: 90px;
}
.hidden-input {
  display: none;
}
.list-card {
  margin-bottom: 14px;
}
.doc-title {
  font-weight: 600;
  color: var(--text-primary);
}
.doc-category {
  margin-top: 2px;
}
.row-restricted {
  background: #fffbeb;
}
.dialog-footer {
  font-size: var(--font-sm);
  color: var(--text-secondary);
  margin-right: 16px;
}
.dialog-body {
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 12px;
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
