// 工作台数据卡空白回归：验证 grid 卡片按内容自适应、无等高拉伸空白、功能与去壳未受影响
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

await page.goto('http://localhost:5173/login', { waitUntil: 'networkidle2' })
await page.evaluate((t, u) => {
  localStorage.setItem('token', t)
  localStorage.setItem('userInfo', JSON.stringify(u))
}, token, user)
await page.goto('http://localhost:5173/dashboard', { waitUntil: 'networkidle2' })
await page.waitForSelector('.data-card', { timeout: 15000 })
await new Promise(r => setTimeout(r, 500))

const m = await page.evaluate(() => {
  const grid = document.querySelector('.grid')
  const cards = [...document.querySelectorAll('.data-card')]
  const info = cards.map(c => {
    const r = c.getBoundingClientRect()
    const body = c.querySelector('.card-body')
    const inner = c.querySelector('.card-body-inner')
    const br = body?.getBoundingClientRect()
    const ir = inner?.getBoundingClientRect()
    const cs = getComputedStyle(c)
    return {
      title: c.querySelector('.card-title')?.textContent?.trim() || '',
      h: Math.round(r.height),
      wasted: br && ir ? Math.round(br.height - ir.height) : null,
      bg: cs.backgroundColor, border: cs.borderTopWidth, shadow: cs.boxShadow
    }
  })
  const overflow = document.documentElement.scrollWidth - document.documentElement.clientWidth
  return { alignItems: grid ? getComputedStyle(grid).alignItems : 'n/a', cards: info, overflow,
    bodyLen: document.body.innerText.length }
})

let pass = 0, fail = 0
const check = (name, ok, extra = '') => {
  if (ok) { pass++; console.log(`PASS ${name}${extra ? ' :: ' + extra : ''}`) }
  else { fail++; console.log(`FAIL ${name}${extra ? ' :: ' + extra : ''}`) }
}

const metric = m.cards.filter(c => c.title === '在职与净增' || c.title === '流失率' || c.title === '测评覆盖率')
const heat = m.cards.find(c => c.title === '能力缺口热力图')

check('grid 卡片按内容自适应（align-items=start）', m.alignItems === 'start', `alignItems=${m.alignItems}`)
check('渲染出 4 张数据卡', m.cards.length === 4, `count=${m.cards.length}`)
check('数值卡无等高拉伸大空白（wasted<50px）', metric.every(c => c.wasted !== null && c.wasted < 50),
  metric.map(c => `${c.title}=${c.wasted}px`).join(', '))
if (heat) check('热力图保持自然高度（不被压扁）', heat.h >= 180, `heatH=${heat.h}`)
check('数值卡明显矮于热力图（不再被拉平）', metric.every(c => heat && c.h < heat.h),
  metric.map(c => `${c.title}=${c.h}`).join(', ') + (heat ? ` vs heat=${heat.h}` : ''))
check('卡片仍去壳（透明/无边框/无阴影）',
  m.cards.every(c => c.bg === 'rgba(0, 0, 0, 0)' && c.border === '0px' && c.shadow === 'none'))
check('无横向溢出', m.overflow <= 2, `overflow=${m.overflow}px`)
check('页面内容正常渲染（无大面积缺失）', m.bodyLen > 300, `bodyLen=${m.bodyLen}`)
check('数值与关键文案保留',
  m.cards.some(c => c.title === '在职与净增') && m.cards.some(c => c.title === '能力缺口热力图'))
check('无 JS 运行错误', errors.length === 0, errors[0] || '')

// hover 不再浮起白卡（用户截图根因）：鼠标移到首卡，阴影/位移必须为 none
await page.mouse.move(5, 5)
await new Promise(r => setTimeout(r, 120))
const cardBox = await page.evaluate(() => {
  const r = document.querySelector('.data-card').getBoundingClientRect()
  return { x: r.x + r.width / 2, y: r.y + r.height / 2 }
})
await page.mouse.move(cardBox.x, cardBox.y)
await new Promise(r => setTimeout(r, 250))
const hov = await page.evaluate(() => {
  const cs = getComputedStyle(document.querySelector('.data-card'))
  return { shadow: cs.boxShadow, transform: cs.transform, bg: cs.backgroundColor }
})
check('hover 无白卡阴影（refresh 后不再浮现）', hov.shadow === 'none', `shadow=${hov.shadow}`)
check('hover 无上浮位移', hov.transform === 'none', `transform=${hov.transform}`)
check('hover 仍有轻量底色反馈', hov.bg === 'rgb(243, 244, 246)', `bg=${hov.bg}`)
await page.mouse.move(5, 5)

await page.screenshot({ path: 'screenshots/dashboard-cards-fixed.png' })
console.log(`\nRESULT ${pass}/${pass + fail}`)
await browser.close()
if (fail) process.exit(1)
