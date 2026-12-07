"""LangGraph 受控规划—执行—观察循环，所有工具只读，失败安全终止。"""
import json
import time
from typing import TypedDict
from langgraph.graph import StateGraph, START, END
from app.agent import tools as _tools  # noqa: F401 确保白名单工具完成注册
from app.agent.planner import Planner
from app.agent.tool_registry import get_tool
from app.core.config import settings
from app.models.agent_run import AgentRun
from app.models.agent_step import AgentStep


class AgentState(TypedDict, total=False):
    question: str
    db: object
    ctx: object
    run_id: int
    current_plan: dict
    observation: str
    observations: list
    step_count: int
    replans: int
    answer: str
    error: str
    memory_context: str


def _record(db, run_id, seq, kind, **kwargs):
    db.add(AgentStep(run_id=run_id, seq=seq, kind=kind, **kwargs))
    db.flush()


def plan_node(state: AgentState):
    seq = state["step_count"] + 1
    try:
        plan = Planner().plan(state["question"], state.get("observation", ""), state.get("memory_context", ""))
        _record(state["db"], state["run_id"], seq, "plan", status="ok", observation=json.dumps(plan, ensure_ascii=False))
        return {**state, "current_plan": plan, "step_count": seq,
                "replans": state.get("replans", 0) + (1 if state.get("observation") else 0)}
    except Exception as exc:
        _record(state["db"], state["run_id"], seq, "error", status="failed", observation=str(exc)[:500])
        return {**state, "error": f"规划失败，已安全停止：{exc}", "answer": "无法安全理解该请求，请缩小问题范围或改用对应业务页面。", "step_count": seq}


def execute_node(state: AgentState):
    observations = list(state.get("observations", []))
    seq = state["step_count"]
    for step in state["current_plan"]["steps"]:
        seq += 1
        spec = get_tool(step["tool"])
        started = time.time()
        try:
            if not state["ctx"].has_perm(spec.permission):
                raise PermissionError("无权限调用该工具")
            result = spec.handler(state["db"], state["ctx"], **step["args"])
            text = json.dumps(result, ensure_ascii=False, default=str)
            # 控制单次工具观察大小，防止把无关业务数据塞进模型上下文。
            text = text[:6000]
            observations.append({"tool": spec.name, "status": "ok", "result": result})
            _record(state["db"], state["run_id"], seq, "tool", tool_name=spec.name,
                    args=step["args"], status="ok", observation=text,
                    latency_ms=int((time.time() - started) * 1000))
        except Exception as exc:
            text = f"{spec.name}执行失败：{exc}"
            observations.append({"tool": spec.name, "status": "error", "result": text})
            _record(state["db"], state["run_id"], seq, "tool", tool_name=spec.name,
                    args=step["args"], status="failed", observation=text,
                    latency_ms=int((time.time() - started) * 1000))
        if seq - state["step_count"] + state.get("replans", 0) >= settings.AGENT_MAX_STEPS:
            break
    return {**state, "observations": observations, "observation": json.dumps(observations, ensure_ascii=False, default=str)[:6000], "step_count": seq}


def route(state: AgentState):
    if state.get("error"):
        return "summarize"
    if state["current_plan"].get("done") or not state["current_plan"].get("steps"):
        return "finish"
    return "execute"


def summarize_node(state: AgentState):
    from app.core.llm_client import ChatClient
    client = ChatClient(model=settings.AGENT_MODEL, timeout=settings.AGENT_TOOL_TIMEOUT_SEC)
    result = client.chat([
        {"role": "system", "content": "根据用户问题与工具观察，用简洁中文回答。只能使用观察里的事实，不得编造；没有足够信息就明确说明。"},
        {"role": "user", "content": state["question"] + "\n工具观察：" + state.get("observation", "")}
    ], max_tokens=350, json_mode=False)
    answer = result["content"] if result else "已获取部分工具结果，但模型汇总失败；请查看执行轨迹或缩小问题后重试。"
    _record(state["db"], state["run_id"], state["step_count"] + 1, "summary", status="ok", observation=answer)
    return {**state, "answer": answer}


def run_agent(db, ctx, question: str) -> dict:
    run = AgentRun(user_id=ctx.user_id, question=question[:2000], status="running",
                   model_version="controlled-readonly-v1")
    db.add(run)
    db.flush()
    started = time.time()
    graph = StateGraph(AgentState)
    graph.add_node("plan", plan_node)
    graph.add_node("execute", execute_node)
    graph.add_node("summarize", summarize_node)
    graph.add_node("finish", lambda state: state)
    graph.add_edge(START, "plan")
    graph.add_conditional_edges("plan", route, {"execute": "execute", "summarize": "summarize", "finish": "finish"})
    graph.add_conditional_edges("execute", lambda s: "finish" if s.get("replans", 0) >= settings.AGENT_REPLAN_LIMIT or len(s.get("observations", [])) >= settings.AGENT_MAX_STEPS else "plan", {"plan": "plan", "finish": "finish"})
    graph.add_edge("finish", "summarize")
    graph.add_edge("summarize", END)
    memory_context = ""
    if settings.MEMORY_ENABLED:
        from app.services.memory_service import MemoryService
        memory_context = "\n".join(m.content for m in MemoryService(db).retrieve(ctx.user_id, question, limit=5))
    final = graph.compile().invoke({"question": question, "db": db, "ctx": ctx,
        "run_id": run.id, "step_count": 0, "replans": 0, "observations": [],
        "memory_context": memory_context})
    run.status = "failed" if final.get("error") else "success"
    run.answer = final.get("answer")
    run.error = final.get("error")
    run.plan = {"steps": len(final.get("observations", []))}
    run.latency_ms = int((time.time() - started) * 1000)
    run.finished_at = __import__("datetime").datetime.now()
    db.commit()
    return {"runId": run.id, "status": run.status, "answer": run.answer,
            "error": run.error, "steps": final.get("observations", []),
            "latencyMs": run.latency_ms}
