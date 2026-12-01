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
          <el-table-column label="问题" min-width="260">
            <template #default="{ row }">{{ row.question }}</template>
          </el-table-column>
          <el-table-column label="命中次数" width="120">
            <template #default="{ row }">
              <span class="t-bold num">{{ row.hitCount }}</span>
            </template>
          </el-table-column>
          <el-table-column label="首次出现" width="160">
            <template #default="{ row }">{{ row.firstAt || '-' }}</template>
          </el-table-column>
          <el-table-column label="最近出现" width="160">
            <template #default="{ row }">{{ row.lastAt || '-' }}</template>
          </el-table-column>
          <el-table-column label="状态" width="100">
            <template #default>
              <el-tag size="small" type="warning" effect="plain">待补充</el-tag>
            </template>
          </el-table-column>
        </el-table>
      </div>
      <div class="foot-note t-xs t-tertiary">
        共 {{ total }} 条未命中问题。建议按命中次数优先补充相关制度文档，降低员工“找不到规定”的情况。
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { listMissQuestions, type KbMissQuestion } from '@/api/kb'

const list = ref<KbMissQuestion[]>([])
const loading = ref(true)
const total = ref(0)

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
