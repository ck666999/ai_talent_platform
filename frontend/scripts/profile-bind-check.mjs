// 档案绑定功能静态契约检查：验证前后端链路字段一致 + 唯一性校验落地。
// 纯源码断言，不依赖服务。
import { readFileSync } from 'node:fs'

const root = new URL('../../', import.meta.url)
const read = (p) => readFileSync(new URL(p, root), 'utf-8')
const schema = read('backend/app/schemas/user.py')
const service = read('backend/app/services/user_service.py')
const router = read('backend/app/routers/users.py')
const api = read('frontend/src/api/user.ts')
const view = read('frontend/src/views/system/users.vue')

let pass = 0, fail = 0
function check(name, ok, extra = '') {
  if (ok) { pass++; console.log('  PASS', name) }
  else { fail++; console.log('  FAIL', name, extra) }
}

console.log('=== 档案绑定契约检查 ===')
// 后端 schema
check('UserCreateRequest 含 profile_id', /class UserCreateRequest[\s\S]*?profile_id:/.test(schema))
check('UserUpdateRequest 含 profile_id(null解绑)', /class UserUpdateRequest[\s\S]*?profile_id:[\s\S]*?null 表示解绑/.test(schema))
check('UserItem 含 profile_id/profile_name', /class UserItem[\s\S]*?profile_name/.test(schema))
// 后端 service 唯一性
check('存在 _validate_profile_id 校验', service.includes('def _validate_profile_id'))
check('校验档案已合并/删除', service.includes('TalentProfile.status != "merged"') && service.includes('TalentProfile.deleted_at.is_(None)'))
check('唯一性：排除自身账号后查占用', service.includes('SysUser.id != exclude_user_id'))
check('占用抛 409', /该档案已绑定其他账号/.test(service))
check('create_user 写入 profile_id', /profile_id=profile_id/.test(service))
check('update_user 仅在显式传时处理', service.includes('if "profile_id" in update_data'))
check('提供可绑定档案列表方法', service.includes('def list_bindable_profiles'))
// 后端 router
check('新增 bindable-profiles 接口', router.includes('@router.get("/bindable-profiles"'))
check('该接口 user:write 权限', /bindable-profiles[\s\S]*?require_perm\("user:write"\)/.test(router))
check('409 业务错误透传(create)', /create_user[\s\S]*?status_code in \(400, 404, 409\)/.test(router))
check('409 业务错误透传(update)', /update_user[\s\S]*?status_code in \(400, 404, 409\)/.test(router))
// 前端
check('api 含 BindableProfile 类型', api.includes('export interface BindableProfile'))
check('api 含 listBindableProfiles 调用', api.includes("'/users/bindable-profiles'"))
check('UserCreateRequest.profile_id', /interface UserCreateRequest[\s\S]*?profile_id\?/.test(api))
check('UserUpdateRequest.profile_id 可 null', /interface UserUpdateRequest[\s\S]*?profile_id\?: string \| null/.test(api))
check('列表展示关联档案列', view.includes('关联档案'))
check('弹窗档案下拉可清空/筛选', view.includes('clearable') && view.includes('filterable'))
check('占用档案不可选(disabled)', view.includes(':disabled="p.bound"'))
check('新建传 profile_id', /profile_id: form\.profile_id \|\| undefined/.test(view))
check('编辑传 profile_id(null解绑)', /profile_id: form\.profile_id \|\| null/.test(view))

console.log(`\n结果: ${pass} PASS / ${fail} FAIL`)
process.exit(fail ? 1 : 0)
