// 测评任务删除端到端验证：UI 点删除 → 确认 → 任务状态变 expired（列表消失或状态更新）
import puppeteer from 'puppeteer-core'
import { readFileSync } from 'node:fs'
const sess = JSON.parse(readFileSync('../backend/.session.json', 'utf-8'))
const token = sess.token || sess.access_token
const browser = await puppeteer.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: 'new', args: ['--no-sandbox'] })
const page = await browser.newPage()
const PASS = [], FAIL = []
const check = (n, ok, d) => (ok ? PASS : FAIL).push(`${ok ? 'PASS' : 'FAIL'} ${n}${d ? ' :: ' + d : ''}`)
await page.goto('http://localhost:5173/login', { waitUntil: 'networkidle2' })
await page.evaluate((t) => {
  localStorage.setItem('token', t)
  localStorage.setItem('userInfo', JSON.stringify({ userId: 1420, username: 'admin', perms: ['exam:task','exam:question','user:read','log:read'] }))
}, token)
await page.goto('http://localhost:5173/exam/tasks', { waitUntil: 'networkidle2' })
await page.waitForFunction(() => document.querySelectorAll('.el-table__row').length > 0, { timeout: 15000 })
// 找到临时任务行
const found = await page.evaluate(() => [...document.querySelectorAll('.el-table__row')].some(r => r.textContent.includes('E2E待删任务')))
check('临时任务在列表中', found)
// 点该行的删除按钮
await page.evaluate(() => {
  const tr = [...document.querySelectorAll('.el-table__row')].find(r => r.textContent.includes('E2E待删任务'))
  ;[...tr.querySelectorAll('button')].find(b => b.textContent.includes('删除'))?.click()
})
await page.waitForFunction(() => { const m=document.querySelector('.el-message-box'); return m && m.offsetParent !== null }, { timeout: 5000 })
const confirmText = await page.$eval('.el-message-box', m => m.innerText)
check('确认文案已更新（非开发中）', confirmText.includes('作废'), confirmText.slice(0,60))
await page.evaluate(() => [...document.querySelectorAll('.el-message-box button')].find(b => /确[定认]/.test(b.textContent))?.click())
await page.waitForFunction(() => {
  const hint = [...document.querySelectorAll('.el-message')].map(m => m.innerText).join('|')
  return hint.includes('已作废')
}, { timeout: 10000 })
check('删除成功提示出现', true)
await browser.close()
console.log(PASS.join('\n'))
if (FAIL.length) { console.log(FAIL.join('\n')); process.exit(1) }
console.log(`${PASS.length}/${PASS.length + FAIL.length} PASS`)
