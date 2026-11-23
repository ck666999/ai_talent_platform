/**
 * 组织架构 API - 接口契约 1.9-1.12
 */
import request from '@/api/index'

export interface DeptNode {
  id: string
  name: string
  parent_id: string | null
  path: string
  headcount: number
  children: DeptNode[]
}

export function getDeptTree(withCount = true) {
  return request.get<never, { code: number; message: string; data: DeptNode[] }>('/depts/tree', {
    params: { with_count: withCount },
  })
}
