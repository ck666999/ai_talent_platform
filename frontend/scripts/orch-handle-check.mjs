/**
 * 「去处理」端到端闭环验证（M7 编排待办）
 *
 * 链路：/todos 点「去处理」→ 跳 /orchestrate/tasks/{id} 且自动打开详情
 *        → 点「确认下发」→ 回 /todos 该待办消失、总数 -1
 */
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import puppeteer from 'puppeteer-core'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(__dirname, '..')
const OUT = path.join(ROOT, 'screenshots', 'orch-handle')
const SESSION = path.resolve(ROOT, '../backend/.session.json')
const BASE = process.env.BASE || 'http://localhost:5173'

const CHROME = [
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
].find((p) => fs.existsSync(p))
if (!CHROME) throw new Error('未找到 Chrome/Edge')

const session = JSON.parse(fs.readFileSync(SESSION, 'utf-8'))
fs.rmSync(OUT, { recursive: true, force: true })
fs.mkdirSync(OUT, { recursive: true })

const OK = []
const FAIL = []
const check = (n, c, d = '') => {
  ;(c ? OK : FAIL).push(n)
  console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  | ' + d : ''))
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

const browser = await puppeteer.launch({
  executablePath: CHROME,
  headless: 'new',
  args: ['--no-sandbox', '--disable-dev-shm-usage', '--lang=zh-CN'],
})
const page = await browser.newPage()
await page.setViewport({ width: 1440, height: 900 })
const errors = []
page.on('console', (m) => m.type() === 'error' && errors.push(m.text().slice(0, 160)))
page.on('pageerror', (e) => errors.push('pageerror: ' + String(e).slice(0, 160)))
await page.evaluateOnNewDocument((s) => {
  localStorage.setItem('token', s.token)
  localStorage.setItem('refreshToken', s.refreshToken || '')
  localStorage.setItem('userInfo', JSON.stringify(s.user))
}, session)

const apiTotal = () =>
  page.evaluate(async () => {
    const r = await fetch('/api/v1/todos?status=open&page=1&pageSize=5', {
      headers: { Authorization: 'Bearer ' + localStorage.getItem('token') },
    })
    const j = await r.json()
    return j.data.summary.total
  })

// ---- 1) 待办页：找到编排待确认行，点「去处理」 ----
await page.goto(BASE + '/todos', { waitUntil: 'networkidle2', timeout: 45000 })
await sleep(1500)
const before = await apiTotal()

const target = await page.evaluate(() => {
  const rows = [...document.querySelectorAll('.todo-list li.row')]
  const row = rows.find((r) => r.textContent.includes('编排结果待确认'))
  if (!row) return null
  const title = row.querySelector('.row-title, .title, .t-main')?.textContent?.trim() || row.textContent.slice(0, 40)
  const btn = [...row.querySelectorAll('button')].find((b) => b.textContent.trim() === '去处理')
  if (!btn) return null
  btn.click()
  return title
})
check('待办列表存在编排待确认且可点「去处理」', !!target, target || '未找到')
await sleep(1200)
await page.screenshot({ path: path.join(OUT, '1-todos-clicked.png') })

// ---- 2) 跳转落地：URL + 详情抽屉 ----
const url = page.url()
const matched = /\/orchestrate\/tasks\/\d+$/.test(url)
check('跳转到 /orchestrate/tasks/{id}', matched, url)

const drawer = await page.evaluate(() => {
  const d = document.querySelector('.el-drawer, .el-dialog')
  if (!d) return null
  const txt = d.textContent || ''
  return {
    open: getComputedStyle(d).display !== 'none',
    hasTaskNo: /OT\d{10,}/.test(txt) || txt.includes('ORCH-DEMO'),
    hasConfirmBtn: !![...d.querySelectorAll('button')].find((b) => b.textContent.includes('确认下发')),
  }
})
check('详情自动打开并含任务号', !!drawer && drawer.open && drawer.hasTaskNo, JSON.stringify(drawer))
check('详情内有「确认下发」按钮', !!drawer && drawer.hasConfirmBtn)
await page.screenshot({ path: path.join(OUT, '2-task-detail.png') })

// ---- 3) 确认下发 ----
await page.evaluate(() => {
  const d = document.querySelector('.el-drawer, .el-dialog')
  const b = [...d.querySelectorAll('button')].find((x) => x.textContent.includes('确认下发'))
  b && b.click()
})
await sleep(1200)
// 可能有二次确认框
await page.evaluate(() => {
  const box = document.querySelector('.el-message-box')
  if (!box) return
  const ok = [...box.querySelectorAll('button')].find((b) => /确定|确认/.test(b.textContent))
  ok && ok.click()
})
await sleep(1800)
const afterDetail = await page.evaluate(() => {
  const d = document.querySelector('.el-drawer, .el-dialog')
  return d ? (d.textContent || '').includes('已下发') || (d.textContent || '').includes('已完成') : false
})
check('确认后详情状态变为已下发/已完成', afterDetail)
await page.screenshot({ path: path.join(OUT, '3-confirmed.png') })

// ---- 4) 回待办验证闭环 ----
await page.goto(BASE + '/todos', { waitUntil: 'networkidle2', timeout: 45000 })
await sleep(1800)
const after = await apiTotal()
check('待办总数 -1（闭环）', after === before - 1, `${before} → ${after}`)

const leftOrch = await page.evaluate(() =>
  [...document.querySelectorAll('.todo-list li.row')].filter((r) =>
    r.textContent.includes('编排结果待确认')
  ).length
)
console.log('   剩余编排待确认行数:', leftOrch)
check('无 console error', errors.length === 0, errors.join(' ; ').slice(0, 200))
await page.screenshot({ path: path.join(OUT, '4-todos-after.png') })

await browser.close()
console.log('\n通过 %d 项，失败 %d 项', OK.length, FAIL.length)
if (FAIL.length) process.exit(1)
