// 验证 /bi/reports 导出按钮下载 Excel 文件
import puppeteer from 'puppeteer-core'
import { existsSync, readFileSync, readdirSync, statSync, rmSync } from 'node:fs'
import { resolve } from 'node:path'

const sess = JSON.parse(readFileSync('../backend/.session.json', 'utf-8'))
const token = sess.access_token || sess.token
const dlDir = resolve('screenshots/dl-test')

const results = []
const check = (name, ok, detail = '') => {
  results.push({ name, ok, detail })
  console.log(`${ok ? 'PASS' : 'FAIL'} ${name} ${detail}`)
}

const browser = await puppeteer.launch({
  executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless: 'new',
  args: ['--no-sandbox'],
})
const page = await browser.newPage()
await page.setViewport({ width: 1440, height: 900 })

// 注入登录态
await page.goto('http://localhost:5173/login', { waitUntil: 'networkidle2' })
await page.evaluate((t) => {
  localStorage.setItem('token', t)
  localStorage.setItem('userInfo', JSON.stringify({
    userId: 1, username: 'admin', nickname: '系统管理员',
    perms: ['bi:report', 'bi:ask', 'bi:export'],
  }))
}, token)

if (existsSync(dlDir)) rmSync(dlDir, { recursive: true, force: true })

// CDP 开启下载行为到指定目录
const cdp = await page.createCDPSession()
await cdp.send('Page.setDownloadBehavior', { behavior: 'allow', downloadPath: dlDir })

await page.goto('http://localhost:5173/bi/reports', { waitUntil: 'networkidle2' })
await page.waitForSelector('.el-table__row', { timeout: 15000 })

// 点击第一行「导出」
const btns = await page.$$('.el-table__row .el-button')
let exportBtn = null
for (const b of btns) {
  const t = await b.evaluate((el) => el.textContent.trim())
  if (t === '导出') { exportBtn = b; break }
}
check('找到导出按钮', !!exportBtn)
await exportBtn.click()

// 等待下载完成（最多 20s）
let xlsxFile = null
for (let i = 0; i < 40; i++) {
  await new Promise((r) => setTimeout(r, 500))
  if (existsSync(dlDir)) {
    const files = readdirSync(dlDir).filter((f) => f.endsWith('.xlsx') || f.endsWith('.crdownload'))
    const done = files.find((f) => f.endsWith('.xlsx'))
    if (done) { xlsxFile = resolve(dlDir, done); break }
  }
}
check('触发浏览器下载 .xlsx', !!xlsxFile, xlsxFile || '未检测到文件')
if (xlsxFile) {
  const buf = readFileSync(xlsxFile)
  check('文件为合法 xlsx（PK 魔数）', buf.slice(0, 2).toString() === 'PK', `${buf.length} bytes`)
  check('文件名含中文月报前缀', xlsxFile.includes('月报'), xlsxFile)
}

await browser.close()
const pass = results.filter((r) => r.ok).length
console.log(`\n${pass}/${results.length} passed`)
process.exit(pass === results.length ? 0 : 1)
