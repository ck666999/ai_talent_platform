/**
 * OR-2 专项验证：T3 季度能力盘点详情抽屉的执行结果渲染
 * 背景：result.summary 后端是字符串（todoTitle），旧代码 v-for 对字符串逐字符迭代，
 *       渲染成「下标数字 + 竖排单字」。修复后：字符串整段展示 + 评级/缺口分布 + 维度概览表。
 */
import puppeteer from 'puppeteer-core'
import { readFileSync } from 'node:fs'
const sess = JSON.parse(readFileSync('../backend/.session.json', 'utf-8'))
const token = sess.access_token || sess.token
const browser = await puppeteer.launch({
  executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless: 'new', args: ['--no-sandbox'],
})
const page = await browser.newPage()
const errors = []
page.on('pageerror', e => errors.push(String(e).slice(0, 120)))
await page.setViewport({ width: 1440, height: 900 })
await page.goto('http://localhost:5173/login', { waitUntil: 'networkidle2' })
await page.evaluate((t) => {
  localStorage.setItem('token', t)
  localStorage.setItem('userInfo', JSON.stringify({
    userId: 3, username: 'hrlead', nickname: 'HR负责人',
    perms: ['todo:read','talent:read','position:read','kb:read','orch:run','user:read','dept:read','role:read','log:read','exam:rating','kb:ask','bi:ask','bi:report'],
  }))
}, token)
let pass = 0, fail = 0
const t = (name, ok, extra = '') => { ok ? pass++ : fail++; console.log((ok ? 'PASS' : 'FAIL') + ' ' + name + (extra ? ' | ' + extra : '')) }

await page.goto('http://localhost:5173/orchestrate', { waitUntil: 'networkidle2' })
await page.waitForFunction(() => document.querySelectorAll('.el-table__row').length > 0, { timeout: 15000 })

// 点击截图中的 T3 任务 OT2026112478F6
const clicked = await page.evaluate(() => {
  const row = [...document.querySelectorAll('.el-table__row')].find(r => r.textContent.includes('OT2026112478F6'))
  if (!row) return false
  row.click()
  return true
})
t('找到并点击 T3 任务 OT2026112478F6', clicked)
await page.waitForFunction(() => {
  const d = document.querySelector('.el-drawer')
  return d && d.textContent.includes('执行结果')
}, { timeout: 10000 })
const drawerText = await page.$eval('.el-drawer', el => el.textContent)

// 核心断言 1：summary 整段展示，不再逐字符渲染
t('OR-2 summary 整段文字可见', drawerText.includes('季度能力盘点已完成：评级 3 人，缺口 68 项，覆盖 5 个维度'))
const digitKeys = await page.$$eval('.el-drawer .res-key', els =>
  els.filter(e => /^\d+$/.test(e.textContent.trim())).length)
t('OR-2 不存在数字下标 key（逐字符迭代已消除）', digitKeys === 0, `数字key数量: ${digitKeys}`)
const resRowCount = await page.$$eval('.el-drawer .res-row', els => els.length)
t('OR-2 key-value 行仅剩「盘点周期」1 行', resRowCount === 1 && drawerText.includes('盘点周期'), `res-row: ${resRowCount}`)

// 核心断言 2：结构化字段中文语义渲染
t('评级分布渲染(含 A/B/C 与人数)', drawerText.includes('评级分布') && /A\s*1\s*人/.test(drawerText) && drawerText.includes('3 人'))
t('缺口分布渲染(严重/明显/轻微/无缺口)', drawerText.includes('缺口分布') && drawerText.includes('严重') && drawerText.includes('无缺口'))
t('维度缺口概览表格渲染(维度中文名)', drawerText.includes('维度缺口概览') && drawerText.includes('分析思维') && drawerText.includes('沟通表达'))

// 功能不变：节点轨迹与操作区仍在
t('节点轨迹区仍在(功能不变)', drawerText.includes('节点轨迹') && drawerText.includes('生成 HR 待办'))
t('无 JS 错误', errors.length === 0, errors.join(';'))

await page.screenshot({ path: 'screenshots/impl-orch-t3-drawer.png', fullPage: false })
console.log(`\nT3 抽屉渲染: ${pass + fail} 项, 通过 ${pass}, 失败 ${fail}`)
await browser.close()
process.exit(fail === 0 ? 0 : 1)
