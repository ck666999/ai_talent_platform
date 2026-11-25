/**
 * M1 权限审批流 · UI 端到端验证
 *
 * 链路：/todos 「权限申请待审批」待办 → 点「去处理」跳 /approvals
 *       → 审批页看到李思 pending 申请 → 点「通过」→ 确认通过
 *       → 行状态变「已通过」→ 接口验证角色已授予 + 待办已关闭
 *
 * 前置：backend/.session.json 为 admin 会话（gen_session.py admin）；
 *      seed_m8_demo.sql 已插入李思的 pending 申请。
 * 收尾：由调用方负责（撤销授予的角色 + 重放 seed 恢复演示数据）。
 */
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import puppeteer from 'puppeteer-core'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(__dirname, '..')
const OUT = path.join(ROOT, 'screenshots', 'approvals-check')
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

// ---------- 1) 待办页出现 m1_perm 待办 ----------
await page.goto(BASE + '/todos', { waitUntil: 'networkidle2', timeout: 30000 })
await sleep(2000)
const todoRow = await page.evaluateHandle(() =>
  [...document.querySelectorAll('.todo-list li.row')].find((el) =>
    el.textContent.includes('权限申请待审批：李思'),
  ),
)
check('待办池出现「权限申请待审批：李思」', (await todoRow.asElement()) !== null)
await page.screenshot({ path: path.join(OUT, '1-todo.png') })

// ---------- 2) 点「去处理」跳审批页 ----------
const jumpBtn = await todoRow.asElement().$('button')
await jumpBtn.click()
await page.waitForFunction(() => location.pathname.includes('/approvals'), { timeout: 10000 })
check('「去处理」跳转 /approvals', page.url().includes('/approvals'), page.url())
await sleep(1500)

// ---------- 3) 审批页显示李思 pending 申请 ----------
const findRow = () =>
  page.evaluate(() => {
    const tr = [...document.querySelectorAll('.el-table__row')].find((el) =>
      el.textContent.includes('李思'),
    )
    return tr ? tr.textContent : null
  })
let rowText = await findRow()
check('审批页可见李思的待审批申请', rowText && rowText.includes('待审批'), (rowText || '').slice(0, 60))
await page.screenshot({ path: path.join(OUT, '2-approvals.png') })

// ---------- 4) 点「通过」→ 确认 ----------
const passBtn = await page.evaluateHandle(() => {
  const tr = [...document.querySelectorAll('.el-table__row')].find((el) => el.textContent.includes('李思'))
  return [...tr.querySelectorAll('button')].find((b) => b.textContent.includes('通过'))
})
await passBtn.asElement().click()
await sleep(800)
const confirmBtn = await page.evaluateHandle(() =>
  [...document.querySelectorAll('.el-dialog button')].find((b) => b.textContent.includes('确认通过')),
)
check('通过弹窗出现', (await confirmBtn.asElement()) !== null)
await page.screenshot({ path: path.join(OUT, '3-decide-dialog.png') })
await confirmBtn.asElement().click()
await page.waitForFunction(
  () => {
    const tr = [...document.querySelectorAll('.el-table__row')].find((el) => el.textContent.includes('李思'))
    return tr && tr.textContent.includes('已通过')
  },
  { timeout: 10000 },
).catch(() => {})
rowText = await findRow()
check('审批后行状态变「已通过」', rowText && rowText.includes('已通过'), (rowText || '').slice(0, 60))
await page.screenshot({ path: path.join(OUT, '4-approved.png') })

// ---------- 5) 待办自动关闭 ----------
await page.goto(BASE + '/todos', { waitUntil: 'networkidle2', timeout: 30000 })
await sleep(2000)
const stillThere = await page.evaluate(() =>
  [...document.querySelectorAll('.todo-list li.row')].some((el) =>
    el.textContent.includes('权限申请待审批：李思'),
  ),
)
check('审批后待办自动关闭', !stillThere)

// ---------- 6) 角色已授予（接口侧验证） ----------
const granted = await page.evaluate(async (tok) => {
  const r = await fetch('/api/v1/auth-applications?scope=all&status=approved', {
    headers: { Authorization: 'Bearer ' + tok },
  })
  const j = await r.json()
  const row = (j.data?.list || []).find((x) => x.applicantName === '李思')
  return row ? { status: row.status, approver: row.approverName, role: row.requestRoleName } : null
}, session.token)
check('接口确认 approved + 审批人', granted && granted.status === 'approved' && granted.approver === '系统管理员', JSON.stringify(granted))

check('无 JS 错误', errors.length === 0, errors.join('; ').slice(0, 150))

await browser.close()
console.log(`\n${OK.length} PASS / ${FAIL.length} FAIL`)
process.exit(FAIL.length ? 1 : 0)
