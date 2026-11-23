<template>
  <div class="page">
    <div class="page-head">
      <h2 class="page-title">组织架构</h2>
      <div class="t-xs t-tertiary">人数为账号数，不是档案数</div>
    </div>

    <div class="card">
      <div v-if="loading" class="card-body">
        <div v-for="i in 6" :key="i" class="skeleton" style="height: 34px; margin-bottom: 8px"></div>
      </div>
      <el-tree
        v-else
        :data="tree"
        node-key="id"
        default-expand-all
        :expand-on-click-node="false"
        class="tree"
      >
        <template #default="{ data }">
          <div class="tree-row">
            <el-icon class="tree-icon"><OfficeBuilding /></el-icon>
            <span class="tree-name">{{ data.name }}</span>
            <span class="tree-count t-xs t-tertiary">{{ data.headcount }} 人</span>
          </div>
        </template>
      </el-tree>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { getDeptTree, type DeptNode } from '@/api/dept'

const tree = ref<DeptNode[]>([])
const loading = ref(true)

onMounted(async () => {
  try {
    const res = await getDeptTree(true)
    tree.value = res.data
  } catch {
    tree.value = []
  } finally {
    loading.value = false
  }
})
</script>

<style scoped>
.page {
  max-width: var(--page-max);
}
.page-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: 16px;
}
.page-title {
  margin: 0;
  font-size: var(--font-xl);
  font-weight: 600;
}
.tree {
  padding: 8px 4px 16px;
}
.tree-row {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
}
.tree-icon {
  color: var(--text-tertiary);
}
.tree-name {
  color: var(--text-primary);
}
.tree-count {
  margin-left: 8px;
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
