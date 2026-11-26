// 知识库文档列表「操作」列排版验证：
// 三枚按钮不再换行（原实心按钮 204px > 单元格可用 192px），改 link 文字按钮后一行排齐。
// 同时验证 @click 事件、danger 语义、弹窗与确认框均未被破坏，且不产生数据变更。
// 运行约定：在 frontend/ 目录执行 `node scripts/kb-ops-check.mjs`
import puppeteer from 'puppeteer-core'
import { readFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const sess = JSON.parse(readFileSync('../backend/.session.json', 'utf-8'))
const token = sess.token || sess.access_token
const user = sess.user || {}

let pass = 0, fail = 0
const check = (name, ok, extra = '') => {
  if (ok) { pass++; console.log(`PASS ${name}${extra ? ' :: ' + extra : ''}`) }
  else { fail++; console.log(`FAIL ${name}${extra ? ' :: ' + extra : ''}`) }
}

const browser = await puppeteer.launch({
  executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless: 'new', args: ['--no-sandbox'],
})
const page = await browser.newPage()
await page.setViewport({ width: 1440, height: 900 })
const errors = []
const mutations = []
page.on('pageerror', e => errors.push(String(e)))
page.on('console', m => { if (m.type() === 'error') errors.push(m.text()) })
page.on('response', r => {
  const m = r.request().method()
  if (['POST', 'PUT', 'PATCH', 'DELETE'].includes(m) && r.url().includes('/kb/docs')) {
    mutations.push(`${m} ${r.url()}`)
  }
})

await page.goto('http://localhost:5173/login', { waitUntil: 'networkidle2' })
await page.evaluate((t, u) => {
  localStorage.setItem('token', t)
  localStorage.setItem('userInfo', JSON.stringify(u))
}, token, user)
await page.goto('http://localhost:5173/kb/docs', { waitUntil: 'networkidle2' })
await page.waitForSelector('.row-ops', { timeout: 15000 })

// ---------- 1. 每一行的操作按钮都在同一行 ----------
const layout = await page.evaluate(() => {
  const rows = [...document.querySelectorAll('.el-table__body-wrapper .el-table__row')]
  return rows.map(row => {
    const ops = row.querySelector('.row-ops')
    const cell = ops?.closest('.cell')
    const btns = [...(ops?.querySelectorAll('button') || [])]
    return {
      labels: btns.map(b => b.innerText.trim()),
      tops: btns.map(b => Math.round(b.getBoundingClientRect().top)),
      classes: btns.map(b => b.className),
      cellClientW: cell?.clientWidth ?? 0,
      cellScrollW: cell?.scrollWidth ?? 0,
      opsW: Math.round(ops?.getBoundingClientRect().width ?? 0),
    }
  })
})
check('文档列表有多行数据', layout.length >= 1, `rows=${layout.length}`)
check('每行均有 3 枚操作按钮且文案不变',
  layout.every(r => JSON.stringify(r.labels) === JSON.stringify(['版本历史', '换档位', '下架'])),
  `labels=${JSON.stringify(layout[0]?.labels)}`)
check('每行 3 枚按钮同一行（top 完全一致，不再换行）',
  layout.every(r => r.tops.length === 3 && r.tops.every(t => t === r.tops[0])),
  `tops=${JSON.stringify(layout.map(r => r.tops))}`)
check('操作单元格无横向溢出',
  layout.every(r => r.cellScrollW <= r.cellClientW),
  `client/scroll=${layout[0]?.cellClientW}/${layout[0]?.cellScrollW}`)
check('三枚按钮均为 link 文字按钮（全站一致样式）',
  layout.every(r => r.classes.every(c => c.includes('is-link'))),
  `classes=${layout[0]?.classes.join(' | ')}`)
check('「下架」仍保留 danger 危险语义',
  layout.every(r => r.classes[2]?.includes('el-button--danger')),
  `class3=${layout[0]?.classes[2]}`)
const pageOverflow = await page.evaluate(() =>
  document.documentElement.scrollWidth - document.documentElement.clientWidth)
check('页面无横向滚动', pageOverflow <= 0, `overflow=${pageOverflow}px`)

// ---------- 2. 功能事件完好（只打开/取消，不提交任何变更） ----------
const clickRowBtn = async (index) => {
  await page.evaluate((i) => {
    const rows = [...document.querySelectorAll('.el-table__body-wrapper .el-table__row')]
    rows[0].querySelectorAll('.row-ops button')[i].click()
  }, index)
}

await clickRowBtn(0)
await page.waitForFunction(() => {
  const d = document.querySelector('.el-dialog')
  return d && d.offsetParent !== null && d.textContent.includes('版本历史')
}, { timeout: 10000 })
check('点击「版本历史」仍弹出版本历史对话框', true)
// 用重载隔离每个交互：Element Plus 弹窗关闭有过渡且 DOM 复用，等「元素消失」不可靠
const resetPage = async () => {
  await page.goto('http://localhost:5173/kb/docs', { waitUntil: 'networkidle2' })
  await page.waitForSelector('.row-ops', { timeout: 15000 })
}
await resetPage()

await clickRowBtn(1)
await page.waitForFunction(() => {
  const d = document.querySelector('.el-dialog')
  return d && d.offsetParent !== null && d.textContent.includes('调整档位')
}, { timeout: 10000 })
check('点击「换档位」仍弹出调整档位对话框', true)
await resetPage()

const rowsBefore = await page.evaluate(() =>
  document.querySelectorAll('.el-table__body-wrapper .el-table__row').length)
await clickRowBtn(2)
await page.waitForSelector('.el-message-box', { visible: true, timeout: 10000 })
check('点击「下架」仍弹出二次确认框', true)
await page.evaluate(() => {
  const btns = [...document.querySelectorAll('.el-message-box__btns button')]
  btns.find(b => b.innerText.trim() === '取消')?.click()
})
await page.waitForFunction(() => !document.querySelector('.el-message-box'), { timeout: 10000 })
const rowsAfter = await page.evaluate(() =>
  document.querySelectorAll('.el-table__body-wrapper .el-table__row').length)
check('取消下架后数据未变（未发出任何写请求）',
  rowsBefore === rowsAfter && mutations.length === 0,
  `rows=${rowsBefore}->${rowsAfter} mutations=${mutations.length}`)

check('全程无 JS 运行时错误', errors.length === 0, errors.slice(0, 2).join(' | '))

const shot = join(tmpdir(), 'kb-ops-fixed.png')
await page.screenshot({ path: shot, fullPage: false })
console.log(`SCREENSHOT ${shot}`)

await browser.close()
console.log(`\nRESULT ${pass} PASS / ${fail} FAIL`)
process.exit(fail ? 1 : 0)
