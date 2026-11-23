<template>
  <div class="notfound">
    <div class="code">404</div>
    <p>页面不存在，或你没有访问权限</p>
    <el-button type="primary" @click="router.replace('/dashboard')">回到工作台</el-button>
  </div>
</template>

<script setup lang="ts">
import { useRouter } from 'vue-router'
const router = useRouter()
</script>

<style scoped>
.notfound {
  height: 100vh;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 16px;
  background: var(--bg-page);
}
.code {
  font-size: 72px;
  font-weight: 700;
  color: var(--color-primary-border);
  line-height: 1;
}
p {
  margin: 0;
  color: var(--text-secondary);
  font-size: 14px;
}
</style>
