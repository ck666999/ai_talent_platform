<template>
  <div class="page">
    <div class="page-head">
      <h2 class="page-title">未命中清单</h2>
      <div class="t-xs t-tertiary">高频未命中问题，供补充制度文档（M3.4-附）</div>
    </div>

    <div class="card">
      <div v-if="loading" class="card-body">
        <div v-for="i in 5" :key="i" class="skeleton" style="height: 52px; margin-bottom: 10px"></div>
      </div>
      <div v-else-if="!list.length" class="empty-block">
        <el-icon :size="26"><ChatLineRound /></el-icon>
        <div>暂无未命中问题</div>
        <div class="t-xs">用户提问未命中时，会自动记录在此，按命中次数排序</div>
      </div>
      <div class="table-scroll table-scroll--wide" v-else>
        <el-table :data="list" style="width: 100%">
          <el-table-column label="问题" min-width="240">
            <template #default="{ row }">{{ row.question }}</template>
          </el-table-column>
          <el-table-column label="命中次数" width="100">
            <template #default="{ row }">
              <span class="t-bold num">{{ row.hitCount }}</span>
            </template>
          </el-table-column>
          <el-table-column label="首次出现" width="170">
            <template #default="{ row }">{{ formatTime(row.firstAt) }}</template>
          </el-table-column>
          <el-table-column label="最近出现" width="170">
            <template #default="{ row }">{{ formatTime(row.lastAt) }}</template>
          </el-table-column>
          <el-table-column label="状态" width="100">
            <template #default>
              <el-tag size="small" type="warning" effect="plain">待补充</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="110" fixed="right">
            <template #default="{ row }">
              <el-button type="primary" link size="small" @click="openFill(row)">补充入库</el-button>
            </template>
          </el-table-column>
        </el-table>
      </div>
      <div class="foot-note t-xs t-tertiary">
        共 {{ total }} 条未命中问题。建议按命中次数优先补充相关制度文档，降低员工“找不到规定”的情况。
      </div>
    </div>

    <!-- 补充入库弹窗：footer 必须是 el-dialog 的直接子级，不能嵌在 el-form 内 -->
    <el-dialog
      v-model="dialogVisible"
      title="补充入库"
      width="640px"
      class="miss-fill-dialog"
      :close-on-click-modal="false"
      :destroy-on-close="true"
    >
      <el-form :model="form" label-width="78px" label-position="right">
        <el-form-item label="未命中问题">
          <div class="question-preview">{{ current?.question || '-' }}</div>
        </el-form-item>
        <el-form-item label="文档标题">
          <el-input v-model="form.title" maxlength="80" placeholder="留空则取问题前 30 字" />
        </el-form-item>
        <el-form-item label="分类">
          <el-select v-model="form.category" style="width: 100%">
            <el-option label="人事制度" value="hr_policy" />
            <el-option label="流程规范" value="process" />
            <el-option label="规章制度" value="regulation" />
            <el-option label="操作手册" value="manual" />
          </el-select>
        </el-form-item>
        <el-form-item label="可见档位">
          <el-select v-model="form.accessLevel" style="width: 100%">
            <el-option label="公开（全员）" value="public" />
            <el-option label="内部（登录用户）" value="internal" />
            <el-option label="受限（管理员/HR负责人）" value="restricted" />
          </el-select>
        </el-form-item>
        <el-form-item label="制度正文">
          <el-input
            v-model="form.content"
            type="textarea"
            :rows="9"
            maxlength="8000"
            show-word-limit
            placeholder="粘贴 HR 提供的真实制度正文，至少 20 字。系统会自动切片并写入知识库与向量库。"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitFill">确认补充入库</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  listMissQuestions,
  fillMissQuestion,
  type KbMissQuestion,
} from '@/api/kb'

const list = ref<KbMissQuestion[]>([])
const loading = ref(true)
const total = ref(0)

/** 把后端 ISO 时间（2026-12-03T00:50:38+08:00）显示为 2026-12-03 00:50:38 */
function formatTime(value: string | null | undefined): string {
  if (!value) return '-'
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return value
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
}

async function reload() {
  loading.value = true
  try {
    const res = await listMissQuestions()
    list.value = res.data.list
    total.value = res.data.total
  } catch {
    list.value = []
  } finally {
    loading.value = false
  }
}

const dialogVisible = ref(false)
const submitting = ref(false)
const current = ref<KbMissQuestion | null>(null)
const form = reactive({ title: '', category: 'hr_policy', accessLevel: 'internal', content: '' })

function openFill(row: KbMissQuestion) {
  current.value = row
  form.title = ''
  form.category = 'hr_policy'
  form.accessLevel = 'internal'
  form.content = ''
  dialogVisible.value = true
}

async function submitFill() {
  if (!current.value) return
  if (form.content.trim().length < 20) {
    ElMessage.warning('补充正文至少 20 字')
    return
  }
  submitting.value = true
  try {
    const res = await fillMissQuestion(current.value.id, {
      content: form.content.trim(),
      category: form.category,
      accessLevel: form.accessLevel,
      title: form.title.trim() || undefined,
    })
    const v = res.data
    const tail = v.vectorSync === 'synced'
      ? '向量库已同步'
      : v.vectorSync === 'pending'
        ? '向量同步中，已可用关键词检索'
        : '向量检索未开启，已用关键词检索'
    ElMessage.success(`补充成功：${v.chunkCount} 个切片，${tail}`)
    dialogVisible.value = false
    await reload()
  } catch {
    // 拦截器已弹出具体错误（含 409 已补充）
  } finally {
    submitting.value = false
  }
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
.foot-note {
  margin-top: 10px;
  line-height: 1.6;
}
.num {
  font-variant-numeric: tabular-nums;
}
.question-preview {
  padding: 6px 10px;
  background: var(--secondary);
  border-radius: var(--border-radius-md);
  line-height: 1.5;
  color: var(--foreground);
}
.miss-fill-dialog {
  max-height: 94vh;
  display: flex;
  flex-direction: column;
  margin: 3vh auto 0 !important;
}
.miss-fill-dialog :deep(.el-dialog__body) {
  overflow-y: auto;
}

@media (max-width: 768px) {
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
