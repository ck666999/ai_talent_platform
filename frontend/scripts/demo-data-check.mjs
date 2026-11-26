/**
 * 演示数据端到端验证：确认各列表页真实渲染出 demo_ 数据、工作台与图表正常、无 JS 错误。
 * 运行：在 frontend/ 目录执行 `node scripts/demo-data-check.mjs`
 */
import puppeteer from 'puppeteer-core'
import { readFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const sess = JSON.parse(readFileSync('../backend/.session.json', 'utf-8'))
const token = sess.token || sess.access_token
const user = sess.user || {}
const BASE = 'http://localhost:5173'

let pass = 0
let fail = 0
const check = (name, ok, detail = '') => {
  if (ok) { pass++; console.log(`  PASS  ${name}${detail ? ' | ' + detail : ''}`) }
  else { fail++; console.log(`  FAIL  ${name}${detail ? ' | ' + detail : ''}`) }
}

const browser = await puppeteer.launch({
  executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless: 'new',
  args: ['--no-sandbox'],
})
const page = await browser.newPage()
await page.setViewport({ width: 1440, height: 900 })
const pageErrors = []
const badResponses = []
page.on('pageerror', (e) => pageErrors.push(String(e)))
page.on('response', (r) => {
  if (r.status() >= 400 && r.url().includes('/api/')) badResponses.push(`${r.status()} ${r.url()}`)
})

await page.goto(`${BASE}/login`, { waitUntil: 'networkidle2' })
await page.evaluate((t, u) => {
  localStorage.setItem('token', t)
  localStorage.setItem('userInfo', JSON.stringify(u))
}, token, user)

const pages = [
  { path: '/dashboard', name: '工作台', needDemo: false, minRows: 0 },
  { path: '/talent', name: '人才档案', needDemo: true, minRows: 5 },
  { path: '/match', name: '岗位匹配', needDemo: true, minRows: 0 },
  { path: '/exam/tasks', name: '测评任务', needDemo: true, minRows: 5 },
  { path: '/exam/papers', name: '试卷', needDemo: true, minRows: 1 },
  { path: '/kb/docs', name: '知识库', needDemo: true, minRows: 5 },
  { path: '/training', name: '培训记录', needDemo: true, minRows: 5 },
  { path: '/todos', name: '待办中心', needDemo: true, minRows: 5 },
  { path: '/notices', name: '通知中心', needDemo: true, minRows: 5 },
  { path: '/bi', name: 'BI 分析', needDemo: false, minRows: 0 },
  { path: '/exam/questions', name: '题库', needDemo: false, minRows: 5 },
]

console.log('=== 页面渲染验证 ===')
for (const p of pages) {
  pageErrors.length = 0
  badResponses.length = 0
  await page.goto(`${BASE}${p.path}`, { waitUntil: 'networkidle2' })
  await page.waitForFunction(() => (document.body.innerText || '').trim().length > 150, { timeout: 15000 })
  const r = await page.evaluate(() => ({
    url: location.pathname,
    notfound: !!document.querySelector('.notfound'),
    text: (document.body.innerText || '').replace(/\s+/g, ' '),
    rows: document.querySelectorAll(
      '.el-table__body-wrapper .el-table__row, .todo-list > *, .notice-item'
    ).length,
    hasChart: !!document.querySelector('canvas, .echarts, [class*=chart]'),
  }))
  const hasDemo = r.text.includes('demo_')
  const ok = !r.notfound && r.url === p.path && pageErrors.length === 0
    && (p.needDemo ? hasDemo : true) && r.rows >= p.minRows
  check(`${p.name} ${p.path}`, ok,
    `notfound=${r.notfound} rows=${r.rows} demo=${hasDemo} chart=${r.hasChart} jsErr=${pageErrors.length} badApi=${badResponses.length}`)
  if (badResponses.length) console.log('       badApi:', badResponses.slice(0, 3).join(' | '))
}

// 工作台数据卡：确认有数值而非全空
console.log('=== 工作台数据卡 ===')
pageErrors.length = 0
await page.goto(`${BASE}/dashboard`, { waitUntil: 'networkidle2' })
await page.waitForFunction(() => (document.body.innerText || '').trim().length > 150, { timeout: 15000 })
const wb = await page.evaluate(() => ({
  quick: document.querySelectorAll('.quick .quick-item').length,
  tiles: document.querySelectorAll('.stat-tile, .data-card').length,
  text: (document.body.innerText || '').replace(/\s+/g, ' '),
  notfound: !!document.querySelector('.notfound'),
}))
check('工作台快捷入口 4 个且非 404', wb.quick === 4 && !wb.notfound, `quick=${wb.quick}`)
check('工作台数据卡有内容', wb.tiles > 0 && /\d/.test(wb.text), `tiles=${wb.tiles}`)

// 缺口图表接口（真实浏览器发起）
const gaps = await page.evaluate(async (t) => {
  const out = {}
  for (const v of ['org', 'team']) {
    const r = await fetch(`/api/v1/gaps?view=${v}`, { headers: { Authorization: 'Bearer ' + t } })
    out[v] = { status: r.status, code: (await r.json()).code }
  }
  return out
}, token)
check('缺口图表 /gaps?view=org|team 均 200', gaps.org.status === 200 && gaps.org.code === 0 && gaps.team.status === 200 && gaps.team.code === 0,
  JSON.stringify(gaps))

// 匹配列表接口（demo 岗位，验证之前修复的 500 不再出现）
const match = await page.evaluate(async (t) => {
  const r = await fetch('/api/v1/positions?page=1&page_size=50', { headers: { Authorization: 'Bearer ' + t } })
  const j = await r.json()
  const demo = (j.data?.list || []).filter((x) => String(x.name || '').startsWith('demo_'))
  const out = []
  for (const p of demo.slice(0, 3)) {
    const m = await fetch(`/api/v1/match/${p.id}/list`, { headers: { Authorization: 'Bearer ' + t } })
    out.push({ id: p.id, status: m.status })
  }
  return { count: demo.length, out }
}, token)
check('demo 岗位 6 个且匹配列表全 200', match.count === 6 && match.out.every((x) => x.status === 200),
  JSON.stringify(match))

check('全程无 JS 运行时错误', pageErrors.length === 0, `errors=${pageErrors.length}`)

// 截图（临时目录，不入库）
const shot = join(tmpdir(), 'demo-data-dashboard.png')
await page.screenshot({ path: shot, fullPage: false })
console.log('SCREENSHOT', shot)
const shot2 = join(tmpdir(), 'demo-data-talent.png')
await page.goto(`${BASE}/talent`, { waitUntil: 'networkidle2' })
await page.waitForFunction(() => (document.body.innerText || '').includes('demo_'), { timeout: 15000 })
await page.screenshot({ path: shot2, fullPage: false })
console.log('SCREENSHOT', shot2)

await browser.close()
console.log(`\nRESULT: ${pass} PASS / ${fail} FAIL`)
process.exit(fail ? 1 : 0)
