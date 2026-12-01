"""
幂等键 - 让重复提交返回首次结果，而不是重复产生副作用

背景：前端 axios 对所有 POST/PUT 都发 Idempotency-Key，但后端此前无校验，
网络重试/用户连点会产生重复导入批次、重复合并、重复导出任务。

实现：MySQL 表 sys_idempotency（key 主键），命中直接返回首次响应快照。
TTL 24 小时，过期条目可定期清理。
"""
import json
from datetime import datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.sys_idempotency import SysIdempotency
from typing import Optional

TTL_HOURS = 24


def run_idempotent(db: Session, key: Optional[str], user_id: Optional[int], endpoint: str, fn):
    """执行 fn()，同 key 重复调用直接返回首次结果。

    key 为空时不做幂等（保持原行为），fn 必须自己完成事务提交。
    """
    if not key:
        return fn()

    existing = db.get(SysIdempotency, key)
    if existing:
        try:
            return json.loads(existing.response)
        except (TypeError, ValueError):
            # 快照损坏：按未命中处理，重新执行一次
            pass

    result = fn()

    db.add(SysIdempotency(
        key=key,
        user_id=user_id,
        endpoint=endpoint,
        response=json.dumps(result, ensure_ascii=False, default=str),
        expire_at=datetime.now() + timedelta(hours=TTL_HOURS),
        created_at=datetime.now(),
    ))
    try:
        db.commit()
    except IntegrityError:
        # 并发同 key：另一个请求已写入快照，本次结果等价，直接返回即可
        db.rollback()
    return result
