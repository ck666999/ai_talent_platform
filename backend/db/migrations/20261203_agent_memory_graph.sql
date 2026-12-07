-- 受控 Agent、长期记忆、MySQL 关系图谱；可重复执行，不修改既有业务表。
CREATE TABLE IF NOT EXISTS agent_run (
  id BIGINT PRIMARY KEY AUTO_INCREMENT, user_id BIGINT NOT NULL, question TEXT NOT NULL,
  status VARCHAR(24) NOT NULL DEFAULT 'running', answer TEXT NULL, plan JSON NULL,
  error VARCHAR(512) NULL, model_version VARCHAR(64) NULL, latency_ms INT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, finished_at DATETIME NULL,
  INDEX idx_agent_run_user (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS agent_step (
  id BIGINT PRIMARY KEY AUTO_INCREMENT, run_id BIGINT NOT NULL, seq INT NOT NULL,
  kind VARCHAR(24) NOT NULL, tool_name VARCHAR(64) NULL, args JSON NULL,
  status VARCHAR(24) NULL, observation TEXT NULL, latency_ms INT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_agent_step_run (run_id), CONSTRAINT fk_agent_step_run FOREIGN KEY (run_id) REFERENCES agent_run(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS agent_memory (
  id BIGINT PRIMARY KEY AUTO_INCREMENT, owner_user_id BIGINT NOT NULL,
  memory_type VARCHAR(24) NOT NULL DEFAULT 'episodic', content TEXT NOT NULL,
  structured_data JSON NULL, source_type VARCHAR(24) NOT NULL DEFAULT 'user_explicit',
  source_id VARCHAR(64) NULL, confidence DECIMAL(4,3) NOT NULL DEFAULT 1.000,
  scope_type VARCHAR(16) NOT NULL DEFAULT 'self', dept_id BIGINT NULL,
  status VARCHAR(24) NOT NULL DEFAULT 'active', version INT NOT NULL DEFAULT 1,
  expires_at DATETIME NULL, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  INDEX idx_am_owner_status (owner_user_id, status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS agent_memory_source (
  id BIGINT PRIMARY KEY AUTO_INCREMENT, memory_id BIGINT NOT NULL,
  source_type VARCHAR(24) NOT NULL, source_id VARCHAR(64) NOT NULL,
  INDEX idx_ams_memory (memory_id), CONSTRAINT fk_ams_memory FOREIGN KEY (memory_id) REFERENCES agent_memory(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS kg_entity (
  id BIGINT PRIMARY KEY AUTO_INCREMENT, entity_type VARCHAR(32) NOT NULL, biz_id BIGINT NOT NULL,
  name VARCHAR(256) NOT NULL, aliases JSON NULL, properties JSON NULL,
  tenant_id BIGINT NOT NULL DEFAULT 1, dept_id BIGINT NULL,
  source_table VARCHAR(64) NOT NULL, source_id BIGINT NOT NULL,
  version INT NOT NULL DEFAULT 1, status VARCHAR(16) NOT NULL DEFAULT 'active',
  valid_to DATETIME NULL, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uq_kg_entity_biz (entity_type, biz_id), INDEX idx_kg_entity_dept (dept_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS kg_relation (
  id BIGINT PRIMARY KEY AUTO_INCREMENT, from_entity_id BIGINT NOT NULL,
  relation_type VARCHAR(32) NOT NULL, to_entity_id BIGINT NOT NULL,
  weight DECIMAL(8,4) NULL, confidence DECIMAL(4,3) NOT NULL DEFAULT 1.000,
  source_type VARCHAR(24) NOT NULL DEFAULT 'rule', source_id BIGINT NOT NULL,
  review_status VARCHAR(16) NOT NULL DEFAULT 'approved', valid_to DATETIME NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_kg_relation (from_entity_id, relation_type, to_entity_id, source_id),
  INDEX idx_kg_rel_from (from_entity_id), INDEX idx_kg_rel_to (to_entity_id),
  CONSTRAINT fk_kg_rel_from FOREIGN KEY (from_entity_id) REFERENCES kg_entity(id),
  CONSTRAINT fk_kg_rel_to FOREIGN KEY (to_entity_id) REFERENCES kg_entity(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS kg_sync_log (
  id BIGINT PRIMARY KEY AUTO_INCREMENT, mode VARCHAR(16) NOT NULL, status VARCHAR(16) NOT NULL,
  entity_count INT NOT NULL DEFAULT 0, relation_count INT NOT NULL DEFAULT 0,
  message VARCHAR(512) NULL, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 权限点仅在不存在时插入；角色绑定由管理员按需配置。
INSERT INTO sys_permission (code, name, module, type)
SELECT * FROM (SELECT 'agent:use' code, '受控Agent使用' name, 'agent' module, 'action' type) t
WHERE NOT EXISTS (SELECT 1 FROM sys_permission WHERE code='agent:use');
INSERT INTO sys_permission (code, name, module, type)
SELECT * FROM (SELECT 'memory:read' code, '记忆查看' name, 'agent' module, 'action' type) t
WHERE NOT EXISTS (SELECT 1 FROM sys_permission WHERE code='memory:read');
INSERT INTO sys_permission (code, name, module, type)
SELECT * FROM (SELECT 'memory:write' code, '记忆维护' name, 'agent' module, 'action' type) t
WHERE NOT EXISTS (SELECT 1 FROM sys_permission WHERE code='memory:write');
INSERT INTO sys_permission (code, name, module, type)
SELECT * FROM (SELECT 'graph:read' code, '图谱查看' name, 'graph' module, 'action' type) t
WHERE NOT EXISTS (SELECT 1 FROM sys_permission WHERE code='graph:read');
INSERT INTO sys_permission (code, name, module, type)
SELECT * FROM (SELECT 'graph:sync' code, '图谱同步' name, 'graph' module, 'action' type) t
WHERE NOT EXISTS (SELECT 1 FROM sys_permission WHERE code='graph:sync');
