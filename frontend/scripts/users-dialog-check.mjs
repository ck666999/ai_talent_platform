// 用户管理新建/编辑弹窗端到端验证
// 覆盖：新建弹窗打开→填写→保存→初始口令展示；编辑弹窗打开→数据回填→改名→保存生效
import puppeteer from 'puppeteer-core'
import { readFileSync } from 'node:fs'

const sess = JSON.parse(readFileSync('../backend/.session.json', 'utf-8'))
const token = sess.token || sess.access_token

const browser = await puppeteer.launch({
  executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless: 'new',
  args: ['--no-sandbox'],
})
const page = await browser.newPage()
await page.goto('http://localhost:5173/login', { waitUntil: 'networkidle2' })
await page.evaluate((t) => {
  localStorage.setItem('token', t)
  localStorage.setItem('userInfo', JSON.stringify({
    userId: 1420, username: 'admin', nickname: '系统管理员',
    perms: ['todo:read','talent:read','position:read','kb:read','orch:run',
            'user:read','user:write','dept:read','role:read','role:write','log:read',
            'exam:rating','kb:ask','bi:ask','bi:report'],
  }))
}, token)
await page.goto('http://localhost:5173/system/users', { waitUntil: 'networkidle2' })
await page.waitForFunction(() => document.querySelectorAll('.el-table__row').length > 0, { timeout: 15000 })

const PASS = [], FAIL = []
const check = (name, ok, detail) => (ok ? PASS : FAIL).push(`${ok ? 'PASS' : 'FAIL'} ${name}${detail ? ' :: ' + detail : ''}`)

// ---------- 1. 新建弹窗 ----------
await page.evaluate(() => [...document.querySelectorAll('button')].find((b) => b.textContent.includes('新建用户'))?.click())
await page.waitForFunction(() => {
  const d = document.querySelector('.el-dialog:not([style*="display: none"])')
  return d && d.textContent.includes('新建用户') && d.querySelector('input')
}, { timeout: 8000 })
check('新建弹窗可打开', true)

const testUser = 'e2e_tmp_' + Date.now().toString().slice(-6)
const inputs = await page.$$('.el-dialog input')
await inputs[0].type(testUser)                       // 账号
await inputs[1].type('E2E临时用户')                   // 姓名
// 勾选第一个角色
await page.evaluate(() => document.querySelector('.el-dialog .el-checkbox')?.click())
await page.evaluate(() => [...document.querySelectorAll('.el-dialog button')].find((b) => b.textContent.trim() === '保存')?.click())
await page.waitForFunction(() => {
  const ds = [...document.querySelectorAll('.el-dialog')]
  return ds.some((d) => d.textContent.includes('用户已创建') && d.offsetParent !== null)
}, { timeout: 10000 })
const pwdText = await page.$$eval('.el-dialog', (ds) => {
  const d = ds.find((x) => x.textContent.includes('用户已创建'))
  return d?.querySelector('.pwd-box')?.textContent?.trim() || ''
})
check('新建成功并展示初始口令', !!pwdText, pwdText)
// 关闭口令弹窗
await page.evaluate(() => [...document.querySelectorAll('.el-dialog button')].find((b) => b.textContent.includes('我已记录'))?.click())

// 验证新用户出现在列表（搜索）
await page.waitForFunction((u) => document.body.textContent.includes(u), { timeout: 10000 }, testUser)
check('新用户出现在列表', true, testUser)

// ---------- 2. 编辑弹窗 ----------
// 找到新用户行，点编辑
await page.evaluate((u) => {
  const tr = [...document.querySelectorAll('.el-table__row')].find((r) => r.textContent.includes(u))
  ;[...tr.querySelectorAll('button')].find((b) => b.textContent.includes('编辑'))?.click()
}, testUser)
await page.waitForFunction(() => {
  const d = document.querySelector('.el-dialog:not([style*="display: none"])')
  return d && d.textContent.includes('编辑用户') && d.querySelector('input')
}, { timeout: 8000 })
const editVals = await page.$$eval('.el-dialog input', (ins) => ins.map((i) => i.value))
check('编辑弹窗回填账号', editVals[0] === testUser, editVals[0])
check('编辑弹窗回填姓名', editVals[1] === 'E2E临时用户', editVals[1])
const acctDisabled = await page.$eval('.el-dialog input', (i) => i.disabled)
check('编辑态账号禁用', acctDisabled === true)
// 改姓名
await page.evaluate(() => {
  const d = [...document.querySelectorAll('.el-dialog')].find((x) => x.textContent.includes('编辑用户'))
  const ins = d.querySelectorAll('input')
  ins[1].value = ''
  ins[1].dispatchEvent(new Event('input', { bubbles: true }))
})
await page.evaluate(() => {
  const d = [...document.querySelectorAll('.el-dialog')].find((x) => x.textContent.includes('编辑用户'))
  d.querySelector('input').focus()
})
await page.evaluate(() => {
  const d = [...document.querySelectorAll('.el-dialog')].find((x) => x.textContent.includes('编辑用户'))
  const ins = d.querySelectorAll('input')
  ins[1].value = 'E2E改名成功'
  ins[1].dispatchEvent(new Event('input', { bubbles: true }))
})
await page.evaluate(() => {
  const d = [...document.querySelectorAll('.el-dialog')].find((x) => x.textContent.includes('编辑用户'))
  ;[...d.querySelectorAll('button')].find((b) => b.textContent.trim() === '保存')?.click()
})
await page.waitForFunction(() => {
  const d = [...document.querySelectorAll('.el-dialog')].find((x) => x.textContent.includes('编辑用户'))
  return !d || d.offsetParent === null
}, { timeout: 10000 })
await page.waitForFunction(() => document.body.textContent.includes('E2E改名成功'), { timeout: 10000 })
check('编辑改名生效（列表更新）', true)

// ---------- 3. 清理：删除测试用户（直接调库，避免 UI 删除未实现影响） ----------
// 不在此脚本删；由外部 python 清理。仅记录账号供清理。
console.log('TEST_USER=' + testUser)
await page.screenshot({ path: 'screenshots/impl-users-dialog.png', fullPage: true })
await browser.close()

console.log(PASS.join('\n'))
if (FAIL.length) { console.log(FAIL.join('\n')); process.exit(1) }
console.log(`\n${PASS.length}/${PASS.length + FAIL.length} PASS`)
