<template>
  <li class="row" :class="[todo.bucket, { suggest: isSuggest }]">
    <div class="flag-wrap">
      <span class="flag" :class="flagClass">{{ flagText }}</span>
    </div>
    <div class="main">
      <div class="title">
        <span v-if="isSuggest" class="suggest-icon">💡</span>
        {{ todo.title }}
        <!-- GA-1：业务语言标题 + 原始标识符悬浮 chip（可追溯，不占视觉） -->
        <span v-if="todo.rawRef" class="id-chip" :title="'原始标识：' + todo.rawRef">{{ todo.rawRef }}</span>
        <span v-if="todo.urgency === 1" class="urgent">紧急</span>
      </div>
      <div class="meta t-xs t-tertiary">
        {{ todo.sourceName }} · {{ todo.bizLabel }}
        <template v-if="todo.overdueHours"> · 已逾期 {{ todo.overdueHours }} 小时</template>
        <template v-else-if="todo.dueAt"> · 到期 {{ fmt(todo.dueAt) }}</template>
      </div>
    </div>
    <div class="actions">
      <el-button
        v-if="todo.inlineAction"
        size="small"
        type="primary"
        plain
        :loading="busy"
        @click="$emit('handle', todo)"
      >
        {{ inlineText }}
      </el-button>
      <el-button v-else size="small" @click="$emit('jump', todo)">去处理</el-button>
    </div>
  </li>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { TodoItem } from '@/api/todo'

const props = defineProps<{ todo: TodoItem; busy: boolean }>()
defineEmits<{ handle: [TodoItem]; jump: [TodoItem] }>()

const FLAG: Record<string, { text: string; cls: string }> = {
  overdue: { text: '逾期', cls: 'danger' },
  today: { text: '今日', cls: 'warn' },
  thisWeek: { text: '本周', cls: '' },
  later: { text: '以后', cls: 'grey' },
}
const flagText = computed(() => FLAG[props.todo.bucket]?.text || '—')
const flagClass = computed(() => FLAG[props.todo.bucket]?.cls || '')

const INLINE: Record<string, string> = {
  confirm_fields: '确认字段',
  confirm_training: '确认培训',
  confirm_rating: '确认评级',
  confirm_orch: '确认结果',
}
const inlineText = computed(() => INLINE[props.todo.inlineAction || ''] || '处理')

/** GA-5：建议类内容（知识库未命中）与待办视觉区分，行为（跳转清单）不变 */
const isSuggest = computed(() => props.todo.bizType === 'miss_question')

function fmt(s: string) {
  const d = new Date(s)
  return `${d.getMonth() + 1}-${String(d.getDate()).padStart(2, '0')} ${String(d.getHours()).padStart(
    2,
    '0'
  )}:${String(d.getMinutes()).padStart(2, '0')}`
}
</script>

<style scoped>
.row {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: 12px var(--space-4);
  border-bottom: 1px solid var(--border-light);
  transition: background-color var(--dur-fast) ease;
}
.row:last-child {
  border-bottom: none;
}
.row:hover {
  background: var(--color-primary-light);
}
/* 逾期项左侧加一条红边，扫列表时不用逐条读标签 */
.row.overdue {
  box-shadow: inset 3px 0 0 var(--color-danger);
}
.flag-wrap {
  flex: 0 0 44px;
}
.flag {
  display: inline-block;
  padding: 2px 6px;
  border-radius: var(--radius-sm);
  font-size: 11px;
  background: var(--color-primary-light);
  color: var(--color-primary);
  white-space: nowrap;
}
.flag.danger {
  background: var(--color-danger-light);
  color: var(--color-danger);
}
.flag.warn {
  background: var(--color-warning-light);
  color: var(--color-warning-deep);
}
.flag.grey {
  background: var(--bg-hover);
  color: var(--text-tertiary);
}
.main {
  flex: 1;
  min-width: 0;
}
.title {
  font-size: var(--font-base);
  color: var(--text-primary);
  line-height: 1.45;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.urgent {
  display: inline-block;
  vertical-align: 1px;
  margin-left: 6px;
  padding: 1px 5px;
  border-radius: 3px;
  background: var(--color-danger);
  color: #fff;
  font-size: 10px;
}
/* GA-1：原始标识符 chip——弱化展示，悬浮看完整值 */
.id-chip {
  display: inline-block;
  vertical-align: 1px;
  margin-left: 6px;
  max-width: 220px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  padding: 1px 7px;
  border-radius: 999px;
  border: 1px dashed var(--border-light, #d4d7dc);
  background: var(--bg-hover);
  color: var(--text-tertiary);
  font-size: 11px;
  cursor: help;
}
/* GA-5：建议类条目虚线卡样式，与待办区分（跳转等行为不变） */
.row.suggest {
  box-shadow: inset 3px 0 0 var(--color-primary-border);
  background: var(--bg-hover);
}
.row.suggest .title {
  color: var(--text-secondary);
}
.suggest-icon {
  margin-right: 4px;
}
.meta {
  margin-top: 3px;
}
.actions {
  flex: 0 0 auto;
}

@media (max-width: 768px) {
  .row {
    flex-wrap: wrap;
    padding: 12px var(--space-3);
    gap: var(--space-2);
  }
  .main {
    flex: 1 1 calc(100% - 56px);
  }
  .actions {
    flex: 1 0 100%;
    display: flex;
    justify-content: flex-end;
  }
}
</style>
