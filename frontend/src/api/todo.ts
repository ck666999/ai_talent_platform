/**
 * M8 待办 API - 接口契约 73 / 74
 */
import request from '@/api/index'

export type Bucket = 'overdue' | 'today' | 'thisWeek' | 'later'

export interface TodoItem {
  id: string
  source: string
  sourceName: string
  bizType: string
  bizLabel: string
  title: string
  /** GA-1：原始标识符（节点键/英文字段名），悬浮 chip 展示用 */
  rawRef?: string | null
  urgency: number
  dueAt: string | null
  overdueHours: number | null
  bucket: Bucket
  inlineAction: string | null
  jumpUrl: string | null
  profileId: string | null
  createdAt: string | null
}

export interface TodoSummary {
  overdue: number
  today: number
  thisWeek: number
  later: number
  total: number
}

export interface TodoListData {
  summary: TodoSummary
  list: TodoItem[]
  total: number
  page: number
  pageSize: number
  sync: Record<string, any> | null
  notConnected: Array<{ source: string; sourceName: string; reason: string }>
  groups?: Array<{ source: string; sourceName: string; count: number; list: TodoItem[] }>
}

export function listTodos(params: {
  status?: 'open' | 'done'
  source?: string
  groupBy?: string
  page?: number
  pageSize?: number
}) {
  return request.get<never, { code: number; message: string; data: TodoListData }>('/todos', { params })
}

export function handleTodo(id: string, action: string, payload?: Record<string, any>) {
  return request.post<never, { code: number; message: string; data: any }>(
    `/todos/${id}/handle`,
    { action, payload: payload || {} }
  )
}
