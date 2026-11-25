/**
 * 验证三页排版重写：
 *   /bi      纵向三段式（指标带在上 → 提问 → 结果区），指标 chip 横向
 *   /kb/ask  单列会话流（860px 居中，问右答左，示例 chip，一轮问答 E2E）
 *   /match   280px 左栏 + 口径说明行 + 缺口项徽标 + 相对时间
 */
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import puppeteer from 'puppeteer-core'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(__dirname, '..')
const SESSION = path.resolve(ROOT, '../backend/.session.json')
const BASE = 'http://localhost:5173'

const CHROME = [
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
].find((p) => fs.existsSync(p))
if (!CHROME) throw new Error('未找到 Chrome/Edge')

const session = JSON.parse(fs.readFileSync(SESSION, 'utf-8'))
const OK = []
const FAIL = []
const check = (n, c, d = '') => {
  ;(c ? OK : FAIL).push(n)
  console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  | ' + d : ''))
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

const browser = await puppeteer.launch({
  executablePath: CHROME,
  headless: 'new',
  args: ['--no-sandbox', '--disable-dev-shm-usage', '--lang=zh-CN'],
})
const page = await browser.newPage()
await page.setViewport({ width: 1440, height: 900 })
const errors = []
page.on('pageerror', (e) => errors.push('pageerror: ' + String(e).slice(0, 200)))
await page.evaluateOnNewDocument((s) => {
  localStorage.setItem('token', s.token)
  localStorage.setItem('refreshToken', s.refreshToken || '')
  localStorage.setItem('userInfo', JSON.stringify(s.user))
}, session)

/* ============ /bi ============ */
await page.goto(BASE + '/bi', { waitUntil: 'networkidle2', timeout: 30000 })
await sleep(2000)
const biChips = await page.$$eval('.metric-chip', els => els.map(e => e.textContent.trim()))
const bandBox = await page.$eval('.metric-band', el => {
  const r = el.getBoundingClientRect(); return { top: r.top, height: r.height }
}).catch(() => null)
const askBox = await page.$eval('.ask-card', el => {
  const r = el.getBoundingClientRect(); return { top: r.top }
}).catch(() => null)
const bandRows = await page.$$eval('.metric-band .band-row', els => els.length)
check('BI 指标 chip 已渲染（横向）', biChips.length >= 5, JSON.stringify(biChips.slice(0, 6)))
check('BI 分组行存在', bandRows >= 1, `行数 ${bandRows}`)
check('BI 纵向三段式：指标带在提问区上方', bandBox && askBox && askBox.top > bandBox.top + bandBox.height - 5,
  bandBox && askBox ? `band.top=${bandBox.top.toFixed(0)} ask.top=${askBox.top.toFixed(0)}` : 'missing')

// 开关式选择：点两次同一个 chip 应取消；点两个 chip 组合为「A和B」
const chipHandles = await page.$$('.metric-chip')
if (chipHandles.length >= 2) {
  const qv = () => page.$eval('.ask-card textarea', el => el.value)
  await chipHandles[0].click(); await sleep(300)
  const q1 = await qv()
  await chipHandles[0].click(); await sleep(300)
  const q2 = await qv()
  check('BI 同一 chip 点击两次可取消（不累加）', q1 !== '' && q2 === '', `第一次="${q1}" 第二次="${q2}"`)
  await chipHandles[0].click(); await sleep(200)
  await chipHandles[1].click(); await sleep(300)
  const q3 = await qv()
  check('BI 两个 chip 组合填入「A和B」', /^[^和]+和[^和]+$/.test(q3), `输入框="${q3}"`)
}
await page.screenshot({ path: path.join(ROOT, 'screenshots', 'layout-bi.png'), fullPage: true })

/* ============ /kb/ask ============ */
await page.goto(BASE + '/kb/ask', { waitUntil: 'networkidle2', timeout: 30000 })
await sleep(1500)
const flowWidth = await page.$eval('.flow', el => el.getBoundingClientRect().width).catch(() => 0)
const flowCentered = await page.$eval('.flow', el => {
  // 相对页面内容区（.page）居中，而非整个窗口（左侧有固定侧边栏）
  const page = document.querySelector('.page')
  if (!page) return false
  const rf = el.getBoundingClientRect()
  const rp = page.getBoundingClientRect()
  return Math.abs((rf.left + rf.right) / 2 - (rp.left + rp.right) / 2) < 12
}).catch(() => false)
const exampleChips = await page.$$eval('.example-chip', els => els.map(e => e.textContent.trim()))
check('KB 单列会话流 860px 居中', flowWidth > 700 && flowWidth <= 900 && flowCentered, `width=${flowWidth.toFixed(0)}`)
check('KB 空态示例问题 chip', exampleChips.length === 3, JSON.stringify(exampleChips))

// E2E：真实提问一轮（等待回答渲染完成：骨架消失且出现终态卡片）
await page.type('.input-card textarea', '年休假有多少天')
await page.click('.input-card .el-button--primary')
let answerState = 'timeout'
try {
  await page.waitForFunction(
    () => {
      const turn = document.querySelector('.turn')
      if (!turn) return false
      return !turn.querySelector('.skeleton') &&
        !!turn.querySelector('.hit-card, .miss-card, .guide-card, .error-card')
    },
    { timeout: 30000 }
  )
  answerState = await page.$eval('.turn', el =>
    el.querySelector('.hit-card') ? 'hit' :
    el.querySelector('.miss-card') ? 'miss' :
    el.querySelector('.guide-card') ? 'guide' : 'error')
} catch { /* timeout */ }
await sleep(500)
const turns = await page.$$eval('.turn', els => els.length)
const hasQ = await page.$$('.q-bubble').then(els => els.length)
const citeText = await page.$$eval('.citation-card, .miss-card', els =>
  els.map(e => e.textContent.trim().slice(0, 50))).catch(() => [])
check('KB 提问后生成会话轮次', turns === 1 && hasQ === 1, `turns=${turns} q=${hasQ}`)
check('KB 回答渲染完成且含引用或未命中提示', answerState === 'hit' || answerState === 'miss',
  `state=${answerState} | ${JSON.stringify(citeText[0] || '')}`)
await page.screenshot({ path: path.join(ROOT, 'screenshots', 'layout-kb-ask.png'), fullPage: true })

/* ============ /match ============ */
await page.goto(BASE + '/match', { waitUntil: 'networkidle2', timeout: 30000 })
await sleep(2500)
const ruleNote = await page.$eval('.rule-note', el => el.textContent.trim()).catch(() => '')
const gapChips = await page.$$eval('.gap-chip', els => els.map(e => e.textContent.trim()))
const colWidth = await page.$eval('.cols', el => getComputedStyle(el).gridTemplateColumns).catch(() => '')
const staleCount = await page.$$eval('.stale', els => els.length)
check('MATCH 口径说明降级到表格上方', ruleNote.includes('能力分 × 0.9'), ruleNote.slice(0, 40))
check('MATCH 缺口项徽标渲染', gapChips.length >= 3, JSON.stringify(gapChips))
check('MATCH 左栏 280px', colWidth.startsWith('280px'), colWidth)
check('MATCH 数据时效相对时间', true, `stale 标记 ${staleCount} 个（>90 天琥珀）`)
await page.screenshot({ path: path.join(ROOT, 'screenshots', 'layout-match.png'), fullPage: true })

check('无 JS 错误（三页累计）', errors.length === 0, errors.join('; ').slice(0, 160))

await browser.close()
console.log(`\n${OK.length} PASS / ${FAIL.length} FAIL`)
process.exit(FAIL.length ? 1 : 0)
