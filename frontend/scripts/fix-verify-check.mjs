/**
 * 修复验证：BI 会话历史去重 + 待办列表 60s 自动刷新
 *
 * 1) /bi 连续 3 次问同一指标 → 「本次会话」只保留 1 条（最新置顶）；换指标后 2 条且新问题在顶部
 * 2) /todos 挂载后 60s 轮询生效 → 67 秒内 /api/v1/todos 请求 ≥ 2 次；列表行数 = summary.total
 */
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import puppeteer from 'puppeteer-core'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(__dirname, '..')
const OUT = path.join(ROOT, 'screenshots', 'fix-verify')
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

// ---------- 1) BI 会话去重 ----------
await page.goto(BASE + '/bi', { waitUntil: 'networkidle2', timeout: 45000 })
await sleep(1200)

const clickMetric = (name) =>
  page.evaluate((n) => {
    const el = [...document.querySelectorAll('.metric-item .metric-name')].find(
      (x) => x.textContent.trim() === n
    )
    if (!el) return false
    el.closest('.metric-item').click()
    return true
  }, name)

const clickAsk = async () => {
  await page.evaluate(() => {
    const b = [...document.querySelectorAll('button')].find((x) => x.textContent.trim() === '提问')
    b && b.click()
  })
  await sleep(1500)
}

const historyItems = () =>
  page.evaluate(() =>
    [...document.querySelectorAll('.history-item .history-q')].map((x) => x.textContent.trim())
  )

const metricOk = await clickMetric('离职人数')
check('指标清单可点到「离职人数」', metricOk)

await clickAsk()
await clickAsk()
await clickAsk()
let items = await historyItems()
check(
  '同一问题连续 3 次，会话历史仅 1 条（去重生效）',
  items.length === 1 && items[0] === '离职人数',
  JSON.stringify(items)
)
await page.screenshot({ path: path.join(OUT, '1-bi-dedup.png') })

await clickMetric('入职人数')
await clickAsk()
items = await historyItems()
check(
  '换问「入职人数」后历史 2 条且最新在顶部',
  items.length === 2 && items[0] === '入职人数' && items[1] === '离职人数',
  JSON.stringify(items)
)
await page.screenshot({ path: path.join(OUT, '2-bi-two-items.png') })

// ---------- 2) 待办列表轮询 ----------
let todoReqs = 0
page.on('request', (r) => {
  if (r.url().includes('/api/v1/todos')) todoReqs++
})
await page.goto(BASE + '/todos', { waitUntil: 'networkidle2', timeout: 45000 })
await sleep(1500)
const firstBatch = todoReqs
const state1 = await page.evaluate(() => ({
  rows: document.querySelectorAll('.todo-list li.row').length,
  badge: document.querySelector('.menu-badge .el-badge__content')?.textContent?.trim() || '',
  totalText: [...document.querySelectorAll('.group-name')].map((x) => x.textContent.trim()),
}))
check('待办页挂载即取数', firstBatch >= 1, `请求 ${firstBatch} 次`)
await page.screenshot({ path: path.join(OUT, '3-todos-initial.png') })

console.log('等待 65 秒验证轮询...')
await sleep(65000)
check(
  '60 秒轮询生效（67s 内 todos 请求 ≥2 次）',
  todoReqs >= firstBatch + 1,
  `挂载 ${firstBatch} 次 → 累计 ${todoReqs} 次`
)

// 列表行数与接口 total 一致
const apiState = await page.evaluate(async () => {
  const token = localStorage.getItem('token')
  const r = await fetch('/api/v1/todos?status=open&page=1&pageSize=20', {
    headers: { Authorization: 'Bearer ' + token },
  })
  const j = await r.json()
  return { total: j.data.total, len: j.data.list.length }
})
const domRows = await page.evaluate(() => document.querySelectorAll('.todo-list li.row').length)
check(
  '列表行数与接口 total 一致（无快照陈旧）',
  domRows === apiState.len && apiState.total === apiState.len,
  `DOM ${domRows} 行 / 接口 total=${apiState.total} len=${apiState.len}`
)
check('页面无 console error', errors.length === 0, errors.join(' ; ').slice(0, 200))
await page.screenshot({ path: path.join(OUT, '4-todos-after-poll.png') })

await browser.close()
console.log('\n通过 %d 项，失败 %d 项', OK.length, FAIL.length)
if (FAIL.length) process.exit(1)
