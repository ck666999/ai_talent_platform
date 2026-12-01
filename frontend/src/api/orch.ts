/**
 * M7 多智能体编排 API - 接口契约 3.7（6 个接口）
 */
import request from '@/api/index'

export interface OrchTaskItem {
  id: string
  taskNo: string
  type: string
  typeName: string
  targetId: string
  /** GA-1：对象业务名（档案人名/岗位名/部门名），原始 id 仍在 targetId */
  targetName?: string | null
  status: string
  failedNode: string | null
  createdBy: string
  createdAt: string | null
  finishedAt: string | null
  costMs: number | null
}

export interface OrchNodeItem {
  nodeKey: string
  seq: number
  status: string
  summary: Record<string, any> | null
  errorMsg: string | null
  costMs?: number | null
}

export interface OrchTaskDetail extends OrchTaskItem {
  params: Record<string, any>
  result: Record<string, any> | null
  confirmedBy: string | null
  confirmedAt: string | null
  startedAt: string | null
  nodes: OrchNodeItem[]
  canConfirm: boolean
  canResume: boolean
  canCancel: boolean
}

export function createOrchTask(payload: {
  type: string
  targetId: string
  params?: Record<string, any>
}) {
  return request.post<never, { code: number; message: string; data: any }>(
    '/orchestrate/tasks',
    payload
  )
}

export function listOrchTasks(params?: {
  page?: number
  pageSize?: number
  type?: string
  status?: string
}) {
  return request.get<
    never,
    { code: number; message: string; data: { list: OrchTaskItem[]; total: number } }
  >('/orchestrate/tasks', { params })
}

export function getOrchTask(id: string) {
  return request.get<never, { code: number; message: string; data: OrchTaskDetail }>(
    `/orchestrate/tasks/${id}`
  )
}

export function confirmOrchTask(id: string) {
  return request.post<never, { code: number; message: string; data: any }>(
    `/orchestrate/tasks/${id}/confirm`,
    {}
  )
}

export function resumeOrchTask(id: string) {
  return request.post<never, { code: number; message: string; data: any }>(
    `/orchestrate/tasks/${id}/resume`,
    {}
  )
}

export function cancelOrchTask(id: string) {
  return request.post<never, { code: number; message: string; data: any }>(
    `/orchestrate/tasks/${id}/cancel`,
    {}
  )
}
