/**
 * 前端视觉与响应式自检
 *
 * 三件事：
 *  1. 在桌面（1440）与手机（390）两个视口逐页截图
 *  2. 检测横向溢出：documentElement.scrollWidth 超过视口宽度即为「出框」
 *  3. 收集 console error 与 4xx/5xx 请求，顺带发现样式改动引起的运行时报错
 *
 * 登录态从 backend/.session.json 读，不在脚本里写口令。
 */
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import puppeteer from 'puppeteer-core'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(__dirname, '..')
const OUT = path.join(ROOT, 'screenshots', 'ui')
const SESSION = path.resolve(ROOT, '../backend/.session.json')
const BASE = process.env.BASE || 'http://127.0.0.1:5173'

const CHROME = [
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
].find((p) => fs.existsSync(p))

const PAGES = [
  { name: 'dashboard', url: '/dashboard' },
  { name: 'todos', url: '/todos' },
  { name: 'talent', url: '/talent' },
  { name: 'talent-detail', url: '/talent/1' },
  { name: 'match', url: '/match' },
  { name: 'notices', url: '/notices' },
  { name: 'kb-docs', url: '/kb/docs' },
  { name: 'kb-ask', url: '/kb/ask' },
  { name: 'bi', url: '/bi' },
  { name: 'orch', url: '/orchestrate' },
  { name: 'depts', url: '/system/depts' },
  { name: 'training', url: '/training' },
  { name: 'talent-import', url: '/talent/import' },
  { name: 'bi-reports', url: '/bi/reports' },
]

const VIEWPORTS = [
  { tag: 'desktop', width: 1440, height: 900 },
  { tag: 'mobile', width: 390, height: 844, isMobile: true, deviceScaleFactor: 2 },
]

function main() {
  if (!CHROME) throw new Error('未找到 Chrome/Edge')
  if (!fs.existsSync(SESSION)) throw new Error(`缺少会话文件：${SESSION}`)
  const session = JSON.parse(fs.readFileSync(SESSION, 'utf-8'))
  return { session }
}

const { session } = main()
fs.rmSync(OUT, { recursive: true, force: true })
fs.mkdirSync(OUT, { recursive: true })

const browser = await puppeteer.launch({
  executablePath: CHROME,
  headless: 'new',
  args: ['--no-sandbox', '--disable-dev-shm-usage', '--lang=zh-CN'],
})

const problems = []

for (const vp of VIEWPORTS) {
  const page = await browser.newPage()
  await page.setViewport(vp)

  const errors = []
  const bad = []
  page.on('console', (m) => {
    if (m.type() === 'error') errors.push(m.text().slice(0, 200))
  })
  page.on('pageerror', (e) => errors.push('pageerror: ' + String(e).slice(0, 200)))
  page.on('response', (r) => {
    if (r.status() >= 400) bad.push(`${r.status()} ${r.request().method()} ${r.url().replace(BASE, '')}`)
  })

  // 首屏前注入登录态，避免被路由守卫弹回登录页
  await page.evaluateOnNewDocument(
    (s) => {
      localStorage.setItem('token', s.token)
      localStorage.setItem('refreshToken', s.refreshToken || '')
      localStorage.setItem('userInfo', JSON.stringify(s.user))
    },
    session
  )

  for (const p of PAGES) {
    errors.length = 0
    bad.length = 0
    await page.goto(BASE + p.url, { waitUntil: 'networkidle2', timeout: 45000 })
    // 等卡片与表格渲染完（骨架屏用 animation，等 DOM 稳定即可）
    await new Promise((r) => setTimeout(r, 900))

    const metrics = await page.evaluate(() => {
      const de = document.documentElement
      const overflow = de.scrollWidth - de.clientWidth
      // 找出真正超宽的元素，便于定位是谁撑破的
      const wide = []
      if (overflow > 1) {
        document.querySelectorAll('*').forEach((el) => {
          const r = el.getBoundingClientRect()
          if (r.width > 0 && r.right > de.clientWidth + 1) {
            const cls = (el.className || '').toString().split(' ').slice(0, 2).join('.')
            if (wide.length < 5) wide.push(`${el.tagName.toLowerCase()}.${cls}@${Math.round(r.right)}`)
          }
        })
      }
      return {
        overflow,
        wide,
        title: document.querySelector('.page-title, .page-header .page-title')?.textContent?.trim() || '',
        sidebarVisible: !!document.querySelector('.sidebar'),
        bodyH: de.scrollHeight,
      }
    })

    const file = path.join(OUT, `${vp.tag}-${p.name}.png`)
    await page.screenshot({ path: file, fullPage: true })

    const line = `${vp.tag.padEnd(7)} ${p.name.padEnd(14)} 标题=${(metrics.title || '—').padEnd(8)} 横向溢出=${metrics.overflow}px`
    console.log(line)
    if (metrics.overflow > 1) {
      problems.push(`${vp.tag}/${p.name}: 横向溢出 ${metrics.overflow}px → ${metrics.wide.join(', ')}`)
    }
    if (errors.length) problems.push(`${vp.tag}/${p.name}: 控制台 ${errors.slice(0, 2).join(' | ')}`)
    if (bad.length) problems.push(`${vp.tag}/${p.name}: 请求异常 ${bad.slice(0, 2).join(' | ')}`)
  }

  await page.close()
}

await browser.close()

console.log('\n--- 问题清单 ---')
if (!problems.length) console.log('无')
else problems.forEach((p) => console.log('• ' + p))
