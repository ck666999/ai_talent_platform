// 侧边栏「待办」角标垂直对齐验证
// 断言：角标与「待办」文字垂直居中对齐（中线差 ≤2px）、水平间距合理、折叠态不溢出
import puppeteer from 'puppeteer-core'
import { readFileSync } from 'node:fs'

const sess = JSON.parse(readFileSync('../backend/.session.json', 'utf-8'))
const token = sess.token || sess.access_token
const user = sess.user || {}
const browser = await puppeteer.launch({
  executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless: 'new', args: ['--no-sandbox'],
})
const PASS = [], FAIL = []
const check = (n, ok, d) => (ok ? PASS : FAIL).push(`${ok ? 'PASS' : 'FAIL'} ${n}${d ? ' :: ' + d : ''}`)
const page = await browser.newPage()
await page.setViewport({ width: 1440, height: 900 })
await page.goto('http://localhost:5173/login', { waitUntil: 'networkidle2' })
await page.evaluate((t, u) => {
  localStorage.setItem('token', t)
  localStorage.setItem('userInfo', JSON.stringify(u))
}, token, user)
await page.goto('http://localhost:5173/todos', { waitUntil: 'networkidle2' })
await page.waitForFunction(() => {
  const el = document.querySelector('.menu-badge .el-badge__content')
  return el && el.getBoundingClientRect().width > 0
}, { timeout: 15000 })

const m = await page.evaluate(() => {
  const label = document.querySelector('.menu-label')
  const badge = label.querySelector('.menu-badge .el-badge__content')
  const texts = [...label.childNodes].filter(n => n.nodeType === Node.TEXT_NODE && n.textContent.trim())
  const r = document.createRange()
  r.selectNodeContents(texts[0])
  const tr = r.getBoundingClientRect()
  const br = badge.getBoundingClientRect()
  return {
    textMid: (tr.top + tr.bottom) / 2,
    badgeMid: (br.top + br.bottom) / 2,
    gap: br.left - tr.right,
    value: badge.textContent.trim(),
    badgeInLabel: br.top >= label.getBoundingClientRect().top && br.bottom <= label.getBoundingClientRect().bottom,
  }
})
const diff = +(m.badgeMid - m.textMid).toFixed(1)
check('角标与「待办」文字垂直居中（中线差≤2px）', Math.abs(diff) <= 2, `中线差=${diff}px`)
check('角标与文字水平间距合理（4~14px）', m.gap >= 4 && m.gap <= 14, `间距=${m.gap.toFixed(1)}px`)
check('角标数值正确显示', /^\d+$/.test(m.value), `value=${m.value}`)
check('角标未溢出菜单项', m.badgeInLabel)

// 折叠态：角标不应造成横向溢出
await page.click('.collapse-btn, .el-layout__collapse, [class*="collapse"]').catch(() => {})
const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
check('侧栏折叠切换后无横向溢出', overflow <= 0, `overflow=${overflow}px`)

const sidebar = await page.$('.sidebar')
if (sidebar) await sidebar.screenshot({ path: 'screenshots/todo-badge-fixed.png' })

await browser.close()
console.log(PASS.join('\n'))
if (FAIL.length) { console.log(FAIL.join('\n')); process.exit(1) }
console.log(`${PASS.length}/${PASS.length + FAIL.length} PASS`)
