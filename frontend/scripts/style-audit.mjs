/**
 * 样式落地核查：读浏览器「计算样式」而不是看截图，确认视觉改动真的应用到了页面。
 *
 * 背景：多个页面在 <style scoped> 里重复定义 .page-title 等全局类，
 * 带 [data-v-xxx] 的局部规则权重更高，会把全局设计令牌盖掉；
 * 工作台又大量使用自定义类（.chip-chip / .section-title / .flag / .todo-item），
 * 于是出现「全局改了、正在看的页面却没变」。此脚本按选择器逐项断言，直接暴露这类问题。
 *
 * 后端不可用时用请求拦截喂 mock 数据，保证数据驱动组件（统计卡、待办行）真实渲染。
 * 用法：BASE=http://127.0.0.1:5188 node scripts/style-audit.mjs
 */
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import puppeteer from 'puppeteer-core'

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const SESSION = path.resolve(ROOT, '../backend/.session.json')
const BASE = process.env.BASE || 'http://127.0.0.1:5188'

const CHROME = [
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
].find((p) => fs.existsSync(p))

const session = JSON.parse(fs.readFileSync(SESSION, 'utf-8'))
const browser = await puppeteer.launch({
  executablePath: CHROME,
  headless: 'new',
  args: ['--no-sandbox', '--disable-dev-shm-usage', '--lang=zh-CN'],
})
const page = await browser.newPage()

await page.evaluateOnNewDocument((s) => {
  localStorage.setItem('token', s.token)
  localStorage.setItem('refreshToken', s.refreshToken || '')
  localStorage.setItem('userInfo', JSON.stringify(s.user))
}, session)

// ---- mock 数据：顶层同时带业务字段与 {code,message,data}，兼容任意一层的响应解包 ----
const card = {
  key: 'headcount', title: '在职人数', unit: '人', size: 'sm', dataUrl: '',
  data: { value: 9 }, cached: false, degraded: false, generatedAt: '2026-11-20T20:00:00',
  emptyState: { text: '暂无数据', action: { text: '去查看', url: '/talent' } },
}
const homeData = {
  role: 'admin', roleName: '系统管理员', unreadNotices: 7,
  generatedAt: '2026-11-20T20:00:00',
  todoSummary: { overdue: 2, today: 0, thisWeek: 3, later: 2, total: 7 },
  sections: [
    { section: 'todo', title: '待办' },
    { section: 'data', title: '数据', cards: [card] },
    { section: 'quick', title: '快捷入口', cards: [
      { key: 'q1', title: '人才档案', url: '/talent' },
      { key: 'q2', title: '岗位匹配', url: '/match' },
    ] },
  ],
}
const HOME = { code: 0, message: 'ok', ...homeData, data: homeData }

const cardData = {
  key: card.key, title: card.title, unit: card.unit,
  data: { value: 9 }, cached: false, degraded: false, generatedAt: homeData.generatedAt,
}
const CARD = { code: 0, message: 'ok', ...cardData, data: cardData }

const todo = (id, bucket, title, extra = {}) => ({
  id, bucket, title, urgency: 0, sourceName: '智能编排', bizLabel: '编排任务失败',
  overdueHours: 0, dueAt: null, inlineAction: null, jumpUrl: '/todos', ...extra,
})
const todoData = {
  total: 4, notConnected: [],
  list: [
    todo('1', 'overdue', '编排任务失败：周九（节点 load_position）', { urgency: 1, overdueHours: 250 }),
    todo('2', 'overdue', '测评复核：孙八（待复核测试）主观题待复核', { overdueHours: 12 }),
    todo('3', 'thisWeek', '档案待补录：陈七（缺 L2 字段，完整度 65%）'),
    todo('4', 'thisWeek', '字段待确认：钱多多（1 个低置信字段）', { inlineAction: 'confirm_fields' }),
  ],
}
const TODOS = { code: 0, message: 'ok', ...todoData, data: todoData }

await page.setRequestInterception(true)
page.on('request', (req) => {
  const u = req.url()
  let body = null
  if (u.includes('/api/v1/workbench/home')) body = u.includes('card=') ? CARD : HOME
  else if (u.includes('/api/v1/todos')) body = TODOS
  // 其余接口一律放行到真实后端（后端停机时页面显示空态，但样式仍可核验）
  if (body) {
    req.respond({ status: 200, contentType: 'application/json; charset=utf-8', body: JSON.stringify(body) })
  } else {
    req.continue()
  }
})

const results = []
const check = (name, ok, actual) => results.push({ name, ok: !!ok, actual })

async function goto(url) {
  await page.goto(BASE + url, { waitUntil: 'networkidle2' })
  await new Promise((r) => setTimeout(r, 900))
}

// ================= 桌面视口 · 工作台 =================
await page.setViewport({ width: 1440, height: 900 })
await goto('/dashboard')

const d = await page.evaluate(() => {
  const cs = (sel, prop) => {
    const el = document.querySelector(sel)
    return el ? getComputedStyle(el)[prop] : null
  }
  const pb = (sel, prop) => {
    const el = document.querySelector(sel)
    return el ? getComputedStyle(el, '::before')[prop] : null
  }
  return {
    titleSize: cs('.page-title', 'fontSize'),
    titleWeight: cs('.page-title', 'fontWeight'),
    titleSpacing: cs('.page-title', 'letterSpacing'),
    titleBarW: pb('.page-title', 'width'),
    titleBarBg: pb('.page-title', 'backgroundColor'),
    subColor: cs('.page-sub', 'color'),
    chipNumSize: cs('.chip-chip b', 'fontSize'),
    chipNumWeight: cs('.chip-chip b', 'fontWeight'),
    chipRadius: cs('.chip-chip', 'borderRadius'),
    chipShadow: cs('.chip-chip', 'boxShadow'),
    chipBarW: pb('.chip-chip', 'width'),
    sectionSize: cs('.section-title', 'fontSize'),
    sectionBarW: pb('.section-title', 'width'),
    sectionBarBg: pb('.section-title', 'backgroundColor'),
    todoPad: cs('.todo-item', 'paddingTop'),
    todoTitleSize: cs('.todo-title', 'fontSize'),
    flagRadius: cs('.flag', 'borderRadius'),
    flagSize: cs('.flag', 'fontSize'),
    cardOverflow: cs('.section .card', 'overflow'),
    btnRadius: cs('.todo-actions .el-button', 'borderRadius'),
    countChips: document.querySelectorAll('.chip-chip').length,
    countTodos: document.querySelectorAll('.todo-item').length,
    overflowX: document.documentElement.scrollWidth - window.innerWidth,
  }
})

const primary = 'rgb(37, 99, 235)'
check('mock 生效：4 张统计卡已渲染', d.countChips === 4, d.countChips)
check('mock 生效：4 条待办已渲染', d.countTodos >= 4, d.countTodos)
check('页标题字号 26px（原 20px）', d.titleSize === '26px', d.titleSize)
check('页标题字重 700（原 600）', d.titleWeight === '700', d.titleWeight)
check('页标题字距收紧', parseFloat(d.titleSpacing) < 0, d.titleSpacing)
check('页标题主色竖线 4px', d.titleBarW === '4px', d.titleBarW)
check('页标题竖线为品牌主色', d.titleBarBg === primary, d.titleBarBg)
check('副标题颜色加深为 #374151', d.subColor === 'rgb(55, 65, 81)', d.subColor)
check('统计数字 24px（原继承 12px）', d.chipNumSize === '24px', d.chipNumSize)
check('统计数字字重 700', d.chipNumWeight === '700', d.chipNumWeight)
check('统计卡圆角 12px（原 8px）', d.chipRadius === '12px', d.chipRadius)
check('统计卡有阴影（原无）', d.chipShadow && d.chipShadow !== 'none', d.chipShadow)
check('统计卡主色竖条 3px', d.chipBarW === '3px', d.chipBarW)
check('分区标题字号 16px（原 14px）', d.sectionSize === '16px', d.sectionSize)
check('分区标题竖线 3px', d.sectionBarW === '3px', d.sectionBarW)
check('分区标题竖线为主色', d.sectionBarBg === primary, d.sectionBarBg)
check('待办行上内边距 16px（原 12px）', d.todoPad === '16px', d.todoPad)
check('待办标题字号 16px（原 14px）', d.todoTitleSize === '16px', d.todoTitleSize)
check('标签圆角 6px（原 4px）', d.flagRadius === '6px', d.flagRadius)
check('标签字号 12px（原 11px）', d.flagSize === '12px', d.flagSize)
check('卡片 overflow hidden（圆角裁切）', d.cardOverflow === 'hidden', d.cardOverflow)
check('按钮圆角 6px', d.btnRadius === '6px', d.btnRadius)
check('桌面无横向溢出', d.overflowX <= 0, d.overflowX + 'px')

const SHOT = path.join(ROOT, 'screenshots', 'ui')
fs.mkdirSync(SHOT, { recursive: true })
await page.screenshot({ path: path.join(SHOT, 'dashboard-after-desktop.png'), fullPage: true })

// ================= 移动端视口 · 工作台 =================
await page.setViewport({ width: 390, height: 844 })
await new Promise((r) => setTimeout(r, 500))
const m = await page.evaluate(() => {
  const chip = document.querySelector('.chip-chip')
  const num = document.querySelector('.chip-chip b')
  const title = document.querySelector('.page-title')
  return {
    chipDir: chip ? getComputedStyle(chip).flexDirection : null,
    numSize: num ? getComputedStyle(num).fontSize : null,
    titleSize: title ? getComputedStyle(title).fontSize : null,
    overflowX: document.documentElement.scrollWidth - window.innerWidth,
  }
})
check('移动端统计卡改纵向排布', m.chipDir === 'column', m.chipDir)
check('移动端统计数字 20px', m.numSize === '20px', m.numSize)
check('移动端页标题收敛到 22px', m.titleSize === '22px', m.titleSize)
check('移动端无横向溢出', m.overflowX <= 0, m.overflowX + 'px')
await page.screenshot({ path: path.join(SHOT, 'dashboard-after-mobile.png'), fullPage: true })

// ================= 其他页面：全局令牌不再被 scoped 覆盖 =================
await page.setViewport({ width: 1440, height: 900 })
let t = null
let picked = ''
for (const u of ['/bi', '/talent', '/notices', '/match', '/todos']) {
  await goto(u)
  t = await page.evaluate(() => {
    const el = document.querySelector('.page-title')
    return {
      href: location.href,
      weight: el ? getComputedStyle(el).fontWeight : null,
      spacing: el ? getComputedStyle(el).letterSpacing : null,
    }
  })
  if (t.weight) {
    picked = u
    break
  }
}
console.log(`（全局页头规则核验页：${picked || '未找到'}）`)
check('其他页页标题字重被全局统一为 700', t && t.weight === '700', t && t.weight)
check('其他页页标题字距令牌已落地', t && t.spacing && parseFloat(t.spacing) < 0, t && t.spacing)

// ================= 待复核列表：页头全站统一 + 表格 fixed 列遮挡 =================
// 用 1080px 窗口复现用户截图，fixed="right" 的白色浮块在这个宽度最明显
await page.setViewport({ width: 1080, height: 800 })
await goto('/exam/reviews')
const rv = await page.evaluate(() => {
  const cs = (sel, prop) => {
    const el = document.querySelector(sel)
    return el ? getComputedStyle(el)[prop] : null
  }
  const pb = (sel, prop) => {
    const el = document.querySelector(sel)
    return el ? getComputedStyle(el, '::before')[prop] : null
  }
  const ths = document.querySelectorAll('.el-table th.el-table__cell')
  const scroll = document.querySelector('.table-scroll')
  const opTh = [...ths].find((x) => x.innerText.includes('操作'))
  return {
    titleSize: cs('.page-title', 'fontSize'),
    titleWeight: cs('.page-title', 'fontWeight'),
    barW: pb('.page-title', 'width'),
    barBg: pb('.page-title', 'backgroundColor'),
    subColor: cs('.page-head .t-tertiary', 'color'),
    colCount: ths.length,
    lastCol: ths.length ? ths[ths.length - 1].innerText.trim() : null,
    fixedRight: document.querySelectorAll('[class*="fixed-right"]').length,
    cardOverflow: cs('.list-card', 'overflow'),
    tableScrollX: scroll ? scroll.scrollWidth - scroll.clientWidth : null,
    opVisible: opTh ? opTh.getBoundingClientRect().right <= window.innerWidth : false,
    overflowX: document.documentElement.scrollWidth - window.innerWidth,
  }
})
check('待复核页标题 26px（与全站统一）', rv.titleSize === '26px', rv.titleSize)
check('待复核页标题字重 700', rv.titleWeight === '700', rv.titleWeight)
check('待复核页标题主色竖线 4px', rv.barW === '4px', rv.barW)
check('待复核页竖线为品牌主色', rv.barBg === primary, rv.barBg)
check('待复核页副标题颜色加深', rv.subColor === 'rgb(55, 65, 81)', rv.subColor)
check('表格 9 列全部保留', rv.colCount === 9, rv.colCount)
check('最后一列为「操作」', rv.lastCol && rv.lastCol.includes('操作'), rv.lastCol)
check('已移除 fixed 右列（白色遮挡块消失）', rv.fixedRight === 0, rv.fixedRight)
check('卡片 overflow hidden', rv.cardOverflow === 'hidden', rv.cardOverflow)
check('1080 窄窗口页面无横向溢出', rv.overflowX <= 0, rv.overflowX + 'px')
check('1080 窗口表格无需横向滚动', rv.tableScrollX !== null && rv.tableScrollX <= 0, rv.tableScrollX + 'px')
check('「操作」列在视口内完整可见', rv.opVisible === true, rv.opVisible)
await page.screenshot({ path: path.join(SHOT, 'reviews-after.png'), fullPage: true })

// ================= 全站页头巡检：统一 + 不被撑破 =================
const PAGES = [
  '/dashboard', '/todos', '/talent', '/match', '/kb/docs', '/bi',
  '/bi/reports', '/training', '/system/users', '/exam/reviews',
]
await page.setViewport({ width: 1440, height: 900 })
const bad = []
for (const u of PAGES) {
  await goto(u)
  const r = await page.evaluate(() => {
    const el = document.querySelector('.page-title')
    const b = el ? getComputedStyle(el, '::before') : null
    return {
      size: el ? getComputedStyle(el).fontSize : null,
      bar: b ? b.width : null,
      overflowX: document.documentElement.scrollWidth - window.innerWidth,
    }
  })
  if (r.size !== '26px' || r.bar !== '4px' || r.overflowX > 0) bad.push({ u, ...r })
}
check('全站 10 页页头统一 26px + 竖线且无溢出', bad.length === 0, JSON.stringify(bad))

await browser.close()

// ================= 输出 =================
let pass = 0
for (const r of results) {
  console.log(`${r.ok ? 'PASS' : 'FAIL'}  ${r.name}${r.ok ? '' : `  → 实际: ${r.actual}`}`)
  if (r.ok) pass++
}
console.log(`\n${pass} / ${results.length} 项通过`)
process.exit(pass === results.length ? 0 : 1)
