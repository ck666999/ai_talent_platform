// 操作日志页字段渲染专项验证
// 覆盖：时间/操作人/对象/追踪号列不再显示 —，模块/动作/结果/IP 仍正常
import puppeteer from 'puppeteer-core'
import { readFileSync } from 'node:fs'

const sess = JSON.parse(readFileSync('../backend/.session.json', 'utf-8'))
const token = sess.token || sess.access_token

const browser = await puppeteer.launch({
  executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless: 'new',
  args: ['--no-sandbox'],
})
const page = await browser.newPage()
const api404 = []
page.on('response', (r) => {
  if (r.url().includes('/logs') && r.status() >= 400) api404.push(`${r.status()} ${r.url()}`)
})
await page.goto('http://localhost:5173/login', { waitUntil: 'networkidle2' })
await page.evaluate((t) => {
  localStorage.setItem('token', t)
  localStorage.setItem('userInfo', JSON.stringify({
    userId: 3, username: 'hrlead', nickname: 'HR负责人',
    perms: ['todo:read','talent:read','position:read','kb:read','orch:run',
            'user:read','dept:read','role:read','log:read','exam:rating',
            'kb:ask','bi:ask','bi:report'],
  }))
}, token)
await page.goto('http://localhost:5173/system/logs', { waitUntil: 'networkidle2' })
await page.waitForFunction(() => document.querySelectorAll('.el-table__row').length > 0, { timeout: 15000 })

const PASS = [], FAIL = []
const check = (name, ok, detail) => (ok ? PASS : FAIL).push(`${ok ? 'PASS' : 'FAIL'} ${name}${detail ? ' :: ' + detail : ''}`)

// 抓取前 8 行各列文本
const rows = await page.$$eval('.el-table__row', (trs) => trs.slice(0, 8).map((tr) =>
  [...tr.querySelectorAll('td')].map((td) => td.innerText.trim())
))
check('表格有数据行', rows.length > 0, `rows=${rows.length}`)

// 列顺序：时间 操作人 模块 动作 对象 结果 IP 追踪号
const times = rows.map((r) => r[0])
const users = rows.map((r) => r[1])
const targets = rows.map((r) => r[4])
const traces = rows.map((r) => r[7])

check('时间列非 —', times.some((t) => t && t !== '—' && /\d{1,2}-\d{1,2}/.test(t)), times[0])
check('操作人列非 —', users.some((u) => u && u !== '—'), users[0])
check('对象列非 —', targets.some((t) => t && t !== '—'), targets[0])
check('对象列显示中文语义', targets.some((t) => /档案|日志|导出|认证|编排|知识库|问数|匹配|岗位|申请|通知|邀请|解析|任务/.test(t)), targets[0])
check('追踪号列至少一条有值', traces.some((x) => x && x !== '—'), traces[0])
check('模块列仍正常', rows.every((r) => /M\d/.test(r[2])), rows[0]?.[2])
check('动作列仍正常', rows.every((r) => /查询|新增|修改|删除|导出|登录/.test(r[3])), rows[0]?.[3])
check('结果列仍正常', rows.every((r) => /成功|失败/.test(r[5])), rows[0]?.[5])
check('IP 列仍正常', rows.every((r) => /\d+\.\d+\.\d+\.\d+/.test(r[6])), rows[0]?.[6])
check('无日志接口 4xx', api404.length === 0, api404.join(','))

await page.screenshot({ path: 'screenshots/impl-logs-fields-fixed.png', fullPage: true })
await browser.close()

console.log(PASS.join('\n'))
if (FAIL.length) { console.log(FAIL.join('\n')); process.exit(1) }
console.log(`\n${PASS.length}/${PASS.length + FAIL.length} PASS`)
