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
    perms: ['todo:read','kb:read','kb:ask','kb:miss','bi:ask','bi:report','orch:run','user:read','dept:read','role:read','log:read','auth:apply','auth:approve','exam:question','exam:task','exam:review','exam:rating','training:read','talent:read','position:read'],
  }))
}, token)
let pass = 0, fail = 0
const t = (name, ok, extra = '') => { ok ? pass++ : fail++; console.log((ok ? 'PASS' : 'FAIL') + ' ' + name + (extra ? ' | ' + extra : '')) }

await page.goto('http://localhost:5173/kb/docs', { waitUntil: 'networkidle2' })
await page.waitForFunction(() => document.querySelectorAll('.el-table__row').length > 0 || document.body.textContent.includes('暂无文档'), { timeout: 15000 })

// KB-1：上传折叠（表单收起，入口一行）
t('KB-1 上传入口一行化', !!(await page.$('.upload-bar')))
t('KB-1 上传表单默认收起', !(await page.$eval('.upload-card .card-body', el => getComputedStyle(el).display !== 'none' && el.offsetHeight > 0).catch(() => false)))
await page.click('.upload-bar .el-button')
await new Promise(r => setTimeout(r, 400))
t('KB-1 点击展开表单(功能保留)', await page.$eval('.upload-card .card-body', el => el.offsetHeight > 0))
// 表单字段齐全（功能不变）
await page.click('.upload-bar .el-button')
await new Promise(r => setTimeout(r, 300))
await page.click('.upload-bar .el-button')
await new Promise(r => setTimeout(r, 400))
const formFields = await page.$$eval('.upload-card .el-form-item', els => els.length)
t('上传表单字段齐全(文件/类别/档位/提交)', formFields >= 4, `fields=${formFields}`)

// GA-2：友好时间 + 悬浮完整时间
const timeCell = await page.$eval('.el-table__row td:nth-child(5) span', el => ({ text: el.textContent.trim(), title: el.getAttribute('title') })).catch(() => null)
t('GA-2 更新时间为友好格式', !!timeCell && /今天|昨天|天前|\d+-\d+/.test(timeCell.text) && !timeCell.text.includes('T'), JSON.stringify(timeCell))
t('GA-2 悬浮可见完整时间', !!timeCell && /\d{4}-\d{2}-\d{2}/.test(timeCell.title || ''))

// 功能不变：搜索/刷新/版本历史/换档位/下架(红色)
t('搜索框存在(功能不变)', !!(await page.$('.list-card .el-input')))
t('刷新按钮存在(功能不变)', await page.evaluate(() => [...document.querySelectorAll('.list-card .el-button')].some(b => b.textContent.includes('刷新'))))
const ops = await page.$$eval('.el-table__row td:last-child .el-button', els => els.map(e => e.textContent.trim()))
t('操作列含版本历史/换档位/下架(功能不变)', ops.includes('版本历史') && ops.includes('换档位') && ops.includes('下架'), ops.join('/'))
const dangerBtn = await page.evaluate(() => {
  const btns = [...document.querySelectorAll('.el-table__row td:last-child .el-button')]
  const b = btns.find(x => x.textContent.includes('下架'))
  return b ? b.className.includes('danger') : false
})
t('下架保持 danger 红色语义', dangerBtn)

// 版本历史对话框可开（功能不变）
await page.evaluate(() => {
  const btns = [...document.querySelectorAll('.el-table__row td:last-child .el-button')]
  btns.find(x => x.textContent.includes('版本历史'))?.click()
})
await new Promise(r => setTimeout(r, 900))
t('版本历史对话框可打开(功能不变)', !!(await page.$('.el-dialog')))
await page.keyboard.press('Escape')
await page.screenshot({ path: 'screenshots/impl-kb.png', fullPage: true })
t('无 JS 错误', errors.length === 0, errors.join(';'))
console.log(`\n知识库页: ${pass + fail} 项, 通过 ${pass}, 失败 ${fail}`)
await browser.close()
