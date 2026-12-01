// 方案 A 两页试点回归：验证去壳样式生效 + 核心功能零改动
import puppeteer from 'puppeteer-core'
import { readFileSync } from 'node:fs'

const sess = JSON.parse(readFileSync('../backend/.session.json', 'utf-8'))
const token = sess.token || sess.access_token
const browser = await puppeteer.launch({
  executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless: 'new', args: ['--no-sandbox']
})
const page = await browser.newPage()
await page.setViewport({ width: 1440, height: 900 })
const errors = []
page.on('pageerror', e => errors.push(String(e)))
const PASS = [], FAIL = []
const check = (n, ok, d) => (ok ? PASS : FAIL).push(`${ok ? 'PASS' : 'FAIL'} ${n}${d ? ' :: ' + d : ''}`)

await page.goto('http://localhost:5173/login', { waitUntil: 'networkidle2' })
await page.evaluate((t) => {
  localStorage.setItem('token', t)
  localStorage.setItem('userInfo', JSON.stringify({
    userId: 1420, username: 'admin',
    perms: ['kb:read','kb:write','training:read','training:confirm','user:read','log:read']
  }))
}, token)

// ========== 知识库页 ==========
await page.goto('http://localhost:5173/kb/docs', { waitUntil: 'networkidle2' })
await page.waitForSelector('.list-card .el-table__row', { timeout: 15000 })
const kb = await page.evaluate(() => {
  const card = document.querySelector('.upload-card')
  const cs = card ? getComputedStyle(card) : null
  return {
    cardBg: cs?.backgroundColor, cardBorder: cs?.borderTopWidth, cardShadow: cs?.boxShadow,
    pageBg: getComputedStyle(document.querySelector('.page')).backgroundColor,
    rows: document.querySelectorAll('.el-table__row').length,
    hasFold: !!document.querySelector('.fold-arrow'),
    hasUploadBtn: [...document.querySelectorAll('button')].some(b => b.textContent.includes('上传文档')),
    hasRefresh: [...document.querySelectorAll('button')].some(b => b.textContent.includes('刷新')),
  }
})
check('KB 卡片外壳已去（透明背景）', kb.cardBg === 'rgba(0, 0, 0, 0)' || kb.cardBg === 'transparent', kb.cardBg)
check('KB 卡片无边框', kb.cardBorder === '0px', kb.cardBorder)
check('KB 卡片无阴影', kb.cardShadow === 'none', kb.cardShadow)
check('KB 画布为白底', kb.pageBg === 'rgb(255, 255, 255)', kb.pageBg)
check('KB 文档列表有数据行', kb.rows > 0, `rows=${kb.rows}`)
check('KB 折叠箭头/上传/刷新按钮保留', kb.hasFold && kb.hasUploadBtn && kb.hasRefresh)

// 折叠交互仍生效
await page.click('.fold-arrow')
await page.waitForFunction(() => getComputedStyle(document.querySelector('.upload-card .card-body')).display !== 'none', { timeout: 5000 })
check('KB 折叠箭头仍可展开', true)
await page.click('.fold-arrow')

// ========== 培训履历页 ==========
await page.goto('http://localhost:5173/training', { waitUntil: 'networkidle2' })
await page.waitForSelector('.stat-grid .stat-tile', { timeout: 15000 })
await page.waitForFunction(() => document.querySelectorAll('.el-table__row').length > 0, { timeout: 15000 })
const tr = await page.evaluate(() => {
  const tile = document.querySelector('.stat-tile')
  const tcs = tile ? getComputedStyle(tile) : null
  // 竖线分栏：取第二块验证左边框（首块按设计无左边框）
  const secondTile = document.querySelectorAll('.stat-tile')[1]
  const secondBorderLeft = secondTile ? getComputedStyle(secondTile).borderLeftWidth : 'n/a'
  const card = document.querySelector('.card')
  const ccs = card ? getComputedStyle(card) : null
  const tiles = [...document.querySelectorAll('.stat-tile')]
  return {
    tileBg: tcs?.backgroundColor, tileBorder: tcs?.borderTopWidth,
    tileBorderLeft: secondBorderLeft,
    cardBg: ccs?.backgroundColor, cardShadow: ccs?.boxShadow, cardBorder: ccs?.borderTopWidth,
    stats: tiles.length,
    statLabels: tiles.map(t => t.querySelector('.stat-tile-label')?.textContent?.trim()),
    rows: document.querySelectorAll('.el-table__row').length,
    hasFilterInput: !!document.querySelector('input[placeholder*="员工档案"]'),
    hasQueryBtn: [...document.querySelectorAll('button')].some(b => b.textContent.includes('查询')),
    hasConfirmBtn: [...document.querySelectorAll('button')].some(b => b.textContent.includes('确认生效')),
    hasRevokeBtn: [...document.querySelectorAll('button')].some(b => b.textContent.includes('撤销')),
    pageBg: getComputedStyle(document.querySelector('.page')).backgroundColor,
  }
})
check('培训 统计块已去壳（透明背景）', tr.tileBg === 'rgba(0, 0, 0, 0)' || tr.tileBg === 'transparent', tr.tileBg)
check('培训 统计带竖线分栏（非首块有左边框）', tr.tileBorderLeft === '1px', tr.tileBorderLeft)
check('培训 统计块无外边框', tr.tileBorder === '0px', tr.tileBorder)
check('培训 表格卡已去壳', tr.cardBg === 'rgba(0, 0, 0, 0)' && tr.cardShadow === 'none' && tr.cardBorder === '0px', `${tr.cardBg}/${tr.cardShadow}/${tr.cardBorder}`)
check('培训 画布白底', tr.pageBg === 'rgb(255, 255, 255)', tr.pageBg)
check('培训 4 个统计项保留', tr.stats === 4, tr.statLabels.join('/'))
check('培训 表格有数据行', tr.rows > 0, `rows=${tr.rows}`)
check('培训 筛选/查询/确认/撤销按钮保留', tr.hasFilterInput && tr.hasQueryBtn && tr.hasConfirmBtn && tr.hasRevokeBtn)

// 筛选交互仍生效：输入档案 ID 后精确点击「查询」按钮
await page.type('input[placeholder*="员工档案"]', '999999')
const queryBtn = await page.$$('button')
let clicked = false
for (const btn of queryBtn) {
  if ((await btn.evaluate(e => e.textContent.trim())).includes('查询')) {
    await btn.click(); clicked = true; break
  }
}
await page.waitForFunction(() => document.body.textContent.includes('暂无培训记录') || document.querySelectorAll('.el-table__row').length === 0, { timeout: 10000 })
check('培训 筛选查询功能仍生效', clicked)

check('无 JS 运行时错误', errors.length === 0, errors.join(' | '))

await browser.close()
console.log(PASS.join('\n'))
if (FAIL.length) { console.log(FAIL.join('\n')); process.exit(1) }
console.log(`${PASS.length}/${PASS.length + FAIL.length} PASS`)
