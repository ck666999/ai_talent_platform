import puppeteer from 'puppeteer-core'
const browser = await puppeteer.launch({
  executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless: 'new', args: ['--no-sandbox'],
})
const page = await browser.newPage()
const errors = []
page.on('pageerror', e => errors.push(String(e)))
await page.setViewport({ width: 1280, height: 900 })
await page.goto('file:///D:/ck666999/ck666_999/AI0824%E7%AC%94%E8%AE%B0/%E4%BB%BB%E5%8A%A1/%E6%9C%88%E5%BA%A6%E6%8A%A5%E5%91%8A%E9%A1%B5_%E4%BC%98%E5%8C%96%E5%8E%9F%E5%9E%8B_v1.html', { waitUntil: 'networkidle2' })
const guideVisible = await page.$eval('#guide', el => !el.classList.contains('hide'))
console.log('引导层默认可见:', guideVisible)
await page.click('#guideGo')
const guideHidden = await page.$eval('#guide', el => el.classList.contains('hide'))
console.log('点「开始体验」后关闭:', guideHidden)
await page.click('#genBtn')
await new Promise(r => setTimeout(r, 1600))
console.log('生成后抽屉打开:', await page.$eval('#device', el => el.classList.contains('open')))
console.log('JS错误:', errors.length ? errors : '无')
await page.screenshot({ path: 'screenshots/proto-guide.png' })
await browser.close()
