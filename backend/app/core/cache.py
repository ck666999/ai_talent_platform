"""
缓存后端 - 首页数据卡片用（M8.5 卡片级隔离：数据卡片缓存 5 分钟）

支持两种后端，由 CACHE_BACKEND 配置切换（默认 local）：
    local：进程内 dict + 锁（原实现，零依赖）
    redis：本地/远程 Redis（懒加载 + 失败自动降级到 local）

对外五个函数签名不变：get / set / delete_prefix / clear / stats。
业务调用点（workbench_service.py）无需改动。

设计约束：
    1. 缓存永远不能成为故障源——Redis 连接/命令异常一律降级，不向上抛。
    2. Redis 只在首次使用时连接（懒加载），避免未启动 Redis 时服务导入失败。
    3. 批量失效用 SCAN 而非 KEYS，避免阻塞 Redis。

禁止用途（M8.5 + 详细设计 §七）：
    待办、通知未读数、任务状态**不得**走这里——缓存会导致「处理了还显示」。
"""
import json
import threading
import time
from typing import Any, Optional

from app.core.config import settings

DEFAULT_TTL = 300  # 5 分钟

# ==========================================================
# 后端一：进程内 dict（原实现，原样保留作为降级）
# ==========================================================
_local_store: dict[str, tuple[float, Any]] = {}
_local_lock = threading.Lock()


def _local_get(key: str) -> Optional[Any]:
    with _local_lock:
        item = _local_store.get(key)
        if not item:
            return None
        expire_at, value = item
        if expire_at < time.time():
            _local_store.pop(key, None)
            return None
        return value


def _local_set(key: str, value: Any, ttl: int = DEFAULT_TTL) -> None:
    with _local_lock:
        _local_store[key] = (time.time() + ttl, value)


def _local_delete_prefix(prefix: str) -> int:
    with _local_lock:
        keys = [k for k in _local_store if k.startswith(prefix)]
        for k in keys:
            _local_store.pop(k, None)
        return len(keys)


def _local_clear() -> None:
    with _local_lock:
        _local_store.clear()


def _local_stats() -> dict:
    with _local_lock:
        now = time.time()
        alive = sum(1 for exp, _ in _local_store.values() if exp >= now)
    return {"keys": len(_local_store), "alive": alive}


# ==========================================================
# 后端二：Redis（懒加载 + 连接失败降级）
# ==========================================================
_redis_client = None
_redis_tried = False
_redis_lock = threading.Lock()


def _get_redis_client():
    """懒加载 Redis 客户端；连接失败返回 None 并永久降级（进程内）。"""
    global _redis_client, _redis_tried
    if _redis_tried:
        return _redis_client
    with _redis_lock:
        if _redis_tried:
            return _redis_client
        _redis_tried = True
        try:
            import redis  # 可选依赖，缺失时回退
            client = redis.Redis(
                host=settings.REDIS_HOST,
                port=settings.REDIS_PORT,
                db=settings.REDIS_DB,
                password=settings.REDIS_PASSWORD or None,
                socket_timeout=settings.REDIS_SOCKET_TIMEOUT,
                socket_connect_timeout=settings.REDIS_CONNECT_TIMEOUT,
                decode_responses=False,
            )
            client.ping()
            _redis_client = client
        except Exception:
            # Redis 不可用：静默降级到进程内实现，不阻断服务
            _redis_client = None
    return _redis_client


def _use_redis() -> bool:
    return settings.CACHE_BACKEND.lower() == "redis" and _get_redis_client() is not None


def _full_key(key: str) -> str:
    return f"{settings.CACHE_KEY_PREFIX}{key}"


def _dump(value: Any) -> str:
    # default=str 兜底：datetime 等不可直接序列化对象转字符串
    return json.dumps(value, ensure_ascii=False, default=str)


def _load(raw: bytes) -> Optional[Any]:
    try:
        return json.loads(raw)
    except Exception:
        return None  # 解析失败当作未命中，走回源


# ==========================================================
# 对外接口：签名与语义保持不变，内部按后端分流
# ==========================================================
def get(key: str) -> Optional[Any]:
    if _use_redis():
        try:
            raw = _redis_client.get(_full_key(key))
            return _load(raw) if raw is not None else None
        except Exception:
            return None  # 命令异常当作未命中，走回源
    return _local_get(key)


def set(key: str, value: Any, ttl: int = DEFAULT_TTL) -> None:
    if _use_redis():
        try:
            _redis_client.setex(_full_key(key), max(1, int(ttl)), _dump(value))
            return
        except Exception:
            pass  # 写失败静默忽略，不影响主流程
    _local_set(key, value, ttl)


def delete_prefix(prefix: str) -> int:
    """权限/组织变更后按前缀失效，例如 delete_prefix("home:10086:")。"""
    if _use_redis():
        deleted = 0
        try:
            pattern = f"{settings.CACHE_KEY_PREFIX}{prefix}*"
            pipe = _redis_client.pipeline(transaction=False)
            for k in _redis_client.scan_iter(match=pattern, count=500):
                pipe.delete(k)
                deleted += 1
            if deleted:
                pipe.execute()
            return deleted
        except Exception:
            return 0
    return _local_delete_prefix(prefix)


def clear() -> None:
    if _use_redis():
        delete_prefix("")  # 只清本命名空间，禁止 FLUSHDB
        return
    _local_clear()


def stats() -> dict:
    if _use_redis():
        try:
            count = sum(
                1 for _ in _redis_client.scan_iter(
                    match=f"{settings.CACHE_KEY_PREFIX}*", count=500
                )
            )
            # Redis 中带 TTL 的 key 过期即被清理，扫描到的均为存活 key
            return {"keys": count, "alive": count}
        except Exception:
            return {"keys": 0, "alive": 0}
    return _local_stats()
