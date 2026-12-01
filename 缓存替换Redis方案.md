# 缓存替换为本地 Redis 实施方案

> 文档性质：评估 + 可落地方案，尚未执行任何代码改动。
> 依据范围：`ai_talent_platform/backend` 当前代码（核实时间 2026-12-01）；所有事实均标注文件/行号，推断均标注【假设】。

---

## 结论先行

**可以替换，且替换面比预期小得多。** 当前缓存只有一个实现文件、一处业务调用点，函数签名（`get/set/delete_prefix/clear/stats`）已经按 key/ttl 抽象，代码注释里就写着"后续换 Redis 只改本文件"（`backend/app/core/cache.py:7`）。因此可以采用**保持函数签名不变、只替换文件内部实现**的方式，让业务调用点零改动。

建议策略：**加一层可切换的缓存后端（后端类型由配置决定，默认仍是进程内），把 Redis 作为可选项接入**。这样既能用上 Redis，又天然满足"随时回退"的要求，不需要改任何业务代码。

---

## 1. 现状假设与适用范围

### 1.1 已核实的现状（代码事实）

| 项目 | 核实结果 | 依据 |
|---|---|---|
| 缓存实现 | 进程内 `dict` + `threading.Lock`，TTL 默认 300 秒 | `backend/app/core/cache.py:12-19` |
| 对外接口 | `get / set / delete_prefix / clear / stats` 五个函数 | `cache.py:22-57` |
| 唯一调用点 | 首页单卡 `WorkbenchService.card()`，键名 `home:{user_id}:{key}`，TTL 300s | `workbench_service.py:214-254`，`CARD_TTL=300` at `:32` |
| 命中语义 | 命中返回 `{**hit, "cached": True}`；失败降级的卡片不写缓存 | `workbench_service.py:225-227,252-253` |
| 缓存值类型 | 完整 dict（含嵌套 `data`、`generatedAt` 字符串、`degraded` 布尔等） | `workbench_service.py:243-251` |
| Redis 配置 | 已有 `REDIS_HOST/PORT/PASSWORD` 三项，但**无客户端、无依赖、无调用** | `config.py:62-65`；`requirements.txt` 无 redis 行 |
| 禁止用途 | 待办、通知未读数、任务状态不得缓存（会"处理了还显示"） | `cache.py:9-10` |
| 显式不用 Redis 的地方 | token 黑名单、登出会话、BI 会话上下文均刻意用 MySQL，注释写明"项目无 Redis 依赖" | `sys_token_blacklist.py:4`、`auth_service.py:223`、`bi_service.py:287` |
| 已知痛点 | 缓存跨进程不可见：测试进程调 `cache.clear()` 清不到服务端进程内缓存 | `backend/tests/m8_api_regression.py:216` |

### 1.2 保守假设（缺乏外部信息，明确标注）

- 【假设 A1】运行环境为**单实例本地开发/演示**，目标是替换进程内实现并用本地 Redis 验证链路，不涉及生产多副本共享。依据：`cache.py:4-7` 注明"本期单实例部署"，`config.py` Redis 指向 `localhost:6379`。
- 【假设 A2】缓存数据允许"最多 5 分钟旧值"，因为当前 TTL 就是 300 秒，业务已接受这个口径。依据：`cache.py:19`、`workbench_service.py:32`。
- 【假设 A3】缓存值里的 `generatedAt` 是 ISO 字符串，其余是可 JSON 序列化的数值/字符串/列表/字典，没有 datetime 对象或自定义类。依据：`workbench_service.py:243-251` 的字段构造。若实际存在不可序列化对象，见 §3.5 的兜底处理。
- 【假设 A4】本地允许新开一个 Redis 进程（占用 6379 端口），且允许修改 `requirements.txt` 增加客户端依赖；若不允许，按 §3.2 的"非工具占位策略"处理。
- 【假设 A5】数据一致性要求为**最终一致**、可容忍缓存短暂失效；不存在"缓存必须命中否则报错"的强依赖。依据：所有取缓存处都有未命中回源分支（`workbench_service.py:224-254`）。

### 1.3 适用边界

**本方案只改动/ covers：**
- `backend/app/core/cache.py`（唯一实现文件，函数签名保持不变）
- `backend/app/core/config.py`（增加 Redis 连接参数与后端开关）
- `backend/requirements.txt`（增加 redis 客户端依赖）
- 可选：新增测试脚本验证切换与降级

**本方案明确不改动：**
- ❌ 业务调用点 `workbench_service.py`（保持 `cache.get/set` 原样调用）
- ❌ token 黑名单 / 登出会话 / BI 会话上下文（这些是刻意用 MySQL 的既有设计，改它们属于业务功能变更，超出本次"缓存实现替换"范围）
- ❌ 任何 API 路由、请求/响应契约、前端页面、数据模型
- ❌ 短信验证码的限流与去重（当前走 MySQL，见 `auth_service.py:223` 同类说明）

---

## 2. 替换可行性分析

### 2.1 现有缓存 vs Redis 对比

| 维度 | 进程内 dict（现状） | 本地 Redis | 影响判断 |
|---|---|---|---|
| 存储位置 | 后端进程内存 | 独立进程内存 | Redis 需多维护一个进程 |
| 跨进程可见性 | ❌ 测试/多进程清不到、看不到 | ✅ 共享 | **解决已知痛点**（`m8_api_regression.py:216`） |
| 重启后数据 | ❌ 全丢 | ✅ 可持久化（RDB/AOF） | 重启后缓存不用重新预热 |
| TTL 到期 | 惰性删除（`get` 时判断） | 惰性 + 定期删除 | Redis 更彻底 |
| 批量失效 | 遍历本地 dict 字符串匹配 | `SCAN` + `DEL`，需防 `KEYS` 阻塞 | 两者都能实现，Redis 要注意用 SCAN |
| 并发安全 | 全局 `threading.Lock` | 单线程模型 + 网络 IO | Redis 没有锁竞争，但增加网络往返 |
| 性能 | 纳秒级内存访问 | 本地回环 ~0.1–0.5ms/次 | 单实例下 Redis 略慢，但卡片缓存 5 分钟才用一次，可忽略 |
| 可观测性 | 仅 `stats()` 计数 | `INFO` + `KEYS` 采样 + 慢查询日志 | Redis 更便于排查 |
| 额外依赖 | 无 | 客户端库 + 服务端进程 | 增加部署与降级复杂度 |

### 2.2 替换收益

1. **打破进程隔离**：服务端与测试脚本、多 worker 看到同一份缓存，直接解决"测试进程清不到缓存"的现状问题（`m8_api_regression.py:216`）。
2. **重启不丢缓存**：服务重启后首页不用冷启动重新查库（是否开启持久化由配置决定）。
3. **过期更可靠**：Redis 的定期删除不依赖请求触发，不会像现在这样"过期 key 一直占内存直到被访问"。
4. **为多实例预留能力**：未来若从 1 个 worker 扩到多个，缓存天然共享，不需要二次改造。
5. **可观测性提升**：能用 `INFO stats` 看命中率，比现在的 `stats()` 只是 Counting 更具体。

### 2.3 替换风险

| 风险 | 说明 | 缓解方式 |
|---|---|---|
| Redis 不可用导致首页报错 | 网络故障/进程未启动时，若直接抛异常会拖垮首页 | 降级：连接失败时回退到进程内实现，或让 `get` 返回 None 走回源（§3.6） |
| 序列化不兼容 | dict 里若有 datetime/自定义对象，JSON 会失败 | 用 `default=str` 兜底，并保留异常降级（§3.5） |
| 键污染 / 命名冲突 | 与其他系统共用 Redis 时 key 撞名 | 统一前缀 `talent:cache:v1:`（§3.4） |
| `KEYS` 命令阻塞 | 一次性遍历全库，数据量大时卡住 Redis | 前缀失效一律用 `SCAN` 迭代（§3.4） |
| 缓存与库不一致 | Redis 里是旧值，DB 已更新 | 沿用 300s TTL + 写操作主动 `delete_prefix`（§3.5、§3.6） |
| 持久化带来的陈旧数据 | 开 RDB 后重启读回旧缓存 | 默认只开 RDB 且 TTL 仍在，或干脆不开持久化（【假设】本地验证场景不需要） |

### 2.4 不适用场景

- **强一致数据**：待办未读、通知数、任务状态——代码已明令禁止缓存（`cache.py:9-10`），Redis 同样不能用于这些场景。
- **单机零依赖演示**：若环境不允许额外进程/依赖，应保持进程内实现，不要为了替换而替换。
- **Redis 单点且无降级的准生产环境**：在没有哨兵/集群、也没有降级开关的情况下把它当生产缓存，风险高于收益。

---

## 3. 具体实施方案

总体思路：**后端可切换 + 签名不变 + 自动降级**。新增一个配置开关（如 `CACHE_BACKEND=local|redis`，默认 `local`），`cache.py` 内部按开关选择实现；对外五个函数签名与行为保持不变，业务调用点零改动。切换只需改配置重启，天然可回退。

### 3.1 步骤一：本地 Redis 部署与连接配置

> 不依赖特定工具。提供三类等价做法，任选其一。

| 方式 | 操作要点（工具无关描述） | 适用 |
|---|---|---|
| A. 包管理器安装 | 用系统包管理器安装 redis-server，前台或后台启动，监听 `127.0.0.1:6379` | 有管理员权限的 Linux/WSL |
| B. 容器方式 | 拉取 redis 官方镜像，映射 6379 端口启动容器 | 有容器运行时 |
| C. Windows 原生/便携版 | 使用 Windows 版 Redis 或兼容实现，解压后运行服务端 exe | 纯 Windows 本地开发 |
| D. 占位策略（不装服务端） | 用内存字典模拟一个"假 Redis"类，实现相同五个方法，仅用于验证切换逻辑与接口契约；不验证网络行为 | 无法安装服务端时，**不通过验收项 V3/V6** |

**连通性自检（工具无关）**：用任意 TCP 客户端连 `127.0.0.1:6379`，发送 `PING\r\n`，收到 `+PONG\r\n` 即通。也可用 `redis-cli ping`（若可用）。

**连接配置**（`backend/app/core/config.py`，在 `:62-65` 的 Redis 段扩充）：

```python
# ===== 缓存（Redis）=====
CACHE_BACKEND: str = "local"          # local | redis，默认 local 保证零风险
REDIS_HOST: str = "localhost"
REDIS_PORT: int = 6379
REDIS_DB: int = 0
REDIS_PASSWORD: str = ""
REDIS_SOCKET_TIMEOUT: float = 1.0    # 秒，防止网络故障拖垮请求
REDIS_CONNECT_TIMEOUT: float = 1.0
CACHE_KEY_PREFIX: str = "talent:cache:v1:"
```

说明：`config.py:107` 已配置从 `.env` 读取，因此本地切换只需在 `.env` 写 `CACHE_BACKEND=redis`，无需改代码。

### 3.2 步骤二：依赖安装（含无工具替代）

- `backend/requirements.txt` 增加一行：`redis>=4.5,<6`（Python 3.10 兼容）。
- **替代方案**：若不能装第三方库，可用标准库 `socket` 按 RESP 协议手写最小客户端，只实现 `GET/SETEX/DEL/SCAN/PING/EXISTS` 六个命令即可覆盖本缓存的全部需求。该写法约 80–120 行，属于占位实现，性能与连接管理不如成熟客户端，仅作无法安装依赖时的兜底。

### 3.3 步骤三：`cache.py` 改造（核心，签名不变）

改造原则：**五个函数保持原签名与语义**，内部委托给当前后端。要点如下（伪代码/结构示意，非直接可粘贴的完整实现）：

```python
# cache.py 改造后的结构示意
import json, threading, time
from app.core import config

# --- 1) 保留原进程内实现（改名内部函数，不删除）---
_local_store = {}
_local_lock = threading.Lock()
# _local_get / _local_set / _local_delete_prefix / _local_clear / _local_stats
# 逻辑与现有 cache.py:22-57 完全一致，原样搬入

# --- 2) Redis 客户端：懒加载 + 连接失败降级 ---
_client = None
_client_tried = False
def _redis_client():
    global _client, _client_tried
    if _client_tried:
        return _client
    _client_tried = True
    try:
        import redis
        _client = redis.Redis(
            host=config.settings.REDIS_HOST,
            port=config.settings.REDIS_PORT,
            db=config.settings.REDIS_DB,
            password=config.settings.REDIS_PASSWORD or None,
            socket_timeout=config.settings.REDIS_SOCKET_TIMEOUT,
            connect_timeout=config.settings.REDIS_CONNECT_TIMEOUT,
            decode_responses=False,   # 取回 bytes， ourselves json.loads
        )
        _client.ping()
    except Exception:
        _client = None                # 关键：失败后置 None，走降级
    return _client

def _use_redis():
    return config.settings.CACHE_BACKEND.lower() == "redis" and _redis_client() is not None
```

五个对外函数的关键行为：

| 函数 | Redis 分支 | 降级分支 | 必须保持的语义 |
|---|---|---|---|
| `get(key)` | `GET prefix+key` → bytes → `json.loads`；不存在返回 None | 调 `_local_get` | 未命中返回 None（`workbench_service.py:226` 依赖 `is not None` 判断） |
| `set(key, value, ttl)` | `SETEX prefix+key ttl json_str` | 调 `_local_set` | value 原样存，TTL 单位秒 |
| `delete_prefix(prefix)` | `SCAN` 迭代匹配 `prefix+key*`，批量 `DEL`，返回删除数 | 调 `_local_delete_prefix` | 返回删除条数（原 `cache.py:39-45`） |
| `clear()` | `SCAN` 全前缀删除（**禁止 `FLUSHDB`**，避免误删其他系统数据） | 调 `_local_clear` | 清空本缓存命名空间 |
| `stats()` | 用 `SCAN` 统计 key 数 + `TTL` 采样估算 alive | 调 `_local_stats` | 返回 `{"keys":..., "alive":...}` 结构不变 |

关键实现约束：
1. **前缀失效用 SCAN，不用 KEYS**：`for key in client.scan_iter(match=f"{prefix}*", count=500)`。
2. **网络异常兜底**：Redis 分支内所有调用包 `try/except`，异常时 `get` 返回 None（触发回源）、`set` 静默跳过、`delete_prefix/clear` 返回 0、`stats` 用本地统计。绝不让异常冒泡到 `workbench_service.py`。
3. **客户端懒加载**：不在模块导入时连接，避免 Redis 未启动时服务无法导入（对齐现有"可选依赖缺失不阻塞启动"的风格，见 `requirements.txt:14-20`）。

### 3.4 步骤四：序列化与键命名规范

**序列化**：
- 写入：`json.dumps(value, ensure_ascii=False, default=str)`。`default=str` 处理【假设 A3】不成立的兜底（datetime 会变成字符串，业务侧仅展示不参与计算，可接受）。
- 读取：`json.loads(raw)`；解析失败视为未命中（返回 None）并记录日志，走回源。

**键命名**（统一前缀，便于隔离与批量清理）：

```
talent:cache:v1:home:{user_id}:{card_key}
```

- `talent`：项目名；`cache`：命名空间；`v1`：结构版本号，若 value 结构变更升 `v2` 即可整体废弃旧键。
- 业务键沿用现有 `home:{user_id}:{key}`（`workbench_service.py:223`），保证 `delete_prefix("home:10086:")` 这类调用语义不变。
- 实现上：`set/get` 内部拼 `CACHE_KEY_PREFIX + key`；`delete_prefix` 内部拼 `CACHE_KEY_PREFIX + prefix + "*"` 再 SCAN。业务调用方完全不感知前缀。

### 3.5 步骤五：过期与淘汰策略

| 策略 | 配置 | 理由 |
|---|---|---|
| 默认 TTL | 300 秒，与 `CARD_TTL`（`workbench_service.py:32`）一致 | 保持行为一致，不改变用户对"5 分钟旧值"的预期 |
| 写入方式 | `SETEX`（原子设值+过期） | 避免先 SET 后 EXPIRE 两步之间崩溃导致永不过期 |
| 内存上限 | 本地验证可不设；若怕膨胀，配 `maxmemory 64mb` | 缓存是派生数据，内存不足时淘汰无业务影响 |
| 淘汰策略 | `maxmemory-policy allkeys-lru` | key 都带 TTL，LRU 淘汰最久未用的卡片缓存最安全 |
| 持久化 | 本地验证建议关闭（ `--save "" --appendonly no` ） | 缓存可重建，持久化反而可能读回陈旧数据 |
| 批量失效 | 权限/组织/人员变更后调 `delete_prefix("home:{user_id}:")` | 与 `cache.py:40` 注释的既有设计一致 |

### 3.6 步骤六：异常降级策略（最重要）

按"**缓存永远不能成为故障源**"设计，三层兜底：

1. **连接层**：客户端 ping 失败 → `_client=None` → 全部操作走进程内实现（等价于现有行为）。
2. **命令层**：Redis 操作抛异常 → 捕获；`get` 返回 None（回源查库）、`set` 忽略、`delete_prefix` 返回 0。前端看到的只是"这次没命中"，不会 500。
3. **数据层**：`workbench_service.py:235-241` 已有单卡 try/except 降级，缓存层再叠加一层，两者互不干扰。

降级优先级：**Redis 不可用 → 进程内实现 → 进程内也异常 → 回源查库**。任何一层失败都不阻断首页渲染。

### 3.7 步骤七：切换操作步骤（按顺序执行）

1. 安装并启动本地 Redis，按 §3.1 自检 PING 通。
2. `requirements.txt` 加 redis 依赖并安装；确认 `import redis` 成功。
3. `config.py` 按 §3.1 补齐配置项；`.env` 先保持 `CACHE_BACKEND=local`，确认服务照常启动（验证未破坏现状）。
4. 改造 `cache.py`（§3.3–3.6），保留原进程内实现作为降级分支。
5. `.env` 改为 `CACHE_BACKEND=redis`，重启后端（服务启动时连接，无需业务逻辑改动）。
6. 执行 §4 全部验收项；任一项不达标按 §5 回退。

---

## 4. 验证与验收标准

> 所有验证均不依赖特定工具：HTTP 用任意 HTTP 客户端（curl / Python urllib 均可）；Redis 命令用 redis-cli 或 TCP 客户端；浏览器非必需。

### 4.1 验收项与通过标准

| 编号 | 验证项 | 操作方法 | 通过标准 |
|---|---|---|---|
| V1 | 功能一致性 | 分别用 `CACHE_BACKEND=local` 和 `redis` 调 `GET /api/v1/workbench/home?card=headcount`（带登录 token），比对响应 | 除 `cached`、`generatedAt` 外，业务字段完全一致 |
| V2 | 命中语义 | 首次请求记 `cached=false`；立刻第二次请求 | 第二次 `cached=true`，且业务数据一致 |
| V3 | 跨进程共享（核心收益） | 服务端请求一次写缓存后，另起 Python 进程直接连 Redis 执行 `EXISTS talent:cache:v1:home:<uid>:headcount` | 返回 1（`local` 模式下该命令查不到，形成对照） |
| V4 | 前缀失效 | 写缓存后调用 `delete_prefix("home:<uid>:")`，再请求同一卡片 | 返回 `cached=false`，Redis 中对应 key 已删除 |
| V5 | TTL 生效 | 写入后 `TTL talent:cache:v1:home:<uid>:headcount` | 返回 1–300 之间，不超过 300 |
| V6 | 故障降级（必测） | 停掉 Redis 进程，请求首页卡片接口 | 接口仍 200，走进程内实现或回源；无 500、无异常堆栈 |
| V7 | 启动兼容性 | 卸载 redis 依赖（或设错误端口）后启动服务 | 服务正常启动，缓存自动退化为进程内，`cache.stats()` 可调用 |
| V8 | 禁止用途未被污染 | 触发待办处理后刷新首页 | 未读数/待办立即变化，无"处理了还显示"（沿用 `cache.py:9-10` 设计） |
| V9 | 无回归 | 运行 `pytest tests/unit -q` 与 `npm run build` | 与替换前结果一致（当前基线 38 passed，构建通过） |
| V10 | 性能对比（可选） | 各模式并发请求同一卡片 50 次，统计耗时 | Redis 模式平均耗时不高于 local 模式 2 倍（本地回环预期 <1ms/次） |

### 4.2 验收判定

- **必须通过**：V1、V2、V4、V5、V6、V7、V8、V9
- **收益确认**：V3（确认解决跨进程痛点）
- **可选参考**：V10（性能；单实例下 Redis 略慢属正常，不作为否决项）

全部"必须通过"项满足，才可认为替换完成；任一失败按 §5 处理。

---

## 5. 回滚与风险控制

### 5.1 回滚条件（满足任一即回滚）

1. V1/V2/V4/V5/V6/V7/V8/V9 任一项不通过，且短时间内无法定位修复。
2. 首页卡片接口出现 5xx 或明显变慢（V10 超阈值）且确认由 Redis 引起。
3. 出现数据串户（A 用户看到 B 用户缓存）——立即回滚并检查键命名。
4. Redis 进程不稳定，频繁触发降级，导致缓存几乎不命中。

### 5.2 回滚步骤（无需改代码）

1. 将 `.env` 中 `CACHE_BACKEND` 改回 `local`（或删除该行，默认值即 `local`）。
2. 重启后端服务，使配置生效。
3. 验证：调首页卡片接口，`cached` 行为恢复；`cache.stats()` 返回进程内计数。
4. 可选：停止 Redis 进程、从 `requirements.txt` 移除 redis 依赖（如需彻底清理）。
5. 数据无需迁移：缓存是派生数据，Redis 里的 key 可直接丢弃或设置较短 TTL 自然过期。

### 5.3 风险控制清单

| 风险点 | 控制措施 | 责任阶段 |
|---|---|---|
| 改坏现有缓存行为 | 默认 `CACHE_BACKEND=local`，改动先在 local 模式验证无回归（步骤 3） | 实施前 |
| Redis 未启动导致服务起不来 | 客户端懒加载 + ping 失败降级，禁止模块顶层连接 | 编码时 |
| 网络抖动拖慢首页 | 设 `socket_timeout/connect_timeout=1.0s`，异常立即回源 | 编码时 |
| 键污染 / 串户 | 统一前缀 + 用户 ID 入键；V3/V8 专项验证 | 编码 + 验收 |
| `KEYS` 阻塞 Redis | 强制用 `SCAN`；代码评审检查 | 编码时 |
| 误删其他系统数据 | `clear()` 只删本前缀，禁止 `FLUSHDB` | 编码时 |
| 无法一键回退 | 后端开关 + 配置驱动，回退只改 `.env` 重启 | 全程 |
| 假设不成立（值不可序列化） | `default=str` 兜底 + 解析失败当未命中 | 编码时 |
| 无 Redis 环境 | §3.2 占位策略，仅验证切换逻辑，不宣称验收通过 | 实施前 |

### 5.4 建议的执行节奏

1. **第一次提交**：只加配置开关 + 保留原实现（local 模式），验证 V9 无回归。
2. **第二次提交**：加入 Redis 后端实现与降级（默认仍 local），在 local 模式验证 V1 一致性。
3. **第三次切换**：仅改 `.env` 为 redis（不提交敏感配置），执行 V1–V10，通过后保持。
4. 三次拆分保证任何一步出问题都能单独回退，不会一次性引入大范围变更。

---

## 附：与"零改动业务功能"红线的关系

本方案全程遵守项目长期约束：
- **不改 API 契约、路由、数据逻辑**：`workbench_service.py` 及所有 routers 零改动（依据：`cache.py:7` 设计的替换契约）。
- **只替换实现层**：`cache.py` 五个函数签名不变，调用方无感。
- **默认行为不变**：`CACHE_BACKEND` 默认 `local`，不改配置就等于现状。
- **所有变更可验证、可回退**：§4 给出 10 项验收，§5 给出配置级回滚。
