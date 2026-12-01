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
// 页面切换
await page.click('[data-pg="orch"]')
await new Promise(r => setTimeout(r, 300))
console.log('编排页可见:', await page.$eval('#pg-orch', el => el.style.display === ''))
// 隐藏已取消开关
const cancelledVisible1 = await page.$$eval('tr.cancelled', els => els.filter(e => !e.classList.contains('hide')).length)
await page.click('#hideCancel')
await new Promise(r => setTimeout(r, 200))
const cancelledVisible2 = await page.$$eval('tr.cancelled', els => els.filter(e => !e.classList.contains('hide')).length)
console.log('取消勾选隐藏: 前', cancelledVisible1, '→ 后', cancelledVisible2, '(应 0→2)')
// 切回知识库，测上传折叠
await page.click('[data-pg="kb"]')
await page.click('#upToggle')
console.log('上传表单展开:', await page.$eval('#upForm', el => el.classList.contains('show')))
// 通知下拉
await page.click('#bell')
console.log('通知下拉:', await page.$eval('#noticePop', el => el.classList.contains('show')))
// 标注
await page.click('#tgAnno')
console.log('标注徽标:', await page.$$eval('.anno-badge', els => els.filter(e => getComputedStyle(e).display !== 'none').length))
// 手机视口
await page.click('#vwMob')
console.log('手机视口生效:', await page.$eval('#device', el => el.className.includes('w-mobile')))
console.log('JS错误:', errors.length ? errors : '无')
await browser.close()
