import puppeteer from 'puppeteer-core'
const browser = await puppeteer.launch({
  executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless: 'new', args: ['--no-sandbox'],
})
const page = await browser.newPage()
const errors = []
page.on('pageerror', e => errors.push(String(e).slice(0, 100)))
await page.setViewport({ width: 1280, height: 900 })
await page.goto('file:///D:/ck666999/ck666_999/AI0824%E7%AC%94%E8%AE%B0/%E4%BB%BB%E5%8A%A1/%E5%85%A8%E7%AB%99%E8%AE%BE%E8%AE%A1%E8%AF%84%E5%AE%A1_%E4%BC%98%E5%8C%96%E5%8E%9F%E5%9E%8B_v1.html', { waitUntil: 'networkidle2' })
await page.click('#guideGo')

// 遍历全部侧边菜单项，逐个点击验证内容区有响应
const items = await page.$$eval('#sidenav .item', els => els.map(e => e.dataset.nav))
let ok = 0
for (const key of items) {
  await page.click(`#sidenav .item[data-nav="${key}"]`)
  await new Promise(r => setTimeout(r, 120))
  const active = await page.$eval(`#sidenav .item[data-nav="${key}"]`, el => el.classList.contains('active'))
  const visible = await page.evaluate((k) => {
    const real = { todos: 'pg-todos', orch: 'pg-orch', kb: 'pg-kb' }
    const id = real[k] || 'pg-placeholder'
    const el = document.getElementById(id)
    return el && el.style.display !== 'none'
  }, key)
  if (active && visible) ok++
  else console.log('FAIL', key, 'active:', active, 'visible:', visible)
}
console.log(`菜单可点: ${ok}/${items.length}`)
// 占位页内容抽查
await page.click('#sidenav .item[data-nav="users"]')
await new Promise(r => setTimeout(r, 150))
const title = await page.$eval('#phTitle', el => el.textContent)
const pts = await page.$$eval('#phList > div', els => els.length)
console.log('占位页抽查(用户与角色):', title, '| 要点数:', pts)
console.log('JS错误:', errors.length ? errors : '无')
await browser.close()
