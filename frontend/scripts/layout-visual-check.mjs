// 内部布局视觉重构验证：视觉生效 + 全站无溢出 + 关键功能回归
import puppeteer from 'puppeteer-core'
import { readFileSync } from 'node:fs'
const sess = JSON.parse(readFileSync('../backend/.session.json', 'utf-8'))
const browser = await puppeteer.launch({
  executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless: 'new', args: ['--no-sandbox'],
})
const PASS = [], FAIL = []
const check = (n, ok, d) => (ok ? PASS : FAIL).push(`${ok ? 'PASS' : 'FAIL'} ${n}${d ? ' :: ' + d : ''}`)
const page = await browser.newPage()
const errors = []
page.on('pageerror', e => errors.push(String(e).slice(0, 120)))
await page.setViewport({ width: 1440, height: 900 })
await page.goto('http://localhost:5173/login', { waitUntil: 'networkidle2' })
await page.evaluate((t, u) => {
  localStorage.setItem('token', t)
  localStorage.setItem('userInfo', JSON.stringify(u))
}, sess.token, sess.user)
await page.goto('http://localhost:5173/dashboard', { waitUntil: 'networkidle2' })
await page.waitForFunction(() => document.querySelectorAll('.el-menu-item').length > 0, { timeout: 15000 })

const visual = await page.evaluate(() => {
  const topbar = document.querySelector('.topbar')
  const sidebar = document.querySelector('.sidebar')
  const content = document.querySelector('.content')
  const active = document.querySelector('.el-menu-item.is-active')
  const ts = getComputedStyle(topbar)
  const as = active ? getComputedStyle(active) : null
  return {
    topbarTranslucent: ts.backgroundColor.includes('0.86') || ts.backdropFilter.includes('blur'),
    sidebarBg: getComputedStyle(sidebar).backgroundColor,
    contentBg: getComputedStyle(content).backgroundColor,
    activeGradient: as ? as.backgroundImage.includes('gradient') : false,
    activeBar: active ? !!getComputedStyle(active, '::before').content : false,
  }
})
check('顶栏毛玻璃生效', visual.topbarTranslucent)
check('侧栏背景为纯白', visual.sidebarBg === 'rgb(255, 255, 255)', visual.sidebarBg)
// 全站「画布流」推广后内容区改为纯白连续画布（原浅灰 #f5f7fb 为 v3 旧规范）
check('内容区为纯白画布流', visual.contentBg === 'rgb(255, 255, 255)', visual.contentBg)
check('选中菜单渐变浅底生效', visual.activeGradient)
check('选中菜单左侧指示条存在', visual.activeBar)

// 多页面横向溢出巡检
const routes = ['/dashboard', '/todos', '/talent/list', '/match', '/kb/docs', '/bi', '/system/logs']
for (const r of routes) {
  await page.goto(`http://localhost:5173${r}`, { waitUntil: 'networkidle2' })
  const o = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  check(`${r} 无横向溢出`, o <= 0, `overflow=${o}px`)
}

// 关键功能回归：待办角标对齐（上次修复成果不能被破坏）
await page.goto('http://localhost:5173/todos', { waitUntil: 'networkidle2' })
await page.waitForFunction(() => {
  const e = document.querySelector('.menu-badge .el-badge__content')
  return e && e.getBoundingClientRect().width > 0
}, { timeout: 15000 })
const badge = await page.evaluate(() => {
  const label = document.querySelector('.menu-label')
  const b = label.querySelector('.menu-badge .el-badge__content')
  const texts = [...label.childNodes].filter(n => n.nodeType === Node.TEXT_NODE && n.textContent.trim())
  const r = document.createRange(); r.selectNodeContents(texts[0])
  const tr = r.getBoundingClientRect(), br = b.getBoundingClientRect()
  return Math.abs((br.top + br.bottom) / 2 - (tr.top + tr.bottom) / 2)
})
check('待办角标仍与文字居中（上次修复未回退）', badge <= 2, `中线差=${badge.toFixed(1)}px`)

// 折叠态无溢出
await page.goto('http://localhost:5173/dashboard', { waitUntil: 'networkidle2' })
await page.evaluate(() => localStorage.setItem('layout:collapsed', '1'))
await page.reload({ waitUntil: 'networkidle2' })
const col = await page.evaluate(() => ({
  overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
  w: document.querySelector('.sidebar').getBoundingClientRect().width,
}))
check('折叠态侧栏收窄且无溢出', col.overflow <= 0 && col.w < 80, `w=${col.w}px overflow=${col.overflow}px`)
check('无 JS 运行时错误', errors.length === 0, errors.join(' | '))

await page.evaluate(() => localStorage.setItem('layout:collapsed', '0'))
await page.reload({ waitUntil: 'networkidle2' })
await page.screenshot({ path: 'screenshots/layout-redesign.png', fullPage: false })
await page.setViewport({ width: 375, height: 812 })
await page.reload({ waitUntil: 'networkidle2' })
await page.screenshot({ path: 'screenshots/layout-redesign-mobile.png', fullPage: false })

await browser.close()
console.log(PASS.join('\n'))
if (FAIL.length) { console.log(FAIL.join('\n')); process.exit(1) }
console.log(`${PASS.length}/${PASS.length + FAIL.length} PASS`)
