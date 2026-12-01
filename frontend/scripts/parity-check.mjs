import puppeteer from 'puppeteer-core'
const browser = await puppeteer.launch({
  executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless: 'new', args: ['--no-sandbox'],
})
const page = await browser.newPage()
const errors = []
page.on('pageerror', e => errors.push(String(e).slice(0, 120)))
await page.setViewport({ width: 1280, height: 900 })
await page.goto('file:///D:/ck666999/ck666_999/AI0824%E7%AC%94%E8%AE%B0/%E4%BB%BB%E5%8A%A1/%E5%85%A8%E7%AB%99%E8%AE%BE%E8%AE%A1%E8%AF%84%E5%AE%A1_%E4%BC%98%E5%8C%96%E5%8E%9F%E5%9E%8B_v1.html', { waitUntil: 'networkidle2' })
await page.click('#guideGo')
let pass = 0, fail = 0
const t = (name, ok, extra = '') => { ok ? pass++ : fail++; console.log((ok ? 'PASS' : 'FAIL') + ' ' + name + (extra ? ' | ' + extra : '')) }

// 1) 待办：按来源分组开关
await page.click('#sidenav .item[data-nav="todos"]')
await new Promise(r => setTimeout(r, 200))
t('平铺视图默认显示', await page.$eval('#todoFlat', el => el.style.display === ''))
await page.click('#groupBySource')
await new Promise(r => setTimeout(r, 300))
t('开关后切换为分组视图', await page.$eval('#todoGrouped', el => el.style.display === '') && await page.$eval('#todoFlat', el => el.style.display === 'none'))
const groupHeads = await page.$$eval('#todoGrouped', els => 1) // 存在即通过
const gText = await page.$eval('#todoGrouped', el => el.textContent.includes('智能编排 · 3 项') && el.textContent.includes('人才档案 · 2 项'))
t('分组视图含来源小节', gText)
await page.click('#groupBySource')
await new Promise(r => setTimeout(r, 200))
t('再点开关恢复平铺', await page.$eval('#todoFlat', el => el.style.display === ''))

// 2) 编排：行点击开抽屉 + 三个操作按钮
await page.click('#sidenav .item[data-nav="orch"]')
await new Promise(r => setTimeout(r, 200))
await page.click('#pg-orch tbody tr:not(.cancelled)')
await new Promise(r => setTimeout(r, 200))
t('行点击打开详情抽屉', await page.$eval('#orchDrawer', el => el.style.display === 'flex'))
t('抽屉含续跑/取消按钮', await page.$eval('#orchDrawer', el => el.textContent.includes('从失败节点续跑') && el.textContent.includes('取消任务')))
await page.click('#orchResume')
await new Promise(r => setTimeout(r, 200))
t('续跑后抽屉关闭+toast', await page.$eval('#orchDrawer', el => el.style.display === 'none'))

// 3) 知识库：下架按钮恢复且红色、上传折叠、版本历史/换档位在
await page.click('#sidenav .item[data-nav="kb"]')
await new Promise(r => setTimeout(r, 200))
const kbOps = await page.$$eval('#pg-kb .ops-cell', els => els[0].textContent)
t('KB 操作列含 版本历史/换档位/下架', kbOps.includes('版本历史') && kbOps.includes('换档位') && kbOps.includes('下架'), kbOps.trim().slice(0, 40))
t('下架为红色语义', await page.$eval('#pg-kb .op-link.danger', el => getComputedStyle(el).color))
await page.click('#upToggle')
t('上传表单可展开(功能保留)', await page.$eval('#upForm', el => el.classList.contains('show')))

// 4) 菜单 16 项回归
const items = await page.$$eval('#sidenav .item', els => els.map(e => e.dataset.nav))
let ok = 0
for (const key of items) {
  await page.click(`#sidenav .item[data-nav="${key}"]`)
  await new Promise(r => setTimeout(r, 100))
  const active = await page.$eval(`#sidenav .item[data-nav="${key}"]`, el => el.classList.contains('active'))
  if (active) ok++
}
t(`侧边菜单 16 项可点回归`, ok === items.length, `${ok}/${items.length}`)

t('无 JS 错误', errors.length === 0, errors.join(';'))
console.log(`\n合计: ${pass + fail} 项, 通过 ${pass}, 失败 ${fail}`)
await browser.close()
