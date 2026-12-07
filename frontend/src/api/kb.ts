/**
 * M3 知识库 API - 接口契约 3.3（7 个接口）
 */
import request from '@/api/index'

export interface KbDoc {
  id: string
  title: string
  category: string
  accessLevel: 'public' | 'internal' | 'restricted'
  status: string
  chunkCount: number
  createdAt: string | null
  updatedAt: string | null
}

export interface KbDocListData {
  list: KbDoc[]
  total: number
  page: number
  pageSize: number
}

export interface KbVersion {
  versionNo: number
  status: string
  chunkCount: number | null
  processedAt: string | null
  createdAt: string | null
}

export interface KbVersionsData {
  docId: string
  versions: KbVersion[]
}

export interface KbCitation {
  chunkId: string
  docTitle: string
  chapterPath: string
  content: string
  score: number
}

export interface KbAskData {
  answer: string
  hit: boolean
  citations: KbCitation[]
  conflict: boolean
  guideToTalent: boolean
  approximateClauses?: Array<{
    docTitle: string
    chapterPath: string
    content: string
  }>
  suggestion?: string
  confidence?: number
}

export interface KbMissQuestion {
  id: string
  question: string
  hitCount: number
  firstAt: string | null
  lastAt: string | null
  status: string
  reopenCount?: number
  resolvedDocId?: string | null
  resolvedVersionId?: string | null
  resolvedAt?: string | null
}

export interface FillMissPayload {
  content: string
  category: string
  accessLevel: string
  title?: string
}

export interface FillMissResult {
  missId: string
  docId: string
  versionId: string
  docTitle: string
  category: string
  accessLevel: string
  chunkCount: number
  missStatus: string
  vectorSync: 'synced' | 'pending' | 'skipped'
}

export interface KbMissListData {
  list: KbMissQuestion[]
  total: number
}

export function uploadDoc(
  file: File,
  category: string,
  accessLevel: string,
) {
  const formData = new FormData()
  formData.append('file', file)
  formData.append('category', category)
  formData.append('access_level', accessLevel)
  return request.post<never, { code: number; message: string; data: any }>(
    '/kb/docs',
    formData,
    { headers: { 'Content-Type': 'multipart/form-data' } }
  )
}

export function listDocs(params?: {
  page?: number
  pageSize?: number
  category?: string
  keyword?: string
}) {
  return request.get<never, { code: number; message: string; data: KbDocListData }>(
    '/kb/docs', { params }
  )
}

export function setDocLevel(docId: string, accessLevel: string) {
  return request.put<never, { code: number; message: string; data: any }>(
    `/kb/docs/${docId}/level`,
    {},
    { params: { access_level: accessLevel } }
  )
}

export function archiveDoc(docId: string) {
  return request.delete<never, { code: number; message: string; data: any }>(
    `/kb/docs/${docId}`
  )
}

export function listVersions(docId: string) {
  return request.get<never, { code: number; message: string; data: KbVersionsData }>(
    `/kb/docs/${docId}/versions`
  )
}

export function kbAsk(question: string) {
  // 全局 axios 超时只有 15s；现在单题要走「Qwen3 向量 + 双路混合检索 +
  // Qwen3-Reranker 精排 + 千问 3B 受约束生成」，本机 CPU 全链路可能 1~3 分钟，
  // 因此单独放宽到 300s，避免后端还没算完前端就断开显示「本次提问失败」。
  return request.post<never, { code: number; message: string; data: KbAskData }>(
    '/kb/ask',
    {},
    { params: { question }, timeout: 300000 }
  )
}

export function listMissQuestions() {
  return request.get<never, { code: number; message: string; data: KbMissListData }>(
    '/kb/miss-questions'
  )
}

export function fillMissQuestion(id: string, payload: FillMissPayload) {
  // embedding + 混合检索可能耗时数十秒，单独放宽超时（同 kbAsk）
  return request.post<never, { code: number; message: string; data: FillMissResult }>(
    `/kb/miss-questions/${id}/fill`, payload, { timeout: 300000 }
  )
}
