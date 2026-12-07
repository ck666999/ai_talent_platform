"""受控 Agent 接口：只读规划、执行轨迹查询。"""
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.deps import get_db, require_perm
from app.core.permission_context import load_perm_context
from app.db.session import SessionLocal
from app.models.sys_user import SysUser
from app.models.agent_run import AgentRun
from app.models.agent_step import AgentStep

router = APIRouter(tags=["受控 Agent"])


class AgentRequest(BaseModel):
    question: str = Field(min_length=2, max_length=2000)


@router.get("/agent/status")
def status():
    return {"code": 0, "message": "success", "data": {
        "mode": settings.AGENT_MODE, "enabled": settings.AGENT_MODE == "assist",
        "writeTools": False, "maxSteps": settings.AGENT_MAX_STEPS}}


@router.post("/agent/ask")
def ask(payload: AgentRequest,
        current_user: Annotated[SysUser, Depends(require_perm("agent:use"))],
        db: Annotated[SessionLocal, Depends(get_db)]):
    if settings.AGENT_MODE != "assist":
        raise HTTPException(status_code=403, detail="受控 Agent 未启用，请配置 AGENT_MODE=assist")
    from app.agent.agent_graph import run_agent
    ctx = load_perm_context(db, current_user)
    return {"code": 0, "message": "success", "data": run_agent(db, ctx, payload.question)}


@router.get("/agent/runs/{run_id}")
def detail(run_id: int,
           current_user: Annotated[SysUser, Depends(require_perm("agent:use"))],
           db: Annotated[SessionLocal, Depends(get_db)]):
    run = db.query(AgentRun).filter(AgentRun.id == run_id, AgentRun.user_id == current_user.id).first()
    if run is None:
        raise HTTPException(status_code=404, detail="运行记录不存在")
    steps = db.query(AgentStep).filter(AgentStep.run_id == run_id).order_by(AgentStep.seq).all()
    return {"code": 0, "message": "success", "data": {
        "id": run.id, "question": run.question, "status": run.status, "answer": run.answer,
        "error": run.error, "latencyMs": run.latency_ms,
        "steps": [{"seq": s.seq, "kind": s.kind, "tool": s.tool_name, "args": s.args,
                   "status": s.status, "observation": s.observation} for s in steps]}}
