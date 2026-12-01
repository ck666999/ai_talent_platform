<template>
  <div class="page">
    <div class="page-head">
      <h2 class="page-title">短信消息</h2>
      <div class="page-actions">
        <span class="t-xs t-tertiary">
          {{ revealCode ? '开发环境：可查看联调验证码' : '生产环境：验证码已脱敏' }}
        </span>
      </div>
    </div>

    <div class="card">
      <div class="filters">
        <el-input
          v-model="phone"
          placeholder="手机号"
          clearable
          style="width: 180px"
          @keyup.enter="reload"
        />
        <el-select v-model="status" placeholder="状态" clearable style="width: 140px" @change="reload">
          <el-option label="已发送" value="sent" />
          <el-option label="已验证" value="verified" />
          <el-option label="已过期" value="expired" />
          <el-option label="失败" value="failed" />
          <el-option label="已作废" value="revoked" />
        </el-select>
        <el-button type="primary" @click="reload">查询</el-button>
        <el-button @click="reset">重置</el-button>
        <div class="grow" />
        <span class="t-xs t-tertiary">共 {{ total }} 条</span>
      </div>

      <div class="table-scroll table-scroll--wide">
        <el-table v-loading="loading" :data="rows" style="width: 100%">
          <el-table-column label="时间" width="160">
            <template #default="{ row }">
              <span class="t-sm">{{ fmt(row.createdAt) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="候选人" width="130">
            <template #default="{ row }">{{ row.candidateName || '—' }}</template>
          </el-table-column>
          <el-table-column label="手机号" width="140">
            <template #default="{ row }"><span class="mono">{{ row.phoneMasked }}</span></template>
          </el-table-column>
          <el-table-column label="短信内容" min-width="300" show-overflow-tooltip>
            <template #default="{ row }"><span class="t-sm">{{ row.content }}</span></template>
          </el-table-column>
          <el-table-column label="验证码" width="120">
            <template #default="{ row }">
              <div v-if="row.devCode" class="code-cell">
                <span class="mono">{{ row.devCode }}</span>
                <el-button link type="primary" @click="copy(row.devCode)">复制</el-button>
              </div>
              <span v-else class="t-xs t-tertiary">******</span>
            </template>
          </el-table-column>
          <el-table-column label="状态" width="100">
            <template #default="{ row }">
              <el-tag size="small" :type="statusType(row.status)" effect="light">
                {{ STATUS[row.status] || row.status }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="尝试" width="80">
            <template #default="{ row }">{{ row.attempts }}</template>
          </el-table-column>
          <el-table-column label="渠道" width="90">
            <template #default="{ row }">{{ row.provider }}</template>
          </el-table-column>
          <el-table-column label="操作" width="90" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" @click="openDetail(row)">详情</el-button>
            </template>
          </el-table-column>
        </el-table>
      </div>

      <div v-if="!loading && !rows.length" class="empty-block">
        <div>没有符合条件的短信消息</div>
        <div class="t-xs">候选人点「获取验证码」后会在这里留痕</div>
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

    <el-dialog v-model="detailVisible" title="短信详情" width="520px">
      <dl v-if="current" class="detail">
        <div><dt>时间</dt><dd>{{ fmt(current.createdAt) }}</dd></div>
        <div><dt>候选人</dt><dd>{{ current.candidateName || '—' }}</dd></div>
        <div><dt>手机号</dt><dd class="mono">{{ current.phoneMasked }}</dd></div>
        <div><dt>短信内容</dt><dd>{{ current.content }}</dd></div>
        <div><dt>验证码</dt><dd class="mono">{{ current.devCode || '******' }}</dd></div>
        <div><dt>状态</dt><dd>{{ STATUS[current.status] || current.status }}</dd></div>
        <div><dt>失败原因</dt><dd>{{ current.failReason || '—' }}</dd></div>
        <div><dt>过期时间</dt><dd>{{ fmt(current.expiresAt) }}</dd></div>
      </dl>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { listSmsMessages, type SmsMessage } from '@/api/sms'

const STATUS: Record<string, string> = {
  sent: '已发送',
  verified: '已验证',
  expired: '已过期',
  failed: '失败',
  revoked: '已作废',
}

const rows = ref<SmsMessage[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const phone = ref('')
const status = ref('')
const revealCode = ref(false)
const loading = ref(true)
const detailVisible = ref(false)
const current = ref<SmsMessage | null>(null)

function statusType(s: string) {
  if (s === 'verified') return 'success'
  if (s === 'failed' || s === 'expired') return 'danger'
  if (s === 'revoked') return 'info'
  return 'primary'
}

function fmt(value: string | null) {
  if (!value) return '—'
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return value
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

async function load() {
  loading.value = true
  try {
    const res = await listSmsMessages({
      page: page.value,
      pageSize: pageSize.value,
      phone: phone.value || undefined,
      status: status.value || undefined,
    })
    rows.value = res.data.list
    total.value = res.data.total
    revealCode.value = res.data.revealCode
  } catch {
    rows.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

function reload() {
  page.value = 1
  load()
}

function reset() {
  phone.value = ''
  status.value = ''
  reload()
}

function onPage(p: number) {
  page.value = p
  load()
}

function openDetail(row: SmsMessage) {
  current.value = row
  detailVisible.value = true
}

async function copy(code: string) {
  try {
    await navigator.clipboard.writeText(code)
    ElMessage.success('验证码已复制')
  } catch {
    ElMessage.warning('复制失败，请手动选择')
  }
}

onMounted(load)
</script>

<style scoped>
.code-cell { display: flex; align-items: center; gap: 4px; }
.detail { margin: 0; display: grid; gap: 10px; }
.detail > div { display: grid; grid-template-columns: 90px 1fr; gap: 8px; font-size: 13px; }
.detail dt { color: var(--text-tertiary); }
.detail dd { margin: 0; word-break: break-all; }
</style>
