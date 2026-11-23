<template>
  <div class="page">
    <div class="page-head">
      <h2 class="page-title">通知</h2>
      <div class="row gap-8">
        <span class="t-xs t-tertiary">保留 {{ listData?.keepDays || 30 }} 天</span>
        <el-button size="small" :disabled="!unread" @click="markAll">全部已读</el-button>
      </div>
    </div>

    <div class="layout">
      <!-- 列表 -->
      <div class="card list-card">
        <div class="tabs">
          <div
            v-for="t in tabs"
            :key="t.key"
            class="tab"
            :class="{ active: activeTab === t.key }"
            @click="switchTab(t.key)"
          >
            {{ t.label }}
          </div>
        </div>

        <div v-if="loading" class="card-body">
          <div v-for="i in 4" :key="i" class="skeleton" style="height: 56px; margin-bottom: 10px"></div>
        </div>
        <div v-else-if="!items.length" class="empty-block">
          <el-icon :size="24"><Bell /></el-icon>
          <div>没有通知</div>
        </div>
        <ul v-else class="notice-list">
          <li
            v-for="n in items"
            :key="n.id"
            class="notice-item"
            :class="{ unread: !n.read }"
            @click="openNotice(n)"
          >
            <div class="dot" :class="n.type" />
            <div class="notice-main">
              <div class="notice-title">
                {{ n.title }}
                <span v-if="!n.read" class="badge-new">未读</span>
              </div>
              <div v-if="n.content" class="notice-content t-sm t-secondary">{{ n.content }}</div>
              <div class="notice-meta t-xs t-tertiary">
                {{ typeText(n.type) }} · {{ fmt(n.createdAt) }}
              </div>
            </div>
          </li>
        </ul>
      </div>

      <!-- 设置 -->
      <div class="card set-card">
        <div class="card-head"><span class="card-title">提醒设置</span></div>
        <div class="card-body">
          <div class="set-row">
            <div>
              <div class="set-name">即时提醒</div>
              <div class="t-xs t-tertiary">{{ settings?.instantLockedReason }}</div>
            </div>
            <el-switch :model-value="true" disabled />
          </div>

          <div class="set-row">
            <div>
              <div class="set-name">每日摘要</div>
              <div class="t-xs t-tertiary">每天 {{ settings?.digestTime || '09:00' }} 汇总待办与最需处理项</div>
            </div>
            <el-switch
              :model-value="settings?.dailyDigestEnabled ?? true"
              :loading="savingSetting"
              @change="toggleDigest"
            />
          </div>

          <div class="set-note t-xs t-tertiary">
            失败任务与超时复核属于事故隐患，不提供关闭；常规待办只进每日摘要，不逐条弹窗。
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  getNoticeSettings,
  listNotices,
  markRead,
  updateNoticeSettings,
  type Notice,
  type NoticeListData,
  type NoticeSettings,
} from '@/api/notice'

const router = useRouter()
const items = ref<Notice[]>([])
const listData = ref<NoticeListData | null>(null)
const settings = ref<NoticeSettings | null>(null)
const loading = ref(true)
const savingSetting = ref(false)
const activeTab = ref('all')

const unread = computed(() => listData.value?.unread || 0)

const tabs = [
  { key: 'all', label: '全部' },
  { key: 'instant', label: '即时' },
  { key: 'daily_digest', label: '每日摘要' },
  { key: 'system', label: '系统' },
]

const TYPE_TEXT: Record<string, string> = {
  instant: '即时提醒',
  daily_digest: '每日摘要',
  system: '系统',
}
const typeText = (t: string) => TYPE_TEXT[t] || t

function fmt(s: string | null) {
  if (!s) return ''
  const d = new Date(s)
  return `${d.getMonth() + 1}-${String(d.getDate()).padStart(2, '0')} ${String(d.getHours()).padStart(
    2,
    '0'
  )}:${String(d.getMinutes()).padStart(2, '0')}`
}

async function load() {
  loading.value = true
  try {
    const res = await listNotices({
      type: activeTab.value === 'all' ? undefined : activeTab.value,
      pageSize: 50,
    })
    listData.value = res.data
    items.value = res.data.list
  } catch {
    items.value = []
  } finally {
    loading.value = false
  }
}

function switchTab(key: string) {
  activeTab.value = key
  load()
}

async function markAll() {
  const res = await markRead()
  ElMessage.success(`已标记 ${res.data.marked} 条`)
  load()
}

async function openNotice(n: Notice) {
  if (!n.read) {
    await markRead(n.id)
  }
  if (n.linkUrl?.startsWith('/todos')) {
    router.push('/todos')
    return
  }
  load()
}

async function toggleDigest(v: boolean) {
  savingSetting.value = true
  try {
    const res = await updateNoticeSettings({ dailyDigestEnabled: v })
    settings.value = res.data
    ElMessage.success(v ? '已开启每日摘要' : '已关闭每日摘要')
  } catch {
    /* 拦截器已提示 */
  } finally {
    savingSetting.value = false
  }
}

onMounted(async () => {
  await load()
  try {
    const s = await getNoticeSettings()
    settings.value = s.data
  } catch {
    /* 无 notice:config 权限时只是看不到开关详情 */
  }
})
</script>

<style scoped>
.page {
  max-width: var(--page-max);
}
.page-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}
.page-title {
  margin: 0;
  font-size: var(--font-xl);
  font-weight: 600;
}
.layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 320px;
  gap: 14px;
  align-items: start;
}
@media (max-width: 1000px) {
  .layout {
    grid-template-columns: 1fr;
  }
}

.tabs {
  display: flex;
  gap: 4px;
  padding: 10px 12px;
  border-bottom: 1px solid var(--border-light);
}
.tab {
  padding: 5px 12px;
  border-radius: 999px;
  font-size: var(--font-sm);
  color: var(--text-secondary);
  cursor: pointer;
}
.tab.active {
  background: var(--color-primary-light);
  color: var(--color-primary);
  font-weight: 600;
}

.notice-list {
  list-style: none;
  margin: 0;
  padding: 0;
}
.notice-item {
  display: flex;
  gap: 12px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--border-light);
  cursor: pointer;
}
.notice-item:last-child {
  border-bottom: none;
}
.notice-item:hover {
  background: #fcfcfd;
}
.notice-item.unread {
  background: #fbfdff;
}
.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  margin-top: 6px;
  flex: 0 0 8px;
  background: var(--text-tertiary);
}
.dot.instant {
  background: var(--color-danger);
}
.dot.daily_digest {
  background: var(--color-primary);
}
.notice-main {
  flex: 1;
  min-width: 0;
}
.notice-title {
  font-size: 14px;
  color: var(--text-primary);
}
.badge-new {
  margin-left: 6px;
  padding: 1px 5px;
  border-radius: 3px;
  background: var(--color-primary-light);
  color: var(--color-primary);
  font-size: 10px;
}
.notice-content {
  margin-top: 4px;
  line-height: 1.6;
}
.notice-meta {
  margin-top: 6px;
}

.set-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 0;
  border-bottom: 1px solid var(--border-light);
}
.set-name {
  font-size: 14px;
  color: var(--text-primary);
  margin-bottom: 3px;
}
.set-note {
  margin-top: 14px;
  line-height: 1.6;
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
