"""长期记忆治理：仅显式写入、本人隔离、TTL、纠错和删除；小数据量使用词元相似召回。"""
import re
from datetime import datetime, timedelta
from sqlalchemy import or_
from app.core.config import settings
from app.models.agent_memory import AgentMemory
from app.models.agent_memory_source import AgentMemorySource

SENSITIVE = re.compile(r"(密码|验证码|身份证|银行卡|token|secret|护照)", re.I)


class MemoryService:
    def __init__(self, db):
        self.db = db

    def _owner(self, user_id: int) -> int:
        return int(user_id)

    @staticmethod
    def _tokens(text: str) -> set:
        words = set(re.findall(r"[a-z0-9_]+", (text or "").lower()))
        chars = re.findall(r"[\u4e00-\u9fff]", text or "")
        words.update(chars)
        words.update(a + b for a, b in zip(chars, chars[1:]))
        return words

    def create(self, user_id: int, content: str, memory_type: str = "semantic",
               source_id: str | None = None, structured_data: dict | None = None) -> AgentMemory:
        content = (content or "").strip()
        if not content or len(content) > 1000:
            raise ValueError("记忆内容须为 1-1000 字符")
        if SENSITIVE.search(content):
            raise ValueError("禁止保存密码、验证码、证件号等敏感信息")
        if memory_type not in {"episodic", "semantic", "procedural"}:
            raise ValueError("不支持的记忆类型")
        row = AgentMemory(owner_user_id=self._owner(user_id), memory_type=memory_type,
            content=content, source_type="user_explicit", source_id=source_id,
            structured_data=structured_data, confidence=1.0, scope_type="self",
            status="active", version=1,
            expires_at=datetime.now() + timedelta(days=settings.MEMORY_DEFAULT_TTL_DAYS))
        self.db.add(row)
        self.db.flush()
        self.db.add(AgentMemorySource(memory_id=row.id,
            source_type="user_explicit", source_id=source_id or f"manual:{row.id}"))
        self.db.commit()
        self.db.refresh(row)
        return row

    def list(self, user_id: int):
        return self.db.query(AgentMemory).filter(AgentMemory.owner_user_id == self._owner(user_id),
            AgentMemory.status == "active", AgentMemory.expires_at > datetime.now()
        ).order_by(AgentMemory.updated_at.desc()).limit(100).all()

    def retrieve(self, user_id: int, query: str = "", limit: int = 5):
        rows = self.list(user_id)
        tokens = self._tokens(query)
        if not tokens:
            return rows[:limit]
        scored = []
        for row in rows:
            text_tokens = self._tokens(row.content)
            score = len(tokens & text_tokens) / max(1, len(tokens))
            if score > 0:
                scored.append((score, row))
        scored.sort(key=lambda item: (-item[0], item[1].updated_at))
        return [row for _, row in scored[:limit]]

    def correct(self, user_id: int, memory_id: int, content: str):
        row = self.db.query(AgentMemory).filter(AgentMemory.id == memory_id,
            AgentMemory.owner_user_id == self._owner(user_id), AgentMemory.status == "active").first()
        if row is None:
            raise LookupError("记忆不存在")
        content = (content or "").strip()
        if not content or len(content) > 1000 or SENSITIVE.search(content):
            raise ValueError("纠正内容不合法或包含敏感信息")
        row.content = content
        row.version += 1
        row.source_type = "user_explicit"
        row.updated_at = datetime.now()
        self.db.commit()
        self.db.refresh(row)
        return row

    def delete(self, user_id: int, memory_id: int) -> bool:
        row = self.db.query(AgentMemory).filter(AgentMemory.id == memory_id,
            AgentMemory.owner_user_id == self._owner(user_id)).first()
        if row is None:
            return False
        row.status = "deleted"
        self.db.query(AgentMemorySource).filter(AgentMemorySource.memory_id == row.id).delete()
        self.db.commit()
        return True
