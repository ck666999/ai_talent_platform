/** 工作台加载验证：4 个卡片数据接口不得出现「资源不存在」 */
import puppeteer from 'puppeteer-core'
import { readFileSync } from 'node:fs'
const sess = JSON.parse(readFileSync('../backend/.session.json', 'utf-8'))
const token = sess.access_token || sess.token
const browser = await puppeteer.launch({
  executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless: 'new', args: ['--no-sandbox'],
})
const page = await browser.newPage()
const errors = []
const api404 = []
page.on('pageerror', e => errors.push(String(e).slice(0, 120)))
page.on('response', r => {
  if (r.url().includes('/api/v1/workbench') && r.status() >= 400) api404.push(`${r.status()} ${r.url()}`)
})
await page.setViewport({ width: 1440, height: 900 })
await page.goto('http://127.0.0.1:5173/login', { waitUntil: 'networkidle2' })
await page.evaluate((t) => {
  localStorage.setItem('token', t)
  localStorage.setItem('userInfo', JSON.stringify({
    userId: 1, username: 'admin', nickname: '系统管理员',
    perms: ['todo:read','talent:read','position:read','kb:read','orch:run','user:read','dept:read','role:read','log:read','auth:apply','auth:approve','exam:question','exam:task','exam:review','exam:rating','training:read','kb:ask','bi:ask','bi:report'],
  }))
}, token)
await page.goto('http://127.0.0.1:5173/dashboard', { waitUntil: 'networkidle2' })
await new Promise(r => setTimeout(r, 2500))
const toastText = await page.evaluate(() =>
  [...document.querySelectorAll('.el-message')].map(e => e.textContent).join('|'))
console.log('toast:', toastText || '(无)')
console.log('workbench 4xx:', api404.join('; ') || '(无)')
console.log('page errors:', errors.join('; ') || '(无)')
const cards = await page.evaluate(() => document.querySelectorAll('.card, .dash-card').length)
console.log('cards rendered:', cards)
await page.screenshot({ path: 'screenshots/dashboard-after-port-fix.png', fullPage: false })
await browser.close()
process.exit(toastText.includes('资源不存在') || api404.length || errors.length ? 1 : 0)
