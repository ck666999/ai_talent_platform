<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">简历导入</h2>
        <div class="t-xs t-tertiary">
          支持 PDF / Word / TXT / Markdown 及图片扫描件。上传后异步解析，可实时查看进度与失败原因
        </div>
      </div>
    </div>

    <!-- 上传区 -->
    <div class="card">
      <div class="card-head"><span class="card-title">上传简历</span></div>
      <div class="card-body">
        <el-form :model="uploadForm" label-width="100px" class="upload-form">
          <el-form-item label="批次名称" required>
            <el-input
              v-model="uploadForm.batchName"
              placeholder="如：2026 秋招技术岗第一批"
              maxlength="64"
              show-word-limit
            />
          </el-form-item>
          <el-form-item label="主体类型" required>
            <el-radio-group v-model="uploadForm.subjectType">
              <el-radio value="employee">员工</el-radio>
              <el-radio value="candidate">候选人</el-radio>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="简历文件">
            <div class="drop-zone" @click="pickFiles" @dragover.prevent @drop.prevent="onDrop">
              <el-icon :size="26"><UploadFilled /></el-icon>
              <div class="drop-title">点击选择或拖拽文件到此处</div>
              <div class="t-xs t-tertiary">
                单批最多 50 个文件，单个不超过 20MB；支持 pdf/doc/docx/txt/md/jpg/png
              </div>
              <input
                ref="fileInput"
                type="file"
                multiple
                accept=".pdf,.doc,.docx,.txt,.md,.jpg,.jpeg,.png"
                class="hidden-input"
                @change="onFileSelect"
              />
            </div>
          </el-form-item>
          <el-form-item v-if="pickedFiles.length" label="已选文件">
            <div class="file-list">
              <div v-for="(f, i) in pickedFiles" :key="i" class="file-item">
                <el-icon><Document /></el-icon>
                <span class="file-name">{{ f.name }}</span>
                <span class="t-xs t-tertiary">{{ fmtSize(f.size) }}</span>
                <el-button link size="small" type="danger" @click="removeFile(i)">移除</el-button>
              </div>
            </div>
          </el-form-item>
          <el-form-item>
            <el-button
              type="primary"
              :loading="uploading"
              :disabled="!pickedFiles.length"
              @click="doUpload"
            >
              开始上传（{{ pickedFiles.length }} 个文件）
            </el-button>
            <el-button @click="clearFiles">清空</el-button>
          </el-form-item>
        </el-form>
      </div>
    </div>

    <!-- 当前批次进度 -->
    <div v-if="current" class="card progress-card">
      <div class="card-head">
        <span class="card-title">
          解析进度 · {{ current.batchId }}
          <el-tag size="small" :type="statusType(current.status)" effect="plain" class="ml-8">
            {{ statusLabel(current.status) }}
          </el-tag>
        </span>
        <div class="row gap-8">
          <span class="t-xs t-tertiary">
            预计剩余 {{ current.estimatedSecondsLeft }} 秒
          </span>
          <el-button size="small" @click="refreshCurrent">刷新</el-button>
        </div>
      </div>
      <div class="card-body">
        <el-progress
          :percentage="Math.round(current.progress * 100)"
          :status="progressStatus"
          :stroke-width="10"
        />
        <div class="stat-row">
          <div class="stat"><span class="t-xs t-tertiary">总数</span><b class="num">{{ current.total }}</b></div>
          <div class="stat"><span class="t-xs t-tertiary">成功</span><b class="num ok">{{ current.success }}</b></div>
          <div class="stat"><span class="t-xs t-tertiary">待确认</span><b class="num warn">{{ current.pendingConfirm }}</b></div>
          <div class="stat"><span class="t-xs t-tertiary">失败</span><b class="num err">{{ current.failed }}</b></div>
        </div>

        <!-- 失败清单：不允许静默丢弃（M2 D2.4），必须逐条给出原因与重试入口 -->
        <div v-if="current.failedList.length" class="fail-block">
          <div class="fail-title">解析失败（{{ current.failedList.length }}）</div>
          <div v-for="f in current.failedList" :key="f.taskId" class="fail-item">
            <div class="fail-main">
              <div class="fail-name">{{ f.fileName }}</div>
              <div class="t-xs t-tertiary">{{ f.reasonCode }} · {{ f.message || '无详细信息' }}</div>
            </div>
            <el-button
              size="small"
              type="primary"
              plain
              :loading="retrying === f.taskId"
              @click="doRetry(f)"
            >重新解析</el-button>
          </div>
        </div>

        <div v-if="current.status === 'completed'" class="done-tip">
          <el-icon color="#16a34a"><CircleCheck /></el-icon>
          全部解析完成，可前往
          <el-button link type="primary" @click="gotoTalent">人才档案</el-button>
          查看并确认字段
        </div>
      </div>
    </div>

    <!-- 我的导入记录：后端无批次列表接口，靠本地记录 batchId 以便刷新后找回 -->
    <div v-if="history.length" class="card history-card">
      <div class="card-head">
        <span class="card-title">最近导入批次</span>
        <el-button size="small" @click="clearHistory">清空记录</el-button>
      </div>
      <div class="card-body">
        <div class="hist-list">
          <div
            v-for="h in history"
            :key="h.batchId"
            class="hist-item"
            :class="{ active: current?.batchId === h.batchId }"
            @click="loadBatch(h.batchId)"
          >
            <div class="hist-main">
              <div class="hist-name">{{ h.batchName || '未命名批次' }}</div>
              <div class="t-xs t-tertiary">{{ h.batchId }} · {{ fmtTime(h.at) }}</div>
            </div>
            <el-icon><ArrowRight /></el-icon>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  getImportBatch,
  importResumes,
  retryParse,
  type ImportBatchStatus,
  type ImportFailedItem,
} from '@/api/talent'

const router = useRouter()

const MAX_FILES = 50
const MAX_BYTES = 20 * 1024 * 1024
const ALLOWED = ['pdf', 'doc', 'docx', 'txt', 'md', 'jpg', 'jpeg', 'png']

const uploadForm = reactive({
  batchName: '',
  subjectType: 'employee',
})

const fileInput = ref<HTMLInputElement | null>(null)
const pickedFiles = ref<File[]>([])
const uploading = ref(false)

const current = ref<ImportBatchStatus | null>(null)
const retrying = ref('')
let pollTimer: number | undefined

interface HistItem {
  batchId: string
  batchName: string
  at: string
}
const HIST_KEY = 'talent_import_history'
const history = ref<HistItem[]>([])

const STATUS_LABELS: Record<string, string> = {
  pending: '排队中',
  processing: '解析中',
  completed: '已完成',
  partial_failed: '部分失败',
}
const statusLabel = (s: string) => STATUS_LABELS[s] || s
const statusType = (s: string) =>
  s === 'completed' ? 'success' : s === 'partial_failed' ? 'warning' : 'info'

const progressStatus = computed(() => {
  if (!current.value) return undefined
  if (current.value.status === 'completed') return 'success'
  if (current.value.status === 'partial_failed') return 'warning'
  return undefined
})

function fmtSize(n: number) {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  return `${(n / 1024 / 1024).toFixed(1)} MB`
}

function fmtTime(iso: string) {
  const d = new Date(iso)
  return `${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')} ${String(
    d.getHours()
  ).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

function pickFiles() {
  fileInput.value?.click()
}

function addFiles(list: FileList | null) {
  if (!list) return
  const incoming = Array.from(list)
  const accepted: File[] = []
  for (const f of incoming) {
    const ext = f.name.includes('.') ? f.name.split('.').pop()!.toLowerCase() : ''
    if (!ALLOWED.includes(ext)) {
      ElMessage.warning(`跳过不支持的格式：${f.name}`)
      continue
    }
    if (f.size > MAX_BYTES) {
      ElMessage.warning(`跳过超过 20MB 的文件：${f.name}`)
      continue
    }
    if (pickedFiles.value.some((x) => x.name === f.name && x.size === f.size)) continue
    accepted.push(f)
  }
  const merged = [...pickedFiles.value, ...accepted]
  if (merged.length > MAX_FILES) {
    ElMessage.warning(`单批最多 ${MAX_FILES} 个文件，已截断`)
  }
  pickedFiles.value = merged.slice(0, MAX_FILES)
}

function onFileSelect(e: Event) {
  const target = e.target as HTMLInputElement
  addFiles(target.files)
  target.value = ''
}

function onDrop(e: DragEvent) {
  addFiles(e.dataTransfer?.files || null)
}

function removeFile(i: number) {
  pickedFiles.value.splice(i, 1)
}

function clearFiles() {
  pickedFiles.value = []
}

function saveHistory(item: HistItem) {
  const list = history.value.filter((h) => h.batchId !== item.batchId)
  list.unshift(item)
  history.value = list.slice(0, 10)
  localStorage.setItem(HIST_KEY, JSON.stringify(history.value))
}

function clearHistory() {
  history.value = []
  localStorage.removeItem(HIST_KEY)
}

function gotoTalent() {
  router.push('/talent')
}

async function doUpload() {
  if (!uploadForm.batchName.trim()) {
    ElMessage.warning('请填写批次名称')
    return
  }
  if (!pickedFiles.value.length) {
    ElMessage.warning('请选择至少一个文件')
    return
  }
  uploading.value = true
  try {
    const res = await importResumes({
      batchName: uploadForm.batchName.trim(),
      subjectType: uploadForm.subjectType,
      files: pickedFiles.value,
    })
    const d = res.data
    if (d.rejected > 0) {
      ElMessage.warning(
        `已受理 ${d.accepted} 个，${d.rejected} 个被拒：${d.rejectedList[0]?.message || ''}`
      )
    } else {
      ElMessage.success(`已受理 ${d.accepted} 个文件，正在后台解析`)
    }
    saveHistory({
      batchId: d.batchId,
      batchName: uploadForm.batchName.trim(),
      at: new Date().toISOString(),
    })
    pickedFiles.value = []
    uploadForm.batchName = ''
    await loadBatch(d.batchId)
  } catch {
    /* 拦截器已提示 */
  } finally {
    uploading.value = false
  }
}

async function loadBatch(batchId: string) {
  try {
    const res = await getImportBatch(batchId)
    current.value = res.data
    schedulePoll()
  } catch {
    /* 拦截器已提示 */
  }
}

async function refreshCurrent() {
  if (current.value) await loadBatch(current.value.batchId)
}

/** 未完成时 2 秒轮询一次；完成即停，避免无意义请求 */
function schedulePoll() {
  window.clearTimeout(pollTimer)
  const s = current.value?.status
  if (!s || s === 'completed' || s === 'partial_failed') return
  pollTimer = window.setTimeout(() => {
    if (current.value) loadBatch(current.value.batchId)
  }, 2000)
}

async function doRetry(f: ImportFailedItem) {
  retrying.value = f.taskId
  try {
    const res = await retryParse(f.taskId)
    ElMessage.success(`已重新提交解析（第 ${res.data.retryCount} 次重试）`)
    setTimeout(() => current.value && loadBatch(current.value.batchId), 800)
  } catch {
    /* 拦截器已提示 */
  } finally {
    retrying.value = ''
  }
}

onMounted(() => {
  try {
    const raw = localStorage.getItem(HIST_KEY)
    if (raw) history.value = JSON.parse(raw)
  } catch {
    history.value = []
  }
})

onUnmounted(() => window.clearTimeout(pollTimer))
</script>

<style scoped>
.page {
  max-width: var(--page-max);
}
.page-head {
  margin-bottom: 14px;
}
.upload-form {
  max-width: 720px;
}
.hidden-input {
  display: none;
}

.drop-zone {
  width: 100%;
  border: 1.5px dashed var(--border-strong);
  border-radius: var(--radius-md);
  background: var(--bg-page);
  padding: 24px 16px;
  text-align: center;
  cursor: pointer;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  transition: border-color var(--dur-fast), background-color var(--dur-fast);
}
.drop-zone:hover {
  border-color: var(--color-primary);
  background: var(--color-primary-light);
}
.drop-title {
  font-size: var(--font-base);
  color: var(--text-primary);
  font-weight: 500;
}

.file-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  width: 100%;
}
.file-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 10px;
  border: 1px solid var(--border-base);
  border-radius: var(--radius-sm);
  background: var(--bg-card);
}
.file-name {
  flex: 1;
  font-size: var(--font-sm);
  color: var(--text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.progress-card,
.history-card {
  margin-top: 14px;
}
.ml-8 {
  margin-left: 8px;
}

.stat-row {
  display: flex;
  gap: 28px;
  flex-wrap: wrap;
  margin-top: 14px;
}
.stat {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.stat b {
  font-size: 20px;
  color: var(--text-primary);
}
.stat b.ok {
  color: var(--color-success);
}
.stat b.warn {
  color: var(--color-warning);
}
.stat b.err {
  color: var(--color-danger);
}

.fail-block {
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px solid var(--border-light);
}
.fail-title {
  font-size: var(--font-sm);
  font-weight: 600;
  color: var(--color-danger);
  margin-bottom: 8px;
}
.fail-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 8px 12px;
  border: 1px solid var(--border-base);
  border-left: 3px solid var(--color-danger);
  border-radius: var(--radius-sm);
  margin-bottom: 6px;
  background: var(--color-danger-light);
}
.fail-main {
  flex: 1;
  min-width: 0;
}
.fail-name {
  font-size: var(--font-sm);
  font-weight: 500;
  color: var(--text-primary);
}

.done-tip {
  margin-top: 14px;
  padding: 10px 12px;
  background: var(--color-success-light);
  border-radius: var(--radius-sm);
  font-size: var(--font-sm);
  color: var(--text-secondary);
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.hist-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.hist-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 12px;
  border: 1px solid var(--border-base);
  border-radius: var(--radius-md);
  cursor: pointer;
  transition: border-color var(--dur-fast), background-color var(--dur-fast);
}
.hist-item:hover {
  border-color: var(--color-primary-border);
  background: var(--color-primary-light);
}
.hist-item.active {
  border-color: var(--color-primary);
  background: var(--color-primary-light);
}
.hist-name {
  font-size: var(--font-sm);
  font-weight: 500;
  color: var(--text-primary);
}

@media (max-width: 768px) {
  .stat-row {
    gap: 16px;
  }
  .fail-item {
    flex-direction: column;
    align-items: flex-start;
  }
}
</style>
