import puppeteer from 'puppeteer-core'
import { readFileSync } from 'node:fs'
const sess = JSON.parse(readFileSync('../backend/.session.json', 'utf-8'))
const token = sess.access_token || sess.token
const browser = await puppeteer.launch({
  executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless: 'new', args: ['--no-sandbox'],
})
const page = await browser.newPage()
const errs = []
page.on('pageerror', e => errs.push(e.message.slice(0, 120)))

const inject = () => page.evaluate((t) => {
  localStorage.setItem('token', t)
  localStorage.setItem('userInfo', JSON.stringify({
    userId: 1, username: 'admin', nickname: '系统管理员',
    perms: ['todo:read','talent:read','talent:import','position:read','kb:read','kb:ask','bi:ask','bi:report','orch:run','user:read','dept:read','role:read','log:read','exam:question','exam:task','exam:review','exam:rating','training:read','auth:apply','auth:approve'],
  }))
}, token)

const desktop = [
  ['dashboard', '/dashboard'], ['todos', '/todos'], ['approvals', '/approvals'],
  ['talent', '/talent'], ['talent-import', '/talent/import'], ['match', '/match'],
  ['kb-docs', '/kb/docs'], ['kb-ask', '/kb/ask'], ['kb-miss', '/kb/miss'],
  ['bi', '/bi'], ['orchestrate', '/orchestrate'],
  ['sys-users', '/system/users'], ['exam-questions', '/exam/questions'], ['training', '/training'],
]
await page.setViewport({ width: 1440, height: 900 })
for (const [name, path] of desktop) {
  await page.goto('http://localhost:5173/login', { waitUntil: 'networkidle2' })
  await inject()
  await page.goto('http://localhost:5173' + path, { waitUntil: 'networkidle2' })
  await new Promise(r => setTimeout(r, 1400))
  await page.screenshot({ path: `screenshots/audit-${name}.png`, fullPage: false })
  console.log('shot', name)
}
// 手机端 4 页
await page.setViewport({ width: 390, height: 844 })
for (const [name, path] of [['m-dashboard','/dashboard'],['m-todos','/todos'],['m-bi','/bi'],['m-talent','/talent']]) {
  await page.goto('http://localhost:5173/login', { waitUntil: 'networkidle2' })
  await inject()
  await page.goto('http://localhost:5173' + path, { waitUntil: 'networkidle2' })
  await new Promise(r => setTimeout(r, 1200))
  await page.screenshot({ path: `screenshots/audit-${name}.png`, fullPage: false })
  console.log('shot', name)
}
console.log('JS errors:', errs.length ? errs.slice(0, 5) : '无')
await browser.close()
