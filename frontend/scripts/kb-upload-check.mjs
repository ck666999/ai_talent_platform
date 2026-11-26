// 知识库上传区修复回归：折叠箭头可点击 + 文件框 placeholder 完整显示 + 功能不变
import puppeteer from 'puppeteer-core'
import { readFileSync } from 'node:fs'

const sess = JSON.parse(readFileSync('../backend/.session.json', 'utf-8'))
const token = sess.token || sess.access_token
const browser = await puppeteer.launch({
  executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless: 'new', args: ['--no-sandbox']
})
const page = await browser.newPage()
await page.setViewport({ width: 1440, height: 900 })
const errors = []
page.on('pageerror', e => errors.push(String(e)))
const PASS = [], FAIL = []
const check = (n, ok, d) => (ok ? PASS : FAIL).push(`${ok ? 'PASS' : 'FAIL'} ${n}${d ? ' :: ' + d : ''}`)

await page.goto('http://localhost:5173/login', { waitUntil: 'networkidle2' })
await page.evaluate((t) => {
  localStorage.setItem('token', t)
  localStorage.setItem('userInfo', JSON.stringify({ userId: 1420, username: 'admin', perms: ['kb:read','user:read','log:read'] }))
}, token)
await page.goto('http://localhost:5173/kb/docs', { waitUntil: 'networkidle2' })
await page.waitForSelector('.upload-card', { timeout: 15000 })

const bodyVisible = () => page.$eval('.upload-card .card-body', b => getComputedStyle(b).display !== 'none')

// 1. 默认折叠
check('默认折叠态', (await bodyVisible()) === false)

// 2. 点箭头展开（核心修复）
await page.click('.fold-arrow')
await page.waitForFunction(() => getComputedStyle(document.querySelector('.upload-card .card-body')).display !== 'none', { timeout: 5000 })
check('点箭头可展开', (await bodyVisible()) === true)
const arrowOpen = await page.$eval('.fold-arrow', e => e.classList.contains('open'))
check('展开态箭头朝上', arrowOpen)
const cursor = await page.$eval('.fold-arrow', e => getComputedStyle(e).cursor)
check('箭头指针光标', cursor === 'pointer', cursor)

// 3. placeholder 完整显示（核心修复）
const ph = await page.$eval('.upload-form .el-input input', i => ({ v: i.placeholder, sw: i.scrollWidth, cw: i.clientWidth }))
check('placeholder 精简为「选择文件」', ph.v === '选择文件', ph.v)
check('placeholder 未被截断', ph.sw <= ph.cw + 1, `scrollW=${ph.sw} clientW=${ph.cw}`)

// 4. 表单三项字段仍在（功能不变）
const labels = await page.$$eval('.upload-form .el-form-item__label', els => els.map(e => e.textContent.trim()))
check('表单字段保留 文件/类别/档位', ['文件','类别','档位'].every(l => labels.includes(l)), labels.join('/'))
const hasUploadBtn = await page.$$eval('.upload-form button', bs => bs.some(b => b.textContent.includes('上传入库')))
check('上传入库按钮保留', hasUploadBtn)
const hasFileInput = await page.evaluate(() => !!document.querySelector('.upload-form input[type=file]'))
check('原生文件选择控件保留', hasFileInput)

// 5. 点箭头再次收起
await page.click('.fold-arrow')
await page.waitForFunction(() => getComputedStyle(document.querySelector('.upload-card .card-body')).display === 'none', { timeout: 5000 })
check('再点箭头可收起', (await bodyVisible()) === false)

// 6. 通过按钮仍能展开（原功能未破坏）
await page.click('.upload-bar .el-button')
await page.waitForFunction(() => getComputedStyle(document.querySelector('.upload-card .card-body')).display !== 'none', { timeout: 5000 })
check('原按钮展开功能未破坏', (await bodyVisible()) === true)

check('无 JS 运行时错误', errors.length === 0, errors.join(' | '))

await page.screenshot({ path: 'screenshots/kb-upload-fixed.png' })
await browser.close()
console.log(PASS.join('\n'))
if (FAIL.length) { console.log(FAIL.join('\n')); process.exit(1) }
console.log(`${PASS.length}/${PASS.length + FAIL.length} PASS`)
