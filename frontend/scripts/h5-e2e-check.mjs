/**
 * H5 页面端到端验证（任务③）：
 *  1) 375px 视口横向溢出 0px、无控制台错误
 *  2) 完整流程：邀请链接 → H5 点击获取验证码 → 系统消息可见 → 验码 → 上传简历 → 解析结果
 */
import fs from 'node:fs'
import puppeteer from 'puppeteer-core'

const BASE = process.env.BASE || 'http://127.0.0.1:5173'
const API = process.env.API || 'http://127.0.0.1:8013/api/v1'
const OK = [], FAIL = []
const check = (name, cond, detail = '') => {
  ;(OK ? 0 : 0)
  ;(cond ? OK : FAIL).push(name)
  console.log((cond ? 'PASS ' : 'FAIL ') + name + (detail ? '  | ' + detail : ''))
}

const CHROME = [
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
].find((p) => fs.existsSync(p))

async function apiJson(path, opts = {}) {
  const res = await fetch(API + path, opts)
  return { status: res.status, body: await res.json().catch(() => ({})) }
}

async function login(username) {
  const r = await apiJson('/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password: 'demo1234' }),
  })
  return r.body?.data?.access_token
}

async function main() {
  // ---- 前置：HR 给候选人创建邀请（取库中第一个有手机号的候选人） ----
  const pymysqlless = await import('node:child_process')
  // 查候选人：直接用后端 /talent 列表（hrlead scope=all，含候选人）
  const hrlead = await login('hrlead')
  const admin = await login('admin')
  const list = await apiJson('/talent?subjectType=candidate&page=1&pageSize=10', {
    headers: { Authorization: 'Bearer ' + hrlead },
  })
  const candidates = list.body?.data?.list || []
  if (!candidates.length) throw new Error('无候选人样本')
  const cand = candidates[new Date().getMinutes() % candidates.length]
  // 列表接口按字段权限裁剪不返回手机号；邀请响应里带完整手机号
  const inv = await apiJson(`/talent/${cand.id}/invite`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + hrlead },
    body: JSON.stringify({ purpose: 'upload_resume' }),
  })
  const inviteUrl = inv.body?.data?.inviteUrl
  const phone = inv.body?.data?.phone
  const candName = inv.body?.data?.name || cand.name
  check('前置：邀请链接已生成', Boolean(inviteUrl), inviteUrl?.slice(0, 60) + '…')

  const browser = await puppeteer.launch({
    executablePath: CHROME,
    headless: 'new',
    args: ['--no-sandbox', '--disable-dev-shm-usage'],
  })
  const page = await browser.newPage()
  await page.setViewport({ width: 375, height: 667 })

  const consoleErrors = []
  page.on('console', (m) => {
    if (m.type() === 'error') consoleErrors.push(m.text())
  })

  // inviteUrl 指向前端基址（http://127.0.0.1:5173），与 BASE 可能一致
  const targetUrl = BASE + '/h5?inviteToken=' + inviteUrl.split('inviteToken=')[1]
  await page.goto(targetUrl, { waitUntil: 'networkidle2', timeout: 30000 })

  // ---- 溢出检查（验证前页面） ----
  const overflow1 = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  check('溢出检查·验证页 =0', overflow1 <= 0, `${overflow1}px`)

  // ---- H5 获取验证码 ----
  await page.waitForSelector('.field input', { timeout: 10000 })
  const inputs = await page.$$('.field input')
  await inputs[0].type(phone)
  await page.click('.code-btn')
  await page.waitForFunction(() => document.body.innerText.includes('验证码已发送'), { timeout: 10000 })
  const btnDisabled = await page.$eval('.code-btn', (el) => el.disabled)
  check('H5：获取验证码后倒计时生效', btnDisabled === true)

  const msgs = await apiJson(
    `/system/sms-messages?phone=${encodeURIComponent(phone)}&pageSize=10`,
    { headers: { Authorization: 'Bearer ' + admin } }
  )
  const devCode = (msgs.body?.data?.list || []).find(
    (m) => String(m.inviteId) === String(inv.body?.data?.inviteId)
  )?.devCode
  check('系统消息页可见验证码', Boolean(devCode), `total=${msgs.body?.data?.total}`)

  await inputs[1].type(devCode)
  await page.click('.btn.primary')
  await page.waitForFunction(() => document.body.innerText.includes('我的档案'), { timeout: 15000 })
  check('流程：验证通过进入档案页', true)

  // ---- 档案内容断言 ----
  const text = await page.evaluate(() => document.body.innerText)
  check('流程：档案含姓名', text.includes(candName), '')
  check('流程：手机号脱敏显示', /\*\*\*\*/.test(text), '')

  const overflow2 = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  check('溢出检查·档案页 =0', overflow2 <= 0, `${overflow2}px`)

  // ---- 上传简历 ----
  const resumePath = process.env.TEMP + '\\h5_e2e_resume.txt'
  fs.writeFileSync(resumePath,
    '姓名：王小明\n手机 13900002222\n邮箱 wangxm@test.com\n学历：本科 计算机\n最近公司 端到端科技有限公司\n最近职位 测试工程师\n工作年限：3年',
    'utf8')
  const fileInput = await page.$('.file-btn input')
  await fileInput.uploadFile(resumePath)
  await page.click('.card .btn.primary')
  // 上传接口含文件落盘 + 建任务，实测约 19s；15s 太短会误判为卡住
  await page.waitForFunction(() => document.body.innerText.includes('上传结果'), { timeout: 45000 })
  await page.waitForFunction(
    () => document.body.innerText.includes('解析成功') || document.body.innerText.includes('解析失败'),
    { timeout: 30000 }
  )
  const resultText = await page.evaluate(() => document.body.innerText)
  check('流程：简历上传并解析成功', resultText.includes('解析成功'), resultText.match(/解析(成功|失败)/)?.[0])

  const overflow3 = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  check('溢出检查·结果页 =0', overflow3 <= 0, `${overflow3}px`)

  // ---- 截图留证 ----
  const shotDir = process.env.TEMP
  await page.screenshot({ path: shotDir + '\\h5_e2e_result.png' })

  const realErrors = consoleErrors.filter((e) => !e.includes('favicon'))
  check('无控制台错误', realErrors.length === 0, realErrors.slice(0, 3).join(' / '))

  await browser.close()

  console.log(`\n通过 ${OK.length} 项，失败 ${FAIL.length} 项`)
  if (FAIL.length) { console.log('失败清单：'); FAIL.forEach((f) => console.log(' -', f)); process.exit(1) }
}

main().catch((e) => { console.error('E2E 异常:', e.message); process.exit(1) })
