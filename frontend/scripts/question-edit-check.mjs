// 题目编辑/删除端到端验证
// 覆盖：新增→编辑回填答案与选项→保存后数量不变且内容已改（非新建重复）→删除生效
import puppeteer from 'puppeteer-core'
import { readFileSync } from 'node:fs'
const sess = JSON.parse(readFileSync('../backend/.session.json', 'utf-8'))
const token = sess.token || sess.access_token
const browser = await puppeteer.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: 'new', args: ['--no-sandbox'] })
const page = await browser.newPage()
const PASS = [], FAIL = []
const check = (n, ok, d) => (ok ? PASS : FAIL).push(`${ok ? 'PASS' : 'FAIL'} ${n}${d ? ' :: ' + d : ''}`)
const dlg = () => page.evaluateHandle(() => [...document.querySelectorAll('.el-dialog')].find(x => x.offsetParent !== null))
const dlgClick = (text) => page.evaluate((t) => {
  const d = [...document.querySelectorAll('.el-dialog')].find(x => x.offsetParent !== null)
  ;[...d.querySelectorAll('button')].find(b => b.textContent.trim() === t || b.textContent.includes(t))?.click()
}, text)

await page.goto('http://localhost:5173/login', { waitUntil: 'networkidle2' })
await page.evaluate((t) => {
  localStorage.setItem('token', t)
  localStorage.setItem('userInfo', JSON.stringify({
    userId: 1420, username: 'admin', nickname: '系统管理员',
    perms: ['user:read','user:write','role:read','dept:read','log:read','exam:question','exam:rating'],
  }))
}, token)
await page.goto('http://localhost:5173/exam/questions', { waitUntil: 'networkidle2' })
await page.waitForFunction(() => document.querySelectorAll('.el-table__row').length > 0, { timeout: 15000 })

const stem = 'E2E题_' + Date.now().toString().slice(-6)
const setVal = async (sel, val) => page.evaluate((s, v) => {
  const d = [...document.querySelectorAll('.el-dialog')].find(x => x.offsetParent !== null)
  const el = d.querySelector(s); el.value = v; el.dispatchEvent(new Event('input', { bubbles: true }))
}, sel, val)

// ---------- 新增 ----------
await page.evaluate(() => [...document.querySelectorAll('button')].find(b => b.textContent.includes('新增题目'))?.click())
await page.waitForFunction(() => { const d=[...document.querySelectorAll('.el-dialog')].find(x=>x.offsetParent!==null); return d && d.querySelector('textarea') }, { timeout: 8000 })
check('新增弹窗有保存按钮', await page.evaluate(() => {
  const d = [...document.querySelectorAll('.el-dialog')].find(x=>x.offsetParent!==null)
  return [...d.querySelectorAll('button')].some(b => b.textContent.trim() === '保存')
}))
await page.evaluate((s) => {
  const d = [...document.querySelectorAll('.el-dialog')].find(x=>x.offsetParent!==null)
  const ta = d.querySelector('textarea[placeholder="请输入题目内容"]'); ta.value=s; ta.dispatchEvent(new Event('input',{bubbles:true}))
}, stem)
// 答案 textarea（placeholder 含"如：A"）
await page.evaluate(() => {
  const d = [...document.querySelectorAll('.el-dialog')].find(x=>x.offsetParent!==null)
  const ta = [...d.querySelectorAll('textarea')].find(t=>t.placeholder?.includes('如：A'))
  ta.value='A'; ta.dispatchEvent(new Event('input',{bubbles:true}))
})
// 点两次添加选项
await page.evaluate(() => {
  const d = [...document.querySelectorAll('.el-dialog')].find(x=>x.offsetParent!==null)
  for (let i=0;i<2;i++) [...d.querySelectorAll('button')].find(b=>b.textContent.includes('添加选项'))?.click()
})
// 填选项 key 与 content（按 placeholder）
await page.evaluate(() => {
  const d = [...document.querySelectorAll('.el-dialog')].find(x=>x.offsetParent!==null)
  const keys=[...d.querySelectorAll('input')].filter(i=>i.placeholder==='A/B/C/D')
  const contents=[...d.querySelectorAll('input')].filter(i=>i.placeholder==='选项内容')
  keys.forEach((k,i)=>{k.value=String.fromCharCode(65+i);k.dispatchEvent(new Event('input',{bubbles:true}))})
  contents.forEach((c,i)=>{c.value='选项'+i;c.dispatchEvent(new Event('input',{bubbles:true}))})
})
await dlgClick('保存')
await page.waitForFunction(() => { const d=[...document.querySelectorAll('.el-dialog')].find(x=>x.offsetParent!==null); return !d }, { timeout: 10000 })
await page.waitForFunction((s) => document.body.textContent.includes(s), { timeout: 10000 }, stem)
check('UI 新增题目成功', true, stem)

// ---------- 编辑 ----------
await page.evaluate((s) => {
  const tr = [...document.querySelectorAll('.el-table__row')].find(r=>r.textContent.includes(s))
  ;[...tr.querySelectorAll('button')].find(b=>b.textContent.includes('编辑'))?.click()
}, stem)
await page.waitForFunction(() => { const d=[...document.querySelectorAll('.el-dialog')].find(x=>x.offsetParent!==null); return d && d.querySelector('textarea') }, { timeout: 8000 })
await page.waitForFunction(() => {
  const d=[...document.querySelectorAll('.el-dialog')].find(x=>x.offsetParent!==null)
  return d && [...d.querySelectorAll('input')].filter(i=>i.placeholder==='选项内容').length >= 2
}, { timeout: 8000 })
const detail = await page.evaluate(() => {
  const d = [...document.querySelectorAll('.el-dialog')].find(x=>x.offsetParent!==null)
  const ans = [...d.querySelectorAll('textarea')].find(t=>t.placeholder?.includes('如：A'))
  const contents = [...d.querySelectorAll('input')].filter(i=>i.placeholder==='选项内容').map(i=>i.value)
  return { answer: ans?.value, options: contents }
})
check('编辑回填答案（详情接口）', detail.answer === 'A', detail.answer)
check('编辑回填选项（详情接口）', detail.options.length === 2 && detail.options[0] === '选项0', JSON.stringify(detail.options))

// 改题干+答案，保存
const stem2 = stem + '_改'
await page.evaluate((s) => {
  const d = [...document.querySelectorAll('.el-dialog')].find(x=>x.offsetParent!==null)
  const ta=d.querySelector('textarea[placeholder="请输入题目内容"]'); ta.value=s; ta.dispatchEvent(new Event('input',{bubbles:true}))
  const ans=[...d.querySelectorAll('textarea')].find(t=>t.placeholder?.includes('如：A')); ans.value='B'; ans.dispatchEvent(new Event('input',{bubbles:true}))
}, stem2)
await dlgClick('保存')
await page.waitForFunction(() => { const d=[...document.querySelectorAll('.el-dialog')].find(x=>x.offsetParent!==null); return !d }, { timeout: 10000 })
await page.waitForFunction((s) => document.body.textContent.includes(s), { timeout: 10000 }, stem2)
check('编辑更新生效（列表显示新题干）', true, stem2)
// 用题干单元格精确匹配判断，避免 stem 是新 stem 的子串导致误判
check('原题消失（非新建重复记录）', await page.evaluate((s) => {
  const cells = [...document.querySelectorAll('.el-table__row td:first-child .cell')]
  return !cells.some((c) => c.textContent.trim() === s)
}, stem))

// ---------- 删除 ----------
await page.evaluate((s) => {
  const tr = [...document.querySelectorAll('.el-table__row')].find(r=>r.textContent.includes(s))
  ;[...tr.querySelectorAll('button')].find(b=>b.textContent.includes('删除'))?.click()
}, stem2)
await page.waitForFunction(() => { const m=document.querySelector('.el-message-box'); return m && m.offsetParent !== null }, { timeout: 5000 })
await page.evaluate(() => [...document.querySelectorAll('.el-message-box button')].find(b=>/确[定认]/.test(b.textContent))?.click())
await page.waitForFunction((s) => !document.body.textContent.includes(s), { timeout: 10000 }, stem2)
check('删除生效（题目从列表消失）', true)

await page.screenshot({ path: 'screenshots/impl-question-edit.png', fullPage: true })
await browser.close()
console.log(PASS.join('\n'))
if (FAIL.length) { console.log(FAIL.join('\n')); process.exit(1) }
console.log(`\n${PASS.length}/${PASS.length + FAIL.length} PASS`)
