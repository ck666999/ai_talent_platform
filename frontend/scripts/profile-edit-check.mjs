/**
 * 静态契约检查：档案编辑功能（方案 A）
 * 校验后端字段映射 + 前端 API/弹窗接线，防止误删导致「待补全」档案无法补全
 * 纯源码断言，不依赖服务
 */
import { readFileSync } from 'node:fs'

const read = (p) => readFileSync(new URL(p, import.meta.url), 'utf-8')
const schema = read('../../backend/app/schemas/talent.py')
const service = read('../../backend/app/services/talent_service.py')
const router = read('../../backend/app/routers/talent.py')
const api = read('../src/api/talent.ts')
const detail = read('../src/views/talent/detail.vue')

let pass = 0
let fail = 0
const check = (name, cond, extra = '') => {
  if (cond) { pass++; console.log('  PASS', name) }
  else { fail++; console.log('  FAIL', name, extra) }
}

console.log('=== 后端：Schema 可写字段 ===')
check('BasicPatch 含 highestEdu', /class BasicPatch[\s\S]*?highestEdu/.test(schema))
check('BasicPatch 含 major', /class BasicPatch[\s\S]*?major/.test(schema))
check('BasicPatch 含 gradMonth', /class BasicPatch[\s\S]*?gradMonth/.test(schema))
check('BasicPatch 含 addressCity/District', /class BasicPatch[\s\S]*?addressCity[\s\S]*?addressDistrict/.test(schema))

console.log('=== 后端：映射与分组修正 ===')
check('CAMEL_MAP 含 highestEdu→highest_edu', /"highestEdu":\s*"highest_edu"/.test(service))
check('CAMEL_MAP 含 major', /"major":\s*"major"/.test(service))
check('CAMEL_MAP 含 gradMonth→grad_month', /"gradMonth":\s*"grad_month"/.test(service))
check('GROUP_FIELD_MAP 修正 expectation.city→expect_city', /"expectation":\s*\{\s*"city":\s*"expect_city"/.test(service))
check('update_profile 按分组查映射', /GROUP_FIELD_MAP\.get\(group_name/.test(service))
check('WRITABLE_FIELDS 含 L2 字段', /WRITABLE_FIELDS[\s\S]*?"highest_edu"[\s\S]*?"work_years"/.test(service))

console.log('=== 后端：路由契约 ===')
check('PUT /talent/{id} 存在', /@router\.put\("\/\{profile_id\}"[\s\S]*?update_talent/.test(router))
check('编辑接口需 talent:write', /@router\.put\("\/\{profile_id\}"[\s\S]*?require_perm\("talent:write"\)/.test(router))
check('确认低置信接口保留', /@router\.post\("\/\{profile_id\}\/confirm"/.test(router))

console.log('=== 前端：API 接线 ===')
check('导出 updateProfile', /export function updateProfile/.test(api))
check('入参含 version（乐观锁）', /TalentUpdatePayload[\s\S]*?version:\s*number/.test(api))
check('用 PUT 方法', /function updateProfile[\s\S]*?request\.put/.test(api))

console.log('=== 前端：详情页编辑弹窗 ===')
check('引入 updateProfile', /import[\s\S]*?updateProfile[\s\S]*?from '@\/api\/talent'/.test(detail))
check('编辑按钮受 canWrite 门控', /编辑档案/.test(detail) && /v-if="canWrite"[\s\S]*?openEditDialog/.test(detail))
check('L2 关键字段高亮', /l2-missing/.test(detail) && /editForm\.highestEdu/.test(detail))
check('diff 策略只提交变化字段', /editInitial[\s\S]*?now === before\) continue/.test(detail))
check('保存后刷新详情与变更历史', /updateProfile[\s\S]*?await load\(\)[\s\S]*?await loadHistory\(\)/.test(detail))
check('乐观锁 40904 提示', /40904/.test(detail))

console.log('=== 前端：字段控件类型 ===')
check('毕业月份使用月份选择器', /毕业月份[\s\S]{0,300}type="month"[\s\S]{0,240}value-format="YYYY-MM"/.test(detail))
check('出生年月使用月份选择器', /出生年月[\s\S]{0,300}type="month"[\s\S]{0,240}value-format="YYYY-MM"/.test(detail))
check('工作年限使用数字输入框', /工作年限[\s\S]{0,300}el-input-number[\s\S]{0,300}v-model="workYearsModel"/.test(detail))
check('期望薪资使用数字输入框', /期望薪资[\s\S]{0,300}el-input-number[\s\S]{0,300}v-model="salaryMinModel"/.test(detail))
check('最高薪资使用数字输入框', /最高薪资[\s\S]{0,300}el-input-number[\s\S]{0,300}v-model="salaryMaxModel"/.test(detail))
check('到岗时间使用日期选择器', /到岗时间[\s\S]{0,300}type="date"[\s\S]{0,240}value-format="YYYY-MM-DD"/.test(detail))
check('数字控件保持字符串提交契约', /String\(editForm\.value\[name\] \?\? ''\)\.trim\(\)/.test(detail))

console.log(`\n结果 ${pass} PASS / ${fail} FAIL`)
if (fail > 0) process.exit(1)
