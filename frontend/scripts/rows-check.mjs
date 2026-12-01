/**
 * 验证：刷新 /todos 后列表条数与角标一致（排查截图 9 vs 7 现象）
 */
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import puppeteer from 'puppeteer-core'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(__dirname, '..')
const SESSION = path.resolve(ROOT, '../backend/.session.json')
const BASE = 'http://localhost:5173'

const CHROME = [
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
].find((p) => fs.existsSync(p))
if (!CHROME) throw new Error('未找到 Chrome/Edge')

const session = JSON.parse(fs.readFileSync(SESSION, 'utf-8'))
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
page.on('pageerror', (e) => errors.push('pageerror: ' + String(e).slice(0, 160)))
await page.evaluateOnNewDocument((s) => {
  localStorage.setItem('token', s.token)
  localStorage.setItem('refreshToken', s.refreshToken || '')
  localStorage.setItem('userInfo', JSON.stringify(s.user))
}, session)
await page.goto(BASE + '/todos', { waitUntil: 'networkidle2', timeout: 30000 })
await sleep(2500)

const badge = await page.$$eval('aside .el-badge__content, [class*=badge] .el-badge__content', els =>
  els.map(e => e.textContent.trim()).filter(t => /^\d+$/.test(t)))
const rows = await page.$$eval('.todo-list li.row', els =>
  els.map(e => e.querySelector('.title, .t-strong, strong')?.textContent?.trim()?.slice(0, 44) || e.textContent.trim().slice(0, 44)))
const summaryText = await page.$eval('.summary, [class*=summary]', el => el.textContent.trim().slice(0, 80)).catch(() => 'N/A')

console.log('badge 角标:', JSON.stringify(badge))
console.log('summary:', summaryText)
console.log('列表行数:', rows.length)
rows.forEach((t, i) => console.log(`  ${i + 1}. ${t}`))
check('列表条数 = 9（与接口 total 一致）', rows.length === 9, `实际 ${rows.length}`)
check('包含 2 条岗位语义编排待办', rows.some(t => t.includes('销售总监')) && rows.some(t => t.includes('后端技术专家')))
check('无 JS 错误', errors.length === 0, errors.join('; ').slice(0, 120))

await page.screenshot({ path: path.join(ROOT, 'screenshots', 'rows-check.png'), fullPage: true })
await browser.close()
console.log(`\n${OK.length} PASS / ${FAIL.length} FAIL`)
process.exit(FAIL.length ? 1 : 0)
