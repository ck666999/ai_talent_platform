/**
 * 权限展示端到端验证（使用真实测试账号「测试账号 / default1234」）
 * 运行：cd frontend && node scripts/permission-gate-e2e.mjs
 *
 * 覆盖：
 * 1. 测试账号登录成功，perms 含 auth:apply/position:read/talent:read，不含 match:compute/auth:approve/talent:import
 * 2. /match     —— 不发起匹配列表请求、无「重新计算」、无档位筛选、显示只读空态
 * 3. /approvals —— 显示「提交权限申请」、无「待审批（全部）」
 * 4. /talent    —— 空态按权限给授权范围说明，不提示导入
 * 5. 管理员账号回归 —— /match 仍有重新计算、审批页仍有待审批 tab、talent 空态仍提示导入
 */
import puppeteer from 'puppeteer-core'

const API = 'http://127.0.0.1:8013/api/v1'
const WEB = 'http://localhost:5173'
const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe'
const PASS = [], FAIL = []
const check = (n, ok, d) => (ok ? PASS : FAIL).push(`${ok ? 'PASS' : 'FAIL'} ${n}${d ? ' :: ' + d : ''}`)

async function login(username, password) {
  const r = await fetch(`${API}/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  })
  const body = await r.json()
  if (r.status !== 200 || body?.code !== 0) throw new Error(`login ${username} failed: ${r.status} ${JSON.stringify(body)}`)
  return { token: body.data.access_token, user: body.data.user }
}

const browser = await puppeteer.launch({ executablePath: CHROME, headless: 'new', args: ['--no-sandbox'] })

async function openAs(session, path, watch = []) {
  const page = await browser.newPage()
  const hits = []
  page.on('request', (req) => {
    const u = req.url()
    if (watch.some((w) => u.includes(w))) hits.push(u.replace(API, ''))
  })
  await page.goto(`${WEB}/login`, { waitUntil: 'networkidle2' })
  await page.evaluate((t, u) => {
    localStorage.setItem('token', t)
    localStorage.setItem('refreshToken', '')
    localStorage.setItem('userInfo', JSON.stringify(u))
  }, session.token, session.user)
  await page.goto(WEB + path, { waitUntil: 'networkidle2' })
  await new Promise((r) => setTimeout(r, 600))
  return { page, hits }
}

try {
  // ---------- 1. 真实登录 ----------
  const tester = await login('测试账号', 'default1234')
  const perms = tester.user.perms || []
  check('测试账号登录成功', !!tester.token, `username=${tester.user.username} role=${tester.user.role_code}`)
  check('持有 auth:apply', perms.includes('auth:apply'), perms.join(','))
  check('持有 position:read', perms.includes('position:read'))
  check('持有 talent:read', perms.includes('talent:read'))
  check('不含 match:compute', !perms.includes('match:compute'))
  check('不含 auth:approve', !perms.includes('auth:approve'))
  check('不含 talent:import', !perms.includes('talent:import'))

  // ---------- 2. /match ----------
  {
    const { page, hits } = await openAs(tester, '/match', ['/api/v1/match'])
    const txt = await page.evaluate(() => document.body.innerText)
    const btns = await page.evaluate(() => [...document.querySelectorAll('button')].map((b) => b.innerText.trim()))
    check('匹配页不发匹配列表/计算请求', hits.length === 0, hits.join(','))
    check('匹配页无「重新计算」按钮', !btns.some((b) => b.includes('重新计算')), btns.join('/'))
    check('匹配页无档位筛选占位', !txt.includes('全部档位'))
    check('匹配页显示只读空态', txt.includes('当前账号可查看岗位列表'))
    check('匹配页仍显示岗位列表（只读）', txt.includes('岗位') && txt.includes('demo_高级后端开发工程师'))
    check('匹配页无 403 弹窗', !txt.includes('无权限访问该资源'))
    await page.screenshot({ path: 'screenshots/impl-perm-match-employee.png', fullPage: true })
    await page.close()
  }

  // ---------- 3. /approvals ----------
  {
    const { page } = await openAs(tester, '/approvals')
    const txt = await page.evaluate(() => document.body.innerText)
    const btns = await page.evaluate(() => [...document.querySelectorAll('button')].map((b) => b.innerText.trim()))
    check('审批页显示「提交权限申请」', btns.some((b) => b.includes('提交权限申请')), btns.join('/'))
    check('审批页无「待审批（全部）」tab', !txt.includes('待审批（全部）'))
    check('审批页无审批操作按钮', !btns.some((b) => b === '通过' || b === '驳回'))
    await page.screenshot({ path: 'screenshots/impl-perm-approvals-employee.png', fullPage: true })
    await page.close()
  }

  // ---------- 4. /talent ----------
  {
    const { page } = await openAs(tester, '/talent')
    const txt = await page.evaluate(() => document.body.innerText)
    check('档案页无「先导入简历」误导', !txt.includes('先导入一批简历'))
    check('档案页显示授权范围说明', txt.includes('当前账号仅可查看授权范围内的档案'))
    check('档案页无「导入简历」按钮', !txt.includes('导入简历'))
    await page.screenshot({ path: 'screenshots/impl-perm-talent-employee.png', fullPage: true })
    await page.close()
  }

  // ---------- 5. 管理员回归 ----------
  const admin = await login('admin', 'demo1234')
  {
    const { page, hits } = await openAs(admin, '/match', ['/api/v1/match'])
    const txt = await page.evaluate(() => document.body.innerText)
    check('管理员 /match 仍请求匹配列表', hits.some((h) => h.includes('/api/v1/match')), hits.join(','))
    check('管理员 /match 仍有重新计算按钮', txt.includes('重新计算'))
    check('管理员 /match 仍有档位筛选', txt.includes('全部档位'))
    await page.close()
  }
  {
    const { page } = await openAs(admin, '/approvals')
    const txt = await page.evaluate(() => document.body.innerText)
    check('管理员审批页仍有待审批 tab', txt.includes('待审批（全部）'))
    check('管理员审批页仍有提交申请按钮', txt.includes('提交权限申请'))
    await page.close()
  }
  {
    const { page } = await openAs(admin, '/talent')
    const txt = await page.evaluate(() => document.body.innerText)
    check('管理员档案页仍有导入入口', txt.includes('导入简历'))
    await page.close()
  }
} finally {
  await browser.close()
}

console.log(PASS.join('\n'))
if (FAIL.length) { console.log('\n' + FAIL.join('\n')); process.exit(1) }
console.log(`\n${PASS.length}/${PASS.length + FAIL.length} PASS`)
