/**
 * M8 工作台 API - 接口契约 72
 *
 * 卡片级隔离：home() 只拿布局，卡片数据必须逐卡调 card()，
 * 前端并发请求 + 单卡超时降级（见 dashboard/index.vue）。
 */
import request from '@/api/index'

export interface CardMeta {
  key: string
  title: string
  unit: string | null
  size: 'sm' | 'md' | 'lg'
  dataUrl: string
  emptyState: { text: string; action: { text: string; url: string } }
}

export interface HomeData {
  role: string
  roleName: string
  sections: Array<{
    section: 'todo' | 'data' | 'quick'
    title: string
    realtime?: boolean
    hint?: string
    cacheTtlSeconds?: number
    cards?: Array<CardMeta | { key: string; title: string; url: string }>
  }>
  todoSummary: { overdue: number; today: number; thisWeek: number; later: number; total: number }
  unreadNotices: number
  generatedAt: string
}

export interface CardData {
  key: string
  title: string
  unit: string | null
  data: Record<string, any>
  cached: boolean
  degraded: boolean
  generatedAt: string
}

export function getHome() {
  return request.get<never, { code: number; message: string; data: HomeData }>('/workbench/home')
}

export function getCard(key: string) {
  return request.get<never, { code: number; message: string; data: CardData }>('/workbench/home', {
    params: { card: key },
  })
}
