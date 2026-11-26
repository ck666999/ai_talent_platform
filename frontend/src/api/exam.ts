/**
 * M5 智能测评 API - 接口契约 45-54
 * 题库 / 组卷 / 发起测评 / 答题提交 / 复核 / 评级确认
 */
import request from '@/api/index'

// ---------- 题库 ----------
export interface QuestionOptionIn {
  key: string
  content: string
}
export interface QuestionCreateRequest {
  category: string
  qtype: string
  difficulty: string
  stem: string
  answer?: string
  knowledgePoint?: string
  dimCode?: string
  score?: number
  options: QuestionOptionIn[]
}
export interface QuestionItem {
  id: string
  category: string
  qtype: string
  difficulty: string
  stem: string
  answer?: string
  dimCode?: string
  score: number
  options: QuestionOptionIn[]
  createdAt: string
}
export interface QuestionListData {
  list: QuestionItem[]
  total: number
  page: number
  pageSize: number
}

export function listQuestions(params: {
  page?: number
  pageSize?: number
  category?: string
  qtype?: string
  difficulty?: string
  keyword?: string
}) {
  return request.get<never, { code: number; message: string; data: QuestionListData }>('/exam/questions', {
    params,
  })
}

export function createQuestion(payload: QuestionCreateRequest) {
  return request.post<never, { code: number; message: string; data: { id: string } }>('/exam/questions', payload)
}

export interface QuestionDetail extends QuestionItem {
  answer?: string
  options: QuestionOptionIn[]
}
export function getQuestion(id: string) {
  return request.get<never, { code: number; message: string; data: QuestionDetail }>(`/exam/questions/${id}`)
}

export function updateQuestion(id: string, payload: QuestionCreateRequest) {
  return request.put<never, { code: number; message: string; data: { id: string } }>(`/exam/questions/${id}`, payload)
}

export function deleteQuestion(id: string) {
  return request.delete<never, { code: number; message: string; data: null }>(`/exam/questions/${id}`)
}

// ---------- 47 组卷 + 试卷列表 ----------
export interface PaperGenerateRequest {
  category: string
  questionCount?: number
  name?: string
  easyRatio?: number
  /** 中档难度比例，三档之和须≈1（±0.05） */
  mediumRatio?: number
  hardRatio?: number
  includeSubjective?: boolean
}
export interface PaperGenerateData {
  paperId: string
  name: string
  questionCount: number
  totalScore?: number
  composition?: Record<string, number>
  dimCoverage?: string[]
  shortage?: Record<string, number>
  notes?: string[]
  questions: QuestionItem[]
}

export function generatePaper(payload: PaperGenerateRequest) {
  return request.post<never, { code: number; message: string; data: PaperGenerateData }>(
    '/exam/papers/generate',
    payload
  )
}

export interface PaperItem {
  paperId: string
  name: string
  category: string
  totalScore: number | null
  questionCount: number
  generator: string
  createdAt: string | null
}
export interface PaperListData {
  list: PaperItem[]
  total: number
  page: number
  pageSize: number
}

export function listPapers(params: {
  page?: number
  pageSize?: number
  category?: string
  keyword?: string
}) {
  return request.get<never, { code: number; message: string; data: PaperListData }>('/exam/papers', {
    params,
  })
}

// ---------- 发起测评 ----------
export interface TaskCreateRequest {
  batchName: string
  paperId?: string
  category?: string
  questionCount?: number
  profileIds: string[]
  deadlineAt?: string
  force?: boolean
}
export interface TaskItem {
  id: string
  taskNo: string
  batchName: string
  status: string
  profileId: string
  profileName: string
  score?: number
  grade?: string
  createdAt: string
  deadlineAt?: string
  token?: string
}
export interface TaskListData {
  list: TaskItem[]
  total: number
}

export interface TaskCreatedItem {
  taskId: string
  profileId: string
  name: string
  link: string
}
export interface TaskCreateData {
  paperId: string
  batchName: string
  created: TaskCreatedItem[]
  skipped: Array<{ profileId: string; reason: string }>
}

export function createTask(payload: TaskCreateRequest) {
  return request.post<never, { code: number; message: string; data: TaskCreateData }>(
    '/exam/tasks',
    payload
  )
}

export function listTasks(params: {
  page?: number
  pageSize?: number
  batchName?: string
  grade?: string
}) {
  return request.get<never, { code: number; message: string; data: TaskListData }>('/exam/tasks', {
    params,
  })
}

export function getTaskLink(taskId: string | number) {
  return request.get<never, { code: number; message: string; data: { link: string; token: string } }>(
    `/exam/tasks/${taskId}/link`
  )
}

export function deleteTask(taskId: string | number) {
  return request.delete<never, { code: number; message: string; data: null }>(
    `/exam/tasks/${taskId}`
  )
}

// ---------- 答题页：凭 token 取题 / 提交（无登录态） ----------
export interface AnswerQuestionOption {
  key: string
  content: string
}
export interface AnswerQuestion {
  id: string
  qtype: string
  stem: string
  score: number | null
  dimCode?: string | null
  options: AnswerQuestionOption[]
}
export interface AnswerPaper {
  taskId: string
  paperId: string
  paperName: string
  batchName: string
  profileName: string | null
  deadlineAt: string | null
  status: string
  submitted: boolean
  note?: string
  questions: AnswerQuestion[]
}

export function getAnswerPaper(token: string) {
  return request.get<never, { code: number; message: string; data: AnswerPaper }>(
    `/exam/answer/${encodeURIComponent(token)}`
  )
}

// ---------- 提交答卷（token 认证，无登录态）----------
export interface AnswerItem {
  questionId: string
  answer?: string
}
export interface TaskSubmitRequest {
  token: string
  answers: AnswerItem[]
  durationSec?: number
  switchCount?: number
}
export interface TaskSubmitData {
  taskId: string
  objectiveScore: number
  subjectivePending: boolean
  status: string
}

export function submitTask(payload: TaskSubmitRequest) {
  return request.post<never, { code: number; message: string; data: TaskSubmitData }>(
    `/exam/answer/${encodeURIComponent(payload.token)}/submit`,
    payload
  )
}

// ---------- 复核 ----------
/** 与后端 review_service.pending_list 返回字段保持一致 */
export interface ReviewItem {
  taskId: string
  profileId: string
  name: string
  batchName: string
  submittedAt: string | null
  reviewWaitHours: number
  overdue: boolean
  subjectiveCount: number
  aiDraftScore: number
  switchCount: number
}
export interface ReviewListData {
  list: ReviewItem[]
  total: number
}

export interface ReviewSubjectiveQuestion {
  questionId: string
  stem: string
  fullScore: number
  answer: string | null
  aiDraftScore: number | null
  aiEvidence: Record<string, any> | null
  reviewScore: number | null
}
export interface ReviewDetail {
  taskId: string
  taskNo: string
  profileName: string | null
  batchName: string
  status: string
  objectiveScore: number
  subjectiveCount: number
  subjectiveQuestions: ReviewSubjectiveQuestion[]
}

export interface ReviewScoreItem {
  questionId: string
  score: number
  reason?: string
}
export interface ReviewSubmitRequest {
  scores: ReviewScoreItem[]
  reason?: string
}

export function listReviews(params: {
  page?: number
  pageSize?: number
  onlyOverdue?: boolean
}) {
  return request.get<never, { code: number; message: string; data: ReviewListData }>('/exam/reviews', {
    params,
  })
}

export function reviewDetail(taskId: string | number) {
  return request.get<never, { code: number; message: string; data: ReviewDetail }>(
    `/exam/reviews/${taskId}/detail`
  )
}

export function submitReview(taskId: string | number, payload: ReviewSubmitRequest) {
  return request.post<never, { code: number; message: string; data: null }>(
    `/exam/reviews/${taskId}/score`,
    payload
  )
}

// ---------- 评级 ----------
/** 与后端 review_service.list_ratings 一致；双轨：sysGrade 系统评级 / finalGrade 确认评级 */
export interface RatingItem {
  id: string
  profileId: string
  name: string
  deptId: string | null
  batchName: string
  sysGrade: string | null
  finalGrade: string | null
  confirmed: boolean
  totalScore: number | null
  measuredAt: string | null
}
export interface RatingListData {
  list: RatingItem[]
  total: number
}
export interface RatingConfirmRequest {
  grade?: string
  reason?: string
}

export function listRatings(params: {
  page?: number
  pageSize?: number
  grade?: string
  batchName?: string
}) {
  return request.get<never, { code: number; message: string; data: RatingListData }>('/exam/ratings', {
    params,
  })
}

export function confirmRating(ratingId: string | number, payload: RatingConfirmRequest) {
  return request.post<never, { code: number; message: string; data: null }>(
    `/exam/ratings/${ratingId}/confirm`,
    payload
  )
}
