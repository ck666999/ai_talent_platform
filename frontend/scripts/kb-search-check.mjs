// 全局搜索制度 → 知识库列表 kw 过滤链路验证
import puppeteer from 'puppeteer-core'
import { readFileSync } from 'node:fs'
const sess = JSON.parse(readFileSync('../backend/.session.json', 'utf-8'))
const token = sess.token || sess.access_token
const browser = await puppeteer.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: 'new', args: ['--no-sandbox'] })
const page = await browser.newPage()
const calls = []
page.on('request', r => { if (r.url().includes('/kb/docs')) calls.push(decodeURIComponent(r.url())) })
const PASS = [], FAIL = []
const check = (n, ok, d) => (ok ? PASS : FAIL).push(`${ok ? 'PASS' : 'FAIL'} ${n}${d ? ' :: ' + d : ''}`)
await page.goto('http://localhost:5173/login', { waitUntil: 'networkidle2' })
await page.evaluate((t) => {
  localStorage.setItem('token', t)
  localStorage.setItem('userInfo', JSON.stringify({ userId: 1420, username: 'admin', perms: ['kb:read','user:read','log:read'] }))
}, token)
// 直接带 kw 访问（模拟全局搜索跳转）
await page.goto('http://localhost:5173/kb/docs?kw=' + encodeURIComponent('薪酬'), { waitUntil: 'networkidle2' })
await page.waitForFunction(() => document.querySelectorAll('.el-table__row').length > 0 || document.body.textContent.includes('暂无'), { timeout: 15000 })
const kwInput = await page.$eval('input[placeholder*="搜索标题"]', i => i.value)
check('搜索框回填 kw', kwInput === '薪酬', kwInput)
check('列表请求带 keyword 参数', calls.some(u => u.includes('keyword=薪酬')), calls.slice(-2).join(' | '))
// 表格行应含薪酬相关文档
const rows = await page.$$eval('.el-table__row', trs => trs.map(t => t.innerText))
check('过滤结果包含薪酬制度文档', rows.some(r => r.includes('薪酬')), rows.slice(0,2).join(' / '))
await page.screenshot({ path: 'screenshots/impl-kb-search-jump.png', fullPage: true })
await browser.close()
console.log(PASS.join('\n'))
if (FAIL.length) { console.log(FAIL.join('\n')); process.exit(1) }
console.log(`${PASS.length}/${PASS.length + FAIL.length} PASS`)
