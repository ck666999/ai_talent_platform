-- ============================================================
-- AI 数字化人才平台 · 建库脚本（MySQL 8.0+，技术栈 v2.0）
-- 版本：v2.0   日期：2026-11-09
-- 数据库：MySQL 8.0.x
-- 向量数据库：Milvus 2.4.x（向量数据不存 MySQL，MySQL 仅保留 vector_id 关联）
-- 用法：mysql -u talent -p talent_db < schema.sql
-- 说明：全库 50 张业务表。
--       早期文档标注 38 张为笔误；v1.1 补 candidate_invite、sys_scheduled_job、sys_export_task。
--       v2.0 技术栈变更：Java+PostgreSQL+pgvector → Python+FastAPI+MySQL+Milvus
--       talent_profile_vec 和 kb_chunk.embedding 已从 MySQL 移除，向量仅存储在 Milvus。
-- ============================================================

-- ---------- 0. 数据库与字符集（在 MySQL 客户端执行）
-- CREATE DATABASE IF NOT EXISTS talent_db DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
-- USE talent_db;

-- ---------- 1. M1 权限与账号（11 张）
-- ============================================================

CREATE TABLE sys_dept (
  id          bigint       NOT NULL AUTO_INCREMENT,
  tenant_id   bigint       NOT NULL DEFAULT 1,
  parent_id   bigint,
  name        varchar(128) NOT NULL,
  path        varchar(512) NOT NULL,          -- /1/12/128/ 便于子树查询
  leader_id   bigint,
  sort_no     int          NOT NULL DEFAULT 0,
  created_at  datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at  datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  deleted_at  datetime,
  PRIMARY KEY (id),
  KEY idx_sd_path (path(100)),
  KEY idx_sd_parent (parent_id, deleted_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE sys_user (
  id            bigint       NOT NULL AUTO_INCREMENT,
  tenant_id     bigint       NOT NULL DEFAULT 1,
  username      varchar(64)  NOT NULL,
  password_hash varchar(128) NOT NULL,
  real_name     varchar(64)  NOT NULL,
  phone         varchar(32),
  email         varchar(128),
  dept_id       bigint,
  profile_id    bigint,                                  -- 员工账号对应的档案；候选人无账号故为空
  status        varchar(16)  NOT NULL DEFAULT 'active',   -- active|disabled|locked
  fail_count    smallint     NOT NULL DEFAULT 0,
  locked_until  datetime,
  last_login_at datetime,
  created_at    datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at    datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  deleted_at    datetime,
  PRIMARY KEY (id),
  UNIQUE KEY uq_su_username (tenant_id, username),
  KEY idx_su_dept (dept_id, deleted_at),
  KEY idx_su_profile (profile_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE sys_role (
  id          bigint       NOT NULL AUTO_INCREMENT,
  tenant_id   bigint       NOT NULL DEFAULT 1,
  code        varchar(32)  NOT NULL,           -- sys_admin|hr_lead|hr_specialist|biz_lead|employee
  name        varchar(64)  NOT NULL,
  description varchar(256),
  is_builtin  tinyint(1)   NOT NULL DEFAULT 1,
  created_at  datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at  datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_sr_code (tenant_id, code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE sys_user_role (
  id         bigint       NOT NULL AUTO_INCREMENT,
  user_id    bigint       NOT NULL,
  role_id    bigint       NOT NULL,
  created_at datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_sur (user_id, role_id),
  KEY idx_sur_user (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 员工账号 → 档案 反查（scope=self 时拦截器用 profile_id 过滤）
-- 已在 sys_user 上建 idx_su_profile 索引

CREATE TABLE sys_permission (
  id         bigint       NOT NULL AUTO_INCREMENT,
  code       varchar(64)  NOT NULL UNIQUE,     -- talent:read
  name       varchar(128) NOT NULL,
  module     varchar(16)  NOT NULL,            -- m1..m8
  type       varchar(16)  NOT NULL DEFAULT 'action',  -- menu|action|data|field
  sort_no    int          NOT NULL DEFAULT 0,
  created_at datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE sys_role_perm (
  id         bigint       NOT NULL AUTO_INCREMENT,
  role_id    bigint       NOT NULL,
  perm_id    bigint       NOT NULL,
  created_at datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_srp (role_id, perm_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE sys_data_scope (
  id            bigint       NOT NULL AUTO_INCREMENT,
  role_id       bigint       NOT NULL,
  scope_type    varchar(16)  NOT NULL,         -- all|dept|dept_and_sub|self
  subject_types varchar(64),                  -- employee,candidate 空=全部
  created_at    datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at    datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_sds_role (role_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE sys_file (
  id           bigint       NOT NULL AUTO_INCREMENT,
  tenant_id    bigint       NOT NULL DEFAULT 1,
  biz_type     varchar(32)  NOT NULL,          -- resume|kb_doc|cert|report
  biz_id       bigint,
  object_key   varchar(512) NOT NULL,
  file_name    varchar(256) NOT NULL,
  content_type varchar(128),
  size_bytes   bigint,
  sha256       char(64),
  uploaded_by  bigint,
  created_at   datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  deleted_at   datetime,
  PRIMARY KEY (id),
  KEY idx_sf_biz (biz_type, biz_id, deleted_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 操作日志（MySQL 不做分区，改为定时归档策略，见文档第 7.2 节）
CREATE TABLE sys_operation_log (
  id          bigint       NOT NULL AUTO_INCREMENT,
  tenant_id   bigint       NOT NULL DEFAULT 1,
  user_id     bigint,
  user_role   varchar(32),
  action      varchar(32)  NOT NULL,           -- create|read|update|delete|export|query|login
  module      varchar(16)  NOT NULL,
  target_type varchar(32),
  target_id   bigint,
  before_val  json,
  after_val   json,
  result      varchar(16)  NOT NULL DEFAULT 'success',  -- success|denied|error
  ip          varchar(45),                       -- MySQL 用 varchar 存储 IP 字符串
  ua          varchar(256),
  trace_id    varchar(64),
  created_at  datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_sol_user (user_id, created_at DESC),
  KEY idx_sol_target (target_type, target_id, created_at DESC),
  KEY idx_sol_result (result)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 候选人临时链接（M1.1：不建永久账号，仅临时链接 + 手机验证码）
-- 接口约定：有效期 7 天；首次验证成功后立即失效（一次性）；重发需 HR 操作
CREATE TABLE candidate_invite (
  id          bigint       NOT NULL AUTO_INCREMENT,
  tenant_id   bigint       NOT NULL DEFAULT 1,
  token_hash  char(64)     NOT NULL UNIQUE,      -- 存 SHA256，不存明文
  profile_id  bigint       NOT NULL,
  phone       varchar(32)  NOT NULL,
  purpose     varchar(24)  NOT NULL DEFAULT 'fill_profile',  -- fill_profile|upload_resume
  expires_at  datetime     NOT NULL,
  used_at     datetime,                      -- 首次换取 accessToken 的时间
  revoked_at  datetime,
  access_count int         NOT NULL DEFAULT 0,   -- 防转发：同一链接多设备访问计数
  created_by  bigint,
  created_at  datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_ci_profile (profile_id),
  KEY idx_ci_expire (expires_at, used_at, revoked_at),
  CONSTRAINT ck_ci_purpose CHECK (purpose IN ('fill_profile','upload_resume'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 短信验证码与发件记录（H5 候选人邀请验证）
-- 库里只存加盐哈希；dev_code 仅非生产环境写入，供系统「短信消息」页联调查看。
CREATE TABLE sms_message (
  id              bigint       NOT NULL AUTO_INCREMENT,
  tenant_id       bigint       NOT NULL DEFAULT 1,
  scene           varchar(32)  NOT NULL DEFAULT 'h5_invite_verify',
  phone           varchar(32)  NOT NULL,
  phone_masked    varchar(32)  NOT NULL,
  invite_id       bigint       NULL,
  profile_id      bigint       NULL,
  candidate_name  varchar(64)  NULL,
  content         varchar(512) NOT NULL,          -- 对系统展示的正文（生产不含明文码）
  code_salt       char(16)     NOT NULL,
  code_hash       char(64)     NOT NULL,          -- sha256(salt + code)
  dev_code        varchar(16)  NULL,              -- 仅 APP_ENV!=production 写入
  status          varchar(16)  NOT NULL DEFAULT 'sent', -- sent|verified|expired|failed|revoked
  attempts        int          NOT NULL DEFAULT 0,
  expires_at      datetime     NOT NULL,
  used_at         datetime     NULL,
  provider        varchar(16)  NOT NULL DEFAULT 'mock',
  provider_msg_id varchar(128) NULL,
  fail_reason     varchar(256) NULL,
  created_at      datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_sms_phone_time (phone, created_at),
  KEY idx_sms_invite (invite_id, status),
  CONSTRAINT ck_sms_status CHECK (status IN ('sent','verified','expired','failed','revoked'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 导出任务（M1.4 五类出口之"导出"：二次确认 + 字段范围留痕 + 异步生成）
CREATE TABLE sys_export_task (
  id            bigint       NOT NULL AUTO_INCREMENT,
  tenant_id     bigint       NOT NULL DEFAULT 1,
  export_type   varchar(32)  NOT NULL,        -- talent|log|report|match_result
  query_params  json         NOT NULL,        -- 原始筛选条件（用于复现与审计）
  field_scope   json         NOT NULL,        -- 实际导出字段清单（脱敏后的字段名）
  row_count     int,
  file_id       bigint,                      -- 生成后指向 sys_file
  confirm_token char(64),                    -- 二次确认凭证（提交前由 /export/prepare 下发）
  status        varchar(16)  NOT NULL DEFAULT 'pending',  -- pending|running|done|failed|expired
  expire_at     datetime     NOT NULL DEFAULT (CURRENT_TIMESTAMP + INTERVAL 7 DAY),
  last_error    varchar(512),
  created_by    bigint       NOT NULL,
  created_at    datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  finished_at   datetime,
  PRIMARY KEY (id),
  KEY idx_set_user (created_by, created_at DESC),
  KEY idx_set_expire (expire_at),
  CONSTRAINT ck_set_status CHECK (status IN ('pending','running','done','failed','expired'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------- 2. M2 人才档案与画像（12 张，向量字段已移至 Milvus）----------

CREATE TABLE talent_profile (
  id                 bigint       NOT NULL AUTO_INCREMENT,
  tenant_id          bigint       NOT NULL DEFAULT 1,
  subject_type       varchar(16)  NOT NULL,           -- employee|candidate
  status             varchar(24)  NOT NULL DEFAULT 'pending_parse',
  name               varchar(64)  NOT NULL,
  phone              varchar(32),
  email              varchar(128),
  gender             varchar(8),
  birth_month        char(7),                        -- YYYY-MM
  city               varchar(64),
  id_card_enc        varbinary(255),                   -- 加密存储（AES-GCM）
  highest_edu        varchar(16),
  major              varchar(128),
  grad_month         char(7),
  has_work_exp       tinyint(1)    NOT NULL DEFAULT 1,
  work_years         decimal(4,1),
  hire_date          date,                             -- 入职日期（M4 指标依赖：入职人数/期初期末/司龄）
  leave_date         date,                             -- 离职日期（M4 指标依赖：离职人数/流失率/主动被动比），NULL=在职
  latest_company     varchar(128),
  latest_position    varchar(128),
  industry           varchar(64),
  expect_position    varchar(128),
  expect_city        varchar(64),
  expect_salary_min  decimal(12,2),
  expect_salary_max  decimal(12,2),
  current_salary     decimal(12,2),
  available_date     date,
  address_city       varchar(64),
  address_district   varchar(64),
  address_detail_enc varbinary(255),
  source_batch       varchar(64),             -- 导入批次
  source_path        varchar(512),             -- 原始相对路径
  parse_confidence   decimal(4,3),            -- 整份解析置信度
  data_completeness  decimal(4,3),            -- 完整度（L2 缺失则标记）
  dept_id            bigint,                  -- 归属部门（员工必填，候选人可空）
  vector_id          varchar(64),             -- Milvus 向量 ID（向量数据不存 MySQL）
  field_confidence   json,                     -- 字段级置信度 {"phone":0.62,...}，用于低置信标黄
  version            int          NOT NULL DEFAULT 0,  -- 乐观锁（PUT /talent/{id} 40904）
  merged_into        bigint,                   -- 被合并进的主档案（M2.10 查重合并）
  merged_at          datetime,                 -- 合并时间（24h 撤销窗口依据）
  created_at         datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at         datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  created_by         bigint,
  updated_by         bigint,
  deleted_at         datetime,
  PRIMARY KEY (id),
  KEY idx_tp_dept (dept_id, deleted_at),
  KEY idx_tp_status (status, deleted_at),
  KEY idx_tp_phone (phone),
  KEY idx_tp_email (email),
  KEY idx_tp_name (name(20)),
  KEY idx_tp_company (latest_company),
  KEY idx_tp_batch (source_batch),
  KEY idx_tp_merged (merged_into, merged_at),
  KEY idx_tp_hire (hire_date),
  KEY idx_tp_leave (leave_date),
  CONSTRAINT chk_tp_subject CHECK (subject_type IN ('employee','candidate')),
  CONSTRAINT chk_tp_status CHECK (status IN ('pending_parse','parsing','pending_confirm',
                                            'active','incomplete','expired','merged','failed')),
  CONSTRAINT chk_tp_contact CHECK (phone IS NOT NULL OR email IS NOT NULL)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 合并历史反查（M2 查重：旧档案 → 主档案）
-- 已在 talent_profile 上建索引

CREATE TABLE talent_work_exp (
  id          bigint       NOT NULL AUTO_INCREMENT,
  profile_id  bigint       NOT NULL,
  company     varchar(128) NOT NULL,
  position    varchar(128),
  industry    varchar(64),
  start_month char(7),
  end_month   char(7),                               -- NULL = 至今
  is_current  tinyint(1)   NOT NULL DEFAULT false,
  description text,
  sort_no     int          NOT NULL DEFAULT 0,
  created_at  datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  deleted_at  datetime,
  PRIMARY KEY (id),
  KEY idx_twe_profile (profile_id, deleted_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE talent_edu (
  id           bigint       NOT NULL AUTO_INCREMENT,
  profile_id   bigint       NOT NULL,
  school       varchar(128),
  major        varchar(128),
  degree       varchar(16),
  start_month  char(7),
  end_month    char(7),
  is_full_time tinyint(1),
  created_at   datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  deleted_at   datetime,
  PRIMARY KEY (id),
  KEY idx_te_profile (profile_id, deleted_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE talent_skill (
  id         bigint       NOT NULL AUTO_INCREMENT,
  profile_id bigint       NOT NULL,
  skill_name varchar(64)  NOT NULL,
  level      varchar(16),                             -- beginner|proficient|expert
  years      decimal(4,1),
  source     varchar(16)  DEFAULT 'model',
  created_at datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  deleted_at datetime,
  PRIMARY KEY (id),
  KEY idx_ts_profile (profile_id, deleted_at),
  KEY idx_ts_name (skill_name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE talent_tag_category (
  id         bigint       NOT NULL AUTO_INCREMENT,
  code       varchar(32)  NOT NULL UNIQUE,             -- basic|skill|industry|function|intent
  name       varchar(64)  NOT NULL,
  sort_no    int          NOT NULL DEFAULT 0,
  created_at datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE talent_tag (
  id          bigint       NOT NULL AUTO_INCREMENT,
  category_id bigint       NOT NULL,
  code        varchar(64)  NOT NULL UNIQUE,
  name        varchar(64)  NOT NULL,
  rule_expr   varchar(1024),                           -- 如 work_years>=5
  enabled     tinyint(1)   NOT NULL DEFAULT true,
  sort_no     int          NOT NULL DEFAULT 0,
  created_at  datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at  datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_tt_cat (category_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE talent_tag_rel (
  id         bigint       NOT NULL AUTO_INCREMENT,
  profile_id bigint       NOT NULL,
  tag_id     bigint       NOT NULL,
  source     varchar(16)  NOT NULL DEFAULT 'rule',     -- manual|rule|model
  confidence decimal(4,3),
  locked     tinyint(1)   NOT NULL DEFAULT false,      -- 人工修正后锁定
  created_at datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_ttr (profile_id, tag_id),
  KEY idx_ttr_tag (tag_id),
  KEY idx_ttr_profile (profile_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE talent_file (
  id           bigint       NOT NULL AUTO_INCREMENT,
  profile_id   bigint,
  file_id      bigint       NOT NULL,
  file_type    varchar(16)  NOT NULL,                  -- pdf|docx|doc|jpg|png
  source       varchar(16)  NOT NULL DEFAULT 'batch',  -- batch|self
  parse_status varchar(16)  NOT NULL DEFAULT 'pending',
  created_at   datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_tf_profile (profile_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE talent_parse_task (
  id           bigint       NOT NULL AUTO_INCREMENT,
  tenant_id    bigint       NOT NULL DEFAULT 1,
  batch_id     varchar(32)  NOT NULL,
  file_id      bigint       NOT NULL,
  profile_id   bigint,
  source_type  varchar(16),                           -- text|scan
  status       varchar(16)  NOT NULL DEFAULT 'pending',-- pending|parsing|success|failed
  reason_code  varchar(32),                           -- format_unsupported|file_corrupted|file_encrypted|
                                                       -- no_text|ocr_failed|fields_missing|duplicate
  confidence   decimal(4,3),
  retry_count  smallint     NOT NULL DEFAULT 0,
  error_msg    varchar(512),
  cost_ms      int,
  created_at   datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at   datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_tpt_status (status, updated_at),
  KEY idx_tpt_batch (batch_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE talent_duplicate_log (
  id         bigint       NOT NULL AUTO_INCREMENT,
  profile_a  bigint       NOT NULL,
  profile_b  bigint       NOT NULL,
  channel    varchar(16)  NOT NULL,                    -- phone|name_company|vector
  similarity decimal(4,3),
  decision   varchar(16)  NOT NULL,                    -- merge|keep_both|not_duplicate
  decided_by bigint,
  decided_at datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_tdl_ab (profile_a, profile_b)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE talent_change_log (
  id         bigint       NOT NULL AUTO_INCREMENT,
  profile_id bigint       NOT NULL,
  field_name varchar(64)  NOT NULL,
  old_value  text,
  new_value  text,
  source     varchar(16),                             -- manual|parse|tag_rule|tag_model
  changed_by bigint,
  changed_at datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_tcl_profile (profile_id, changed_at DESC)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- talent_profile_vec 表已移除，向量数据仅存储在 Milvus 集合 talent_profile_vector 中。
-- MySQL 中 talent_profile 表通过 vector_id 字段关联 Milvus 向量 ID。

-- ---------- 3. M3 RAG 知识库（5 张，向量字段已移至 Milvus）----------

CREATE TABLE kb_document (
  id                 bigint       NOT NULL AUTO_INCREMENT,
  tenant_id          bigint       NOT NULL DEFAULT 1,
  title              varchar(256) NOT NULL,
  category           varchar(32)  NOT NULL,            -- hr_policy|process|regulation|manual
  access_level       varchar(16)  NOT NULL DEFAULT 'internal',  -- public|internal|restricted
  current_version_id bigint,
  status             varchar(16)  NOT NULL DEFAULT 'active',    -- active|archived
  created_by         bigint,
  created_at         datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at         datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  deleted_at         datetime,
  PRIMARY KEY (id),
  KEY idx_kd_cat (category, deleted_at),
  CONSTRAINT ck_kd_level CHECK (access_level IN ('public','internal','restricted'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE kb_doc_version (
  id           bigint       NOT NULL AUTO_INCREMENT,
  doc_id       bigint       NOT NULL,
  version_no   int          NOT NULL,
  file_id      bigint       NOT NULL,
  status       varchar(16)  NOT NULL DEFAULT 'processing',  -- processing|active|archived
  chunk_count  int          DEFAULT 0,
  processed_at datetime,
  created_at   datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_kdv (doc_id, version_no)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE kb_chunk (
  id           bigint       NOT NULL AUTO_INCREMENT,
  version_id   bigint       NOT NULL,
  seq          int          NOT NULL,
  chapter_path varchar(512) NOT NULL,                 -- 考勤办法>第四章>4.2
  chunk_type   varchar(16)  NOT NULL DEFAULT 'clause',-- clause|paragraph
  content      text         NOT NULL,
  token_count  int,
  page_no      int,
  vector_id    varchar(64),             -- Milvus 向量 ID（向量数据不存 MySQL）
  created_at   datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_kc_ver (version_id, seq)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- kb_chunk.embedding 字段已移除，向量数据仅存储在 Milvus 集合 kb_chunk_vector 中。

CREATE TABLE kb_qa_log (
  id              bigint       NOT NULL AUTO_INCREMENT,
  tenant_id       bigint       NOT NULL DEFAULT 1,
  user_id         bigint       NOT NULL,
  question        text         NOT NULL,
  answer          text,
  hit             tinyint(1)   NOT NULL DEFAULT false,
  confidence      decimal(4,3),
  cited_chunk_ids json,                                    -- MySQL 用 json 替代 bigint[]
  conflict        tinyint(1)   NOT NULL DEFAULT false,
  model_version   varchar(32),
  prompt_version  varchar(16),
  latency_ms      int,
  created_at      datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_kql_user (user_id, created_at DESC),
  KEY idx_kql_hit (hit)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE kb_miss_question (
  id         bigint       NOT NULL AUTO_INCREMENT,
  question   text         NOT NULL,
  normalized varchar(256) NOT NULL,
  hit_count  int          NOT NULL DEFAULT 1,
  first_at   datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  last_at    datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  status     varchar(16)  NOT NULL DEFAULT 'open',     -- open|todo_doc|ignored
  PRIMARY KEY (id),
  UNIQUE KEY uq_kmq (normalized)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------- 4. M4 数据决策问数（4 张）----------

CREATE TABLE bi_metric (
  id            bigint       NOT NULL AUTO_INCREMENT,
  code          varchar(64)  NOT NULL UNIQUE,
  name          varchar(128) NOT NULL,
  group_code    varchar(32)  NOT NULL,                 -- scale|flow|structure|salary|recruit
  caliber       text         NOT NULL,                 -- 口径说明（必填）
  sql_template  text         NOT NULL,
  visible_scope varchar(64)  NOT NULL DEFAULT 'mgmt',  -- mgmt|hr_lead|biz_lead|all
  enabled       tinyint(1)   NOT NULL DEFAULT true,
  sort_no       int          NOT NULL DEFAULT 0,
  created_at    datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at    datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE bi_query_log (
  id             bigint       NOT NULL AUTO_INCREMENT,
  user_id        bigint       NOT NULL,
  question       text         NOT NULL,
  metric_codes   varchar(256),
  generated_sql  text,
  final_sql      text         NOT NULL,
  injected_scope json,
  row_count      int,
  refused        tinyint(1)   NOT NULL DEFAULT false,
  refuse_code    varchar(32),
  latency_ms     int,
  async_task_id  bigint,
  created_at     datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_bql_user (user_id, created_at DESC)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE bi_report_template (
  id           bigint       NOT NULL AUTO_INCREMENT,
  name         varchar(128) NOT NULL,
  metric_codes varchar(512) NOT NULL,
  layout       json,
  created_by   bigint,
  created_at   datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at   datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE bi_report (
  id           bigint       NOT NULL AUTO_INCREMENT,
  template_id  bigint,
  period       char(7)      NOT NULL,                  -- 2026-11
  content      json         NOT NULL,
  file_id      bigint,
  generated_by bigint,
  created_at   datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_br_period (period DESC)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------- 5. M5 智能测评（8 张）----------

CREATE TABLE exam_question (
  id              bigint       NOT NULL AUTO_INCREMENT,
  tenant_id       bigint       NOT NULL DEFAULT 1,
  category        varchar(32)  NOT NULL,               -- tech|sales|function|management
  qtype           varchar(16)  NOT NULL,               -- single|multiple|judge|subjective
  difficulty      varchar(8)   NOT NULL,               -- easy|medium|hard
  stem            text         NOT NULL,
  answer          text,
  knowledge_point varchar(128),
  dim_code        varchar(24),                        -- 能力维度：knowledge|analysis|communication|
                                                      -- experience|potential|management（M5.4 六维）
  score           decimal(5,2) NOT NULL DEFAULT 5.00, -- 题目满分（组卷算总分用）
  discrimination  decimal(4,3) DEFAULT 1.0,
  last_used_at    datetime,
  enabled         tinyint(1)   NOT NULL DEFAULT true,
  created_by      bigint,
  created_at      datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at      datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  deleted_at      datetime,
  PRIMARY KEY (id),
  KEY idx_eq_pick (category, difficulty, deleted_at),
  CONSTRAINT ck_eq_type CHECK (qtype IN ('single','multiple','judge','subjective')),
  CONSTRAINT ck_eq_diff CHECK (difficulty IN ('easy','medium','hard'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE exam_question_option (
  id          bigint       NOT NULL AUTO_INCREMENT,
  question_id bigint       NOT NULL,
  opt_key     char(2)      NOT NULL,
  content     text         NOT NULL,
  sort_no     int          NOT NULL DEFAULT 0,
  PRIMARY KEY (id),
  UNIQUE KEY uq_eqo (question_id, opt_key)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE exam_paper (
  id           bigint       NOT NULL AUTO_INCREMENT,
  name         varchar(128),
  category     varchar(32),
  question_ids json         NOT NULL,                   -- MySQL 用 json 替代 bigint[]
  total_score  decimal(6,2),
  generator    varchar(16)  DEFAULT 'rule',
  created_at   datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE exam_task (
  id           bigint       NOT NULL AUTO_INCREMENT,
  tenant_id    bigint       NOT NULL DEFAULT 1,
  paper_id     bigint       NOT NULL,
  profile_id   bigint       NOT NULL,
  batch_name   varchar(64)  NOT NULL,
  token        char(64)     NOT NULL UNIQUE,
  status       varchar(16)  NOT NULL DEFAULT 'pending',
  deadline_at  datetime,
  submitted_at datetime,
  duration_sec int,
  switch_count smallint     NOT NULL DEFAULT 0,
  created_by   bigint,
  created_at   datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at   datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_et_profile (profile_id, created_at DESC),
  KEY idx_et_status (status),
  CONSTRAINT ck_et_status CHECK (status IN ('pending','running','submitted','reviewing',
                                            'scored','confirmed','expired'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE exam_answer (
  id             bigint       NOT NULL AUTO_INCREMENT,
  task_id        bigint       NOT NULL,
  question_id    bigint       NOT NULL,
  answer         text,
  is_correct     tinyint(1),
  score          decimal(5,2),
  auto_scored    tinyint(1)   NOT NULL DEFAULT true,
  ai_draft_score decimal(5,2),
  ai_evidence    json,
  PRIMARY KEY (id),
  UNIQUE KEY uq_ea (task_id, question_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE exam_review (
  id           bigint       NOT NULL AUTO_INCREMENT,
  task_id      bigint       NOT NULL,
  reviewer_id  bigint       NOT NULL,
  score        decimal(5,2) NOT NULL,
  reason       text,
  override_ai  tinyint(1)   NOT NULL DEFAULT false,
  reviewed_at  datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_er_task (task_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE exam_ability_score (
  id           bigint       NOT NULL AUTO_INCREMENT,
  exam_task_id bigint       NOT NULL,
  profile_id   bigint       NOT NULL,
  dim_code     varchar(24)  NOT NULL,                  -- knowledge|analysis|communication|
                                                      -- experience|potential|management
  score        decimal(4,2) NOT NULL,
  weighted     decimal(6,2),
  evidence     json,
  measured_at  date         NOT NULL,
  created_at   datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_eas (exam_task_id, dim_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE exam_rating (
  id             bigint       NOT NULL AUTO_INCREMENT,
  exam_task_id   bigint       NOT NULL,
  profile_id     bigint       NOT NULL,
  sys_grade      varchar(2),                          -- S|A|B|C|D 系统评级
  final_grade    varchar(2),                          -- 确认评级（M6 只读这个）
  total_score    decimal(6,2),
  confirmed_by   bigint,
  confirmed_at   datetime,
  confirm_reason text,
  created_at     datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  -- 一个测评任务只产生一条评级，防止"确认两次"产生两条（M5.5 双轨制）
  PRIMARY KEY (id),
  UNIQUE KEY uq_er_task (exam_task_id),
  CONSTRAINT ck_er_sys_grade   CHECK (sys_grade   IS NULL OR sys_grade   IN ('S','A','B','C','D')),
  CONSTRAINT ck_er_final_grade CHECK (final_grade IS NULL OR final_grade IN ('S','A','B','C','D'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX idx_er2_profile ON exam_rating(profile_id, created_at DESC);
CREATE INDEX idx_er2_grade   ON exam_rating(final_grade);

-- ---------- 6. M6 岗位匹配与培训（5 张）----------

CREATE TABLE position_model (
  id              bigint       NOT NULL AUTO_INCREMENT,
  tenant_id       bigint       NOT NULL DEFAULT 1,
  name            varchar(128) NOT NULL,
  dept_id         bigint,
  level           varchar(16),
  category        varchar(32)  NOT NULL,
  status          varchar(16)  NOT NULL DEFAULT 'draft',  -- draft|reviewing|published|archived
  jd_text         text,
  hard_gates      json,                                 -- {edu, workYears, major, certs, certsHardEnabled}
  skill_prefs     json,
  version         int          NOT NULL DEFAULT 0,      -- 乐观锁（PUT /positions/{id}）
  weight_version  varchar(16)  NOT NULL DEFAULT 'v1',   -- 权重版本：编辑后 +1，历史匹配保留旧值
  created_by      bigint,
  published_by    bigint,
  published_at    datetime,
  created_at      datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at      datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  deleted_at      datetime,
  PRIMARY KEY (id),
  KEY idx_pm_dept (dept_id, deleted_at),
  CONSTRAINT ck_pm_status CHECK (status IN ('draft','reviewing','published','archived'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE position_requirement (
  id           bigint       NOT NULL AUTO_INCREMENT,
  position_id  bigint       NOT NULL,
  dim_code     varchar(24)  NOT NULL,
  min_score    decimal(4,2),
  expect_score decimal(4,2) NOT NULL,
  weight       decimal(4,2) NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_pr (position_id, dim_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE match_result (
  id               bigint       NOT NULL AUTO_INCREMENT,
  position_id      bigint       NOT NULL,
  profile_id       bigint       NOT NULL,
  hard_pass        tinyint(1)   NOT NULL,
  hard_fail_reason varchar(256),
  ability_score    decimal(5,2),
  skill_bonus      decimal(4,1),
  total_score      decimal(5,2),
  grade_band       varchar(16),                       -- high|medium|normal|low
  breakdown        json,
  weight_version   varchar(16),
  data_as_of       date,
  computed_at      datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  -- 同岗位同人只有一条当前结果，重算走 UPSERT（避免历史结果堆积）
  PRIMARY KEY (id),
  UNIQUE KEY uq_mr_pos_profile (position_id, profile_id),
  KEY idx_mr_pos (position_id, computed_at DESC),
  KEY idx_mr_prof (profile_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE gap_record (
  id           bigint       NOT NULL AUTO_INCREMENT,
  profile_id   bigint       NOT NULL,
  position_id  bigint,
  dim_code     varchar(24)  NOT NULL,
  expect_score decimal(4,2),
  actual_score decimal(4,2),
  delta        decimal(4,2),
  level        varchar(16)  NOT NULL,                  -- none|slight|obvious|severe
  computed_at  datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_gr_profile (profile_id, computed_at DESC)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE training_record (
  id             bigint       NOT NULL AUTO_INCREMENT,
  tenant_id      bigint       NOT NULL DEFAULT 1,
  profile_id     bigint       NOT NULL,
  name           varchar(256) NOT NULL,
  provider       varchar(128),
  start_date     date,
  end_date       date,
  hours          decimal(5,1),
  verified_hours decimal(5,1),
  cert_file_id   bigint,
  dim_code       varchar(24),
  status         varchar(16)  NOT NULL DEFAULT 'pending',  -- pending|active|revoked
  submitted_by   bigint,
  confirmed_by   bigint,
  confirmed_at   datetime,
  created_at     datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at     datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_tr (profile_id, name, start_date),
  KEY idx_tr_profile (profile_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------- 7. M7 多智能体编排（2 张）----------

CREATE TABLE orch_task (
  id           bigint       NOT NULL AUTO_INCREMENT,
  tenant_id    bigint       NOT NULL DEFAULT 1,
  task_no      varchar(32)  NOT NULL UNIQUE,
  type         varchar(32)  NOT NULL,                  -- onboarding_package|recommend_package|quarterly_review
  target_id    bigint       NOT NULL,
  params       json,
  status       varchar(24)  NOT NULL DEFAULT 'pending',
  failed_node  varchar(32),
  result       json,
  created_by   bigint       NOT NULL,
  confirmed_by bigint,
  confirmed_at datetime,
  started_at   datetime,
  finished_at  datetime,
  cost_ms      int,
  created_at   datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at   datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  -- M7 调度字段
  retry_count  int          NOT NULL DEFAULT 0,      -- 已重试次数，上限 3
  max_retries  int          NOT NULL DEFAULT 3,      -- 最大重试次数
  next_retry_at datetime     NULL,                    -- 下次重试时间点，NULL 表示不重试
  last_error   varchar(1024) NULL,                    -- 最后一次错误信息
  -- MySQL 无部分索引，用生成列 + 唯一键实现「同一对象同一类型只允许一个未完成任务」
  -- 完成/取消失败后 open_flag 为 NULL，唯一键对 NULL 不生效，可继续创建
  open_flag    tinyint GENERATED ALWAYS AS (
    CASE WHEN status IN ('pending','running','pending_confirm') THEN 1 ELSE NULL END
  ) STORED,
  PRIMARY KEY (id),
  UNIQUE KEY uk_orch_open (type, target_id, open_flag),
  CONSTRAINT ck_ot_status CHECK (status IN ('pending','running','pending_confirm','done',
                                            'failed','cancelled','interrupted'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE orch_node (
  id             bigint       NOT NULL AUTO_INCREMENT,
  task_id        bigint       NOT NULL,
  node_key       varchar(32)  NOT NULL,
  seq            int          NOT NULL,
  status         varchar(16)  NOT NULL,                -- pending|running|success|failed|skipped
  output_summary json,
  error_msg      varchar(512),
  started_at     datetime,
  finished_at    datetime,
  cost_ms        int,
  PRIMARY KEY (id),
  UNIQUE KEY uq_on (task_id, node_key),
  KEY idx_on_task (task_id, seq)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------- 8. M8 智能工作台（2 张）----------

CREATE TABLE todo_item (
  id         bigint       NOT NULL AUTO_INCREMENT,
  tenant_id  bigint       NOT NULL DEFAULT 1,
  source     varchar(16)  NOT NULL,                    -- m1_perm|m2_file|m3_kb|m5_exam|m6_match|m7_orch
  biz_type   varchar(32)  NOT NULL,
  biz_id     bigint       NOT NULL,
  title      varchar(256) NOT NULL,
  profile_id bigint,
  dept_id    bigint,
  urgency    smallint     NOT NULL DEFAULT 3,          -- 1 最高
  due_at     datetime,
  handled_at datetime,
  handled_by bigint,
  created_at datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_todo (source, biz_type, biz_id),  -- 防重复创建
  KEY idx_ti_open (dept_id, due_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE notification (
  id         bigint       NOT NULL AUTO_INCREMENT,
  tenant_id  bigint       NOT NULL DEFAULT 1,
  user_id    bigint       NOT NULL,
  type       varchar(32)  NOT NULL,                    -- instant|daily_digest|system
  title      varchar(256) NOT NULL,
  content    text,
  link_url   varchar(512),
  read_at    datetime,
  channel    varchar(16)  NOT NULL DEFAULT 'inapp',
  created_at datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_nt_user (user_id, created_at DESC)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- v1.1 增补（M8.4）：通知开关需要持久化，「人 × 类型」是二维结构，
-- 塞进 sys_user 的 JSON 列无法用唯一键防重、每次读写还要整块反序列化。
-- instant 类（失败任务/超时复核/权限审批）不受开关控制，写入口直接拒绝关闭。
CREATE TABLE notification_setting (
  id         bigint      NOT NULL AUTO_INCREMENT,
  user_id    bigint      NOT NULL,
  type       varchar(32) NOT NULL,                     -- instant|daily_digest
  enabled    tinyint(1)  NOT NULL DEFAULT 1,
  updated_at datetime    NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_ns (user_id, type)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------- 9. 平台调度（1 张）----------
-- 用途：M7 T1 的"30 天后提醒复测"、日志 12 个月清理、通知 30 天清理
-- 执行器：复用 M7.5 定的"扫表 + Redis 锁"，不引入 XXL-Job
CREATE TABLE sys_scheduled_job (
  id          bigint       NOT NULL AUTO_INCREMENT,
  tenant_id   bigint       NOT NULL DEFAULT 1,
  job_type    varchar(32)  NOT NULL,   -- reminder|cleanup_log|cleanup_notice
  payload     json,                  -- 如 {"profile_id":123,"task_id":45,"template":"retest"}
  run_at      datetime     NOT NULL,
  status      varchar(16)  NOT NULL DEFAULT 'pending',  -- pending|running|done|failed|canceled
  retry_count smallint     NOT NULL DEFAULT 0,
  max_retry   smallint     NOT NULL DEFAULT 3,
  last_error  varchar(512),
  dedup_key   varchar(128),           -- 幂等键：同 key 未完成时不重复插入
  created_at  datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at  datetime     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  -- 幂等：同 dedup_key 在「未完成」状态只能有一条；完成后释放
  open_flag   tinyint GENERATED ALWAYS AS (
    CASE WHEN status IN ('pending','running') THEN 1 ELSE NULL END
  ) STORED,
  PRIMARY KEY (id),
  KEY idx_sj_due (run_at),
  UNIQUE KEY uq_sj_dedup (dedup_key, open_flag),
  CONSTRAINT ck_sj_status CHECK (status IN ('pending','running','done','failed','canceled'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ============================================================
-- Milvus 集合说明（不在 MySQL 中创建，由 Milvus 客户端或 ai-gateway 初始化）
-- 集合 1：talent_profile_vector（档案语义向量，维度 1024）
-- 集合 2：kb_chunk_vector（知识切片向量，维度 1024）
-- 向量数据仅在 Milvus 中存储，MySQL 仅通过 vector_id 字段关联。
-- ============================================================
-- ============================================================
-- 2026-11-22 安全加固：token 黑名单（登出/刷新轮换拉黑 jti）
-- ============================================================
CREATE TABLE IF NOT EXISTS sys_token_blacklist (
  jti VARCHAR(36) NOT NULL PRIMARY KEY COMMENT 'JWT ID',
  user_id INT NULL,
  expire_at DATETIME NOT NULL COMMENT 'token 原过期时间',
  created_at DATETIME NOT NULL,
  INDEX idx_stb_user (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='token 黑名单（登出/刷新轮换）';

-- ============================================================
-- 2026-11-22 幂等键快照表（重复提交返回首次结果）
-- ============================================================
CREATE TABLE IF NOT EXISTS sys_idempotency (
  `key` VARCHAR(64) NOT NULL PRIMARY KEY,
  user_id INT NULL,
  endpoint VARCHAR(128) NOT NULL,
  response JSON NOT NULL,
  expire_at DATETIME NOT NULL,
  created_at DATETIME NOT NULL,
  INDEX idx_idem_user (user_id),
  INDEX idx_idem_expire (expire_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='幂等键快照';

-- ============================================================
-- 2026-11-24 M1 补充：权限申请单与审批流（m1_perm 待办数据源）
-- 状态机：pending -> approved | rejected（审批人）；pending -> cancelled（申请人撤销）
-- 审批通过由服务层写 sys_user_role 生效（权限每请求实时查库，无需重登）
-- ============================================================
CREATE TABLE IF NOT EXISTS auth_application (
  id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  tenant_id INT NOT NULL DEFAULT 1,
  applicant_user_id INT NOT NULL COMMENT '申请人 sys_user.id',
  request_role_id INT NOT NULL COMMENT '目标角色 sys_role.id',
  reason VARCHAR(256) NOT NULL COMMENT '申请理由',
  status VARCHAR(16) NOT NULL DEFAULT 'pending' COMMENT 'pending|approved|rejected|cancelled',
  approver_user_id INT NULL COMMENT '审批人 sys_user.id',
  opinion VARCHAR(256) NULL COMMENT '审批意见（驳回必填）',
  decided_at DATETIME NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  INDEX idx_aa_tenant (tenant_id),
  INDEX idx_aa_status (status),
  INDEX idx_aa_applicant (applicant_user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='权限申请单（M1 审批流）';
