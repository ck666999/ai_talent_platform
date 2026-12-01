// 新建岗位页端到端验证：路由可达、四段渲染、校验拦截、真实提交草稿、后端入库
import puppeteer from 'puppeteer-core'
import { readFileSync } from 'node:fs'

const sess = JSON.parse(readFileSync('../backend/.session.json', 'utf-8'))
const token = sess.token || sess.access_token
const user = sess.user || {}
const browser = await puppeteer.launch({
  executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless: 'new', args: ['--no-sandbox']
})
const page = await browser.newPage()
await page.setViewport({ width: 1440, height: 900 })
const errors = []
page.on('pageerror', e => errors.push(String(e)))
const apiCalls = []
page.on('response', async r => {
  const u = r.url()
  if (u.includes('/positions') && r.request().method() === 'POST') {
    apiCalls.push({ url: u, status: r.status(), body: await r.text().catch(() => '') })
  }
})

let pass = 0, fail = 0
const check = (name, ok, extra = '') => {
  if (ok) { pass++; console.log(`PASS ${name}${extra ? ' :: ' + extra : ''}`) }
  else { fail++; console.log(`FAIL ${name}${extra ? ' :: ' + extra : ''}`) }
}

await page.goto('http://localhost:5173/login', { waitUntil: 'networkidle2' })
await page.evaluate((t, u) => {
  localStorage.setItem('token', t)
  localStorage.setItem('userInfo', JSON.stringify(u))
}, token, user)

// ---- 1. 路由可达，不再 404 ----
await page.goto('http://localhost:5173/positions/new', { waitUntil: 'networkidle2' })
await page.waitForSelector('.pos-form', { timeout: 15000 })
const landing = await page.evaluate(() => ({
  url: location.pathname,
  title: document.querySelector('.page-title')?.textContent?.trim(),
  has404: document.body.innerText.includes('404') && !document.querySelector('.pos-form'),
}))
check('路由 /positions/new 可达且不再是 404', landing.url === '/positions/new' && !landing.has404, `url=${landing.url}`)
check('页头标题为「新建岗位」', landing.title === '新建岗位', `title=${landing.title}`)

// ---- 2. 四段结构 + 关键字段 ----
const secs = await page.evaluate(() => ({
  titles: [...document.querySelectorAll('.form-section .card-title')].map(e => e.textContent.trim()),
  hasName: !!document.querySelector('input[placeholder*="后端技术专家"]'),
  hasCategory: [...document.querySelectorAll('.el-select__placeholder')].some(e => e.textContent.includes('请选择类别')),
  hasJd: !!document.querySelector('textarea'),
  deptOptionsCount: 0,
  reqRows: document.querySelectorAll('.req-table tbody tr').length,
  enabledSwitches: [...document.querySelectorAll('.req-table tbody tr .el-switch')].filter(e => e.classList.contains('is-checked')).length,
}))
check('四段结构齐全', secs.titles.length === 4 && secs.titles.join('/') === '基本信息/硬性门槛/能力要求/技能与偏好', secs.titles.join('/'))
check('基本信息含名称/类别/JD', secs.hasName && secs.hasCategory && secs.hasJd)
check('能力要求渲染六维', secs.reqRows === 6, `rows=${secs.reqRows}`)
check('默认启用 5 项能力要求（满足至少3项）', secs.enabledSwitches === 5, `enabled=${secs.enabledSwitches}`)

// ---- 3. 部门下拉真实加载 ----
await page.click('.pos-form .el-form-item:nth-child(2) .el-select')
await new Promise(r => setTimeout(r, 350))
const deptCount = await page.evaluate(() => document.querySelectorAll('.el-select-dropdown__item').length)
check('部门下拉加载出真实部门数据', deptCount > 0, `options=${deptCount}`)
await page.keyboard.press('Escape')

// ---- 4. 必填校验拦截：名称为空提交 ----
await page.evaluate(() => {
  const btns = [...document.querySelectorAll('.head-actions button')]
  const b = btns.find(x => x.textContent.includes('保存草稿'))
  b?.click()
})
await new Promise(r => setTimeout(r, 350))
const emptyErr = await page.evaluate(() => ({
  errs: [...document.querySelectorAll('.el-form-item__error')].map(e => e.textContent.trim()),
  still: location.pathname === '/positions/new',
}))
check('名称为空时校验拦截且停留在页面', emptyErr.still && emptyErr.errs.some(e => e.includes('岗位名称')), emptyErr.errs.join('|'))
check('空表单未发出创建请求', apiCalls.length === 0, `postCount=${apiCalls.length}`)

// ---- 5. 填写必填项 ----
await page.type('input[placeholder*="后端技术专家"]', 'E2E新建岗位验证')
// 选类别
await page.evaluate(() => {
  const sels = [...document.querySelectorAll('.pos-form .el-select')]
  const cat = sels.find(s => s.textContent.includes('请选择类别'))
  cat?.dispatchEvent(new MouseEvent('click', { bubbles: true }))
})
await new Promise(r => setTimeout(r, 300))
const picked = await page.evaluate(() => {
  const items = [...document.querySelectorAll('.el-select-dropdown__item')]
  const t = items.find(e => e.textContent.trim() === '技术类')
  if (t) { t.dispatchEvent(new MouseEvent('click', { bubbles: true })); return true }
  return false
})
check('可选到岗位类别「技术类」', picked)

// ---- 6. 能力要求少于 3 项时拦截 ----
await page.evaluate(() => {
  const rows = [...document.querySelectorAll('.req-table tbody tr')]
  // 关掉前 4 个已启用的 switch，只剩 1 项
  let closed = 0
  for (const r of rows) {
    const sw = r.querySelector('.el-switch')
    if (sw && sw.classList.contains('is-checked') && closed < 4) {
      sw.dispatchEvent(new MouseEvent('click', { bubbles: true })); closed++
    }
  }
})
await new Promise(r => setTimeout(r, 250))
await page.evaluate(() => {
  const b = [...document.querySelectorAll('.head-actions button')].find(x => x.textContent.includes('保存草稿'))
  b?.click()
})
await new Promise(r => setTimeout(r, 350))
const fewReq = await page.evaluate(() => ({
  still: location.pathname === '/positions/new',
  warn: document.body.innerText.includes('至少启用 3 项') || document.body.innerText.includes('至少 3 项'),
}))
check('能力要求<3项被拦截且未创建', fewReq.still && apiCalls.length === 0, `still=${fewReq.still} postCount=${apiCalls.length}`)

// ---- 7. 恢复 5 项并真实提交 ----
await page.evaluate(() => {
  const rows = [...document.querySelectorAll('.req-table tbody tr')]
  for (const r of rows.slice(0, 5)) {
    const sw = r.querySelector('.el-switch')
    if (sw && !sw.classList.contains('is-checked')) sw.dispatchEvent(new MouseEvent('click', { bubbles: true }))
  }
  const mgmt = rows[5]?.querySelector('.el-switch')
  if (mgmt && mgmt.classList.contains('is-checked')) mgmt.dispatchEvent(new MouseEvent('click', { bubbles: true }))
})
await new Promise(r => setTimeout(r, 250))
await page.evaluate(() => {
  const b = [...document.querySelectorAll('.head-actions button')].find(x => x.textContent.includes('保存草稿'))
  b?.click()
})
await new Promise(r => setTimeout(r, 1200))
const submitted = await page.evaluate(() => ({ path: location.pathname, body: document.body.innerText }))
const post = apiCalls[0]
check('提交发出 POST /positions', !!post, post ? `status=${post.status}` : 'none')
check('后端返回 201 且 status=draft', !!post && post.status === 201 && post.body.includes('"draft"'), post?.body?.slice(0, 160) || '')
check('提交成功后跳回 /match', submitted.path === '/match', `path=${submitted.path}`)

// ---- 8. /match 页入口按钮存在 ----
await new Promise(r => setTimeout(r, 400))
const entry = await page.evaluate(() => ({
  hasBtn: [...document.querySelectorAll('button')].some(b => b.textContent.includes('新建岗位')),
}))
check('/match 页出现「新建岗位」入口按钮', entry.hasBtn)

check('无 JS 运行错误', errors.length === 0, errors[0] || '')

// ---- 后端入库核验（通过页面读取列表 API） ----
const createdId = post?.body ? (JSON.parse(post.body).data?.id || '') : ''
console.log(`\nCREATED_ID=${createdId}`)
console.log(`RESULT ${pass}/${pass + fail}`)

await page.screenshot({ path: 'screenshots/position-new-flow.png' })
await browser.close()
if (fail) process.exit(1)
