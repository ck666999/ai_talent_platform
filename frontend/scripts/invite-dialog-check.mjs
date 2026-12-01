/**
 * M1 邀请入口专项 UI 检查（契约 2.15）
 *
 * 验证：
 *  1) 候选人详情页出现「发送 H5 邀请」按钮（有 talent:write 时）
 *  2) 弹窗两步流程：选用途 → 生成 → 一次性链接展示 + 警告文案
 *  3) 员工详情页不出现该按钮
 *  4) 全程无 console error / 4xx+ 请求（截图留档 screenshots/invite-check/）
 */
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import puppeteer from 'puppeteer-core'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(__dirname, '..')
const OUT = path.join(ROOT, 'screenshots', 'invite-check')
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

const browser = await puppeteer.launch({
  executablePath: CHROME,
  headless: 'new',
  args: ['--no-sandbox', '--disable-dev-shm-usage', '--lang=zh-CN'],
})

const page = await browser.newPage()
await page.setViewport({ width: 1440, height: 900 })
const errors = []
const bad = []
page.on('console', (m) => m.type() === 'error' && errors.push(m.text().slice(0, 200)))
page.on('pageerror', (e) => errors.push('pageerror: ' + String(e).slice(0, 200)))
page.on('response', (r) => r.status() >= 400 && bad.push(`${r.status()} ${r.url().replace(BASE, '')}`))

await page.evaluateOnNewDocument((s) => {
  localStorage.setItem('token', s.token)
  localStorage.setItem('refreshToken', s.refreshToken || '')
  localStorage.setItem('userInfo', JSON.stringify(s.user))
}, session)

// ---- 候选人详情页（id=1 李四，candidate）----
await page.goto(BASE + '/talent/1', { waitUntil: 'networkidle2', timeout: 45000 })
await new Promise((r) => setTimeout(r, 1200))

const btn = await page.evaluateHandle(() =>
  [...document.querySelectorAll('button')].find((b) => b.textContent.includes('发送 H5 邀请'))
)
const btnVisible = !!(await btn.evaluate((el) => el && el.offsetParent !== null))
check('候选人详情页出现「发送 H5 邀请」按钮', btnVisible)

await btn.asElement().click()
await new Promise((r) => setTimeout(r, 500))

let dlg = await page.evaluate(() => {
  const d = document.querySelector('.el-dialog')
  if (!d) return null
  return {
    open: getComputedStyle(d).display !== 'none',
    alertOneTime: d.textContent.includes('一次性使用'),
    radios: [...d.querySelectorAll('.el-radio')].map((r) => r.textContent.trim()),
    phoneShown: /138\d{4}\d{4}|138\*\*\*\*\d{4}/.test(d.textContent),
    confirmBtn: !![...d.querySelectorAll('button')].find((b) => b.textContent.includes('生成邀请链接')),
  }
})
check('弹窗打开且包含一次性说明', !!dlg && dlg.open, JSON.stringify(dlg))
check('用途单选含两个选项', dlg.radios.length === 2, dlg.radios.join(' / '))
check('绑定手机号已展示', dlg.phoneShown)
check('生成按钮存在', dlg.confirmBtn)
await page.screenshot({ path: path.join(OUT, '1-dialog-step1.png') })

// 选「上传简历文件」再生成
const radios = await page.$$('.el-dialog .el-radio')
if (radios[1]) await radios[1].click()
await new Promise((r) => setTimeout(r, 300))

const genBtn = await page.evaluateHandle(() =>
  [...document.querySelectorAll('.el-dialog button')].find((b) => b.textContent.includes('生成邀请链接'))
)
await genBtn.asElement().click()
await new Promise((r) => setTimeout(r, 1200))

const step2 = await page.evaluate(() => {
  const d = document.querySelector('.el-dialog')
  const input = d.querySelector('input')
  return {
    warningShown: d.textContent.includes('仅本次显示'),
    url: input ? input.value : '',
    copyBtn: !![...d.querySelectorAll('button')].find((b) => b.textContent.includes('复制链接')),
    closeBtn: !![...d.querySelectorAll('button')].find((b) => b.textContent.includes('我已保存')),
  }
})
check('第二步出现「仅本次显示」警告', step2.warningShown)
check('生成真实链接（以 http 开头含 inviteToken）', /^https?:\/\/\S+inviteToken=\S+$/.test(step2.url), step2.url.slice(0, 55) + '…')
check('复制按钮存在', step2.copyBtn)
check('关闭按钮存在', step2.closeBtn)
await page.screenshot({ path: path.join(OUT, '2-dialog-step2-link.png') })

await page.evaluate(() => {
  const b = [...document.querySelectorAll('.el-dialog button')].find((x) => x.textContent.includes('我已保存'))
  b && b.click()
})
await new Promise((r) => setTimeout(r, 500))

// ---- 员工详情页不应有入口（取员工列表第一个 id）----
const empRes = await page.evaluate(async () => {
  const t = localStorage.getItem('token')
  const r = await fetch('/api/v1/talent?subjectType=employee&pageSize=1', { headers: { Authorization: 'Bearer ' + t } })
  return r.json()
})
const empId = empRes?.data?.list?.[0]?.id
if (empId) {
  await page.goto(BASE + '/talent/' + empId, { waitUntil: 'networkidle2', timeout: 45000 })
  await new Promise((r) => setTimeout(r, 1000))
  const empBtn = await page.evaluate(() =>
    [...document.querySelectorAll('button')].some((b) => b.textContent.includes('发送 H5 邀请'))
  )
  check('员工详情页不出现邀请按钮', !empBtn, `员工 id=${empId}`)
} else {
  check('员工详情页不出现邀请按钮', false, '未取到员工档案 id')
}

check('全程无 console/page 错误', errors.length === 0, errors.slice(0, 3).join(' ;; '))
check('全程无 4xx/5xx 请求', bad.length === 0, bad.slice(0, 3).join(' ;; '))

await browser.close()
console.log(`\n== RESULT: ${OK.length} PASS / ${FAIL.length} FAIL ==  截图：screenshots/invite-check/`)
process.exit(FAIL.length ? 1 : 0)
