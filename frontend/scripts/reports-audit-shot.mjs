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
page.on('pageerror', e => errs.push(String(e)))
await page.goto('http://localhost:5173/login', { waitUntil: 'networkidle2' })
await page.evaluate((t) => {
  localStorage.setItem('token', t)
  localStorage.setItem('userInfo', JSON.stringify({ userId: 1, username: 'admin', nickname: '系统管理员', perms: ['bi:report','bi:ask','bi:export'] }))
}, token)
// 桌面端
await page.setViewport({ width: 1440, height: 900 })
await page.goto('http://localhost:5173/bi/reports', { waitUntil: 'networkidle2' })
await new Promise(r => setTimeout(r, 1500))
await page.screenshot({ path: 'screenshots/audit-reports-desktop.png', fullPage: true })
// 打开抽屉态
const viewBtns = await page.$$('.el-table__row .el-button')
for (const b of viewBtns) {
  const t = await b.evaluate(el => el.textContent.trim())
  if (t === '查看报告') { await b.click(); break }
}
await new Promise(r => setTimeout(r, 1800))
await page.screenshot({ path: 'screenshots/audit-reports-drawer.png' })
// 窄屏
await page.keyboard.press('Escape')
await new Promise(r => setTimeout(r, 600))
await page.setViewport({ width: 390, height: 844 })
await new Promise(r => setTimeout(r, 800))
await page.screenshot({ path: 'screenshots/audit-reports-mobile.png', fullPage: true })
console.log('done', errs)
await browser.close()
