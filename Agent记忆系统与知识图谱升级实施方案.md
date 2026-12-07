# Agent、长期记忆系统与知识图谱升级实施方案

> 版本：v1.0  
> 日期：2026-12-03  
> 适用项目：`ai_talent_platform`  
> 方案性质：可落地的分期实施方案；本次只做方案，不修改业务代码

---

## 一、结论：是否满足开发条件

**三项均满足开发可运行原型（PoC）的条件，但不建议同时全量上线。** 推荐顺序为：Agent 受控工具调用 → 长期记忆 → 知识图谱。

| 升级项 | PoC 条件 | 生产上线条件 | 当前判断 |
|---|---|---|---|
| 真正的 Agent | LangGraph、中文模型、业务工具、权限上下文已具备 | 需要稳定工具调用模型、Agent 评测集、完整审计、人工审批与回退机制 | **满足 PoC，不完全满足生产** |
| 长期记忆系统 | MySQL、bge-m3、Milvus、Redis 可复用 | 需要明确记忆写入/遗忘规则、权限隔离、敏感信息策略和用户纠错机制 | **满足 PoC，需先补治理规则** |
| 知识图谱 | 已有员工、岗位、技能、能力、测评、培训等结构化数据 | 需要实体标准化、关系质量标注、增量同步和图查询验收 | **满足小规模 PoC，数据量暂不适合复杂生产图谱** |

### 当前可用基础

| 基础能力 | 当前状态 | 依据 |
|---|---|---|
| LangGraph | 已接入，T1/T2/T3 共 13 个确定性节点 | `orch_graph.py`、`orch_service.py` |
| 中文对话模型 | 本地已有 `qwen2.5:3b-instruct`，Ollama 标记支持 tools | `/api/tags` 实测 |
| 向量模型 | 本地 `bge-m3`，1024 维 | `embedding.py`、Ollama 模型列表 |
| 向量检索 | Milvus/milvus-lite 已用于知识库 | `vector_store.py`、`kb_service.py` |
| 权限体系 | `PermContext`、`apply_scope`、三档知识权限 | `permission_context.py`、`deps.py` |
| 审计与轨迹 | `orch_task`、`orch_node`、操作日志 | `schema.sql`、`audit.py` |
| 业务数据 | 33 份档案、49 条技能、27 段工作经历、9 个岗位、49 条岗位要求、40 条能力分、21 条培训记录、11 条知识文档 | 本地 MySQL 实测 |

### 当前主要缺口

1. **Agent 还没有工具注册表和规划评测集**，不能直接让模型“自由执行”。
2. **长期记忆没有业务边界**：哪些能记、谁能看、何时删除尚未定义。
3. **知识图谱实体名称未完全标准化**，例如技能别名、岗位别名、部门名称可能存在同义不同字。
4. 本地 3B 模型适合验证链路，复杂规划和稳定 JSON 工具调用建议使用 7B/14B 中文模型或生产 API。
5. 当前数据量适合做图谱 PoC，不足以证明大规模图查询性能与复杂推荐收益。

---

## 二、总体目标与边界

### 2.1 目标

1. 让系统从“固定流程执行”升级为“受约束的智能体协助执行”。
2. 让系统能够跨会话记住用户偏好、已确认事实和历史任务结论。
3. 将员工、岗位、技能、能力、测评、培训等连接为可查询的关系网络。
4. 保持现有页面、API、权限、数据库主表和确定性工作流可用。

### 2.2 红线

- **不允许模型直接执行 SQL**，只能调用白名单工具。
- **权限过滤必须在工具内部完成**，不能先把全量数据交给模型再过滤。
- **未授权数据不进入模型上下文、记忆和图谱查询结果**。
- **Agent 不自动修改员工档案、测评和评级**；写入仅限任务、节点、待办和明确授权的记忆。
- **Agent 不能自动确认下发**，涉及组织动作时保留人工确认。
- **所有新增能力必须可开关、可审计、可回退**。
- **图谱和记忆都不能成为业务事实的唯一来源**，MySQL 业务表仍是事实主库。

---

## 三、阶段 0：公共基础与评测集（三个升级共同依赖）

### 3.1 新增统一运行开关

```env
AGENT_MODE=off                 # off | assist | auto
AGENT_MODEL=qwen2.5:7b-instruct
AGENT_MAX_STEPS=8
AGENT_REPLAN_LIMIT=2
AGENT_TOOL_TIMEOUT_SEC=15
AGENT_REQUIRE_APPROVAL=true

MEMORY_ENABLED=false
MEMORY_WRITE_MODE=explicit     # explicit | confirmed_only
MEMORY_DEFAULT_TTL_DAYS=180

GRAPH_ENABLED=false
GRAPH_SYNC_ENABLED=false
GRAPH_QUERY_MODE=mysql         # mysql | neo4j
```

### 3.2 建立评测集

| 评测集 | 规模建议 | 覆盖内容 |
|---|---:|---|
| Agent 任务集 | 30 条 | 找人、岗位匹配、能力查询、培训推荐、制度问答、跨部门越权、歧义问题 |
| 记忆评测集 | 20 条 | 偏好保存、事实纠正、过期、删除、跨用户隔离、跨部门隔离 |
| 图谱评测集 | 50 条 | 技能查询、岗位技能关系、能力缺口、培训提升路径、多跳关系 |

验收前先记录确定性系统基线，再比较 Agent/记忆/图谱升级后的准确率、权限和耗时。

---

## 四、阶段 1：升级为真正的 Agent

### 4.1 定位

不是删除现有 T1/T2/T3，而是增加一个“受控规划层”：

- 简单、明确请求仍走固定工作流，保证速度和稳定性。
- 复杂请求由 Agent 拆解为多个白名单工具调用。
- 规划失败、工具失败或超时，回退到固定工作流或明确告知无法完成。

### 4.2 工具注册表

新增 `backend/app/agent/tool_registry.py`，每个工具声明名称、参数 Schema、权限码、数据范围、是否只读、超时时间和审计级别。

| 工具 | 类型 | 说明 |
|---|---|---|
| `search_talent` | 只读 | 按姓名、部门、技能检索档案，内部执行 `apply_scope` |
| `get_profile` | 只读 | 获取有权限的档案详情，敏感字段脱敏 |
| `search_position` | 只读 | 查询岗位与任职要求 |
| `compute_match` | 只读 | 复用 `MatchService`，只计算不落库 |
| `query_ability` | 只读 | 查询能力维度、评级和测评时间 |
| `query_training` | 只读 | 查询培训记录与能力提升关系 |
| `query_knowledge` | 只读 | 复用 RAG 知识问答，返回引用 |
| `query_graph` | 只读 | 查询权限范围内的实体关系 |
| `create_orch_task` | 写入 | 创建编排任务，必须继承当前用户权限 |
| `confirm_orch_task` | 写入 | 仅接受人工确认后的调用，不自动执行 |

### 4.3 Agent 图结构

```text
用户请求
  → 意图识别
  → 权限预检
  → 生成计划（JSON）
  → 计划白名单校验
  → 工具执行
  → 结果观察
  → 是否继续？
       ├─ 是：重新规划（最多 2 次）
       └─ 否：汇总答案
  → 人工审批（涉及写入时）
  → 返回结果与执行轨迹
```

计划格式示例：

```json
{
  "goal": "为前端工程师岗位筛选候选人并说明匹配理由",
  "steps": [
    {"tool": "search_position", "args": {"keyword": "前端工程师"}},
    {"tool": "compute_match", "args": {"positionId": "12"}},
    {"tool": "query_knowledge", "args": {"question": "候选人推荐流程"}}
  ],
  "requiresApproval": false
}
```

### 4.4 代码落点

| 文件 | 职责 |
|---|---|
| `backend/app/agent/tool_registry.py` | 工具注册、Schema、权限与审计元数据 |
| `backend/app/agent/planner.py` | 调用模型生成 JSON 计划并校验 |
| `backend/app/agent/executor.py` | 执行白名单工具、超时、重试和结果裁剪 |
| `backend/app/agent/agent_graph.py` | LangGraph 规划—执行—观察循环 |
| `backend/app/agent/schemas.py` | 请求、计划、工具结果、轨迹结构 |
| `backend/app/routers/agent.py` | Agent 对话与执行接口 |
| `backend/app/models/agent_run.py` | 一次 Agent 运行记录 |
| `backend/app/models/agent_step.py` | 每次规划、工具调用、观察和审批记录 |

### 4.5 与现有编排的关系

- `orch_task/orch_node` 继续作为确定性工作流的持久化检查点。
- `agent_run/agent_step` 记录 Agent 的规划和工具调用。
- Agent 可以调用 `create_orch_task`，但不能绕过现有确认下发逻辑。
- 现有 OrchService 和 API 不删除，作为回退路径。

### 4.6 验收标准

- 工具白名单校验覆盖率 100%，模型无法调用未注册工具。
- 越权工具调用返回拒绝，敏感数据不进入上下文。
- 写入操作 100% 需要人工确认。
- 30 条 Agent 评测任务完成率 ≥ 90%。
- 涉及事实答案的工具结果可追溯率 100%。
- 模型超时或非法计划时，100% 回退或安全拒答。

---

## 五、阶段 2：增加长期记忆系统

### 5.1 记忆分层

| 类型 | 内容 | 存储位置 | 生命周期 |
|---|---|---|---|
| 工作记忆 | 当前任务目标、中间结果、当前计划 | LangGraph State / 运行时内存 | 任务结束即失效 |
| 情节记忆 | 历史任务、用户采纳/拒绝结果、纠错记录 | MySQL `agent_memory` | 默认 180 天，可删除 |
| 语义记忆 | 用户偏好、已确认事实、技能别名 | MySQL + 向量索引 | 明确确认后长期保存 |
| 程序记忆 | 常用流程、审批规则、工具使用偏好 | MySQL 配置/记忆表 | 版本化管理 |

注意：现有 `MemorySaver` 和 `orch_node` 属于流程状态保存，不是长期记忆系统。

### 5.2 数据模型

#### `agent_memory`

| 字段 | 说明 |
|---|---|
| `id` | 主键 |
| `tenant_id` | 租户 |
| `owner_user_id` | 记忆所属用户 |
| `memory_type` | episodic / semantic / procedural |
| `content` | 记忆正文 |
| `structured_data` | 结构化偏好或事实 |
| `source_type` | user_explicit / task_confirmed / system_inferred |
| `source_id` | 对应任务、对话或业务记录 |
| `confidence` | 置信度 |
| `scope_type` | self / dept / all |
| `dept_id` | 部门范围 |
| `status` | active / expired / deleted |
| `expires_at` | 过期时间 |
| `version` | 版本号，支持纠错 |
| `created_at/updated_at` | 时间 |

#### `agent_memory_source`

- 记录记忆来源切片、档案 ID、知识文档 ID、任务 ID。
- 用于回答“这条记忆从哪来”，支持撤销和重新核验。

#### 向量索引

- 复用 Milvus，新增独立 collection：`agent_memory`。
- MySQL 是事实主库，Milvus 仅用于语义召回。
- 向量记录携带 `owner_user_id`、`scope_type`、`dept_id`、`status`、`expires_at`，检索前过滤。
- 初期数据量小，可先使用 MySQL 精确检索 + bge-m3 内存相似度，不必立即引入新组件。

### 5.3 写入策略

允许写入：

1. 用户明确说“请记住”。
2. 用户确认任务结果，且该结果适合长期复用。
3. 用户纠正系统记忆。
4. 管理员配置的流程性偏好。

禁止写入：

- 密码、验证码、令牌、身份证明文、银行卡等敏感信息。
- 未经确认的模型推测。
- 无权限范围的数据。
- 跨部门比较结果中的他人敏感信息。

### 5.4 读取与遗忘

- 默认只读取当前用户自己的记忆。
- 部门共享记忆需要显式授权，并按 `dept_id` 过滤。
- 每条记忆带来源，用户可查看、纠正、删除。
- 过期记忆不参与召回；删除后同步删除向量。
- 业务数据变化时，相关记忆标记 `needs_review`，不能继续作为事实答案。

### 5.5 代码落点

| 文件 | 职责 |
|---|---|
| `backend/app/services/memory_service.py` | 记忆增删改查、权限、过期和纠错 |
| `backend/app/services/memory_retriever.py` | 精确 + 语义召回 |
| `backend/app/services/memory_extractor.py` | 从对话和已确认任务提取候选记忆 |
| `backend/app/core/memory_vector_store.py` | 记忆向量索引与 ACL 过滤 |
| `backend/app/models/agent_memory.py` | 记忆主表 |
| `backend/app/models/agent_memory_source.py` | 来源关系表 |
| `backend/app/routers/agent_memory.py` | 查看、纠正、删除记忆接口 |

### 5.6 验收标准

- 跨用户记忆泄露测试 0 例。
- 跨部门越权召回测试 0 例。
- 用户纠正后，旧版本记忆不再被召回。
- 删除记忆后，MySQL 与向量索引均不可检索。
- 每条长期记忆均有来源和置信度。
- 20 条记忆评测集准确率 ≥ 90%。

---

## 六、阶段 3：建设知识图谱

### 6.1 建设策略

采用“**关系型图谱优先，图数据库可选**”：

- PoC 使用 MySQL 实体表、关系表和递归 CTE，运维成本低，便于与现有事务和权限结合。
- 当出现大量多跳遍历、路径复杂、关系规模超过十万级时，再切换 Neo4j。
- 不改变现有业务主表，图谱是派生关系层，可随时重建。

### 6.2 实体设计

| 实体 | 主数据来源 |
|---|---|
| Employee | `sys_user` + `talent_profile` |
| Candidate | `talent_profile(subject_type=candidate)` |
| Department | `sys_dept` |
| Position | `position_model` |
| Skill | `talent_skill` + `position_model.skill_prefs` |
| AbilityDimension | `exam_ability_score.dim_code` |
| Assessment | 测评任务、答卷、评级 |
| Training | `training_record` |
| KnowledgeDocument | `kb_document` |

### 6.3 关系设计

| 关系 | 示例 |
|---|---|
| `BELONGS_TO` | 员工 → 部门 |
| `HAS_SKILL` | 员工 → Python |
| `REQUIRES_SKILL` | 岗位 → Python |
| `HAS_ABILITY` | 员工 → 逻辑思维 |
| `MEASURED_BY` | 能力分 → 测评 |
| `HAS_GAP` | 员工 → 岗位能力缺口 |
| `TRAINING_IMPROVES` | 培训 → 能力维度 |
| `ATTENDED_TRAINING` | 员工 → 培训 |
| `MATCHES` | 员工 → 岗位匹配结果 |
| `CITES` | 知识答案 → 文档切片 |

### 6.4 数据表

#### `kg_entity`

| 字段 | 说明 |
|---|---|
| `id` | 主键 |
| `entity_type` | employee / position / skill / ability / training 等 |
| `biz_id` | 对应业务表 ID |
| `name` | 标准名称 |
| `aliases` | 别名 JSON |
| `properties` | 属性 JSON |
| `tenant_id/dept_id` | 权限范围 |
| `source_table/source_id` | 数据来源 |
| `version/status` | 版本与状态 |
| `valid_from/valid_to` | 关系/事实有效期 |

#### `kg_relation`

| 字段 | 说明 |
|---|---|
| `id` | 主键 |
| `from_entity_id` | 起点 |
| `relation_type` | 关系类型 |
| `to_entity_id` | 终点 |
| `weight` | 权重或匹配分 |
| `confidence` | 关系置信度 |
| `source_type/source_id` | 规则来源或模型提取来源 |
| `review_status` | pending / approved / rejected |
| `valid_from/valid_to` | 有效期 |

#### `kg_sync_log`

- 记录增量同步批次、来源记录数、成功数、失败数。
- 支持按业务表重新构建图谱。

### 6.5 实体标准化

1. **规则优先**：从现有结构化字段直接生成实体和关系。
2. **别名合并**：`Python`、`python`、`Python 开发` 先映射到标准技能。
3. **模型辅助**：从岗位 JD、工作经历描述中抽取候选技能，但必须人工审核后入图。
4. **来源可追溯**：每条关系记录业务来源和置信度。
5. **定期重建**：业务数据更新后增量同步，支持全量校验。

### 6.6 首批图谱应用

1. **技能人才查询**：查找掌握某技能且属于某部门的人员。
2. **匹配解释**：解释员工与岗位在技能、能力、经验上的关系。
3. **培训路径**：根据能力缺口和“培训→能力”关系推荐学习路径。
4. **多跳查询**：查找“具备 Python 且负责过后端且参加过某培训”的候选人。
5. **关系解释**：展示结论经过的实体和关系路径。

### 6.7 代码落点

| 文件 | 职责 |
|---|---|
| `backend/app/services/graph_sync_service.py` | 从业务表增量同步实体和关系 |
| `backend/app/services/graph_query_service.py` | 图查询、权限过滤、路径解释 |
| `backend/app/services/graph_extractor.py` | 从 JD/简历描述抽取候选实体关系 |
| `backend/app/models/kg_entity.py` | 实体表 |
| `backend/app/models/kg_relation.py` | 关系表 |
| `backend/app/models/kg_sync_log.py` | 同步日志 |
| `backend/app/routers/graph.py` | 图谱查询与解释接口 |

### 6.8 验收标准

- 现有结构化数据实体覆盖率 ≥ 95%。
- 抽样关系准确率 ≥ 98%。
- 图谱查询权限泄露 0 例。
- 每条查询结果可返回来源与关系路径。
- 同步失败可重跑，不影响业务主表。
- 50 条图谱评测集准确率 ≥ 90%。

---

## 七、推荐开发顺序与交付物

| 阶段 | 交付物 | 是否可独立上线 |
|---|---|---|
| 0 公共基础 | 配置开关、工具 Schema、三套评测集、审计结构 | 是 |
| 1 Agent | 工具注册表、规划器、执行器、Agent 图、运行轨迹、回退机制 | 是，建议先 assist 模式 |
| 2 长期记忆 | 记忆表、来源表、记忆服务、向量召回、用户纠正/删除页面 | 是 |
| 3 知识图谱 | 实体/关系表、同步服务、查询服务、首批图谱应用 | 是 |

### 每阶段统一交付要求

1. 数据库迁移脚本与回滚脚本。
2. 单元测试、权限测试、端到端测试。
3. 性能与超时测试。
4. 操作审计和运行日志。
5. 用户操作说明与管理员配置说明。
6. 更新《系统现状说明文档》和技术架构图。

---

## 八、风险与规避

| 风险 | 规避方式 |
|---|---|
| 模型自由发挥导致错误操作 | 白名单工具 + JSON Schema + 人工审批 + 最大步数 |
| Agent 调用工具泄露数据 | 工具内部再次执行权限过滤，模型只收到裁剪后的结果 |
| 记忆成为错误事实来源 | 明确来源、置信度、有效期、用户纠错和业务变更复核 |
| 图谱数据质量差 | 规则优先、模型抽取人工审核、抽样准确率门槛 |
| 新组件过多 | PoC 不新增 Neo4j，复用 MySQL/Milvus/Redis |
| 改坏现有功能 | 所有能力默认关闭，保留确定性工作流和一键回退 |
| 本地模型性能不足 | Agent 生产使用 7B/14B 或 API；本地 3B 仅用于链路验证 |

---

## 九、最终建议

1. **先做 Agent 受控工具调用**：复用现有 LangGraph 和业务服务，不重写业务逻辑。
2. **再做长期记忆**：先实现“用户明确偏好 + 已确认任务结论”，不要一开始做开放式自动记忆。
3. **最后做知识图谱**：先做 MySQL 关系图谱，首批应用选择技能查询、匹配解释和培训路径。
4. 三个能力都采用“**默认关闭、灰度启用、评测通过、可随时回退**”的方式推进。

**一句话：条件已经满足，可以开发；但应把“能跑通”与“可生产”分开，先做受控 Agent，再补记忆治理，最后建设可解释的知识图谱。**
