// 登录页演示账号开关验证：开发态显示且可点选登录
import puppeteer from 'puppeteer-core'
const browser = await puppeteer.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: 'new', args: ['--no-sandbox'] })
const page = await browser.newPage()
const PASS = [], FAIL = []
const check = (n, ok, d) => (ok ? PASS : FAIL).push(`${ok ? 'PASS' : 'FAIL'} ${n}${d ? ' :: ' + d : ''}`)
await page.goto('http://localhost:5173/login', { waitUntil: 'networkidle2' })
await page.waitForFunction(() => document.querySelector('.form-card') !== null, { timeout: 10000 })
const demoVisible = await page.evaluate(() => {
  const d = document.querySelector('.demo')
  return !!d && d.offsetParent !== null
})
check('开发态演示账号区可见', demoVisible)
const chips = await page.$$eval('.demo .chip', (els) => els.map((e) => e.textContent.trim()))
check('演示账号完整（5 个）', chips.length === 5, chips.join('/'))
// 点击「系统管理员」chip
await page.evaluate(() => [...document.querySelectorAll('.demo .chip')].find((c) => c.textContent.includes('系统管理员'))?.click())
const picked = await page.$$eval('.form-card input', (ins) => ins.map((i) => i.value))
check('点选 chip 回填账号', picked[0] === 'admin', picked[0])
check('点选 chip 回填口令', picked[1] === 'demo1234', picked[1])
await page.screenshot({ path: 'screenshots/impl-login-demo-toggle.png', fullPage: true })
await browser.close()
console.log(PASS.join('\n'))
if (FAIL.length) { console.log(FAIL.join('\n')); process.exit(1) }
console.log(`\n${PASS.length}/${PASS.length + FAIL.length} PASS`)
