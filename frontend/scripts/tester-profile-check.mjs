// 测试账号档案绑定脚本静态检查：验证只针对 1435、不碰内置角色、回滚标记完备。
// 纯源码断言，不依赖服务。
import { readFileSync } from 'node:fs'

const src = readFileSync(new URL('../../backend/scripts/bind_tester_profile.py', import.meta.url), 'utf-8')
let pass = 0, fail = 0
function check(name, ok, extra = '') {
  if (ok) { pass++; console.log('  PASS', name) }
  else { fail++; console.log('  FAIL', name, extra) }
}

console.log('=== 测试账号档案绑定脚本检查 ===')
check('固定账号 1435', src.includes('TESTER_USER_ID = 1435'))
check('档案标记批次', src.includes('TESTER_BATCH = "TESTER_PROFILE_1435"'))
check('扩展角色标记', src.includes('TESTER_ROLE_CODE = "tester_ext"'))
check('只授予两项权限', /GRANT_PERMS = \("match:compute", "kb:read"\)/.test(src))
check('不修改内置角色', !src.includes("code='employee'") && !src.includes('UPDATE sys_role'))
check('扩展角色非内置', src.includes('is_builtin)\n           VALUES (1, %s, %s, %s, 0)'))
check('不建 data_scope 行（保持 self）', !src.includes('INSERT INTO sys_data_scope'))
check('单事务回滚', src.includes('conn.rollback()') && src.includes('conn.commit()'))
check('支持 --clean', src.includes('ap.add_argument("--clean"'))
check('支持 --stats', src.includes('ap.add_argument("--stats"'))
check('回滚恢复原始绑定', src.includes('ORIGINAL_PROFILE_ID = None') && src.includes('ORIGINAL_DEPT_ID = None'))
check('档案身份 employee', src.includes('"employee", "active", "陈"'))
check('部门技术部 2', src.includes('DEPT_ID = 2'))
check('满足 contact 约束（填 email）', src.includes('tester1435@example.com'))
check('关联数据 3 类', ['talent_skill', 'talent_edu', 'talent_work_exp'].every(t => src.includes(t)))
check('精确清理子表', src.includes('f"DELETE FROM {table} WHERE profile_id IN ({ph})"') && /\("talent_skill", "skills"\), \("talent_edu", "edus"\), \("talent_work_exp", "works"\)/.test(src))

console.log(`\n结果: ${pass} PASS / ${fail} FAIL`)
process.exit(fail ? 1 : 0)
