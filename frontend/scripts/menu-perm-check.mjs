// 菜单权限条件验证：仅有 role:read / log:read 的角色应能看到对应系统管理菜单
import puppeteer from 'puppeteer-core'
import { readFileSync } from 'node:fs'
const sess = JSON.parse(readFileSync('../backend/.session.json', 'utf-8'))
const token = sess.token || sess.access_token
const browser = await puppeteer.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: 'new', args: ['--no-sandbox'] })
const PASS = [], FAIL = []
const check = (n, ok, d) => (ok ? PASS : FAIL).push(`${ok ? 'PASS' : 'FAIL'} ${n}${d ? ' :: ' + d : ''}`)

async function openWithPerms(perms) {
  const page = await browser.newPage()
  await page.goto('http://localhost:5173/login', { waitUntil: 'networkidle2' })
  await page.evaluate((t, p) => {
    localStorage.setItem('token', t)
    localStorage.setItem('userInfo', JSON.stringify({ userId: 1420, username: 'probe', perms: p }))
  }, token, perms)
  await page.goto('http://localhost:5173/dashboard', { waitUntil: 'networkidle2' })
  await page.waitForFunction(() => document.querySelectorAll('.el-menu-item').length > 0, { timeout: 15000 })
  return page
}

// 场景1：只有 role:read（无 user:read/dept:read）
const p1 = await openWithPerms(['role:read'])
const menu1 = await p1.$$eval('.el-menu-item', els => els.map(e => e.textContent.trim()))
check('仅 role:read 可见「角色权限」菜单', menu1.some(m => m.includes('角色权限')), menu1.filter(m => m.includes('角色') || m.includes('用户')).join('/'))
check('仅 role:read 不见「用户与角色」菜单', !menu1.some(m => m.includes('用户与角色')))
await p1.close()

// 场景2：只有 log:read
const p2 = await openWithPerms(['log:read'])
const menu2 = await p2.$$eval('.el-menu-item', els => els.map(e => e.textContent.trim()))
check('仅 log:read 可见「操作日志」菜单', menu2.some(m => m.includes('操作日志')), menu2.filter(m => m.includes('日志') || m.includes('用户')).join('/'))
await p2.close()

// 场景3：无任何系统权限 → 分组不出现
const p3 = await openWithPerms(['talent:read'])
const menu3 = await p3.$$eval('.el-menu-item', els => els.map(e => e.textContent.trim()))
check('仅 talent:read 不见系统管理子菜单', !menu3.some(m => ['用户与角色','组织架构','角色权限','操作日志'].includes(m)), menu3.join('/'))
await p3.close()

await browser.close()
console.log(PASS.join('\n'))
if (FAIL.length) { console.log(FAIL.join('\n')); process.exit(1) }
console.log(`${PASS.length}/${PASS.length + FAIL.length} PASS`)
