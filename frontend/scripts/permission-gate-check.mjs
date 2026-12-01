// 权限展示门控静态检查：验证 3 处页面按账号已有权限收敛展示
// 纯源码断言，不依赖运行中的前后端服务
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, resolve } from 'node:path'

const here = dirname(fileURLToPath(import.meta.url))
const src = (p) => readFileSync(resolve(here, '..', 'src', p), 'utf8')

const PASS = [], FAIL = []
const check = (n, ok, d) => (ok ? PASS : FAIL).push(`${ok ? 'PASS' : 'FAIL'} ${n}${d ? ' :: ' + d : ''}`)
const has = (s, needle) => s.includes(needle)

// ---------- 1. 岗位匹配页：match:compute ----------
const match = src('views/match/index.vue')
check('匹配页定义 canCompute', has(match, "hasPerm('match:compute')"))
check('匹配页注释标明接口权限来源', has(match, 'match.py:27/47/61'))
check('档位筛选按权限显示', has(match, '<div v-if="canCompute" class="row gap-8">'))
check('无权限空态分支存在', has(match, 'v-else-if="!canCompute"'))
check('无权限空态文案可读', has(match, '当前账号可查看岗位列表'))
check('loadMatches 无权限不请求', has(match, 'if (!current.value || !canCompute.value) return'))
check('recompute 无权限不请求', /if \(!current\.value \|\| !canCompute\.value\) return\r?\n\s*computing\.value = true/.test(match))
check('岗位列表未加 match 权限门槛（保留只读）', has(match, 'listPositions({ pageSize: 50, status: \'published\' })'))

// ---------- 2. 权限审批页：auth:apply vs auth:approve ----------
const approvals = src('views/approvals/index.vue')
check('审批页定义 canApply', has(approvals, "const canApply = computed(() => userStore.hasPerm('auth:apply'))"))
check('提交申请按钮改用 canApply', has(approvals, '<el-button v-if="canApply" type="primary" plain @click="openApply">提交权限申请</el-button>'))
check('提交申请按钮不再误用 canApprove', !has(approvals, 'v-if="canApprove" type="primary" plain @click="openApply"'))
check('审批仍由 auth:approve 控制', has(approvals, "const canApprove = computed(() => userStore.hasPerm('auth:approve'))"))
check('待审批 tab 仍按审批权限显示', has(approvals, 'value="all" v-if="canApprove"'))

// ---------- 3. 人才档案空态：talent:import ----------
const talent = src('views/talent/list.vue')
check('导入按钮仍按 talent:import 显示', has(talent, "v-if=\"userStore.hasPerm('talent:import')\""))
check('空态导入提示按权限显示', has(talent, 'v-if="userStore.hasPerm(\'talent:import\')" class="t-xs"'))
check('无导入权限给出授权范围说明', has(talent, '当前账号仅可查看授权范围内的档案'))

// ---------- 4. 岗位匹配页：方案 B 排版（仅展示层） ----------
check('岗位改为顶部横向 Chip 条', has(match, 'class="job-strip"') && has(match, 'class="job-chip"'))
check('Chip 仍调用原有 selectPosition', has(match, '@click="selectPosition(p)"'))
check('结果卡片全宽（移除左右双栏容器）', !has(match, 'class="cols"'))
check('页头副标题改为上方选岗', has(match, '顶部选择岗位，下方查看候选人匹配结果'))
check('空态文案改为上方选岗', has(match, '从上方选择岗位查看匹配结果'))
check('匹配度列由档位映射，不造总分', has(match, 'label="匹配度"') && has(match, 'bandPercent(row.gradeBand)'))
check('列表未新增 totalScore 字段引用', !has(match, 'row.totalScore'))

console.log(PASS.join('\n'))
if (FAIL.length) { console.log(FAIL.join('\n')); process.exit(1) }
console.log(`\n${PASS.length}/${PASS.length + FAIL.length} PASS`)
