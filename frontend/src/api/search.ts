/**
 * M8 全局搜索 API - 接口契约 75
 * 三类结果分组固定额度：人 10 / 制度 5 / 岗位 5
 */
import request from '@/api/index'

export interface SearchItem {
  type: 'person' | 'doc' | 'position'
  id: string
  title: string
  subtitle: string | null
  extra: Record<string, any>
  url: string
}

export interface SearchGroup {
  type: 'person' | 'doc' | 'position'
  typeName: string
  total: number
  hasMore: boolean
  list: SearchItem[]
}

export interface SearchData {
  query: string
  groups: SearchGroup[]
  total: number
  note?: string
}

export function globalSearch(q: string, types?: string) {
  return request.get<never, { code: number; message: string; data: SearchData }>('/search', {
    params: { q, types },
  })
}
