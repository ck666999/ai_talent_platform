-- ============================================================
-- AI 数字化人才平台 · 初始数据
-- 版本：v1.0   日期：2026-11-08
-- 用法：psql -U talent -d talent_db -f seed.sql
-- 说明：可重复执行（INSERT IGNORE）
--       所有账号初始密码：demo1234
-- ============================================================

-- ============================================================
-- 1. 组织架构
-- ============================================================
-- ============================================================
-- 幂等清理：本文件仅用于开发/演示环境初始化
-- talent_profile 无业务唯一键（允许同名），重复执行会累积，故先清演示数据
-- 【生产环境不要执行本文件】
-- ============================================================
DELETE FROM talent_tag_rel;
DELETE FROM talent_work_exp;
DELETE FROM talent_edu;
DELETE FROM talent_skill;
DELETE FROM talent_change_log;
DELETE FROM talent_duplicate_log;
DELETE FROM talent_parse_task;
DELETE FROM talent_file;
DELETE FROM talent_profile;
DELETE FROM exam_answer;
DELETE FROM exam_review;
DELETE FROM exam_ability_score;
DELETE FROM exam_rating;
DELETE FROM exam_task;
DELETE FROM exam_paper;
DELETE FROM exam_question_option;
DELETE FROM exam_question;
DELETE FROM match_result;
DELETE FROM gap_record;
DELETE FROM training_record;
DELETE FROM exam_ability_score;
DELETE FROM exam_rating;
DELETE FROM position_requirement;
DELETE FROM position_model;
DELETE FROM candidate_invite;
DELETE FROM sys_scheduled_job;
-- M7 编排任务：M8 演示数据（待确认/失败各一条）依赖它们从这条清理起步
DELETE FROM orch_task;
-- M8：待办与通知都是从上面这些表派生的，源数据清了不清它们会留下指向已删对象的脏待办
DELETE FROM todo_item;
DELETE FROM notification;
DELETE FROM notification_setting;

-- ---------- 自增归零（必须）----------
-- 下面的 INSERT 都不写主键，而 exam_ability_score / gap_record / orch_task 等表
-- 用 profile_id = 1..9 这类硬编码外键引用档案。若不归零，第二次执行 seed 得到的
-- 档案 id 会从 10 开始，所有引用静默失配——接口不报错，只是「查不到人」。
ALTER TABLE talent_profile        AUTO_INCREMENT = 1;
ALTER TABLE talent_work_exp       AUTO_INCREMENT = 1;
ALTER TABLE talent_edu            AUTO_INCREMENT = 1;
ALTER TABLE talent_skill          AUTO_INCREMENT = 1;
ALTER TABLE talent_file           AUTO_INCREMENT = 1;
ALTER TABLE talent_parse_task     AUTO_INCREMENT = 1;
ALTER TABLE exam_question         AUTO_INCREMENT = 1;
ALTER TABLE exam_question_option  AUTO_INCREMENT = 1;
ALTER TABLE exam_paper            AUTO_INCREMENT = 1;
ALTER TABLE exam_task             AUTO_INCREMENT = 1;
ALTER TABLE exam_answer           AUTO_INCREMENT = 1;
ALTER TABLE exam_review           AUTO_INCREMENT = 1;
ALTER TABLE exam_ability_score    AUTO_INCREMENT = 1;
ALTER TABLE exam_rating           AUTO_INCREMENT = 1;
ALTER TABLE position_model        AUTO_INCREMENT = 1;
ALTER TABLE position_requirement  AUTO_INCREMENT = 1;
ALTER TABLE match_result          AUTO_INCREMENT = 1;
ALTER TABLE gap_record            AUTO_INCREMENT = 1;
ALTER TABLE training_record       AUTO_INCREMENT = 1;
ALTER TABLE candidate_invite      AUTO_INCREMENT = 1;
ALTER TABLE sys_scheduled_job     AUTO_INCREMENT = 1;
ALTER TABLE todo_item             AUTO_INCREMENT = 1;
ALTER TABLE notification          AUTO_INCREMENT = 1;
ALTER TABLE notification_setting  AUTO_INCREMENT = 1;
ALTER TABLE orch_task             AUTO_INCREMENT = 1;
-- 员工账号→档案的绑定也要重置：否则重建后 profile_id 仍指向已删除的旧 id
UPDATE sys_user SET profile_id = NULL;

INSERT IGNORE INTO sys_dept (id, parent_id, name, path, sort_no) VALUES
  (1, NULL, '总公司',   '/1/',      1),
  (2, 1,    '技术部',   '/1/2/',    1),
  (3, 1,    '市场部',   '/1/3/',    2),
  (4, 1,    '销售部',   '/1/4/',    3),
  (5, 1,    '职能部',   '/1/5/',    4)
;

INSERT IGNORE INTO sys_dept (parent_id, name, path, sort_no) VALUES
  (2, '后端组', '/1/2/6/', 1),
  (2, '前端组', '/1/2/7/', 2),
  (2, '测试组', '/1/2/8/', 3)
;

-- ============================================================
-- 2. 角色
-- ============================================================
INSERT IGNORE INTO sys_role (code, name, description) VALUES
  ('sys_admin',     '系统管理员', '平台配置、用户与权限管理，全量数据+强审计'),
  ('hr_lead',       'HR 负责人',  '档案全量管理、测评审核、招聘决策'),
  ('hr_specialist', 'HR 专员',    '本部门档案录入、测评复核、日常检索'),
  ('biz_lead',      '业务负责人', '本部门用人需求、团队能力管理'),
  ('employee',      '员工',       '查看本人档案、参加测评与培训')
;

-- ============================================================
-- 3. 权限点
-- ============================================================
INSERT IGNORE INTO sys_permission (code, name, module, type) VALUES
  -- M1
  ('user:read','查看用户','m1','action'),
  ('user:write','管理用户','m1','action'),
  ('role:read','查看角色','m1','action'),
  ('role:write','配置角色权限','m1','action'),
  ('dept:read','查看组织架构','m1','action'),
  ('dept:write','维护组织架构','m1','action'),
  ('log:read','查看操作日志','m1','action'),
  ('sms:read','查看短信消息','m1','action'),
  -- M1 审批流（2026-11-24 补）：申请单是 m8 待办池 m1_perm 来源的数据源
  ('auth:apply','提交权限申请','m1','action'),
  ('auth:approve','审批权限申请','m1','action'),
  ('log:export','导出操作日志','m1','action'),
  -- 数据与字段权限（M1/M2）
  ('talent:cross_dept','跨部门档案浏览','m2','data'),
  ('talent:field_l2','查看手机号/邮箱明文（他人）','m2','field'),
  ('talent:field_self','查看本人档案全部字段','m2','field'),
  ('talent:field_l3','查看身份证/薪资明文','m2','field'),
  -- M2
  ('talent:read','查看档案','m2','action'),
  ('talent:write','编辑档案','m2','action'),
  ('talent:import','批量导入','m2','action'),
  ('talent:export','导出档案','m2','action'),
  ('talent:merge','合并档案','m2','action'),
  ('talent:tag','维护标签','m2','action'),
  -- M3
  ('kb:read','查看文档','m3','action'),
  ('kb:write','维护文档','m3','action'),
  ('kb:ask','知识问答','m3','action'),
  -- M4
  ('bi:ask','智能问数','m4','action'),
  ('bi:metric:config','配置指标可见范围','m4','action'),
  ('bi:report','生成报告','m4','action'),
  -- M5
  ('exam:question','维护题库','m5','action'),
  ('exam:task','发起测评','m5','action'),
  ('exam:review','复核测评','m5','action'),
  ('exam:rating','确认评级','m5','action'),
  ('exam:take','参加测评/提交答卷','m5','action'),
  -- M6
  ('position:read','查看岗位','m6','action'),
  ('position:write','编辑岗位','m6','action'),
  ('position:publish','发布岗位','m6','action'),
  ('match:compute','执行匹配','m6','action'),
  ('gap:read','查看能力缺口','m6','action'),
  ('training:read','查看培训记录','m6','action'),
  ('training:confirm','确认培训记录','m6','action'),
  ('training:self','提交本人培训记录','m6','action'),
  -- M7
  ('orch:run','创建编排任务','m7','action'),
  ('orch:confirm','确认编排结果','m7','action'),
  -- M8
  ('todo:read','查看待办','m8','action'),
  ('search:global','全局搜索','m8','action'),
  ('notice:config','通知设置','m8','action')
;

-- ============================================================
-- 4. 角色权限分配
-- ============================================================
-- 系统管理员：全部
INSERT IGNORE INTO sys_role_perm (role_id, perm_id)
SELECT r.id, p.id FROM sys_role r CROSS JOIN sys_permission p
WHERE r.code = 'sys_admin'
;

-- HR 负责人：除 user/role/dept 写、log:export 外全部（含 L3 字段、跨部门）
INSERT IGNORE INTO sys_role_perm (role_id, perm_id)
SELECT r.id, p.id FROM sys_role r CROSS JOIN sys_permission p
WHERE r.code = 'hr_lead'
  AND p.code NOT IN ('user:write','role:write','dept:write')
;

-- HR 专员：档案读写导入、测评复核、知识问答、待办
-- 字段级：有 L2（手机号/邮箱本部门明文），无 L3（身份证/薪资不显示）——M1.3
INSERT IGNORE INTO sys_role_perm (role_id, perm_id)
SELECT r.id, p.id FROM sys_role r CROSS JOIN sys_permission p
WHERE r.code = 'hr_specialist'
  AND p.code IN ('talent:read','talent:write','talent:import','talent:export','talent:field_l2',
                 'exam:review','exam:task','position:read','match:compute','gap:read',
                 'training:read','training:confirm',
                 'kb:read','kb:ask','bi:ask','todo:read','search:global','notice:config','sms:read',
                 -- v1.3 修正（M7 开发）：契约写「创建编排任务 HR 专员+」，
                 -- 但原权限集里没有 orch:run，导致 HR 专员连创建入口都打不开
                 'orch:run','orch:confirm',
                 -- v1.4（M1 审批流）：专员可提交权限申请
                 'auth:apply')
;

-- 业务负责人：档案只读（本部门）、岗位、匹配、缺口、培训确认
-- v1.2 修正（M8 联调）：补 orch:confirm。M8.1 把「待确认推荐包」列为业务负责人首页待办，
-- 但他原本没有编排确认权限 → 该待办永远扫不出来，首页那块等于画上去的。
INSERT IGNORE INTO sys_role_perm (role_id, perm_id)
SELECT r.id, p.id FROM sys_role r CROSS JOIN sys_permission p
WHERE r.code = 'biz_lead'
  AND p.code IN ('talent:read','position:read','position:write','match:compute',
                 'gap:read','training:read','training:confirm','orch:confirm','orch:run','todo:read',
                 'search:global','kb:ask','bi:ask',
                 -- v1.4（M1 审批流）：业务负责人可提交权限申请
                 'auth:apply')
;

-- 员工：只看自己（靠数据范围 self），问答与待办
-- v1.1 修正：原仅 3 个权限点，连 talent:read 都没有 → 员工登录后打不开"我的档案"（M1.3、M8 员工工作台直接失效）
-- 为什么不直接给 field_l3：L3 是"看他人身份证/薪资"，员工基数最大，一旦范围过滤出 bug 就是全员泄露；
-- 改用 field_self（仅当 target==self 时放行全部字段），把风险限制在"自己那份"。
INSERT IGNORE INTO sys_role_perm (role_id, perm_id)
SELECT r.id, p.id FROM sys_role r CROSS JOIN sys_permission p
WHERE r.code = 'employee'
  AND p.code IN ('talent:read','talent:field_self',
                 'exam:take','position:read','gap:read','training:read','training:self',
                 'kb:ask','todo:read','notice:config','search:global',
                 -- v1.4（M1 审批流）：员工可提交权限申请
                 'auth:apply')
;

-- ============================================================
-- 5. 数据范围
-- ============================================================
INSERT IGNORE INTO sys_data_scope (role_id, scope_type, subject_types)
SELECT id, 'all',          'employee,candidate' FROM sys_role WHERE code = 'sys_admin'
;
INSERT IGNORE INTO sys_data_scope (role_id, scope_type, subject_types)
SELECT id, 'all',          'employee,candidate' FROM sys_role WHERE code = 'hr_lead'
;
INSERT IGNORE INTO sys_data_scope (role_id, scope_type, subject_types)
SELECT id, 'dept',         'employee,candidate' FROM sys_role WHERE code = 'hr_specialist'
;
INSERT IGNORE INTO sys_data_scope (role_id, scope_type, subject_types)
SELECT id, 'dept',         'employee,candidate' FROM sys_role WHERE code = 'biz_lead'
;
INSERT IGNORE INTO sys_data_scope (role_id, scope_type, subject_types)
SELECT id, 'self',         'employee' FROM sys_role WHERE code = 'employee'
;

-- ============================================================
-- 6. 账号（初始密码 demo1234）
-- ============================================================
INSERT IGNORE INTO sys_user (username, password_hash, real_name, phone, email, dept_id) VALUES
  ('admin',    '$2b$12$KzyH/EczWKHPvXW5pQ9XKeoiVvaJACrC6fV6ZboverzAXg9KZaLpO', '系统管理员', '13800000001', 'admin@example.com',    1),
  ('hrlead',   '$2b$12$KzyH/EczWKHPvXW5pQ9XKeoiVvaJACrC6fV6ZboverzAXg9KZaLpO', '赵敏',       '13800000002', 'hrlead@example.com',   5),
  ('zhangsan', '$2b$12$KzyH/EczWKHPvXW5pQ9XKeoiVvaJACrC6fV6ZboverzAXg9KZaLpO', '张三',       '13800000003', 'zhangsan@example.com', 2),
  ('lisi_hr',  '$2b$12$KzyH/EczWKHPvXW5pQ9XKeoiVvaJACrC6fV6ZboverzAXg9KZaLpO', '李思',       '13800000004', 'lisi_hr@example.com',  2),
  ('lihua',    '$2b$12$KzyH/EczWKHPvXW5pQ9XKeoiVvaJACrC6fV6ZboverzAXg9KZaLpO', '李华',       '13800000005', 'lihua@example.com',    2),
  ('wangqiang','$2b$12$KzyH/EczWKHPvXW5pQ9XKeoiVvaJACrC6fV6ZboverzAXg9KZaLpO', '王强',       '13800000006', 'wangqiang@example.com',3),
  ('chenchen', '$2b$12$KzyH/EczWKHPvXW5pQ9XKeoiVvaJACrC6fV6ZboverzAXg9KZaLpO', '陈晨',       '13800000007', 'chenchen@example.com', 2),
  ('zhaoliu',  '$2b$12$KzyH/EczWKHPvXW5pQ9XKeoiVvaJACrC6fV6ZboverzAXg9KZaLpO', '赵六',       '13800000008', 'zhaoliu@example.com',  4)
;

INSERT IGNORE INTO sys_user_role (user_id, role_id)
SELECT u.id, r.id FROM sys_user u JOIN sys_role r ON
  (u.username = 'admin'     AND r.code = 'sys_admin') OR
  (u.username = 'hrlead'    AND r.code = 'hr_lead') OR
  (u.username IN ('zhangsan','lisi_hr') AND r.code = 'hr_specialist') OR
  (u.username = 'lihua'     AND r.code = 'biz_lead') OR
  (u.username IN ('wangqiang','zhaoliu') AND r.code = 'biz_lead') OR
  (u.username = 'chenchen'  AND r.code = 'employee')
;

-- ============================================================
-- 7. 标签类目与标签（5 类 · 62 个）
-- ============================================================
INSERT IGNORE INTO talent_tag_category (code, name, sort_no) VALUES
  ('basic',    '基本属性', 1),
  ('skill',    '技能能力', 2),
  ('industry', '行业经验', 3),
  ('function', '岗位职能', 4),
  ('intent',   '职业意向', 5)
;

-- 基本属性（12）
INSERT IGNORE INTO talent_tag (category_id, code, name, rule_expr, sort_no)
SELECT c.id, v.code, v.name, v.rule, v.sn FROM talent_tag_category c,
(SELECT 'edu_college' AS code, '大专' AS name, 'highest_edu = ''大专''' AS rule, 1 AS sn
  UNION ALL SELECT 'edu_bachelor', '本科', 'highest_edu = ''本科''', 2
  UNION ALL SELECT 'edu_master', '硕士', 'highest_edu = ''硕士''', 3
  UNION ALL SELECT 'edu_doctor', '博士', 'highest_edu = ''博士''', 4
  UNION ALL SELECT 'exp_lt1', '1 年以内', 'work_years < 1', 5
  UNION ALL SELECT 'exp_1_3', '1-3 年', 'work_years >= 1 AND work_years < 3', 6
  UNION ALL SELECT 'exp_3_5', '3-5 年', 'work_years >= 3 AND work_years < 5', 7
  UNION ALL SELECT 'exp_5_10', '5-10 年', 'work_years >= 5 AND work_years < 10', 8
  UNION ALL SELECT 'exp_gt10', '10 年以上', 'work_years >= 10', 9
  UNION ALL SELECT 'city_tier1', '一线城市', 'city IN (''北京'',''上海'',''广州'',''深圳'')', 10
  UNION ALL SELECT 'city_tier2', '新一线', 'city IN (''成都'',''杭州'',''武汉'',''西安'',''苏州'',''东莞'')', 11
  UNION ALL SELECT 'fresh_grad', '应届生', 'has_work_exp = false', 12) v
WHERE c.code = 'basic'
;

-- 技能能力（20）
INSERT IGNORE INTO talent_tag (category_id, code, name, rule_expr, sort_no)
SELECT c.id, v.code, v.name, NULL, v.sn FROM talent_tag_category c,
(SELECT 'sk_java' AS code, 'Java' AS name, 1 AS sn
  UNION ALL SELECT 'sk_python', 'Python', 2
  UNION ALL SELECT 'sk_go', 'Go', 3
  UNION ALL SELECT 'sk_js', 'JavaScript', 4
  UNION ALL SELECT 'sk_spring', 'Spring Cloud', 5
  UNION ALL SELECT 'sk_db', '数据库', 6
  UNION ALL SELECT 'sk_redis', 'Redis', 7
  UNION ALL SELECT 'sk_k8s', 'Kubernetes', 8
  UNION ALL SELECT 'sk_mq', '消息队列', 9
  UNION ALL SELECT 'sk_micro', '微服务', 10
  UNION ALL SELECT 'sk_da', '数据分析', 11
  UNION ALL SELECT 'sk_ml', '机器学习', 12
  UNION ALL SELECT 'sk_test', '自动化测试', 13
  UNION ALL SELECT 'sk_ui', 'UI 设计', 14
  UNION ALL SELECT 'sk_pm', '项目管理', 15
  UNION ALL SELECT 'sk_en', '英语流利', 16
  UNION ALL SELECT 'sk_cpa', 'CPA', 17
  UNION ALL SELECT 'sk_pmp', 'PMP', 18
  UNION ALL SELECT 'sk_legal', '法律职业资格', 19
  UNION ALL SELECT 'sk_hrm', '人力资源管理师', 20) v
WHERE c.code = 'skill'
;

-- 行业经验（10）
INSERT IGNORE INTO talent_tag (category_id, code, name, rule_expr, sort_no)
SELECT c.id, v.code, v.name, NULL, v.sn FROM talent_tag_category c,
(SELECT 'ind_it' AS code, '互联网' AS name, 1 AS sn
  UNION ALL SELECT 'ind_mfg', '制造业', 2
  UNION ALL SELECT 'ind_fin', '金融', 3
  UNION ALL SELECT 'ind_retail', '零售', 4
  UNION ALL SELECT 'ind_edu', '教育', 5
  UNION ALL SELECT 'ind_med', '医疗健康', 6
  UNION ALL SELECT 'ind_logi', '物流', 7
  UNION ALL SELECT 'ind_real', '地产', 8
  UNION ALL SELECT 'ind_energy', '能源', 9
  UNION ALL SELECT 'ind_tel', '通信', 10) v
WHERE c.code = 'industry'
;

-- 岗位职能（10）
INSERT IGNORE INTO talent_tag (category_id, code, name, rule_expr, sort_no)
SELECT c.id, v.code, v.name, NULL, v.sn FROM talent_tag_category c,
(SELECT 'fn_junior' AS code, '初级' AS name, 'work_years < 3' AS rule, 1 AS sn
  UNION ALL SELECT 'fn_mid', '中级', 'work_years >= 3 AND work_years < 5', 2
  UNION ALL SELECT 'fn_senior', '资深', 'work_years >= 5 AND work_years < 10', 3
  UNION ALL SELECT 'fn_expert', '专家', 'work_years >= 10', 4
  UNION ALL SELECT 'fn_tech', '技术岗', NULL, 5
  UNION ALL SELECT 'fn_sales', '销售岗', NULL, 6
  UNION ALL SELECT 'fn_func', '职能岗', NULL, 7
  UNION ALL SELECT 'fn_mgmt', '管理岗', NULL, 8
  UNION ALL SELECT 'fn_rd', '研发', NULL, 9
  UNION ALL SELECT 'fn_ops', '运营', NULL, 10) v
WHERE c.code = 'function'
;

-- 职业意向（10）
INSERT IGNORE INTO talent_tag (category_id, code, name, rule_expr, sort_no)
SELECT c.id, v.code, v.name, NULL, v.sn FROM talent_tag_category c,
(SELECT 'in_looking' AS code, '在职看机会' AS name, 1 AS sn
  UNION ALL SELECT 'in_available', '随时到岗', 2
  UNION ALL SELECT 'in_notice', '一个月内到岗', 3
  UNION ALL SELECT 'in_slow', '三个月以上', 4
  UNION ALL SELECT 'in_relocate', '接受异地', 5
  UNION ALL SELECT 'in_local', '期望本地', 6
  UNION ALL SELECT 'in_travel', '可出差', 7
  UNION ALL SELECT 'in_no_travel', '不接受出差', 8
  UNION ALL SELECT 'in_urgent', '急聘', 9
  UNION ALL SELECT 'in_passive', '暂无意愿', 10) v
WHERE c.code = 'intent'
;

-- ============================================================
-- 8. 预置指标（18 个）
-- ============================================================
INSERT IGNORE INTO bi_metric (code, name, group_code, caliber, sql_template, visible_scope, sort_no) VALUES
  ('headcount_active','在职人数','scale',
   '统计时点在册且状态为在职的人数，含试用期','SELECT count(*) FROM employee WHERE status=''active''',  'all',1),
  ('headcount_begin','期初人数','scale',
   '统计周期首日在职人数','SELECT count(*) FROM employee WHERE status=''active'' AND hire_date < :period_start','all',2),
  ('headcount_end','期末人数','scale',
   '统计周期末日在职人数','SELECT count(*) FROM employee WHERE status=''active'' AND hire_date <= :period_end','all',3),
  ('headcount_net','净增人数','scale',
   '期末 − 期初','SELECT (:end - :begin)','all',4),
  ('headcount_quota','编制达成率','scale',
   '在职人数 ÷ 编制数，无编制数据时不计算','SELECT round(:active / NULLIF(:quota,0), 3)','all',5),
  ('join_count','入职人数','flow',
   '统计周期内入职且已报到人数（自然月）','SELECT count(*) FROM employee WHERE join_date BETWEEN :s AND :e','all',6),
  ('leave_count','离职人数','flow',
   '统计周期内办理离职手续人数，含主动与被动','SELECT count(*) FROM employee WHERE leave_date BETWEEN :s AND :e','all',7),
  ('turnover_rate','流失率','flow',
   '期间离职人数 ÷ 期初在职人数，不含实习生','SELECT round(:leave / NULLIF(:begin,0), 4)','all',8),
  ('leave_ratio','主动/被动离职比','flow',
   '主动离职数 ÷ 被动离职数','SELECT round(:voluntary / NULLIF(:involuntary,0), 2)','all',9),
  ('edu_dist','学历分布','structure',
   '按最高学历分组的人数与占比','SELECT highest_edu, count(*) FROM employee GROUP BY 1','all',10),
  ('age_dist','年龄分布','structure',
   '按年龄段（≤25/26-30/31-35/36-40/>40）分组','SELECT age_band, count(*) FROM employee GROUP BY 1','all',11),
  ('tenure_dist','司龄分布','structure',
   '按司龄段（<1/1-3/3-5/>5 年）分组','SELECT tenure_band, count(*) FROM employee GROUP BY 1','all',12),
  ('salary_avg','平均薪资','salary',
   '月固定薪资算术平均，不含奖金与补贴；分组<3 不展示','SELECT round(avg(base_salary),2) FROM employee','mgmt',13),
  ('salary_p50','薪资 P50','salary',
   '月固定薪资中位数；分组<3 不展示','SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY base_salary) FROM employee','mgmt',14),
  ('salary_p75','薪资 P75','salary',
   '月固定薪资 75 分位；分组<3 不展示','SELECT percentile_cont(0.75) WITHIN GROUP (ORDER BY base_salary) FROM employee','mgmt',15),
  ('recruit_days','招聘周期','recruit',
   'offer 接受至实际入职天数中位数','SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY (join_date - offer_accept_date)) FROM recruit','all',16),
  ('position_open','在招岗位数','recruit',
   '状态为 published 且未关闭的岗位数','SELECT count(*) FROM position_model WHERE status=''published''','all',17),
  ('offer_accept_rate','到岗率','recruit',
   '实际入职人数 ÷ 已接受 offer 人数','SELECT round(:joined / NULLIF(:accepted,0), 3)','all',18)
;

-- ============================================================
-- 9. 演示数据（6 份档案，便于首次启动能看到东西）
-- ============================================================
INSERT IGNORE INTO talent_profile
  (subject_type, status, name, phone, email, gender, birth_month, city,
   highest_edu, major, grad_month, has_work_exp, work_years,
   latest_company, latest_position, industry,
   expect_position, expect_city, expect_salary_min, expect_salary_max,
   address_city, address_district, source_batch, parse_confidence,
   data_completeness, dept_id)
VALUES
  ('candidate','active','李四','13812345678','lisi@example.com','male','1995-06','深圳',
   '本科','计算机科学与技术','2017-06',true,8.5,
   '某某科技有限公司','高级后端工程师','互联网',
   '后端技术专家','深圳',30000,40000,'深圳','南山区','2026Q4技术部',0.952,0.92,2),
  ('candidate','active','王五','13912341234','wangwu@example.com','male','1993-03','深圳',
   '硕士','软件工程','2015-06',true,6.5,
   '某某网络科技','后端工程师','互联网',
   '后端工程师','深圳',25000,32000,'深圳','福田区','2026Q4技术部',0.881,0.88,2),
  ('candidate','active','赵六','13790120012','zhaoliu@example.com','female','1996-09','广州',
   '本科','通信工程','2018-06',true,7.0,
   'XX 集团','测试工程师','通信',
   '测试工程师','广州',18000,24000,'广州','天河区','2026Q4技术部',0.913,0.90,2),
  ('candidate','incomplete','陈七','13533443344',NULL,'male','1992-11','东莞',
   '大专','机械设计','2014-06',true,10.0,
   '某某制造','工艺工程师','制造业',
   '工艺工程师','东莞',15000,20000,'东莞','长安镇','2026Q4技术部',0.742,0.65,2),
  ('employee','active','孙八','13677887788','sunba@example.com','female','1994-07','深圳',
   '本科','金融学','2016-06',true,5.5,
   '某某金融科技','数据分析师','金融',
   '高级数据分析师','深圳',28000,35000,'深圳','南山区','2026Q3技术部',0.938,0.95,2),
  ('candidate','active','周九','13922332233','zhoujiu@example.com','female','1997-02','深圳',
   '硕士','统计学','2019-06',true,4.5,
   '某某电商','数据工程师','互联网',
   '数据工程师','深圳',26000,33000,'深圳','龙岗区','2026Q4技术部',0.906,0.91,2)
;

-- 工作经历（每条档案 1–2 段）
INSERT IGNORE INTO talent_work_exp (profile_id, company, position, industry, start_month, end_month, is_current, description, sort_no)
SELECT p.id, v.company, v.pos, v.ind, v.sm, v.em, v.cur, v.descr, v.sn
FROM talent_profile p
JOIN (SELECT '李四' AS nm, '某某科技有限公司' AS company, '高级后端工程师' AS pos, '互联网' AS ind, '2020-03' AS sm, NULL AS em, true AS cur, '负责支付系统重构，主导 Spring Cloud 微服务拆分，QPS 从 800 提升至 4200' AS descr, 1 AS sn
  UNION ALL SELECT '李四', '某某信息科技', '后端工程师', '互联网', '2017-07', '2020-02', false, '负责订单系统开发与维护', 2
  UNION ALL SELECT '王五', '某某网络科技', '后端工程师', '互联网', '2019-08', NULL, true, '负责用户中心与权限系统', 1
  UNION ALL SELECT '赵六', 'XX 集团', '测试工程师', '通信', '2018-07', NULL, true, '负责终端测试与自动化用例建设', 1
  UNION ALL SELECT '陈七', '某某制造', '工艺工程师', '制造业', '2014-07', NULL, true, '负责生产线工艺优化', 1
  UNION ALL SELECT '孙八', '某某金融科技', '数据分析师', '金融', '2020-09', NULL, true, '负责风控指标体系建设与报表开发', 1
  UNION ALL SELECT '周九', '某某电商', '数据工程师', '互联网', '2021-07', NULL, true, '负责数仓建模与实时链路', 1) v ON p.name = v.nm
;

-- 教育经历
INSERT IGNORE INTO talent_edu (profile_id, school, major, degree, start_month, end_month, is_full_time)
SELECT p.id, v.school, v.major, v.degree, v.sm, v.em, true
FROM talent_profile p
JOIN (SELECT '李四' AS nm, '某某大学' AS school, '计算机科学与技术' AS major, '本科' AS degree, '2013-09' AS sm, '2017-06' AS em
  UNION ALL SELECT '王五', '某某大学', '软件工程', '硕士', '2012-09', '2015-06'
  UNION ALL SELECT '赵六', '某某大学', '通信工程', '本科', '2014-09', '2018-06'
  UNION ALL SELECT '陈七', '某某职业技术学院', '机械设计', '大专', '2011-09', '2014-06'
  UNION ALL SELECT '孙八', '某某大学', '金融学', '本科', '2012-09', '2016-06'
  UNION ALL SELECT '周九', '某某大学', '统计学', '硕士', '2016-09', '2019-06') v ON p.name = v.nm
;

-- 标签（按规则简单打标）
INSERT IGNORE INTO talent_tag_rel (profile_id, tag_id, source, confidence, locked)
SELECT p.id, t.id, 'rule', 1.0, false
FROM talent_profile p JOIN talent_tag t ON
  (t.code = 'edu_bachelor' AND p.highest_edu = '本科') OR
  (t.code = 'edu_master'   AND p.highest_edu = '硕士') OR
  (t.code = 'edu_college'  AND p.highest_edu = '大专') OR
  (t.code = 'exp_5_10'     AND p.work_years >= 5 AND p.work_years < 10) OR
  (t.code = 'exp_3_5'      AND p.work_years >= 3 AND p.work_years < 5) OR
  (t.code = 'exp_gt10'     AND p.work_years >= 10) OR
  (t.code = 'city_tier1'   AND p.city IN ('深圳','广州','北京','上海'))
;

-- 技能（示例）
INSERT IGNORE INTO talent_skill (profile_id, skill_name, level, source)
SELECT p.id, v.sk, v.lv, 'model'
FROM talent_profile p
JOIN (SELECT '李四' AS nm, 'Java' AS sk, 'expert' AS lv
  UNION ALL SELECT '李四', 'Spring Cloud', 'expert'
  UNION ALL SELECT '李四', '微服务', 'proficient'
  UNION ALL SELECT '王五', 'Java', 'proficient'
  UNION ALL SELECT '王五', 'Redis', 'proficient'
  UNION ALL SELECT '赵六', '自动化测试', 'proficient'
  UNION ALL SELECT '孙八', '数据分析', 'expert'
  UNION ALL SELECT '孙八', 'SQL', 'expert'
  UNION ALL SELECT '周九', 'Python', 'proficient'
  UNION ALL SELECT '周九', '数据分析', 'proficient') v ON p.name = v.nm
;

-- ============================================================
-- 9b. 敏感字段样例（M1.3 L3 字段验证用）
--     开发环境用 plain:base64 前缀（对应 crypto.reveal_field 的降级分支）；
--     生产必须走 AES-GCM，不得以此方式存储。
-- ============================================================
UPDATE IGNORE talent_profile
SET id_card_enc = CONCAT('plain:', TO_BASE64('440301199506123456'))
WHERE name IN ('李四', '孙八');

UPDATE IGNORE talent_profile
SET address_detail_enc = CONCAT('plain:', TO_BASE64('科技园南路 8 号 3 栋 1201'))
WHERE name = '李四';

-- 档案向量：需要 embedding 服务生成，此处留空，由 /ai/v1/embed 批量回填
-- INSERT INTO talent_profile_vec ...

-- ============================================================
-- 10. 演示岗位（1 个已发布，供匹配演示）
-- ============================================================
INSERT IGNORE INTO position_model (name, dept_id, level, category, status, jd_text, hard_gates, skill_prefs, published_by, published_at)
SELECT '后端技术专家', 2, 'P7', 'tech', 'published',
       '负责核心系统的架构设计与开发，要求 5 年以上后端经验，熟悉分布式系统。',
       '{"edu":"本科","workYears":5,"major":"计算机相关","certs":[],"certsHardEnabled":false}',
       '{"skills":["Java","Spring Cloud","支付系统","微服务"],"city":"深圳"}',
       (SELECT id FROM sys_user WHERE username='hrlead'), now()
WHERE NOT EXISTS (SELECT 1 FROM position_model WHERE name='后端技术专家');

INSERT IGNORE INTO position_requirement (position_id, dim_code, min_score, expect_score, weight)
SELECT pm.id, v.dim, v.mn, v.ex, v.w
FROM position_model pm,
(SELECT 'knowledge' AS dim, 3.0 AS mn, 4.0 AS ex, 35 AS w
  UNION ALL SELECT 'analysis', 2.5, 4.0, 20
  UNION ALL SELECT 'communication', 2.5, 3.5, 20
  UNION ALL SELECT 'experience', 3.0, 4.0, 15
  UNION ALL SELECT 'potential', 3.0, 3.5, 10) v
WHERE pm.name='后端技术专家'
;

-- ============================================================
-- 10a. 题库（M5 演示数据：17 题，覆盖 4 题型 / 3 难度 / 6 维度）
--     难度比例便于验证 5:3:2 组卷：easy 8 / medium 6 / hard 3
-- ============================================================
INSERT INTO exam_question (tenant_id, category, qtype, difficulty, stem, answer, knowledge_point, dim_code, score, created_by)
SELECT 1, v.cat, v.qt, v.diff, v.stem, v.ans, v.kp, v.dim, v.sc,
       (SELECT id FROM sys_user WHERE username='hrlead')
FROM (
  SELECT 'tech' AS cat,'single' AS qt,'easy' AS diff,'HTTP 状态码 404 表示什么？' AS stem,'A' AS ans,'HTTP' AS kp,'knowledge' AS dim,5 AS sc
  UNION ALL SELECT 'tech','single','easy','Java 中 == 与 equals 的主要区别是什么？','B','Java 基础','knowledge',5
  UNION ALL SELECT 'tech','single','easy','数据库中索引的主要作用是？','C','数据库','knowledge',5
  UNION ALL SELECT 'tech','judge','easy','TCP 是面向连接的传输层协议。','正确','网络','knowledge',3
  UNION ALL SELECT 'tech','multiple','easy','以下哪些属于 HTTP 请求方法？','A,B,C','HTTP','knowledge',8
  UNION ALL SELECT 'tech','single','easy','Redis 的默认端口号是？','B','Redis','knowledge',3
  UNION ALL SELECT 'tech','judge','easy','Java 的垃圾回收需要开发者手动释放对象内存。','错误','JVM','knowledge',3
  UNION ALL SELECT 'tech','single','easy','下列排序算法中平均时间复杂度为 O(n log n) 的是？','D','算法','analysis',5
  UNION ALL SELECT 'tech','multiple','medium','以下哪些场景可能导致数据库索引失效？','A,B,D','数据库','knowledge',8
  UNION ALL SELECT 'tech','single','medium','缓存穿透、缓存击穿、缓存雪崩中，因大量 key 同时过期引起的是？','C','缓存','analysis',5
  UNION ALL SELECT 'tech','multiple','medium','分布式事务的常见解决方案包括？','A,B,C','分布式','analysis',8
  UNION ALL SELECT 'tech','judge','medium','微服务架构必须使用消息队列才能保证最终一致性。','错误','微服务','analysis',3
  UNION ALL SELECT 'tech','single','medium','单例模式在多线程环境下推荐使用的实现方式是？','D','设计模式','knowledge',5
  UNION ALL SELECT 'tech','subjective','medium','请说明你如何向非技术同事解释「接口超时」这个问题，并给出排查建议。','（参考答案）用生活化类比说明超时含义，再给出分步排查建议，语气平和、避免术语堆砌。','沟通表达','communication',10
  UNION ALL SELECT 'tech','single','hard','根据 CAP 理论，网络分区发生时系统必须在一致性与可用性之间取舍，这说法？','A','分布式','analysis',5
  UNION ALL SELECT 'tech','subjective','hard','请设计一个支撑 10 万 QPS 的秒杀系统，说明关键瓶颈与应对方案。','（参考答案）分层限流、库存预扣减、异步下单、热点隔离、降级预案。','系统设计','analysis',15
  UNION ALL SELECT 'tech','subjective','hard','线上服务出现 OOM，请描述你的完整排查思路与止损动作。','（参考答案）先止损（扩容/重启/限流），再取证（heap dump、GC 日志），定位泄漏点后修复验证。','故障排查','experience',15
) v;

INSERT INTO exam_question_option (question_id, opt_key, content, sort_no)
SELECT q.id, v.ok, v.content, v.so
FROM exam_question q
JOIN (
  SELECT 'HTTP 状态码 404 表示什么？' AS stem,'A' AS ok,'请求的资源不存在' AS content,0 AS so
  UNION ALL SELECT 'HTTP 状态码 404 表示什么？','B','服务器内部错误',1
  UNION ALL SELECT 'HTTP 状态码 404 表示什么？','C','请求参数错误',2
  UNION ALL SELECT 'HTTP 状态码 404 表示什么？','D','权限不足',3
  UNION ALL SELECT 'Java 中 == 与 equals 的主要区别是什么？','A','两者完全等价',0
  UNION ALL SELECT 'Java 中 == 与 equals 的主要区别是什么？','B','== 比较引用/值，equals 默认比较引用但可被重写',1
  UNION ALL SELECT 'Java 中 == 与 equals 的主要区别是什么？','C','equals 只能用于字符串',2
  UNION ALL SELECT 'Java 中 == 与 equals 的主要区别是什么？','D','== 只能用于基本类型',3
  UNION ALL SELECT '数据库中索引的主要作用是？','A','保证数据一致性',0
  UNION ALL SELECT '数据库中索引的主要作用是？','B','节省磁盘空间',1
  UNION ALL SELECT '数据库中索引的主要作用是？','C','加快查询速度',2
  UNION ALL SELECT '数据库中索引的主要作用是？','D','自动分表',3
  UNION ALL SELECT '以下哪些属于 HTTP 请求方法？','A','GET',0
  UNION ALL SELECT '以下哪些属于 HTTP 请求方法？','B','POST',1
  UNION ALL SELECT '以下哪些属于 HTTP 请求方法？','C','DELETE',2
  UNION ALL SELECT '以下哪些属于 HTTP 请求方法？','D','FETCHALL',3
  UNION ALL SELECT 'Redis 的默认端口号是？','A','3306',0
  UNION ALL SELECT 'Redis 的默认端口号是？','B','6379',1
  UNION ALL SELECT 'Redis 的默认端口号是？','C','8080',2
  UNION ALL SELECT 'Redis 的默认端口号是？','D','9200',3
  UNION ALL SELECT '下列排序算法中平均时间复杂度为 O(n log n) 的是？','A','冒泡排序',0
  UNION ALL SELECT '下列排序算法中平均时间复杂度为 O(n log n) 的是？','B','插入排序',1
  UNION ALL SELECT '下列排序算法中平均时间复杂度为 O(n log n) 的是？','C','选择排序',2
  UNION ALL SELECT '下列排序算法中平均时间复杂度为 O(n log n) 的是？','D','快速排序',3
  UNION ALL SELECT '以下哪些场景可能导致数据库索引失效？','A','在索引列上使用函数',0
  UNION ALL SELECT '以下哪些场景可能导致数据库索引失效？','B','使用 LIKE ''%关键词'' 前缀模糊匹配',1
  UNION ALL SELECT '以下哪些场景可能导致数据库索引失效？','C','在索引列上使用等值查询',2
  UNION ALL SELECT '以下哪些场景可能导致数据库索引失效？','D','隐式类型转换',3
  UNION ALL SELECT '缓存穿透、缓存击穿、缓存雪崩中，因大量 key 同时过期引起的是？','A','缓存穿透',0
  UNION ALL SELECT '缓存穿透、缓存击穿、缓存雪崩中，因大量 key 同时过期引起的是？','B','缓存击穿',1
  UNION ALL SELECT '缓存穿透、缓存击穿、缓存雪崩中，因大量 key 同时过期引起的是？','C','缓存雪崩',2
  UNION ALL SELECT '缓存穿透、缓存击穿、缓存雪崩中，因大量 key 同时过期引起的是？','D','都不是',3
  UNION ALL SELECT '分布式事务的常见解决方案包括？','A','两阶段提交（2PC）',0
  UNION ALL SELECT '分布式事务的常见解决方案包括？','B','TCC',1
  UNION ALL SELECT '分布式事务的常见解决方案包括？','C','基于消息的最终一致性',2
  UNION ALL SELECT '分布式事务的常见解决方案包括？','D','单机事务回滚',3
  UNION ALL SELECT '单例模式在多线程环境下推荐使用的实现方式是？','A','懒汉式（无同步）',0
  UNION ALL SELECT '单例模式在多线程环境下推荐使用的实现方式是？','B','饿汉式 + 双重检查容易出错',1
  UNION ALL SELECT '单例模式在多线程环境下推荐使用的实现方式是？','C','每次 new 一个实例',2
  UNION ALL SELECT '单例模式在多线程环境下推荐使用的实现方式是？','D','静态内部类或枚举',3
  UNION ALL SELECT '根据 CAP 理论，网络分区发生时系统必须在一致性与可用性之间取舍，这说法？','A','正确',0
  UNION ALL SELECT '根据 CAP 理论，网络分区发生时系统必须在一致性与可用性之间取舍，这说法？','B','错误',1
  UNION ALL SELECT '根据 CAP 理论，网络分区发生时系统必须在一致性与可用性之间取舍，这说法？','C','取决于编程语言',2
  UNION ALL SELECT '根据 CAP 理论，网络分区发生时系统必须在一致性与可用性之间取舍，这说法？','D','取决于数据库版本',3
) v ON v.stem = q.stem;

-- ============================================================
-- 10b. 第二个岗位（销售类，用于对比不同权重模板）
-- ============================================================
INSERT IGNORE INTO position_model (name, dept_id, level, category, status, jd_text, hard_gates, skill_prefs, published_by, published_at)
SELECT '销售总监', 4, 'M2', 'sales', 'published',
       '负责区域销售目标达成与团队管理，要求 3 年以上销售经验。',
       '{"edu":"大专","workYears":3,"major":null,"certs":[],"certsHardEnabled":false}',
       '{"skills":["大客户销售","渠道管理","团队管理"],"city":"北京"}',
       (SELECT id FROM sys_user WHERE username='hrlead'), now()
WHERE NOT EXISTS (SELECT 1 FROM position_model WHERE name='销售总监');

INSERT IGNORE INTO position_requirement (position_id, dim_code, min_score, expect_score, weight)
SELECT pm.id, v.dim, v.mn, v.ex, v.w
FROM position_model pm,
(SELECT 'knowledge' AS dim, 2.5 AS mn, 3.5 AS ex, 20 AS w
  UNION ALL SELECT 'analysis', 2.5, 3.5, 15
  UNION ALL SELECT 'communication', 3.5, 4.5, 35
  UNION ALL SELECT 'experience', 3.0, 4.0, 20
  UNION ALL SELECT 'potential', 2.5, 3.0, 10) v
WHERE pm.name='销售总监';

-- ============================================================
-- 10c. 能力分与评级演示数据（M5 未开发，先用演示数据打通 M6）
--      M5 上线后由测评任务写入，本节可删
--      measured_at 设为 54 天前，用于验证 dataAgeDays / 数据陈旧提示
-- ============================================================
INSERT IGNORE INTO exam_ability_score (exam_task_id, profile_id, dim_code, score, measured_at)
SELECT v.task_id, p.id, v.dim, v.sc, DATE_SUB(CURDATE(), INTERVAL 54 DAY)
FROM talent_profile p
JOIN (
  SELECT '李四' AS nm, 9001 AS task_id, 'knowledge' AS dim, 4.20 AS sc
  UNION ALL SELECT '李四',9001,'analysis',3.90
  UNION ALL SELECT '李四',9001,'communication',3.60
  UNION ALL SELECT '李四',9001,'experience',4.50
  UNION ALL SELECT '李四',9001,'potential',3.80
  UNION ALL SELECT '王五',9002,'knowledge',3.50
  UNION ALL SELECT '王五',9002,'analysis',3.00
  UNION ALL SELECT '王五',9002,'communication',3.20
  UNION ALL SELECT '王五',9002,'experience',3.80
  UNION ALL SELECT '王五',9002,'potential',3.50
  UNION ALL SELECT '赵六',9003,'knowledge',3.00
  UNION ALL SELECT '赵六',9003,'analysis',2.60
  UNION ALL SELECT '赵六',9003,'communication',2.80
  UNION ALL SELECT '赵六',9003,'experience',3.20
  UNION ALL SELECT '赵六',9003,'potential',3.00
  UNION ALL SELECT '陈七',9004,'knowledge',2.80
  UNION ALL SELECT '陈七',9004,'analysis',2.50
  UNION ALL SELECT '陈七',9004,'communication',2.60
  UNION ALL SELECT '陈七',9004,'experience',3.00
  UNION ALL SELECT '陈七',9004,'potential',2.90
  UNION ALL SELECT '孙八',9005,'knowledge',3.80
  UNION ALL SELECT '孙八',9005,'analysis',3.40
  UNION ALL SELECT '孙八',9005,'communication',3.00
  UNION ALL SELECT '孙八',9005,'experience',3.50
  UNION ALL SELECT '孙八',9005,'potential',3.60
  UNION ALL SELECT '周九',9006,'knowledge',3.60
  UNION ALL SELECT '周九',9006,'analysis',3.80
  UNION ALL SELECT '周九',9006,'communication',3.50
  UNION ALL SELECT '周九',9006,'experience',3.40
  UNION ALL SELECT '周九',9006,'potential',3.90
) v ON v.nm = p.name;

-- 确认评级（M5.5：M6 只引用 final_grade）
INSERT IGNORE INTO exam_rating (exam_task_id, profile_id, sys_grade, final_grade, total_score, confirmed_by, confirmed_at)
SELECT 9001, p.id, 'A', 'A', 86.50,
       (SELECT id FROM sys_user WHERE username='hrlead'), DATE_SUB(NOW(), INTERVAL 54 DAY)
FROM talent_profile p WHERE p.name='李四';

INSERT IGNORE INTO exam_rating (exam_task_id, profile_id, sys_grade, final_grade, total_score, confirmed_by, confirmed_at)
SELECT 9002, p.id, 'B', 'B', 76.20,
       (SELECT id FROM sys_user WHERE username='hrlead'), DATE_SUB(NOW(), INTERVAL 54 DAY)
FROM talent_profile p WHERE p.name='王五';

INSERT IGNORE INTO exam_rating (exam_task_id, profile_id, sys_grade, final_grade, total_score, confirmed_by, confirmed_at)
SELECT 9003, p.id, 'C', 'C', 66.00,
       (SELECT id FROM sys_user WHERE username='hrlead'), DATE_SUB(NOW(), INTERVAL 54 DAY)
FROM talent_profile p WHERE p.name='赵六';

-- 未确认评级样例：sys_grade 有值、final_grade 为空 → M6 不应把它当确认评级
INSERT IGNORE INTO exam_rating (exam_task_id, profile_id, sys_grade, final_grade, total_score)
SELECT 9006, p.id, 'B', NULL, 74.00
FROM talent_profile p WHERE p.name='周九';

-- ============================================================
-- 11. 员工账号 ↔ 档案 绑定（M1.2 scope=self 的依据）
--     不绑定则员工登录后查不到"我的档案"，权限管道无法翻译成 SQL 条件
-- ============================================================
UPDATE sys_user u
JOIN talent_profile p
  ON p.subject_type = 'employee' AND p.name = '孙八'
SET u.profile_id = p.id
WHERE u.username = 'chenchen' AND u.profile_id IS NULL;

-- ============================================================
-- 12. 候选人临时链接样例（M1.1 / P-07 H5 自助入口）
--     明文 token 仅用于本演示：demo-invite-lisi，库里只存 SHA256
--     有效期 7 天，首次验证成功后 used_at 置位即失效
-- ============================================================
INSERT IGNORE INTO candidate_invite (token_hash, profile_id, phone, purpose, expires_at, created_by)
SELECT SHA2('demo-invite-lisi', 256), p.id, p.phone, 'fill_profile',
       DATE_ADD(NOW(), INTERVAL 7 DAY),
       (SELECT id FROM sys_user WHERE username='zhangsan')
FROM talent_profile p
WHERE p.name = '李四'
  AND NOT EXISTS (SELECT 1 FROM candidate_invite ci WHERE ci.profile_id = p.id);

-- ============================================================
-- 13. 调度任务样例（M7.2 T1 的 30 天复测提醒 + 分区滚动预建）
-- ============================================================
INSERT IGNORE INTO sys_scheduled_job (job_type, payload, run_at, dedup_key)
SELECT 'reminder',
       JSON_OBJECT('profile_id', p.id, 'template', 'retest_30d', 'title', '入职 30 天复测提醒'),
       DATE_ADD(NOW(), INTERVAL 30 DAY),
       CONCAT('retest:', p.id)
FROM talent_profile p
WHERE p.name = '孙八';

INSERT IGNORE INTO sys_scheduled_job (job_type, payload, run_at, dedup_key)
VALUES ('ensure_partition',
        '{"parents":["sys_operation_log","notification"],"months_ahead":3}',
        DATE_ADD(DATE_FORMAT(NOW(), '%Y-%m-01'), INTERVAL 1 MONTH),
        NULL);

-- ============================================================
-- 14. 跨部门档案（v1.1 新增）
--     目的：v1.0 的 6 份档案全在部门 2，导致"部门隔离"无法验证——
--           HR 专员(部门2) 与 HR 负责人 看到的一样多，会被误判为权限没生效。
--     现补：部门 3（市场部）2 人、部门 4（销售部）1 人。
-- ============================================================
INSERT IGNORE INTO talent_profile
  (subject_type, status, name, phone, email, gender, birth_month, city,
   highest_edu, major, grad_month, has_work_exp, work_years,
   latest_company, latest_position, industry,
   expect_position, expect_city, expect_salary_min, expect_salary_max,
   address_city, address_district, source_batch, parse_confidence,
   data_completeness, dept_id)
SELECT * FROM (SELECT 'candidate' AS subject_type, 'active' AS status, '吴十' AS name, '13800001111' AS phone, 'wushi@example.com' AS email, 'male' AS gender, '1994-04' AS birth_month, '深圳' AS city, '本科' AS highest_edu, '市场营销' AS major, '2016-06' AS grad_month, true AS has_work_exp, 7.0 AS work_years, '某某品牌管理' AS latest_company, '市场经理' AS latest_position, '消费品' AS industry, '市场经理' AS expect_position, '深圳' AS expect_city, 22000 AS expect_salary_min, 30000 AS expect_salary_max, '深圳' AS address_city, '罗湖区' AS address_district, '2026Q4市场部' AS source_batch, 0.944 AS parse_confidence, 0.93 AS data_completeness, 3 AS dept_id
  UNION ALL SELECT 'candidate', 'active', '郑十一', '13800002222', NULL, 'female', '1990-08', '广州', '硕士', '工商管理', '2013-06', true, 10.5, 'XX 广告', '市场总监', '广告', '市场总监', '广州', 35000, 45000, '广州', '海珠区', '2026Q4市场部', 0.907, 0.89, 3
  UNION ALL SELECT 'employee', 'active', '冯十二', '13800003333', 'fengshier@example.com', 'male', '1991-02', '北京', '本科', '国际贸易', '2013-06', true, 9.0, '某某贸易', '销售经理', '贸易', '销售总监', '北京', 28000, 38000, '北京', '朝阳区', '2026Q3销售部', 0.931, 0.94, 4) v
WHERE NOT EXISTS (SELECT 1 FROM talent_profile p WHERE p.name = v.name);

-- ============================================================
-- 完成
-- ============================================================
SELECT
  (SELECT count(*) FROM sys_user)          AS `用户`,
  (SELECT count(*) FROM sys_permission)    AS `权限点`,
  (SELECT count(*) FROM talent_tag)        AS `标签`,
  (SELECT count(*) FROM bi_metric)         AS `指标`,
  (SELECT count(*) FROM talent_profile)    AS `演示档案`,
  (SELECT count(*) FROM candidate_invite)  AS `邀请链接`,
  (SELECT count(*) FROM sys_scheduled_job) AS `调度任务`;
