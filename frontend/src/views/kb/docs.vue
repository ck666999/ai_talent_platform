<template>
  <div class="page">
    <div class="page-head">
      <h2 class="page-title">知识库</h2>
      <div class="t-xs t-tertiary">制度 / 流程 / 政策 / 手册，条款级引用溯源</div>
    </div>

    <!-- [KB-1] 上传折叠为一行入口：表单与字段原样保留，仅收纳层级（功能不变） -->
    <div class="card upload-card">
      <div class="upload-bar">
        <el-button type="primary" size="small" @click="uploadOpen = !uploadOpen">
          ⬆ 上传文档
        </el-button>
        <span class="t-xs t-tertiary">支持 PDF / Word / TXT / Markdown · 自动切片向量化 · 上传即生效</span>
        <el-icon
          class="fold-arrow"
          :class="{ open: uploadOpen }"
          title="展开 / 收起上传区"
          @click="uploadOpen = !uploadOpen"
        ><ArrowDown /></el-icon>
      </div>
      <div v-show="uploadOpen" class="card-body">
        <el-form :model="uploadForm" label-width="90px" class="upload-form">
          <el-form-item label="文件">
            <el-input
              v-model="uploadForm.fileName"
              placeholder="选择文件"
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
            <!-- [GA-2] 友好时间为主，悬浮看完整时间 -->
            <template #default="{ row }">
              <span class="t-xs" :title="row.updatedAt || ''">{{ fmtTime(row.updatedAt) }}</span>
            </template>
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
            <template #default="{ row }">
              <span :title="row.processedAt || ''">{{ fmtTime(row.processedAt) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="创建时间" min-width="160">
            <template #default="{ row }">
              <span :title="row.createdAt || ''">{{ fmtTime(row.createdAt) }}</span>
            </template>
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
import { ref, watch } from 'vue'
import { useRoute } from 'vue-router'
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
const route = useRoute()
const loading = ref(true)
/** [KB-1] 上传表单折叠态：默认收起，点「上传文档」展开 */
const uploadOpen = ref(false)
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

/** [GA-2] ISO 时间 → 友好时间（今天/昨天/N 天前，7 天外回退日期）；完整值由调用方放 title 悬浮 */
function fmtTime(s: string | null): string {
  if (!s) return '-'
  const d = new Date(s)
  if (isNaN(d.getTime())) return s
  const now = new Date()
  const pad = (n: number) => String(n).padStart(2, '0')
  const hm = `${pad(d.getHours())}:${pad(d.getMinutes())}`
  const dayMs = 86400000
  const startOf = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime()
  const diffDays = Math.round((startOf(now) - startOf(d)) / dayMs)
  if (diffDays === 0) return `今天 ${hm}`
  if (diffDays === 1) return `昨天 ${hm}`
  if (diffDays > 1 && diffDays <= 7) return `${diffDays} 天前`
  return `${d.getMonth() + 1}-${pad(d.getDate())} ${hm}`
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

// 全局搜索「制度」类结果跳转过来时带 kw 参数，回填搜索框并触发过滤。
// watch immediate 同时覆盖首屏加载，因此不再单独 onMounted(reload)。
watch(
  () => route.query.kw,
  (kw) => {
    if (typeof kw === 'string' && kw) {
      searchKeyword.value = kw
      page.value = 1
    }
    reload()
  },
  { immediate: true }
)
</script>

<style scoped>
/* ===== [样张 A · 无卡画布流] 仅本页生效：去卡片外壳 + 连续白底画布 =====
   说明：以下规则只在本组件 scoped 作用域内生效，不改全局令牌、不改模板与脚本。
   回退方式：删除本段带「样张 A」注释的规则即可恢复原卡片样式。 */
.page {
  max-width: none;
  /* 负 margin 抵消内容区 padding，让白底画布铺满，避免又出现一块白板 */
  margin: calc(var(--content-pad) * -1);
  padding: var(--content-pad) calc(var(--content-pad) + 8px) 32px;
  min-height: calc(100vh - var(--header-h) - var(--content-pad));
  background: #fff;
}
/* 卡片统一去壳：透明背景 + 无边框 + 无阴影，改为连续内容流 */
.page :deep(.card) {
  background: transparent;
  border: none;
  border-radius: 0;
  box-shadow: none;
}
.page :deep(.card-body) {
  padding: 0;
}
.page :deep(.card-head) {
  min-height: 0;
  padding: 0;
  border-bottom: none;
}

.page-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: 0;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--border-light);
}
.page-title {
  margin: 0;
  font-size: var(--font-xl);
  font-weight: 600;
}
.upload-card {
  /* 样张 A：上传区改为带自身内边距的内容段，底部细线分区 */
  margin-bottom: 0;
  padding: 16px 0;
  border-bottom: 1px solid var(--border-light);
}
/* [KB-1] 折叠条：上传入口一行化 */
.upload-bar {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: 0; /* 样张 A：外层已给内边距，这里归零避免双层留白 */
}
.fold-arrow {
  margin-left: auto;
  margin-right: -6px; /* 抵消 padding，维持原右对齐位置 */
  padding: 6px; /* 扩大点击热区，视觉图标位置不变 */
  border-radius: var(--radius-sm);
  color: var(--text-tertiary);
  cursor: pointer; /* 明确可点击 */
  transition: transform var(--dur-fast) ease, background-color var(--dur-fast) ease,
    color var(--dur-fast) ease;
}
.fold-arrow:hover {
  background: var(--bg-hover);
  color: var(--color-primary);
}
.fold-arrow.open {
  transform: rotate(180deg);
}
.upload-form {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  align-items: center;
  padding-top: 14px; /* 样张 A：补偿 card-body 归零后的段内间距 */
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
  margin-bottom: 0;
  padding-top: 16px; /* 样张 A：与上传段拉开呼吸，靠细线而非卡片边界分区 */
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
