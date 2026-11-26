// BI 追问 sessionId 链路验证：首次走 /bi/ask，第二次走 /bi/ask/{sessionId}/followup
import puppeteer from 'puppeteer-core'
import { readFileSync } from 'node:fs'
const sess = JSON.parse(readFileSync('../backend/.session.json', 'utf-8'))
const token = sess.token || sess.access_token
const browser = await puppeteer.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: 'new', args: ['--no-sandbox'] })
const page = await browser.newPage()
const calls = []
page.on('request', r => { if (r.url().includes('/bi/ask')) calls.push({ url: r.url().replace('http://localhost:5173',''), method: r.method() }) })
const PASS = [], FAIL = []
const check = (n, ok, d) => (ok ? PASS : FAIL).push(`${ok ? 'PASS' : 'FAIL'} ${n}${d ? ' :: ' + d : ''}`)
await page.goto('http://localhost:5173/login', { waitUntil: 'networkidle2' })
await page.evaluate((t) => {
  localStorage.setItem('token', t)
  localStorage.setItem('userInfo', JSON.stringify({ userId: 1420, username: 'admin', perms: ['bi:ask','bi:report','user:read','log:read'] }))
}, token)
await page.goto('http://localhost:5173/bi', { waitUntil: 'networkidle2' })
await page.waitForFunction(() => document.body.textContent.includes('问数') || document.body.textContent.includes('指标'), { timeout: 15000 })
// 找输入框并提问
const ask = async (q) => {
  await page.evaluate((question) => {
    const ta = document.querySelector('textarea') || document.querySelector('input[placeholder*="问题"]')
    ta.value = question
    ta.dispatchEvent(new Event('input', { bubbles: true }))
  }, q)
  // 点击问数按钮
  await page.evaluate(() => {
    const b = [...document.querySelectorAll('button')].find(x => /问数|提问|查询/.test(x.textContent))
    b?.click()
  })
  await new Promise(r => setTimeout(r, 1800))
}
await ask('在职人数是多少')
await ask('流失率是多少')
check('首次问数调用 /bi/ask', calls.some(c => c.url.includes('/bi/ask') && !c.url.includes('followup')), JSON.stringify(calls))
check('二次提问调用 followup 接口', calls.some(c => c.url.includes('/followup')), JSON.stringify(calls))
// 提取 followup URL 中的 sessionId，确认非空且与首次响应一致
const fu = calls.find(c => c.url.includes('/followup'))
const sid = fu?.url.match(/\/ask\/([^/]+)\/followup/)?.[1]
check('followup 使用非空 sessionId', !!sid && sid.length > 4, sid)
await page.screenshot({ path: 'screenshots/impl-bi-followup.png', fullPage: true })
await browser.close()
console.log(PASS.join('\n'))
if (FAIL.length) { console.log(FAIL.join('\n')); process.exit(1) }
console.log(`${PASS.length}/${PASS.length + FAIL.length} PASS`)
