/**
 * M2 P2 专项验证：档案问答交互 + 变更历史渲染
 * 前置：5173 dev server + 8011 后端已启动，backend/.session.json 有登录态
 */
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import puppeteer from 'puppeteer-core'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(__dirname, '..')
const SESSION = JSON.parse(fs.readFileSync(path.resolve(ROOT, '../backend/.session.json'), 'utf8'))
const CHROME = [
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
].find((p) => fs.existsSync(p))

const browser = await puppeteer.launch({ executablePath: CHROME, headless: 'new' })
const page = await browser.newPage()
await page.setViewport({ width: 1440, height: 900 })
await page.evaluateOnNewDocument((s) => {
  localStorage.setItem('token', s.token)
  localStorage.setItem('refreshToken', s.refreshToken || '')
  localStorage.setItem('userInfo', JSON.stringify(s.user))
}, SESSION)
await page.goto('http://127.0.0.1:5173/talent/1', { waitUntil: 'networkidle2', timeout: 30000 })
await page.waitForFunction(() => document.body.innerText.includes('档案问答'), { timeout: 15000 })

// 1. 问答命中
await page.type('.qa-input input', '他的最高学历是什么')
await page.click('.qa-input button')
await page.waitForFunction(() => document.body.innerText.includes('置信度'), { timeout: 10000 })

// 2. 问答拒答（跨档案）：先等输入框恢复可用（答案渲染与 loading 复位有先后），再输入
await page.waitForFunction(() => {
  const i = document.querySelector('.qa-input input')
  return i && !i.disabled
}, { timeout: 10000 })
await page.type('.qa-input input', '他和张三谁更强')
await page.waitForFunction(() => {
  const b = document.querySelector('.qa-input button')
  return b && !b.disabled
}, { timeout: 10000 })
await page.click('.qa-input button')
await page.waitForFunction(
  () => document.querySelectorAll('.qa-item').length >= 2,
  { timeout: 10000 }
)
await page.waitForFunction(
  () => !!document.querySelector('.qa-item.refused'),
  { timeout: 10000 }
)

const qaText = await page.$eval('.qa-list', (el) => el.innerText)
console.log('--- 问答记录 ---')
console.log(qaText.slice(0, 600))

// 3. 变更历史
const chg = await page.evaluate(() => ({
  items: document.querySelectorAll('.chg-item').length,
  total: document.body.innerText.match(/共 (\d+) 条变更记录/)?.[1],
}))
console.log('--- 变更历史 ---', JSON.stringify(chg))

await page.screenshot({ path: path.join(ROOT, 'screenshots', 'ui', 'talent-detail-qa.png'), fullPage: true })
console.log('screenshot: screenshots/ui/talent-detail-qa.png')
await browser.close()
