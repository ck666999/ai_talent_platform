-- ============================================================
-- M8 演示数据（待办来源 + 全局搜索样本）
-- 幂等：依赖各自的唯一键（normalized / task_no / profile_id+name+start_date）
-- 生产环境不要执行
-- ============================================================

-- ---------- M6 培训记录待确认（供「就地确认」演示）----------
INSERT IGNORE INTO training_record
  (tenant_id, profile_id, name, provider, start_date, end_date, hours, dim_code, status, submitted_by)
VALUES
  (1, 5, 'ISO9001 内审员培训', '市质量协会', '2026-10-12', '2026-10-14', 16.0, 'knowledge', 'pending', 7),
  (1, 3, '项目管理实战工作坊', '外部培训机构', '2026-10-20', '2026-10-22', 24.0, 'analysis', 'pending', 7)
;

-- ---------- M3 知识库未命中问题（按月聚合，3 条）----------
INSERT IGNORE INTO kb_miss_question (question, normalized, hit_count, status) VALUES
  ('试用期可以延长几次？', '试用期可以延长几次', 3, 'open'),
  ('年假没休完能不能折现？', '年假没休完能不能折现', 2, 'open'),
  ('竞业协议补偿标准是多少？', '竞业协议补偿标准是多少', 1, 'open')
;

-- ---------- M3 制度文档（供全局搜索，三档各一条）----------
INSERT IGNORE INTO kb_document (id, tenant_id, title, category, access_level, status, created_by) VALUES
  (1, 1, '员工考勤管理办法', 'hr_policy', 'public',     'active', 2),
  (2, 1, '薪酬保密制度',     'regulation', 'restricted', 'active', 2),
  (3, 1, '招聘与入职流程手册', 'process',   'internal',   'active', 2)
;

-- ---------- M7 编排任务（待确认 / 失败 各一条）----------
-- created_by 用真实账号 id：用户表是自增主键，硬编码 2 会查无此人（创建人列退化为裸 id）
SET @hr_id := (SELECT id FROM sys_user WHERE username = 'hrlead' AND tenant_id = 1 LIMIT 1);
SET @admin_id := (SELECT id FROM sys_user WHERE username = 'admin' AND tenant_id = 1 LIMIT 1);
INSERT IGNORE INTO orch_task
  (tenant_id, task_no, type, target_id, status, failed_node, created_by, started_at, finished_at)
VALUES
  (1, 'ORCH-DEMO-001', 'onboarding_package', 5, 'pending_confirm', NULL, @hr_id, '2026-11-08 09:00:00', '2026-11-08 09:02:10'),
  (1, 'ORCH-DEMO-002', 'recommend_package',  2, 'failed',          'generate_package', @hr_id, '2026-11-08 10:00:00', '2026-11-08 10:00:40'),
  -- 给市场部（dept 3）的吴十造一条推荐包待确认：业务负责人首页「待确认推荐包」的数据来源
  (1, 'ORCH-DEMO-003', 'recommend_package',  1, 'pending_confirm', NULL, @hr_id, '2026-11-08 11:00:00', '2026-11-08 11:01:30')
;

-- ---------- 员工工作台样本：本人的待参加测评 ----------
-- 孙八（profile 5）是唯一绑定了系统账号的员工（chenchen），
-- 没有待作答任务时员工首页三张卡全空，验收会被判「没做完」（M8.5 空状态）
INSERT IGNORE INTO exam_task
  (tenant_id, paper_id, profile_id, batch_name, token, status, deadline_at, created_by)
VALUES
  (1, 1, 5, '2026 年度能力测评', 'm8demo0000000000000000000000000000000000000000000000000000000001',
   'pending', '2026-11-20 23:59:59', @admin_id)
;

-- ---------- 员工工作台样本：本人的低置信字段 ----------
-- 只给已经有值、且员工自己最清楚的字段，避免造出一条「确认不了」的待办
UPDATE talent_profile
SET field_confidence = JSON_OBJECT('latest_company', 0.62, 'latest_position', 0.58)
WHERE id = 5 AND field_confidence IS NULL;


-- ---------- M1 审批流演示：一条待审批的权限申请 ----------
-- HR 专员李思申请晋升 HR 负责人：给 hrlead/admin 的待办池加一条「权限申请待审批」，
-- 用于演示 m1_perm 来源待办与 /approvals 审批页闭环。
-- 幂等：lisi_hr 已有同角色 pending 申请时跳过。
INSERT INTO auth_application (tenant_id, applicant_user_id, request_role_id, reason, status)
SELECT 1, u.id, r.id, '晋升后可统筹全公司档案治理与测评复核排班', 'pending'
FROM sys_user u JOIN sys_role r ON r.code = 'hr_lead'
WHERE u.username = 'lisi_hr'
  AND NOT EXISTS (
    SELECT 1 FROM auth_application a
    WHERE a.applicant_user_id = u.id AND a.request_role_id = r.id AND a.status = 'pending'
  )
;
