"""LangGraph execution kernel for M7 orchestration.

The graph only owns execution/state routing. Business nodes, permissions, database
records, retry policy and the outer scheduler remain in ``orch_service`` and
``orch_scheduler``. ``orch_task`` / ``orch_node`` are the durable checkpoint:
every invocation rebuilds graph state from successful node records, so a process
restart does not lose completed work.
"""
from __future__ import annotations

import time
from datetime import datetime
from typing import Any, Optional, TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from app.models.orch_node import OrchNode
from app.models.orch_task import OrchTask


class OrchGraphState(TypedDict, total=False):
    outputs: dict[str, Any]
    error: Optional[dict[str, Any]]
    failed_node: Optional[str]
    resumed_from: Optional[str]


# Runtime checkpoint for LangGraph introspection. Durable resume is based on
# orch_node, not this process-local saver (see module docstring).
_CHECKPOINTER = MemorySaver()


def _route(state: OrchGraphState, next_node: str) -> str:
    return END if state.get("error") else next_node


def build_orch_graph(service, task: OrchTask, ctx, timeout: int,
                     deadline: float, from_node: Optional[str]):
    """Build one deterministic graph for the task type.

    Node functions deliberately delegate to the existing OrchService handlers.
    This keeps matching/rating/permission semantics unchanged while LangGraph
    owns sequencing, conditional failure routing and runtime checkpoints.
    """
    # Local import avoids a module cycle: OrchService calls this builder lazily.
    from app.services.orch_service import NODE_DEFS, _jsonable

    graph = StateGraph(OrchGraphState)
    node_defs = NODE_DEFS[task.type]

    for index, (node_key, _node_name, seq) in enumerate(node_defs):
        next_node = node_defs[index + 1][0] if index + 1 < len(node_defs) else END

        def make_node(key: str, node_seq: int):
            def run_node(state: OrchGraphState) -> dict:
                outputs = dict(state.get("outputs") or {})
                rec = (
                    service.db.query(OrchNode)
                    .filter(OrchNode.task_id == task.id, OrchNode.node_key == key)
                    .first()
                )

                # Durable checkpoint: reuse a previously successful node output.
                if rec and rec.status == "success" and rec.output_summary:
                    outputs[key] = rec.output_summary
                    return {"outputs": outputs}

                if time.time() > deadline:
                    message = f"任务超时（>{timeout}s）"
                    if rec is None:
                        rec = OrchNode(task_id=task.id, node_key=key, seq=node_seq,
                                       status="pending")
                        service.db.add(rec)
                    rec.status = "failed"
                    rec.error_msg = message[:512]
                    rec.finished_at = datetime.now()
                    service.db.commit()
                    service._mark_failed(task, key, message, None)
                    return {
                        "outputs": outputs,
                        "error": {"message": message, "retryable": True, "cost_ms": None},
                        "failed_node": key,
                    }

                if rec is None:
                    rec = OrchNode(task_id=task.id, node_key=key, seq=node_seq,
                                   status="pending")
                    service.db.add(rec)
                    service.db.commit()
                    service.db.refresh(rec)

                rec.status = "running"
                rec.started_at = datetime.now()
                service.db.commit()
                node_started = time.time()
                try:
                    summary = _jsonable(service._run_node(key, task, ctx, outputs))
                    rec.status = "success"
                    rec.output_summary = summary
                    rec.error_msg = None
                    rec.finished_at = datetime.now()
                    rec.cost_ms = int((time.time() - node_started) * 1000)
                    service.db.commit()
                    outputs[key] = summary
                    patch = {"outputs": outputs}
                    if from_node == key:
                        patch["resumed_from"] = key
                    return patch
                except Exception as exc:
                    from app.services.orch_service import DataInsufficient

                    retryable = not isinstance(exc, DataInsufficient)
                    cost_ms = int((time.time() - node_started) * 1000)
                    message = exc.message if isinstance(exc, DataInsufficient) else f"{type(exc).__name__}: {exc}"
                    rec.status = "failed"
                    rec.error_msg = (
                        f"DATA_INSUFFICIENT: {message}" if not retryable else message
                    )[:512]
                    rec.finished_at = datetime.now()
                    rec.cost_ms = cost_ms
                    service.db.commit()
                    service._mark_failed(task, key, message, cost_ms, retryable=retryable)
                    return {
                        "outputs": outputs,
                        "error": {"message": message, "retryable": retryable, "cost_ms": cost_ms},
                        "failed_node": key,
                    }

            return run_node

        graph.add_node(node_key, make_node(node_key, seq))
        if index == 0:
            graph.add_edge(START, node_key)
        graph.add_conditional_edges(
            node_key,
            lambda state, next_key=next_node: _route(state, next_key),
            {next_node: next_node},
        )

    return graph.compile(checkpointer=_CHECKPOINTER)


def initial_graph_state(service, task: OrchTask) -> OrchGraphState:
    """Rebuild state from durable node records before invoking the graph."""
    records = (
        service.db.query(OrchNode)
        .filter(OrchNode.task_id == task.id, OrchNode.status == "success")
        .all()
    )
    return {
        "outputs": {r.node_key: r.output_summary for r in records if r.output_summary},
        "error": None,
        "failed_node": None,
        "resumed_from": None,
    }
