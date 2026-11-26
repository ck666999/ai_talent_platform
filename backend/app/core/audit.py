"""
集中操作审计。

背景：M1.5 要求「全量操作日志」，但此前全项目只有 M8 待办就地操作一处写了
sys_operation_log，登录、改权限、导出、档案变更等关键动作都不留痕——出了
数据事故无法回溯是谁做的。

设计取舍：
1. 只记写操作（POST/PUT/PATCH/DELETE），GET 不记。读操作量大且价值低，
   全记会把日志表刷爆，反而找不到关键动作。
2. 独立 session 落库，不复用请求事务。请求失败回滚时审计记录必须保留，
   否则「失败的越权尝试」恰恰是查不到的那条。
3. 任何异常都吞掉。审计不能反过来让业务 500。
4. 不记录请求体。登录密码、档案手机号等敏感内容不能进日志表。
"""
from __future__ import annotations

import logging
import time
import uuid
from typing import Optional

from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.security import decode_token
from app.db.session import SessionLocal
from app.models.sys_operation_log import SysOperationLog
from app.models.sys_user import SysUser

logger = logging.getLogger(__name__)

# 员工 token 的 sub 是用户名（见 security.create_access_token），不是 id。
# 每条日志都查一次库太浪费，这里做 60 秒的 username -> id 缓存。
_UID_CACHE: dict[str, tuple[int, float]] = {}
_UID_TTL = 60.0


def _resolve_user_id(sub) -> Optional[int]:
    """把 token 的 sub 解析成 sys_user.id；解析不出来返回 None。"""
    if sub is None or sub == "":
        return None
    s = str(sub)
    if s.isdigit():
        return int(s)
    now = time.time()
    hit = _UID_CACHE.get(s)
    if hit and now - hit[1] < _UID_TTL:
        return hit[0]
    db = SessionLocal()
    try:
        uid = db.query(SysUser.id).filter(SysUser.username == s).scalar()
    except Exception as exc:  # noqa: BLE001
        logger.warning("审计解析 user_id 失败(%s): %s", s, exc)
        uid = None
    finally:
        db.close()
    if uid:
        _UID_CACHE[s] = (int(uid), now)
    return int(uid) if uid else None

# 路径前缀 → 模块号。按最长前缀匹配，避免 /talent/tags 被归到别的模块。
MODULE_RULES = [
    ("/api/v1/talent", "m2"),
    ("/api/v1/tags", "m2"),
    ("/api/v1/files", "m2"),
    ("/api/v1/h5", "m2"),
    ("/api/v1/positions", "m6"),
    ("/api/v1/match", "m6"),
    ("/api/v1/exam", "m5"),
    ("/api/v1/workbench", "m8"),
    ("/api/v1/todos", "m8"),
    ("/api/v1/notifications", "m8"),
    ("/api/v1/kb", "m3"),
    ("/api/v1/bi", "m4"),
    ("/api/v1/orchestrate", "m7"),
    ("/api/v1/users", "m1"),
    ("/api/v1/roles", "m1"),
    ("/api/v1/depts", "m1"),
    ("/api/v1/logs", "m1"),
    ("/api/v1/export", "m1"),
    ("/api/v1/auth", "m1"),
]

# 这些路径不审计：健康检查、文档、日志自身的读取、token 轮换（噪音大且无审计价值）
# /auth/login 由路由显式记录（登录时还没有 token，中间件拿不到 user_id，记不全）
SKIP_PREFIXES = (
    "/health",
    "/docs",
    "/redoc",
    "/openapi.json",
    "/api/v1/auth/refresh",
    "/api/v1/auth/login",
)


# 匹配具体动作的路径片段，优先级高于按 method 推断
ACTION_RULES = [
    ("/export", "export"),
    ("/import", "create"),
    ("/merge", "update"),
    ("/confirm", "update"),
    ("/compute", "query"),
    ("/login", "login"),
    ("/logout", "login"),
]

MUTATING = {"POST", "PUT", "PATCH", "DELETE"}

# 读操作白名单：RTM R-004 的「五类出口」（列表/详情/导出/问数/问答）里，
# 读取即属于敏感出口的路径才记读日志，其余 GET（工作台轮询、字典接口等）
# 不记——全量记 GET 会把日志表刷爆，且其中绝大多数毫无审计价值。
READ_AUDIT_PREFIXES = (
    "/api/v1/talent",   # 档案列表/详情/检索/问答/变更历史
    "/api/v1/bi",       # 问数与月报（经营数据出口）
    "/api/v1/export",   # 导出凭证与下载
    "/api/v1/logs",     # 日志查询本身（R-005：日志导出自记录）
)


def _module_of(path: str) -> str:
    for prefix, module in MODULE_RULES:
        if path.startswith(prefix):
            return module
    return "m1"


def _action_of(method: str, path: str) -> str:
    for frag, action in ACTION_RULES:
        if frag in path:
            return action
    if method == "GET":
        # 详情类读取用 read（语义区别于列表的 query）：形如 /xxx/123 的 GET
        parts = [p for p in path.split("/") if p]
        if len(parts) > 3 and parts[3].isdigit():
            return "read"
        return "query"
    if method in ("PUT", "PATCH"):
        return "update"
    if method == "DELETE":
        return "delete"
    if method == "POST":
        return "create"
    return "query"


def _result_of(status_code: int) -> str:
    if 200 <= status_code < 300:
        return "success"
    if status_code in (401, 403):
        return "denied"
    return "error"


def _target_of(path: str) -> tuple[Optional[str], Optional[int]]:
    """从 /api/v1/talent/12/merge 里取出 ('talent', 12)。"""
    parts = [p for p in path.split("/") if p]
    # 去掉 api/v1 前缀
    if parts[:2] == ["api", "v1"]:
        parts = parts[2:]
    if not parts:
        return None, None
    target_type = parts[0]
    target_id = None
    if len(parts) > 1 and parts[1].isdigit():
        target_id = int(parts[1])
    return target_type, target_id


def write_audit(
    *,
    action: str,
    module: str,
    result: str = "success",
    user_id: Optional[int] = None,
    user_role: Optional[str] = None,
    target_type: Optional[str] = None,
    target_id: Optional[int] = None,
    after_val: Optional[dict] = None,
    ip: Optional[str] = None,
    ua: Optional[str] = None,
    trace_id: Optional[str] = None,
) -> None:
    """写一条审计日志。失败只记 warning，不影响调用方。"""
    db = SessionLocal()
    try:
        db.add(SysOperationLog(
            tenant_id=1,
            user_id=user_id,
            user_role=(user_role or None) and user_role[:32],
            action=action,
            module=module,
            target_type=(target_type or None) and target_type[:32],
            target_id=target_id,
            after_val=after_val,
            result=result,
            ip=(ip or None) and ip[:45],
            ua=(ua or None) and ua[:256],
            # 绝大多数请求不携带 X-Trace-Id，兜底生成本地追踪号，避免日志追踪号列恒为空
            trace_id=((trace_id or None) or uuid.uuid4().hex[:16])[:64],
        ))
        db.commit()
    except Exception as exc:  # noqa: BLE001 - 审计绝不能让业务失败
        db.rollback()
        logger.warning("审计日志写入失败: %s", exc)
    finally:
        db.close()


class AuditMiddleware(BaseHTTPMiddleware):
    """对写请求统一留痕。读请求只在显式调用 write_audit 时记录。"""

    async def dispatch(self, request, call_next):
        response = await call_next(request)
        try:
            path = request.url.path
            method = request.method
            is_mutating = method in MUTATING and not path.startswith(SKIP_PREFIXES)
            is_read_audit = (
                method == "GET"
                and path.startswith(READ_AUDIT_PREFIXES)
                and not path.startswith(SKIP_PREFIXES)
            )
            if is_mutating or is_read_audit:
                payload = decode_token(self._bearer(request)) or {}
                sub = payload.get("sub")
                scope = payload.get("scope") or "staff"
                target_type, target_id = _target_of(path)
                if scope == "candidate":
                    # 候选人 token 的 sub 是 profile_id，不是 sys_user.id。
                    # 直接当 user_id 记会把候选人操作算到某位员工头上（串号），
                    # 这里置空并在 target 上标明主体是候选人档案。
                    user_id = None
                    target_type = "h5_candidate"
                    target_id = int(sub) if sub and str(sub).isdigit() else target_id
                else:
                    user_id = _resolve_user_id(sub)
                await run_in_threadpool(
                    write_audit,
                    action=_action_of(method, path),
                    module=_module_of(path),
                    result=_result_of(response.status_code),
                    user_id=user_id,
                    target_type=target_type,
                    target_id=target_id,
                    ip=request.client.host if request.client else None,
                    ua=request.headers.get("user-agent"),
                    trace_id=response.headers.get("X-Trace-Id"),
                )
        except Exception as exc:  # noqa: BLE001
            logger.warning("审计中间件跳过: %s", exc)
        return response

    @staticmethod
    def _bearer(request) -> str:
        auth = request.headers.get("authorization") or ""
        return auth[7:] if auth.lower().startswith("bearer ") else ""
