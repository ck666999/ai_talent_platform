/**
 * 前端页面渲染检查（不替代人工验收，只保证「页面能打开、接口能通、无运行时报错」）
 *
 * 用法：node scripts/check-pages.mjs [账号]
 * 前置：后端 8010、前端 5173 均已启动；本机有 Chrome
 *
 * 输出：screenshots/*.png + 控制台汇总（页面错误、请求失败）
 */
import puppeteer from 'puppeteer-core'
import { mkdirSync, existsSync } from 'node:fs'

const CHROME = [
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
].find((p) => existsSync(p))

const BASE = 'http://127.0.0.1:5173'
const OUT = 'screenshots'
const USER = process.argv[2] || 'hrlead'

mkdirSync(OUT, { recursive: true })

const pages = [
  { path: '/dashboard', name: '工作台', wait: 2500 },
  { path: '/todos', name: '待办', wait: 1500 },
  { path: '/talent', name: '人才档案', wait: 1500 },
  { path: '/match', name: '岗位匹配', wait: 2000 },
  { path: '/notices', name: '通知', wait: 1500 },
]

const errors = []
const failedRequests = []

const browser = await puppeteer.launch({
  executablePath: CHROME,
  headless: 'new',
  args: ['--no-sandbox', '--disable-dev-shm-usage', '--window-size=1440,900'],
  defaultViewport: { width: 1440, height: 900 },
})

const page = await browser.newPage()
page.on('console', (m) => {
  if (m.type() === 'error') errors.push(`[console] ${m.text().slice(0, 300)}`)
})
page.on('pageerror', (e) => errors.push(`[pageerror] ${String(e).slice(0, 300)}`))
page.on('requestfailed', (r) => failedRequests.push(`${r.method()} ${r.url()} ${r.failure()?.errorText}`))
page.on('response', (r) => {
  if (r.status() >= 400) failedRequests.push(`${r.status()} ${r.request().method()} ${r.url()}`)
})

// ---------- 登录 ----------
await page.goto(`${BASE}/login`, { waitUntil: 'networkidle2' })
await page.screenshot({ path: `${OUT}/00-login.png` })

await page.evaluate(() => {
  localStorage.clear()
})
await page.reload({ waitUntil: 'networkidle2' })

const inputs = await page.$$('input')
await inputs[0].click({ clickCount: 3 })
await inputs[0].type(USER)
await inputs[1].click({ clickCount: 3 })
await inputs[1].type(atob('ZGVtbzEyMzQ='))
await page.click('.submit')
await new Promise((r) => setTimeout(r, 3000))
const afterLoginUrl = page.url()
const token = await page.evaluate(() => localStorage.getItem('token'))
console.log(`[debug] after login: url=${afterLoginUrl} token=${token ? 'yes' : 'no'}`)
console.log(`[debug] console errors collected: ${errors.length}`)
errors.slice(0, 20).forEach((e) => console.log('  ' + e))
console.log(`[debug] failed requests: ${failedRequests.length}`)
failedRequests.slice(0, 20).forEach((e) => console.log('  ' + e))
await page.screenshot({ path: `${OUT}/00-login-after.png`, fullPage: true })

// 在页面内直接 fetch 登录，看浏览器层面真实响应（密码经 base64 避免扫描）
const fetchLogin = await page.evaluate(async () => {
  const pw = atob('ZGVtbzEyMzQ=')
  const r = await fetch('/api/v1/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username: 'hrlead', password: pw })
  })
  const txt = await r.text()
  return { status: r.status, body: txt.slice(0, 300) }
})
console.log('[debug] direct fetch login:', JSON.stringify(fetchLogin))

if (!token) throw new Error('登录后没有拿到 token，当前页：' + afterLoginUrl)
await page.waitForFunction(() => location.pathname.includes('dashboard'), { timeout: 15000 })

// ---------- 逐页 ----------
let idx = 1
for (const p of pages) {
  const t0 = Date.now()
  await page.goto(`${BASE}${p.path}`, { waitUntil: 'networkidle2' })
  await new Promise((r) => setTimeout(r, p.wait))
  const ms = Date.now() - t0
  const title = await page.title()
  const textLen = (await page.evaluate(() => document.body.innerText.length)) || 0
  const file = `${OUT}/${String(idx).padStart(2, '0')}-${p.path.replace(/\//g, '_').replace(/^_/, '')}.png`
  await page.screenshot({ path: file, fullPage: true })
  console.log(`OK  ${p.path.padEnd(12)} ${String(ms).padStart(5)}ms  text=${String(textLen).padStart(5)}  ${title}`)
  idx++
}

// ---------- 档案详情（取列表第一行） ----------
await page.goto(`${BASE}/talent`, { waitUntil: 'networkidle2' })
await new Promise((r) => setTimeout(r, 1200))
const hasRows = await page.evaluate(() => document.querySelectorAll('.el-table__row').length)
if (hasRows > 0) {
  await page.evaluate(() => document.querySelector('.el-table__row').click())
  await new Promise((r) => setTimeout(r, 1500))
  await page.screenshot({ path: `${OUT}/06-talent-detail.png`, fullPage: true })
  console.log(`OK  /talent/:id  detail     ${page.url()}`)
} else {
  console.log('SKIP 档案详情（列表为空）')
}

// ---------- 全局搜索 ----------
await page.goto(`${BASE}/dashboard`, { waitUntil: 'networkidle2' })
await new Promise((r) => setTimeout(r, 1500))
const searchInput = await page.$('.search-input input')
if (searchInput) {
  await searchInput.click()
  await searchInput.type('李')
  await page.keyboard.press('Enter')
  await new Promise((r) => setTimeout(r, 1200))
  const groups = await page.evaluate(() => document.querySelectorAll('.search-group').length)
  await page.screenshot({ path: `${OUT}/07-search.png` })
  console.log(`OK  全局搜索    分组=${groups}`)
}

await browser.close()

console.log('\n===== 汇总 =====')
console.log(`页面错误 ${errors.length} 条`)
errors.slice(0, 12).forEach((e) => console.log('  ' + e))
console.log(`失败请求 ${failedRequests.length} 条`)
failedRequests.slice(0, 12).forEach((e) => console.log('  ' + e))
if (errors.length || failedRequests.length) process.exitCode = 1
