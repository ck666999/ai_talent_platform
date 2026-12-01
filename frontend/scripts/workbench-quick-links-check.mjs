// 工作台入口映射验证（方案 1 最小改动）：
// 只把 /exam/tasks/new、/kb 改为已注册的真实路由 /exam/tasks、/kb/docs，
// 不新增页面、不改前端路由。验证源码、接口下发、以及从工作台真实点击落地。
import puppeteer from 'puppeteer-core'
import { readFileSync } from 'node:fs'

// 运行约定：在 frontend/ 目录执行 `node scripts/workbench-quick-links-check.mjs`
const sess = JSON.parse(readFileSync('../backend/.session.json', 'utf-8'))
const token = sess.token || sess.access_token
const user = sess.user || {}
const src = readFileSync('../backend/app/services/workbench_service.py', 'utf-8')
const routerSrc = readFileSync('./src/router/index.ts', 'utf-8')

let pass = 0, fail = 0
const check = (name, ok, extra = '') => {
  if (ok) { pass++; console.log(`PASS ${name}${extra ? ' :: ' + extra : ''}`) }
  else { fail++; console.log(`FAIL ${name}${extra ? ' :: ' + extra : ''}`) }
}

// ---------- 1. 源码级：覆盖所有角色布局（含 admin home 不返回的 team_gap_top3） ----------
check('源码已无 /exam/tasks/new 残留', !src.includes('/exam/tasks/new'))
check('源码已无独立 /kb 残留', !src.includes('"kb": ("知识库", "/kb"'))
check('launch_exam 指向 /exam/tasks', src.includes('"launch_exam": ("发起测评", "/exam/tasks", "exam:task")'))
check('kb 指向 /kb/docs', src.includes('"kb": ("知识库", "/kb/docs", "kb:read")'))
const emptyExam = (src.match(/"emptyAction": \{"text": "发起测评", "url": "\/exam\/tasks"\}/g) || []).length
check('3 处空状态动作均指向 /exam/tasks', emptyExam === 3, `count=${emptyExam}`)
check('前端路由表未新增 exam/tasks/new 或独立 /kb（方案 1 边界）',
  !routerSrc.includes("path: 'exam/tasks/new'") && !routerSrc.includes("path: 'kb'"))
check('前端路由表仍保留 positions/new（上次改动无回归）', routerSrc.includes("path: 'positions/new'"))

const browser = await puppeteer.launch({
  executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless: 'new', args: ['--no-sandbox'],
})
const page = await browser.newPage()
await page.setViewport({ width: 1440, height: 900 })
const errors = []
page.on('pageerror', e => errors.push(String(e)))
page.on('console', m => { if (m.type() === 'error') errors.push(m.text()) })

await page.goto('http://localhost:5173/login', { waitUntil: 'networkidle2' })
await page.evaluate((t, u) => {
  localStorage.setItem('token', t)
  localStorage.setItem('userInfo', JSON.stringify(u))
}, token, user)

// ---------- 2. 接口下发：走前端同源 proxy，与实际消费路径一致 ----------
await page.goto('http://localhost:5173/dashboard', { waitUntil: 'networkidle2' })
await page.waitForSelector('.quick .quick-item', { timeout: 15000 })
const home = await page.evaluate(async (t) => {
  const r = await fetch('/api/v1/workbench/home', { headers: { Authorization: 'Bearer ' + t } })
  return (await r.json()).data
}, token)
const quick = home.sections.find(s => s.section === 'quick').cards
const dataCards = home.sections.find(s => s.section === 'data').cards
const allUrls = [...quick.map(q => q.url), ...dataCards.map(c => c.emptyState.action.url)]
check('home 仍下发 4 个快捷入口（权限过滤未变）', quick.length === 4, `count=${quick.length}`)
check('home 下发的 url 无 /exam/tasks/new', !allUrls.includes('/exam/tasks/new'))
check('home 下发的 url 无独立 /kb', !allUrls.includes('/kb'))
check('home launch_exam = /exam/tasks', quick.find(q => q.key === 'launch_exam')?.url === '/exam/tasks')
check('home kb = /kb/docs', quick.find(q => q.key === 'kb')?.url === '/kb/docs')
check('home new_position 仍 = /positions/new（无回归）', quick.find(q => q.key === 'new_position')?.url === '/positions/new')
check('home 空状态动作均无 404 路径', !dataCards.some(c => c.emptyState.action.url === '/exam/tasks/new'),
  `urls=${dataCards.map(c => c.emptyState.action.url).join(',')}`)

// ---------- 3. 真实点击：从工作台快捷入口落地 ----------
const clickQuick = async (label, expected, expectedTitle, assertFn, desc) => {
  await page.goto('http://localhost:5173/dashboard', { waitUntil: 'networkidle2' })
  await page.waitForSelector('.quick .quick-item', { timeout: 15000 })
  const idx = await page.evaluate(
    (l) => [...document.querySelectorAll('.quick .quick-item')].findIndex(e => e.textContent.trim() === l),
    label,
  )
  if (idx < 0) { check(desc, false, `未找到快捷入口「${label}」`); return }
  await page.click(`.quick .quick-item:nth-child(${idx + 1})`)
  await page.waitForFunction((p) => location.pathname === p, { timeout: 15000 }, expected)
  // 路由地址变化早于异步组件渲染，必须等目标页标题出现，否则读到的是工作台残留 DOM
  await page.waitForFunction((t) => {
    const h = document.querySelector('.page-title')
    return !!h && h.textContent.trim() === t
  }, { timeout: 15000 }, expectedTitle)
  const r = await page.evaluate(() => ({
    url: location.pathname,
    notfound: !!document.querySelector('.notfound'),
    title: document.querySelector('.page-title')?.textContent?.trim() || '',
    bodyText: (document.body.innerText || '').replace(/\s+/g, ' '),
    hasPosForm: !!document.querySelector('.pos-form'),
  }))
  check(desc, !r.notfound && r.url === expected && assertFn(r),
    `url=${r.url} title=${r.title} notfound=${r.notfound}`)
}

await clickQuick('发起测评', '/exam/tasks', '发起测评',
  (r) => r.title === '发起测评' && r.bodyText.includes('发起新测评'),
  '点击「发起测评」落地 /exam/tasks（非 404，业务内容完整）')
await clickQuick('知识库', '/kb/docs', '知识库',
  (r) => r.title === '知识库' && r.bodyText.includes('上传文档'),
  '点击「知识库」落地 /kb/docs（非 404，业务内容完整）')
await clickQuick('新建岗位', '/positions/new', '新建岗位',
  (r) => r.title === '新建岗位' && r.hasPosForm,
  '点击「新建岗位」落地 /positions/new（无回归）')

// ---------- 4. 边界说明：孤立路径手输仍 404，但已无任何入口指向 ----------
for (const p of ['/exam/tasks/new', '/kb']) {
  await page.goto('http://localhost:5173' + p, { waitUntil: 'networkidle2' })
  const r = await page.evaluate(() => ({
    url: location.pathname, notfound: !!document.querySelector('.notfound'),
  }))
  check(`孤立路径 ${p} 手输仍 404（方案 1 不新增页面，预期）`, r.notfound && !allUrls.includes(p),
    `url=${r.url} notfound=${r.notfound}`)
}

check('全程无 JS 运行时错误', errors.length === 0, errors.slice(0, 2).join(' | '))

await browser.close()
console.log(`\nRESULT ${pass} PASS / ${fail} FAIL`)
process.exit(fail ? 1 : 0)
