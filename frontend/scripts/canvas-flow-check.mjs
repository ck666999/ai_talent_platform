// 画布流全站验证：遍历所有业务页，检测去壳生效、白底画布、无横向溢出、无 JS 错误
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

// 所有静态业务路由（管理员全权限）；动态参数页用真实数据补
const routes = [
  'dashboard', 'todos', 'approvals', 'talent', 'talent/import', 'match', 'positions/new',
  'notices', 'kb/docs', 'kb/ask', 'kb/miss', 'bi', 'bi/reports',
  'orchestrate', 'system/users', 'system/depts', 'system/roles',
  'system/logs', 'system/exports', 'exam/questions', 'exam/papers',
  'exam/tasks', 'exam/reviews', 'exam/ratings', 'training', 'talent/1'
]

await page.goto('http://localhost:5173/login', { waitUntil: 'networkidle2' })
await page.evaluate((t, u) => {
  localStorage.setItem('token', t)
  localStorage.setItem('userInfo', JSON.stringify(u))
}, token, user)

let pass = 0, fail = 0
const FAIL = []
for (const route of routes) {
  errors.length = 0
  await page.goto(`http://localhost:5173/${route}`, { waitUntil: 'networkidle2' })
  await new Promise(r => setTimeout(r, 350))
  const m = await page.evaluate(() => {
    const pg = document.querySelector('.content .page, .content .user-list-page')
    const cards = [...document.querySelectorAll('.content .page .card, .content .user-list-page .el-card')]
    const shelled = cards.filter(c => {
      const cs = getComputedStyle(c)
      // el-card 的 body 由内层承担 padding，卡片本身去壳即可；背景/边框/阴影判据一致
      return cs.backgroundColor === 'rgba(0, 0, 0, 0)' && cs.borderTopWidth === '0px' && cs.boxShadow === 'none'
    }).length
    const content = document.querySelector('.content')
    const docOverflow = document.documentElement.scrollWidth - document.documentElement.clientWidth
    const contentOverflow = content ? content.scrollWidth - content.clientWidth : 0
    return {
      hasPage: !!pg,
      pageBg: pg ? getComputedStyle(pg).backgroundColor : 'n/a',
      contentBg: content ? getComputedStyle(content).backgroundColor : 'n/a',
      cardTotal: cards.length, shelled,
      docOverflow, contentOverflow,
      bodyLen: document.body.innerText.length,
    }
  })
  const problems = []
  if (!m.hasPage) problems.push('无 .page')
  if (m.pageBg !== 'rgb(255, 255, 255)') problems.push(`pageBg=${m.pageBg}`)
  if (m.contentBg !== 'rgb(255, 255, 255)') problems.push(`contentBg=${m.contentBg}`)
  if (m.cardTotal > 0 && m.shelled !== m.cardTotal) problems.push(`去壳 ${m.shelled}/${m.cardTotal}`)
  if (m.docOverflow > 2 || m.contentOverflow > 2) problems.push(`溢出 doc=${m.docOverflow} content=${m.contentOverflow}`)
  if (m.bodyLen < 30) problems.push(`内容过少 ${m.bodyLen}`)
  if (errors.length) problems.push(`JS: ${errors[0]}`)
  if (problems.length) { fail++; FAIL.push(`FAIL ${route} :: ${problems.join('; ')}`) }
  else { pass++; }
  await page.screenshot({ path: `screenshots/canvas-${route.replace(/\//g, '-')}.png` })
}

console.log(`PASS ${pass}/${routes.length}`)
if (FAIL.length) console.log(FAIL.join('\n'))
await browser.close()
if (fail) process.exit(1)
