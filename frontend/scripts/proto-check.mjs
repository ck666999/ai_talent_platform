import puppeteer from 'puppeteer-core'
const browser = await puppeteer.launch({
  executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless: 'new', args: ['--no-sandbox'],
})
const page = await browser.newPage()
const errors = []
page.on('pageerror', e => errors.push('PAGEERROR: ' + e))
page.on('console', m => { if (m.type() === 'error') errors.push('CONSOLE: ' + m.text()) })
await page.setViewport({ width: 1280, height: 900 })
await page.goto('file:///D:/ck666999/ck666_999/AI0824%E7%AC%94%E8%AE%B0/%E4%BB%BB%E5%8A%A1/%E6%9C%88%E5%BA%A6%E6%8A%A5%E5%91%8A%E9%A1%B5_%E4%BC%98%E5%8C%96%E5%8E%9F%E5%9E%8B_v1.html', { waitUntil: 'networkidle2' })

// 1) 点击「一键生成」
await page.click('#genBtn')
await new Promise(r => setTimeout(r, 1600))
const drawerOpen = await page.$eval('#device', el => el.classList.contains('open'))
console.log('生成后抽屉打开:', drawerOpen)
const rows = await page.$$eval('#tbody tr', els => els.length)
console.log('生成后表格行数:', rows)

// 2) 表格内点导出
await page.$$eval('#tbody .op-sub', els => els[0].click())
await new Promise(r => setTimeout(r, 1100))
const toasts = await page.$$eval('.toast', els => els.map(e => e.textContent))
console.log('toast:', toasts)

// 3) 切换手机视口
await page.click('#vwMob')
await new Promise(r => setTimeout(r, 400))
const mobVisible = await page.$eval('.mob-list', el => getComputedStyle(el).display)
const tblVisible = await page.$eval('.tbl-wrap', el => getComputedStyle(el).display)
console.log('手机视口: 卡片列表', mobVisible, '/ 表格', tblVisible)

// 4) 期间切换与重复提醒
await page.click('#picker')
await new Promise(r => setTimeout(r, 300))
const dup = await page.$eval('#dupWarn', el => el.classList.contains('show'))
console.log('2026-12 无重复提醒(应false):', dup)
await page.click('#picker')
await new Promise(r => setTimeout(r, 300))
console.log('切回 2026-11 提醒(应true):', await page.$eval('#dupWarn', el => el.classList.contains('show')))

// 5) 标注开关
await page.click('#tgAnno')
const badges = await page.$$eval('.anno-badge', els => els.filter(e => getComputedStyle(e).display !== 'none').length)
console.log('标注徽标显示数:', badges)

console.log('JS错误:', errors.length ? errors : '无')
await page.screenshot({ path: 'screenshots/proto-interactive.png' })
await browser.close()
