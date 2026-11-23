"""
进程内 TTL 缓存 - 首页数据卡片用（M8.5 卡片级隔离：数据卡片缓存 5 分钟）

为什么不用 Redis：
    本期单实例部署，Redis 会引入「缓存不可用要降级」的额外分支；
    而这张缓存的价值只在「5 分钟内少查几次库」，进程内足够。
    接口形态按 key/ttl 设计，后续换 Redis 只改本文件。

禁止用途（M8.5 + 详细设计 §七）：
    待办、通知未读数、任务状态**不得**走这里——缓存会导致「处理了还显示」。
"""
import threading
import time
from typing import Any, Optional

_store: dict[str, tuple[float, Any]] = {}
_lock = threading.Lock()

DEFAULT_TTL = 300  # 5 分钟


def get(key: str) -> Optional[Any]:
    with _lock:
        item = _store.get(key)
        if not item:
            return None
        expire_at, value = item
        if expire_at < time.time():
            _store.pop(key, None)
            return None
        return value


def set(key: str, value: Any, ttl: int = DEFAULT_TTL) -> None:
    with _lock:
        _store[key] = (time.time() + ttl, value)


def delete_prefix(prefix: str) -> int:
    """权限/组织变更后按前缀失效，例如 delete_prefix("home:10086:")"""
    with _lock:
        keys = [k for k in _store if k.startswith(prefix)]
        for k in keys:
            _store.pop(k, None)
        return len(keys)


def clear() -> None:
    with _lock:
        _store.clear()


def stats() -> dict:
    with _lock:
        now = time.time()
        alive = sum(1 for exp, _ in _store.values() if exp >= now)
    return {"keys": len(_store), "alive": alive}
