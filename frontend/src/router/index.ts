/**
 * 路由配置 - 按权限点动态加载
 * 无权限路由不注册，避免「点进去 404 闪一下」再被踢回
 */
import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import { useUserStore } from '@/stores/user'

const routes: Array<RouteRecordRaw> = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('@/views/login.vue'),
    meta: { requiresAuth: false, title: '登录' },
  },
  {
    path: '/',
    name: 'Layout',
    component: () => import('@/views/layout/MainLayout.vue'),
    redirect: '/dashboard',
    meta: { requiresAuth: true },
    children: [
      {
        path: 'dashboard',
        name: 'Dashboard',
        component: () => import('@/views/dashboard/index.vue'),
        meta: { requiresAuth: true, title: '工作台' },
      },
      {
        path: 'todos',
        name: 'Todos',
        component: () => import('@/views/todos/index.vue'),
        meta: { requiresAuth: true, title: '待办', perm: 'todo:read' },
      },
      {
        // 权限审批页：路由级不设 perm——员工（auth:apply）也要能进来看自己的申请，
        // 审批操作在页内按 auth:approve 与「非本人」双重判定显隐
        path: 'approvals',
        name: 'Approvals',
        component: () => import('@/views/approvals/index.vue'),
        meta: { requiresAuth: true, title: '权限审批' },
      },
      {
        path: 'talent',
        name: 'TalentList',
        component: () => import('@/views/talent/list.vue'),
        meta: { requiresAuth: true, title: '人才档案', perm: 'talent:read' },
      },
      // 注意：静态段必须排在动态段之前，否则 /talent/import 会被 talent/:id 吃掉（id='import'）
      {
        path: 'talent/import',
        name: 'TalentImport',
        component: () => import('@/views/talent/import.vue'),
        meta: { requiresAuth: true, title: '简历导入', perm: 'talent:import' },
      },
      {
        path: 'talent/:id',
        name: 'TalentDetail',
        component: () => import('@/views/talent/detail.vue'),
        meta: { requiresAuth: true, title: '档案详情', perm: 'talent:read' },
      },
      {
        path: 'match',
        name: 'Match',
        component: () => import('@/views/match/index.vue'),
        meta: { requiresAuth: true, title: '岗位匹配', perm: 'position:read' },
      },
      {
        // 岗位管理（M6.1）：列表 + 状态筛选 + 发布草稿入口。
        // 路由只要求 position:read，页内「新建/发布」按钮再按 write/publish 细粒度显隐，
        // 避免只读角色被弹回工作台。
        path: 'positions',
        name: 'PositionList',
        component: () => import('@/views/position/list.vue'),
        meta: { requiresAuth: true, title: '岗位管理', perm: 'position:read' },
      },
      {
        // 契约 3.2 POST /positions；工作台快捷入口 new_position 指向此路由（M8.1-附·P-38）
        path: 'positions/new',
        name: 'PositionNew',
        component: () => import('@/views/position/new.vue'),
        meta: { requiresAuth: true, title: '新建岗位', perm: 'position:write' },
      },
      {
        path: 'notices',
        name: 'Notices',
        component: () => import('@/views/notices/index.vue'),
        meta: { requiresAuth: true, title: '通知' },
      },
      {
        path: 'kb/docs',
        name: 'KbDocs',
        component: () => import('@/views/kb/docs.vue'),
        meta: { requiresAuth: true, title: '知识库文档', perm: 'kb:read' },
      },
      {
        path: 'kb/ask',
        name: 'KbAsk',
        component: () => import('@/views/kb/ask.vue'),
        meta: { requiresAuth: true, title: '知识问答', perm: 'kb:ask' },
      },
      {
        path: 'kb/miss',
        name: 'KbMiss',
        component: () => import('@/views/kb/miss.vue'),
        meta: { requiresAuth: true, title: '未命中清单', perm: 'kb:read' },
      },
      {
        path: 'bi',
        name: 'Bi',
        component: () => import('@/views/bi/index.vue'),
        meta: { requiresAuth: true, title: '智能问数', perm: 'bi:ask' },
      },
      {
        path: 'bi/reports',
        name: 'BiReports',
        component: () => import('@/views/bi/reports.vue'),
        meta: { requiresAuth: true, title: '月度报告', perm: 'bi:report' },
      },
      {
        path: 'orchestrate',
        name: 'Orchestrate',
        component: () => import('@/views/orch/index.vue'),
        meta: { requiresAuth: true, title: '任务编排', perm: 'orch:run' },
      },
      {
        // 待办「去处理」跳转落地页：/orchestrate/tasks/{id} 自动打开该任务详情
        path: 'orchestrate/tasks/:id',
        name: 'OrchestrateTask',
        component: () => import('@/views/orch/index.vue'),
        meta: { requiresAuth: true, title: '任务编排', perm: 'orch:run' },
      },
      {
        path: 'system/users',
        name: 'SystemUsers',
        component: () => import('@/views/system/users.vue'),
        meta: { requiresAuth: true, title: '用户与角色', perm: 'user:read' },
      },
      {
        path: 'system/depts',
        name: 'SystemDepts',
        component: () => import('@/views/system/depts.vue'),
        meta: { requiresAuth: true, title: '组织架构', perm: 'dept:read' },
      },
      {
        path: 'system/roles',
        name: 'SystemRoles',
        component: () => import('@/views/system/roles.vue'),
        meta: { requiresAuth: true, title: '角色权限', perm: 'role:read' },
      },
      {
        path: 'system/logs',
        name: 'SystemLogs',
        component: () => import('@/views/system/logs.vue'),
        meta: { requiresAuth: true, title: '操作日志', perm: 'log:read' },
      },
      {
        path: 'system/sms',
        name: 'SystemSms',
        component: () => import('@/views/system/sms.vue'),
        meta: { requiresAuth: true, title: '短信消息', perm: 'sms:read' },
      },
      {
        path: 'system/exports',
        name: 'SystemExports',
        component: () => import('@/views/system/exports.vue'),
        meta: { requiresAuth: true, title: '导出中心', perm: 'talent:read' },
      },

      // ---------- M5 智能测评 ----------
      {
        path: 'exam/questions',
        name: 'ExamQuestions',
        component: () => import('@/views/exam/questions.vue'),
        meta: { requiresAuth: true, title: '题库管理', perm: 'exam:question' },
      },
      {
        path: 'exam/papers',
        name: 'ExamPapers',
        component: () => import('@/views/exam/papers.vue'),
        meta: { requiresAuth: true, title: '规则组卷', perm: 'exam:question' },
      },
      {
        path: 'exam/tasks',
        name: 'ExamTasks',
        component: () => import('@/views/exam/tasks.vue'),
        meta: { requiresAuth: true, title: '发起测评', perm: 'exam:task' },
      },
      {
        path: 'exam/reviews',
        name: 'ExamReviews',
        component: () => import('@/views/exam/reviews.vue'),
        meta: { requiresAuth: true, title: '待复核列表', perm: 'exam:review' },
      },
      {
        path: 'exam/ratings',
        name: 'ExamRatings',
        component: () => import('@/views/exam/ratings.vue'),
        meta: { requiresAuth: true, title: '评级确认', perm: 'exam:rating' },
      },
      {
        path: 'training',
        name: 'Training',
        component: () => import('@/views/training/index.vue'),
        meta: { requiresAuth: true, title: '培训履历', perm: 'training:read' },
      },
    ],
  },
  // 答题页独立于主布局：被测评者可能没有系统账号，不应看到内部侧边栏
  {
    path: '/exam/take',
    name: 'ExamTake',
    component: () => import('@/views/exam/take.vue'),
    meta: { requiresAuth: false, title: '答题作答' },
  },
  // 候选人 H5 轻量页（R-006/R-007）：凭 HR 邀请链接进入，独立于员工端布局与鉴权
  {
    path: '/h5',
    name: 'H5Index',
    component: () => import('@/views/h5/Index.vue'),
    meta: { requiresAuth: false, title: '候选人服务' },
  },
  {
    path: '/:pathMatch(.*)*',
    name: 'NotFound',
    component: () => import('@/views/error/404.vue'),
    meta: { requiresAuth: false },
  },
]

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes,
})

router.beforeEach((to) => {
  const userStore = useUserStore()

  if (to.name === 'Login' && userStore.isLoggedIn) {
    return { name: 'Dashboard' }
  }

  if (to.meta.requiresAuth) {
    if (!userStore.isLoggedIn) {
      return { name: 'Login', query: { redirect: to.fullPath } }
    }
    const requiredPerm = to.meta.perm as string | undefined
    // 无权限不注册给用户看：直接回工作台，而不是渲染一个「403 页」告诉他这里有东西
    if (requiredPerm && !userStore.hasPerm(requiredPerm)) {
      return { name: 'Dashboard' }
    }
  }
  return true
})

router.afterEach((to) => {
  const title = (to.meta.title as string) || ''
  document.title = title ? `${title} · AI 数字化人才平台` : 'AI 数字化人才平台'
})

export default router
