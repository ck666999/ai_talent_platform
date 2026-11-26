// 登录页视觉重构验证：视觉元素存在 + 表单功能/事件保留 + 截图
import puppeteer from 'puppeteer-core'
const browser = await puppeteer.launch({
  executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless: 'new', args: ['--no-sandbox'],
})
const PASS = [], FAIL = []
const check = (n, ok, d) => (ok ? PASS : FAIL).push(`${ok ? 'PASS' : 'FAIL'} ${n}${d ? ' :: ' + d : ''}`)
const page = await browser.newPage()
const errors = []
page.on('pageerror', e => errors.push(String(e).slice(0, 120)))
await page.setViewport({ width: 1440, height: 900, deviceScaleFactor: 1 })
await page.goto('http://localhost:5173/login', { waitUntil: 'networkidle2' })

// 视觉：装饰层与表单卡片
const visual = await page.evaluate(() => {
  const left = document.querySelector('.login-left')
  const card = document.querySelector('.form-card')
  const orbs = document.querySelectorAll('.orb').length
  const cs = e => getComputedStyle(e)
  return {
    hasLeft: !!left,
    leftBg: left ? cs(left).backgroundImage.includes('gradient') : false,
    orbs,
    cardRadius: card ? cs(card).borderRadius : '',
    cardShadow: card ? cs(card).boxShadow !== 'none' : false,
    hasGlow: !!document.querySelector('.form-glow'),
  }
})
check('左侧品牌渐变生效', visual.hasLeft && visual.leftBg)
check('弥散光球存在（3 个）', visual.orbs === 3, `orbs=${visual.orbs}`)
check('表单卡片圆角生效', visual.cardRadius === '18px', `radius=${visual.cardRadius}`)
check('表单卡片投影生效', visual.cardShadow)
check('卡片柔光装饰存在', visual.hasGlow)

// 功能保留：输入框、演示账号 chips、提交按钮逻辑
const func = await page.evaluate(() => {
  const inputs = [...document.querySelectorAll('.form-card input')]
  const chips = [...document.querySelectorAll('.demo .chip')]
  return {
    inputCount: inputs.length,
    userVal: inputs[0]?.value,
    pwType: inputs[1]?.type,
    chipCount: chips.length,
    submitText: document.querySelector('.submit')?.textContent?.trim(),
  }
})
check('两个输入框保留且账号预填', func.inputCount === 2 && func.userVal === 'hrlead', JSON.stringify(func))
check('密码框 type=password 保留', func.pwType === 'password')
check('演示账号 chips 保留（5 个）', func.chipCount === 5, `chips=${func.chipCount}`)
check('提交按钮保留', func.submitText === '登录')

// 交互保留：点击 chip 回填账号（纯前端，不发请求）
await page.click('.demo .chip:nth-child(2)')
const picked = await page.$eval('.form-card input', el => el.value)
check('点击演示 chip 仍回填账号', picked === 'zhangsan', `value=${picked}`)

// 无横向溢出
const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
check('桌面视口无横向溢出', overflow <= 0, `overflow=${overflow}px`)
check('无 JS 运行时错误', errors.length === 0, errors.join(' | '))

await page.screenshot({ path: 'screenshots/login-redesign.png', fullPage: false })

// 移动端 375px
await page.setViewport({ width: 375, height: 812, deviceScaleFactor: 1 })
await page.reload({ waitUntil: 'networkidle2' })
const mob = await page.evaluate(() => ({
  leftHidden: getComputedStyle(document.querySelector('.login-left')).display === 'none',
  overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
}))
check('移动端隐藏左侧品牌区', mob.leftHidden)
check('移动端无横向溢出', mob.overflow <= 0, `overflow=${mob.overflow}px`)
await page.screenshot({ path: 'screenshots/login-redesign-mobile.png', fullPage: false })

await browser.close()
console.log(PASS.join('\n'))
if (FAIL.length) { console.log(FAIL.join('\n')); process.exit(1) }
console.log(`${PASS.length}/${PASS.length + FAIL.length} PASS`)
