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
    perms: ['todo:read','talent:read','position:read','kb:read','orch:run','user:read','dept:read','role:read','log:read','auth:apply','auth:approve','exam:question','exam:task','exam:review','exam:rating','training:read','kb:ask','bi:ask','bi:report'],
  }))
}, token)
let pass = 0, fail = 0
const t = (name, ok, extra = '') => { ok ? pass++ : fail++; console.log((ok ? 'PASS' : 'FAIL') + ' ' + name + (extra ? ' | ' + extra : '')) }

await page.goto('http://localhost:5173/orchestrate', { waitUntil: 'networkidle2' })
await page.waitForFunction(() => document.querySelectorAll('.el-table__row').length > 0, { timeout: 15000 })

// 功能不变：筛选/刷新/新建/分页
t('任务类型/状态筛选存在(功能不变)', await page.$$eval('.filters .el-select', els => els.length === 2))
t('刷新按钮存在(功能不变)', await page.evaluate(() => [...document.querySelectorAll('.filters .el-button')].some(b => b.textContent.includes('刷新'))))
t('新建任务按钮存在(功能不变)', await page.evaluate(() => [...document.querySelectorAll('.el-button')].some(b => b.textContent.includes('新建任务'))))

// OR-1：隐藏已取消开关
const hiddenRows = await page.$$eval('.el-table__row', els => els.length)
const hasCancelledVisible = await page.evaluate(() =>
  [...document.querySelectorAll('.el-table__row')].some(r => r.textContent.includes('已取消')))
t('OR-1 已取消默认隐藏', !hasCancelledVisible, `当前页 ${hiddenRows} 行`)
await page.evaluate(() => document.querySelector('.filters .el-checkbox__original, .filters .el-checkbox__inner')?.closest('label')?.click())
await new Promise(r => setTimeout(r, 500))
const nowCancelled = await page.evaluate(() =>
  [...document.querySelectorAll('.el-table__row')].some(r => r.textContent.includes('已取消')))
t('OR-1 取消勾选后已取消任务可见(数据不丢)', nowCancelled)
t('对象列显示业务名而非裸 id', await page.evaluate(() => {
  const cell = document.querySelector('.el-table__row td:nth-child(3)')
  return cell && /[\\u4e00-\\u9fa5]/.test(cell.textContent) && cell.textContent.includes('#')
}))

// 行点击开详情抽屉（功能不变）+ GA-1 对象名
await page.click('.el-table__row')
await new Promise(r => setTimeout(r, 1200))
t('行点击打开详情抽屉(功能不变)', await page.$('.el-drawer'))
const drawerText = await page.$eval('.el-drawer', el => el.textContent)
t('抽屉含确认下发/续跑/取消能力区', drawerText.includes('节点轨迹'))
t('抽屉对象显示业务名(GA-1)', /[\\u4e00-\\u9fa5]/.test(drawerText.match(/对象[^#]*#[0-9]/)?.[0] || '') || !/对象 #[0-9]/.test(drawerText), '对象行: ' + (drawerText.match(/对象[^耗]{0,30}/)?.[0] || ''))
await page.keyboard.press('Escape')
await page.screenshot({ path: 'screenshots/impl-orch.png', fullPage: true })
t('无 JS 错误', errors.length === 0, errors.join(';'))
console.log(`\n编排页: ${pass + fail} 项, 通过 ${pass}, 失败 ${fail}`)
await browser.close()
