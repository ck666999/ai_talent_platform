/**
 * 用户删除功能端到端验证（契约 1.6.1）
 * 运行：cd frontend && node scripts/user-delete-check.mjs
 *
 * 覆盖：静态契约一致性、权限 403、自我保护 40901、UI 真实点击删除、
 *       刷新不复现、重复删除 404、旧 token 失效、无 JS 错误。
 * 副作用：创建一个 e2e_del_* 临时账号并在 UI 中删除；脚本输出 TEMP_ID，
 *         由调用方用后端脚本精确物理清理（本脚本不直接连数据库）。
 */
import puppeteer from 'puppeteer-core'
import { readFileSync, existsSync } from 'node:fs'
import { join } from 'node:path'
import { tmpdir } from 'node:os'

const BASE = 'http://localhost:5173/api/v1'
const ROOT = '..'
const sess = JSON.parse(readFileSync(join(ROOT, 'backend/.session.json'), 'utf-8'))
const token = sess.token || sess.access_token
const user = sess.user || {}
const authHeaders = { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }

let pass = 0
let fail = 0
const check = (name, ok, detail = '') => {
  if (ok) { pass++; console.log(`  PASS  ${name}`) }
  else { fail++; console.log(`  FAIL  ${name}${detail ? ' | ' + detail : ''}`) }
}

const call = async (path, opts = {}) => {
  const r = await fetch(BASE + path, {
    ...opts,
    headers: { ...authHeaders, ...(opts.headers || {}) },
  })
  let body = null
  try { body = await r.json() } catch { /* 忽略非 JSON 响应 */ }
  return { status: r.status, body }
}

// ---------- 1. 静态：占位逻辑移除 + 前后端/契约一致 ----------
const vueSrc = readFileSync(join(ROOT, 'frontend/src/views/system/users.vue'), 'utf-8')
const apiSrc = readFileSync(join(ROOT, 'frontend/src/api/user.ts'), 'utf-8')
const pySrc = readFileSync(join(ROOT, 'backend/app/routers/users.py'), 'utf-8')
check('页面「删除功能开发中」占位提示已移除', !vueSrc.includes('删除功能开发中'))
check('页面删除按钮改调真实 API', vueSrc.includes('deleteUserApi(row.id)'))
check('前端 api/user.ts 已封装 deleteUser', apiSrc.includes('export function deleteUser'))
check('后端 users.py 已注册 DELETE 路由', pySrc.includes('@router.delete("/{user_id}"'))
const contractPath = join(process.cwd(), '../../../任务/接口契约_38个核心接口.md')
if (existsSync(contractPath)) {
  const c = readFileSync(contractPath, 'utf-8')
  check('契约已新增 1.6.1 DELETE /users/{id}', c.includes('## 1.6.1 DELETE /users/{id}'))
  const sec14 = c.split('## 1.4 GET /users')[1]?.split('## 1.5')[0] || ''
  check('1.4 段落已移除「系统不提供删除用户」旧约束', !sec14.includes('系统不提供删除用户'))
  check('1.4 已写明删除入口', sec14.includes('DELETE /users/{id}'))
} else {
  console.log('  SKIP  契约文档未找到：' + contractPath)
}

// ---------- 2. 准备：创建临时账号、拿低权限 token ----------
const suffix = Math.random().toString(36).slice(2, 8)
const username = `e2e_del_${suffix}`
const password = 'Test@12345'
let tempId = null

const created = await call('/users', {
  method: 'POST',
  headers: { 'Idempotency-Key': `e2e-del-${Date.now()}` },
  body: JSON.stringify({
    username,
    real_name: 'E2E删除验证',
    phone: '',
    email: '',
    dept_id: '',
    role_codes: ['employee'],
    init_password: password,
  }),
})
check('创建临时测试账号（POST /users → 201）', created.status === 201 && !!created.body?.data?.id,
  `status=${created.status} body=${JSON.stringify(created.body).slice(0, 160)}`)
tempId = Number(created.body?.data?.id)
if (!tempId) {
  console.log('\nRESULT 中止：临时账号创建失败，无法继续')
  process.exit(1)
}

const before = await call('/users?page=1&page_size=20')
check('删除前 GET /users 含临时账号',
  (before.body?.data?.list || []).some(u => u.username === username))

const lowLogin = await fetch(BASE + '/auth/login', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ username: 'zhangsan', password: 'demo1234' }),
})
const lowToken = (await lowLogin.json())?.data?.access_token
const denied = await fetch(`${BASE}/users/${tempId}`, {
  method: 'DELETE', headers: { Authorization: `Bearer ${lowToken}` },
})
check('无 user:write 权限时 DELETE 返回 403', denied.status === 403, `status=${denied.status}`)

const selfDel = await call(`/users/${user.id}`, { method: 'DELETE' })
check('不能删除当前登录账号（409 / 40901）',
  selfDel.status === 409 && String(selfDel.body?.code) === '40901',
  `status=${selfDel.status} body=${JSON.stringify(selfDel.body).slice(0, 120)}`)

// 删除前先用临时账号登录，留一个「旧 token」用于验证删除后立即失效
const tmpLogin = await fetch(BASE + '/auth/login', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ username, password }),
})
const tmpToken = (await tmpLogin.json())?.data?.access_token
check('临时账号删除前可正常登录', !!tmpToken)

// ---------- 3. UI：真实点击「删除」 ----------
const browser = await puppeteer.launch({
  executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless: 'new',
  args: ['--no-sandbox'],
})
let jsErrors = []
try {
  const page = await browser.newPage()
  await page.setViewport({ width: 1440, height: 900 })
  page.on('pageerror', e => jsErrors.push(String(e)))
  await page.goto('http://localhost:5173/login', { waitUntil: 'networkidle2' })
  await page.evaluate((t, u) => {
    localStorage.setItem('token', t)
    localStorage.setItem('userInfo', JSON.stringify(u))
  }, token, user)
  await page.goto('http://localhost:5173/system/users', { waitUntil: 'networkidle2' })
  await page.waitForSelector('.el-table__body-wrapper .el-table__row', { timeout: 15000 })

  const readTotal = () => page.evaluate(() =>
    Number((document.querySelector('.el-pagination__total')?.textContent || '').replace(/\D/g, '') || 0))
  const hasRow = (name) => page.evaluate((n) =>
    [...document.querySelectorAll('.el-table__body-wrapper .el-table__row')]
      .some(r => r.innerText.includes(n)), name)

  const totalBefore = await readTotal()
  check('页面列表可见临时账号', await hasRow(username), `total=${totalBefore}`)

  let dialogText = ''
  page.once('dialog', async d => { dialogText = d.message(); await d.accept() })
  await page.evaluate((name) => {
    const row = [...document.querySelectorAll('.el-table__body-wrapper .el-table__row')]
      .find(r => r.innerText.includes(name))
    const btn = [...(row?.querySelectorAll('button') || [])]
      .find(b => b.innerText.trim() === '删除')
    btn?.click()
  }, username)

  await page.waitForFunction((name) =>
    ![...document.querySelectorAll('.el-table__body-wrapper .el-table__row')]
      .some(r => r.innerText.includes(name)), { timeout: 15000 }, username)
  check('点击「删除」并确认后，列表立即移除该账号', true)
  check('二次确认包含账号与「不可恢复」提示',
    dialogText.includes(username) && dialogText.includes('不可恢复'),
    dialogText.slice(0, 90))
  check('页面不再出现「开发中」提示', !(await page.evaluate(() => document.body.innerText.includes('删除功能开发中'))))

  await page.reload({ waitUntil: 'networkidle2' })
  await page.waitForSelector('.el-table__body-wrapper .el-table__row', { timeout: 15000 })
  check('刷新页面后不再出现（软删除持久生效）', !(await hasRow(username)))
  const totalAfter = await readTotal()
  check('分页总数 -1', totalAfter === totalBefore - 1, `${totalBefore} → ${totalAfter}`)
  check('页面无 JS 错误', jsErrors.length === 0, jsErrors.join(' | ').slice(0, 200))

  await page.screenshot({ path: join(tmpdir(), 'user-delete-fixed.png') })
} finally {
  await browser.close()
}

// ---------- 4. API / 数据层复核 ----------
const after = await call('/users?page=1&page_size=20')
check('GET /users 不再返回该账号',
  !(after.body?.data?.list || []).some(u => u.username === username))
const again = await call(`/users/${tempId}`, { method: 'DELETE' })
check('重复删除返回 404 / 40401',
  again.status === 404 && String(again.body?.code) === '40401',
  `status=${again.status} body=${JSON.stringify(again.body).slice(0, 120)}`)
const oldTokenRes = await fetch(BASE + '/users', {
  headers: { Authorization: `Bearer ${tmpToken}` },
})
check('被删账号的旧 token 立即失效（403）', oldTokenRes.status === 403, `status=${oldTokenRes.status}`)

console.log(`\nTEMP_ID=${tempId} TEMP_USERNAME=${username}`)
console.log(`RESULT ${pass}/${pass + fail} PASS`)
if (fail > 0) process.exitCode = 1
