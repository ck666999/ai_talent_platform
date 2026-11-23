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
  return request.post<never, { code: number; message: string; data: KbAskData }>(
    '/kb/ask',
    {},
    { params: { question } }
  )
}

export function listMissQuestions() {
  return request.get<never, { code: number; message: string; data: KbMissListData }>(
    '/kb/miss-questions'
  )
}
