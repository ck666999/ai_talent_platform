/**
 * 视觉规则落地探针：不截图，直接读计算样式，确认令牌与组件样式真的生效。
 * 避免「改了 CSS 但没被应用」这类静默失败。
 */
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import puppeteer from 'puppeteer-core'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(__dirname, '..')
const SESSION = path.resolve(ROOT, '../backend/.session.json')
const BASE = 'http://127.0.0.1:5173'

const CHROME = [
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
].find((p) => fs.existsSync(p))

const session = JSON.parse(fs.readFileSync(SESSION, 'utf-8'))
const browser = await puppeteer.launch({
  executablePath: CHROME,
  headless: 'new',
  args: ['--no-sandbox', '--lang=zh-CN'],
})
const page = await browser.newPage()
await page.setViewport({ width: 1440, height: 900 })
await page.evaluateOnNewDocument((s) => {
  localStorage.setItem('token', s.token)
  localStorage.setItem('refreshToken', s.refreshToken || '')
  localStorage.setItem('userInfo', JSON.stringify(s.user))
}, session)

const checks = []
const push = (name, ok, detail) => checks.push({ name, ok, detail })

await page.goto(BASE + '/training', { waitUntil: 'networkidle2' })
await new Promise((r) => setTimeout(r, 1200))

const t = await page.evaluate(() => {
  const g = (sel, prop) => {
    const el = document.querySelector(sel)
    if (!el) return null
    return getComputedStyle(el)[prop]
  }
  return {
    statValueSize: g('.stat-tile-value', 'fontSize'),
    statValueWeight: g('.stat-tile-value', 'fontWeight'),
    statGridCols: g('.stat-grid', 'gridTemplateColumns'),
    thFontSize: g('.el-table th.el-table__cell', 'fontSize'),
    thBg: g('.el-table th.el-table__cell', 'backgroundColor'),
    thLetterSpacing: g('.el-table th .cell', 'letterSpacing'),
    tdPadding: g('.el-table td.el-table__cell', 'paddingTop'),
    pageTitleSpacing: g('.page-title', 'letterSpacing'),
    tagRadius: g('.el-tag', 'borderRadius'),
  }
})

push('统计数值 28px', t.statValueSize === '28px', t.statValueSize)
push('统计数值 600 字重', t.statValueWeight === '600', t.statValueWeight)
push('统计卡 4 列网格', (t.statGridCols || '').split(' ').length === 4, t.statGridCols)
push('表头字号 13px', t.thFontSize === '13px', t.thFontSize)
push('表头底色 #fafbfc', t.thBg === 'rgb(250, 251, 252)', t.thBg)
push('表头字距 0.02em', t.thLetterSpacing === '0.26px', t.thLetterSpacing)
push('表格行内边距 10px', t.tdPadding === '10px', t.tdPadding)
push('页标题字距收紧', t.pageTitleSpacing === '-0.2px', t.pageTitleSpacing)
push('Tag 圆角 6px', t.tagRadius === '6px', t.tagRadius)

// 卡片标题竖线要在有 card-head 的页面验证（培训页没有 card-head）
await page.goto(BASE + '/bi/reports', { waitUntil: 'networkidle2' })
await new Promise((r) => setTimeout(r, 900))
const ct = await page.evaluate(() => {
  const el = document.querySelector('.card-title')
  if (!el) return { width: null, bg: null, display: null }
  const b = getComputedStyle(el, '::before')
  return { width: b.width, bg: b.backgroundColor, display: b.display }
})
push('卡片标题主色竖线 3px', ct.width === '3px', ct.width)
push('竖线为主色', ct.bg === 'rgb(37, 99, 235)', ct.bg)

// 移动端：统计卡应变 2 列，数值保持 20px
await page.goto(BASE + '/training', { waitUntil: 'networkidle2' })
await page.setViewport({ width: 390, height: 844 })
await new Promise((r) => setTimeout(r, 800))
const m = await page.evaluate(() => {
  const el = document.querySelector('.stat-grid')
  return {
    cols: el ? getComputedStyle(el).gridTemplateColumns.split(' ').length : -1,
    valueSize: document.querySelector('.stat-tile-value')
      ? getComputedStyle(document.querySelector('.stat-tile-value')).fontSize
      : null,
  }
})
push('移动端统计卡 2 列', m.cols === 2, String(m.cols))
push('移动端数值降为 20px', m.valueSize === '20px', m.valueSize)

await browser.close()

let fail = 0
for (const c of checks) {
  if (!c.ok) fail++
  console.log(`${c.ok ? 'PASS' : 'FAIL'}  ${c.name}  -> ${c.detail}`)
}
console.log(`\n汇总：PASS ${checks.length - fail} / FAIL ${fail}`)
process.exit(fail ? 1 : 0)
