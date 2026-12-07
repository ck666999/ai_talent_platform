"""受控 Agent / 记忆 / 图谱的安全边界单元测试。"""
from datetime import datetime, timedelta
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.agent import tools  # noqa: F401 触发工具注册
from app.agent.tool_registry import REGISTRY, get_tool, validate_args
from app.agent.planner import Planner
from app.core.permission_context import PermContext
from app.models.agent_memory import AgentMemory
from app.models.agent_memory_source import AgentMemorySource
from app.models.kg_entity import KgEntity
from app.models.kg_relation import KgRelation
from app.services.memory_service import MemoryService
from app.services.graph_query_service import GraphQueryService


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    from app.db.base import Base
    Base.metadata.create_all(engine, tables=[AgentMemory.__table__, AgentMemorySource.__table__,
                                             KgEntity.__table__, KgRelation.__table__])
    yield sessionmaker(bind=engine)()
    engine.dispose()


def test_registry_is_readonly_whitelist():
    from app.agent import agent_graph  # noqa: F401 验证运行入口会注册工具
    assert set(REGISTRY) == {"search_talent", "get_profile", "search_position",
        "query_ability", "query_training", "query_knowledge", "query_graph"}
    with pytest.raises(ValueError):
        get_tool("run_sql")
    with pytest.raises(ValueError):
        get_tool("create_orch_task")


def test_tool_argument_validation():
    spec = get_tool("get_profile")
    with pytest.raises(ValueError):
        validate_args(spec, {"profile_id": "1"})
    with pytest.raises(ValueError):
        validate_args(spec, {"profile_id": 1, "sql": "select 1"})
    assert validate_args(spec, {"profile_id": 1}) == {"profile_id": 1}


class FakeClient:
    last_error = None
    def __init__(self, content): self.content = content
    def chat(self, *args, **kwargs): return {"content": self.content}


def test_planner_rejects_unknown_tool_and_write():
    with pytest.raises(ValueError):
        Planner(FakeClient('{"steps":[{"tool":"run_sql","args":{}}]}')).plan("查询")
    with pytest.raises(ValueError):
        Planner(FakeClient('{"steps":[{"tool":"create_orch_task","args":{}}]}')).plan("创建任务")
    with pytest.raises(ValueError):
        Planner(FakeClient('not-json')).plan("查询")


def test_memory_owner_isolation_correction_delete(db):
    svc = MemoryService(db)
    a = svc.create(1, "我偏好按部门查看人才")
    svc.create(2, "另一用户的记忆")
    assert [r.id for r in svc.list(1)] == [a.id]
    assert svc.retrieve(1, "部门")[0].id == a.id
    svc.correct(1, a.id, "我偏好按技能查看人才")
    assert svc.list(1)[0].version == 2
    assert "技能" in svc.list(1)[0].content
    assert svc.delete(1, a.id)
    assert svc.list(1) == []
    with pytest.raises(LookupError):
        svc.correct(2, a.id, "越权")


def test_memory_sensitive_rejected_and_expired_hidden(db):
    svc = MemoryService(db)
    with pytest.raises(ValueError):
        svc.create(1, "密码是123456")
    row = svc.create(1, "临时偏好")
    row.expires_at = datetime.now() - timedelta(days=1)
    db.commit()
    assert svc.list(1) == []


def test_graph_permission_and_paths(db):
    dept1, dept2, skill = KgEntity(entity_type="employee", biz_id=1, name="张三", source_table="talent_profile", source_id=1, dept_id=1), KgEntity(entity_type="employee", biz_id=2, name="李四", source_table="talent_profile", source_id=2, dept_id=2), KgEntity(entity_type="skill", biz_id=3, name="python", source_table="talent_skill", source_id=3)
    db.add_all([dept1, dept2, skill]); db.flush()
    db.add(KgRelation(from_entity_id=dept1.id, relation_type="HAS_SKILL", to_entity_id=skill.id, source_id=1)); db.commit()
    ctx = PermContext(user_id=1, username="u", real_name="u", perms={"graph:read"}, scope_type="dept", dept_id=1)
    result = GraphQueryService(db).search(ctx, "")
    assert {r["name"] for r in result["items"]} == {"python", "张三"}
    person = next(r for r in result["items"] if r["name"] == "张三")
    assert any(p["relation"] == "HAS_SKILL" and p["sourceId"] == 1 for p in person["paths"])
