// 把「系统现状说明文档」第 3.1 节的分层架构图 SVG 渲染成高清 PNG
// 用法：cd frontend && node scripts/render-arch-png.mjs
// 产物：assets/architecture-diagram.png（2x 高清，Typora 可直接显示）
import puppeteer from 'puppeteer-core'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, resolve } from 'node:path'

const here = dirname(fileURLToPath(import.meta.url))
const root = resolve(here, '../..')
const svgPath = resolve(root, 'assets/architecture-diagram.svg')
const pngPath = resolve(root, 'assets/architecture-diagram.png')

const svg = readFileSync(svgPath, 'utf-8')
const browser = await puppeteer.launch({
  executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless: true,
  args: ['--no-sandbox', '--disable-setuid-sandbox', '--disable-gpu', '--disable-dev-shm-usage'],
})
const page = await browser.newPage()
await page.setViewport({ width: 680, height: 636, deviceScaleFactor: 2 })
await page.setContent(`<!doctype html><html><head><meta charset="utf-8"></head><body style="margin:0;background:#fff">${svg}</body></html>`, { waitUntil: 'load' })
const el = await page.$('svg')
if (!el) throw new Error('未找到 SVG 元素')
await el.screenshot({ path: pngPath })
await browser.close()
console.log('PNG 已生成：', pngPath)
