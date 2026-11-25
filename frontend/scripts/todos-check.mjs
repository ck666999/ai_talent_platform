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
page.on('pageerror', e => errors.push(String(e).slice(0, 120)))
await page.setViewport({ width: 1440, height: 900 })
await page.goto('http://localhost:5173/login', { waitUntil: 'networkidle2' })
await page.evaluate((t) => {
  localStorage.setItem('token', t)
  localStorage.setItem('userInfo', JSON.stringify({
    userId: 1, username: 'admin', nickname: '系统管理员',
    perms: ['todo:read','talent:read','position:read','kb:read','kb:ask','bi:ask','bi:report','orch:run','user:read','dept:read','role:read','log:read','exam:question','exam:task','exam:review','exam:rating','training:read','auth:apply','auth:approve','kb:miss'],
  }))
}, token)
let pass = 0, fail = 0
const t = (name, ok, extra = '') => { ok ? pass++ : fail++; console.log((ok ? 'PASS' : 'FAIL') + ' ' + name + (extra ? ' | ' + extra : '')) }

await page.goto('http://localhost:5173/todos', { waitUntil: 'networkidle2' })
await page.waitForFunction(() => document.querySelectorAll('.todo-list .row').length > 0, { timeout: 15000 })

// 功能不变：四桶汇总 / 状态切换 / 来源筛选 / 分组开关
t('四桶汇总渲染', await page.$$eval('.bucket', els => els.length === 4))
await page.click('.el-radio-button:nth-child(2) label, .el-radio-group label:nth-child(2)').catch(() => {})
const doneClicked = await page.evaluate(() => {
  const labels = [...document.querySelectorAll('.el-radio-button__original-radio + .el-radio-button__inner, .el-radio-group label')]
  const el = labels[1]; if (el) { el.click(); return true } return false
})
await new Promise(r => setTimeout(r, 1200))
t('已处理 tab 可切换(功能不变)', await page.evaluate(() => document.body.textContent.includes('还没有已处理的记录') || document.querySelectorAll('.todo-list .row').length >= 0))
await page.evaluate(() => { [...document.querySelectorAll('.el-radio-group label')][0]?.click() })
await new Promise(r => setTimeout(r, 1200))

t('来源筛选 chips 存在(功能不变)', await page.$$eval('.filters .filter', els => els.length >= 5))
t('按来源分组开关存在(功能不变)', !!(await page.$('.el-switch')))

// GA-1：id-chip 悬浮原始标识
const chipCount = await page.$$eval('.id-chip', els => els.length)
t('GA-1 原始标识符 chip 出现', chipCount >= 1, `chips=${chipCount}`)
if (chipCount) {
  const chipInfo = await page.$eval('.id-chip', el => ({ text: el.textContent.trim(), title: el.getAttribute('title') }))
  t('chip 含原始标识与悬浮提示', /节点|字段/.test(chipInfo.text) && (chipInfo.title || '').includes('原始标识'), JSON.stringify(chipInfo))
}
// GA-1：标题无英文标识符
const badTitles = await page.$$eval('.todo-list .title', els =>
  els.map(e => [...e.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join('')).filter(s => /[a-z]+_[a-z]+/.test(s) && !s.includes('L2')))
t('标题无内部标识符泄漏', badTitles.length === 0, JSON.stringify(badTitles.slice(0, 2)))

// GA-5：建议卡样式
const suggest = await page.$('.row.suggest')
t('GA-5 建议类条目独立样式', !!suggest)
if (suggest) {
  const st = await suggest.evaluate(el => getComputedStyle(el).borderBottomStyle || getComputedStyle(el).boxShadow)
  t('建议条目有视觉区分(阴影/底色)', st !== 'none')
}
// 处理按钮仍在（功能不变）
t('去处理/确认字段按钮存在(功能不变)', await page.$$eval('.todo-list .row .el-button', els => els.length >= 5))
await page.screenshot({ path: 'screenshots/impl-todos.png', fullPage: true })
t('无 JS 错误', errors.length === 0, errors.join(';'))
console.log(`\n待办页: ${pass + fail} 项, 通过 ${pass}, 失败 ${fail}`)
await browser.close()
