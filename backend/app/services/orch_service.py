"""
多智能体编排 - M7，接口契约 3.7（6 个接口）

架构决策（依据 M7.3-附，不是随手换框架）：
    M7.3 把 LangGraph 定为「技术倾向，非技术决议，最终选型留待 S2 概要设计」。
    同一个决议还写着「T1 本质是线性流程，仅一个分支，用 LangGraph 是为状态管理，
    不是为复杂图结构，避免过度设计」。结论：**用自研轻量状态机 + 节点轨迹落库**。
    - 状态持久化：orch_task.status + orch_node 逐节点记录，等价于 LangGraph 的 checkpoint
    - 断点续跑：跳过 status=success 的节点、复用其 output_summary，等价于 resume
    - 可测试可复现：节点路径写死，不依赖模型自由规划（M7.1 的验收前提）
    - 不引入未决策依赖：S2 若最终选 LangGraph，只需把 _execute 换成图执行器，接口不变

三条固定工作流（M7.2）：
    T1 onboarding_package  档案 → 能力基线 → 匹配 → 缺口 → 入职包清单（待确认）
    T2 recommend_package   岗位 → 候选池 → 排序 → 对比摘要（待确认）
    T3 quarterly_review    评级 → 缺口聚合 → 热力图 → HR 待办

四条红线：
    1. **Agent 只写任务与待办，不写业务档案与评分**（M7.4-附）。节点内全部只读业务表；
       唯一的写操作是生成 todo_item / notification。
    2. **权限继承触发人**（M7.4）：每次执行都重新 load_perm_context（按 created_by），
       权限被收回立即生效，不用创建时的快照。
    3. **不得自动下发**（M7.2-附）：T1/T2 跑完落 pending_confirm，必须人工 confirm 才发待办。
    4. **数据不足不重试**（M7.3-附）：抛 DataInsufficient，直接中断并提示补数据，
       重试一万次结果相同。
"""
import json
import time
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

from sqlalchemy import desc, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.permission_context import PermContext, apply_scope, load_perm_context
from app.exceptions import AppException
from app.models.exam_rating import ExamRating
from app.models.gap_record import GapRecord
from app.models.notification import Notification
from app.models.orch_node import OrchNode
from app.models.orch_task import OrchTask
from app.models.position_model import PositionModel
from app.models.sys_dept import SysDept
from app.models.sys_user import SysUser
from app.models.talent_profile import TalentProfile
from app.models.todo_item import TodoItem
from app.services.ability_service import DIM_NAMES, latest_ability, latest_rating
from app.services.match_service import MatchService

# 任务类型
T1 = "onboarding_package"
T2 = "recommend_package"
T3 = "quarterly_review"

TASK_NAMES = {
    T1: "新员工入职包",
    T2: "候选人推荐包",
    T3: "季度能力盘点",
}

# 超时（秒）：M7.3-附 按数据规模差异化
TIMEOUTS = {T1: 120, T2: 120, T3: 900}

# 节点定义：(node_key, 展示名, seq)
NODE_DEFS = {
    T1: [
        ("check_profile", "校验档案完整性", 1),
        ("ability_baseline", "生成能力基线", 2),
        ("match_position", "匹配目标岗位", 3),
        ("gap_summary", "汇总能力缺口", 4),
        ("package_list", "生成入职包清单", 5),
    ],
    T2: [
        ("load_position", "读取岗位要求", 1),
        ("search_candidates", "检索候选池", 2),
        ("rank_candidates", "匹配排序", 3),
        ("compare_summary", "生成对比摘要", 4),
    ],
    T3: [
        ("collect_ratings", "拉取确认评级", 1),
        ("aggregate_gaps", "聚合能力缺口", 2),
        ("heatmap_data", "生成热力图数据", 3),
        ("hr_todo", "生成 HR 待办", 4),
    ],
}


# 续跑可复用的节点白名单：只保留「读的是静态对象、不会因补数据而变」的节点。
# 能力基线 / 匹配 / 缺口 / 聚合都是数据快照，补数据后必须重算——
# 否则会出现「匹配分 90 但能力基线显示暂无测评」这种自相矛盾的结果。
RESUME_KEEP = {
    T1: {"check_profile"},
    T2: {"load_position"},
    T3: set(),
}


class DataInsufficient(Exception):
    """数据不足类失败：不重试，直接中断并提示补数据（M7.3-附）"""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


# 重试间隔（分钟）：第1次重试1分钟、第2次5分钟、第3次15分钟（M7.3-附）
RETRY_INTERVALS = [1, 5, 15]


def _retry_interval(retry_count: int) -> Optional[int]:
    """第 retry_count 次重试的间隔分钟；超出上限返回 None。"""
    if retry_count < len(RETRY_INTERVALS):
        return RETRY_INTERVALS[retry_count]
    return None


class NodeTimeout(Exception):
    pass


def _jsonable(obj):
    if isinstance(obj, dict):
        return {k: _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, (datetime,)):
        return obj.isoformat()
    if hasattr(obj, "isoformat"):
        return obj.isoformat()
    return obj


class OrchService:
    def __init__(self, db: Session):
        self.db = db

    # ============================================================
    # 66 POST /orchestrate/tasks —— 创建并执行
    # ============================================================
    def create_task(self, ctx: PermContext, type_: str, target_id: int,
                    params: Optional[dict] = None) -> dict:
        if type_ not in NODE_DEFS:
            raise AppException(status_code=400, detail=f"type 仅支持 {list(NODE_DEFS)}", code="40000")

        # T3 的 target_id 是「盘点范围」：0 表示全公司。
        # 非管理层只能盘点本部门，且不同部门要能各自跑（否则唯一约束会把别人的任务算成自己的冲突）
        if type_ == T3 and target_id == 0 and ctx.scope_type == "dept" and ctx.dept_id:
            target_id = ctx.dept_id

        # 唯一约束在数据库层：同对象 + 同类型 + 未完成 → 只允许一条（M7.6 异常用例④）
        task = OrchTask(
            tenant_id=1,
            task_no=self._gen_task_no(),
            type=type_,
            target_id=target_id,
            params=params or {},
            status="pending",
            created_by=ctx.user_id,
        )
        self.db.add(task)
        try:
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            raise AppException(
                status_code=409,
                detail="该对象已有执行中的同类任务，请等待完成或取消后再试",
                code="40903",
            )
        self.db.refresh(task)

        # 同步执行（T1/T2 秒级，T3 受规模限制；生产可换 BackgroundTasks，接口不变）
        result = self._execute(task, ctx)
        return {
            "taskId": task.task_no,
            "id": str(task.id),
            "status": result["status"],
            "type": type_,
            "typeName": TASK_NAMES[type_],
            "estimatedSeconds": 30 if type_ != T3 else 300,
            "result": result.get("result"),
            "nodes": result.get("nodes"),
        }

    def _gen_task_no(self) -> str:
        # OT + 年月日 + 4 位序号；用 uuid 后 4 位兜底并发
        return f"OT{datetime.now():%Y%m%d}{uuid.uuid4().hex[:4].upper()}"

    # ============================================================
    # 67 GET /orchestrate/tasks —— 任务列表
    # ============================================================
    def list_tasks(self, ctx: PermContext, page: int = 1, page_size: int = 20,
                   type_: Optional[str] = None, status: Optional[str] = None) -> dict:
        q = self.db.query(OrchTask)
        # 登录用户只看自己创建的；HR 负责人/管理员看全部（M7.5 任务中心）
        if not (ctx.is_admin or ctx.is_hr_lead):
            q = q.filter(OrchTask.created_by == ctx.user_id)
        if type_:
            q = q.filter(OrchTask.type == type_)
        if status:
            q = q.filter(OrchTask.status == status)

        total = q.count()
        rows = (
            q.order_by(desc(OrchTask.created_at))
            .offset((page - 1) * page_size).limit(page_size).all()
        )
        creator_ids = {r.created_by for r in rows if r.created_by}
        creators = {}
        if creator_ids:
            creators = {
                u.id: u.real_name
                for u in self.db.query(SysUser).filter(SysUser.id.in_(creator_ids)).all()
            }

        # GA-1：对象列显示业务名（T1→档案人名 / T2→岗位名 / T3→部门名），
        # 原始 target_id 仍透出，前端做悬浮 chip 保留可追溯性。
        # 返回 key 用 (type, target_id)：岗位 id 与部门 id 撞号，必须按类型分表解析
        def _target_names(rs):
            pids = {r.target_id for r in rs if r.type not in (T2, T3) and r.target_id}
            pos_ids = {r.target_id for r in rs if r.type == T2 and r.target_id}
            dept_ids = {r.target_id for r in rs if r.type == T3 and r.target_id}
            pnames = {}
            if pids:
                pnames = {
                    p.id: p.name
                    for p in self.db.query(TalentProfile)
                    .filter(TalentProfile.id.in_(pids), TalentProfile.deleted_at.is_(None))
                    .all()
                }
            posnames = {}
            if pos_ids:
                posnames = {
                    p.id: p.name
                    for p in self.db.query(PositionModel).filter(PositionModel.id.in_(pos_ids)).all()
                }
            deptnames = {}
            if dept_ids:
                deptnames = {
                    d.id: d.name
                    for d in self.db.query(SysDept).filter(SysDept.id.in_(dept_ids)).all()
                }
            out = {}
            for r in rs:
                if not r.target_id:
                    continue
                if r.type == T2:
                    out[(r.type, r.target_id)] = posnames.get(r.target_id)
                elif r.type == T3:
                    out[(r.type, r.target_id)] = deptnames.get(r.target_id)
                else:
                    out[(r.type, r.target_id)] = pnames.get(r.target_id)
            return out

        tnames = _target_names(rows)

        return {
            "list": [
                {
                    "id": str(r.id),
                    "taskNo": r.task_no,
                    "type": r.type,
                    "typeName": TASK_NAMES.get(r.type, r.type),
                    "targetId": str(r.target_id),
                    "targetName": tnames.get((r.type, r.target_id)) if r.target_id else None,
                    "status": r.status,
                    "failedNode": r.failed_node,
                    "createdBy": creators.get(r.created_by, str(r.created_by)),
                    "createdAt": r.created_at.isoformat() + "+08:00" if r.created_at else None,
                    "finishedAt": r.finished_at.isoformat() + "+08:00" if r.finished_at else None,
                    "costMs": r.cost_ms,
                }
                for r in rows
            ],
            "total": total,
            "page": page,
            "pageSize": page_size,
        }

    # ============================================================
    # 68 GET /orchestrate/tasks/{id} —— 详情（含节点轨迹）
    # ============================================================
    def _target_name_of(self, task: OrchTask) -> Optional[str]:
        """单任务对象业务名（T1→档案 / T2→岗位 / T3→部门），与列表口径一致"""
        if not task.target_id:
            return None
        if task.type == T2:
            p = self.db.query(PositionModel).filter(PositionModel.id == task.target_id).first()
            return p.name if p else None
        if task.type == T3:
            d = self.db.query(SysDept).filter(SysDept.id == task.target_id).first()
            return d.name if d else None
        p = (
            self.db.query(TalentProfile)
            .filter(TalentProfile.id == task.target_id, TalentProfile.deleted_at.is_(None))
            .first()
        )
        return p.name if p else None

    def get_task(self, ctx: PermContext, task_id: int) -> dict:
        task = self._load_task(ctx, task_id)
        nodes = (
            self.db.query(OrchNode)
            .filter(OrchNode.task_id == task.id)
            .order_by(OrchNode.seq)
            .all()
        )
        return {
            "id": str(task.id),
            "taskNo": task.task_no,
            "type": task.type,
            "typeName": TASK_NAMES.get(task.type, task.type),
            "targetId": str(task.target_id),
            "targetName": self._target_name_of(task),
            "status": task.status,
            "failedNode": task.failed_node,
            "params": task.params or {},
            # M7.4-附：T3 报表按查看人权限动态过滤，不做「一份报表发所有人」。
            # 落库的是创建人视角的快照，查看人部门更窄时这里重算一次只读聚合。
            "result": self._result_for_viewer(task, ctx),
            "createdBy": str(task.created_by),
            "confirmedBy": str(task.confirmed_by) if task.confirmed_by else None,
            "confirmedAt": task.confirmed_at.isoformat() + "+08:00" if task.confirmed_at else None,
            "startedAt": task.started_at.isoformat() + "+08:00" if task.started_at else None,
            "finishedAt": task.finished_at.isoformat() + "+08:00" if task.finished_at else None,
            "costMs": task.cost_ms,
            "nodes": [
                {
                    "nodeKey": n.node_key,
                    "seq": n.seq,
                    "status": n.status,
                    "summary": n.output_summary,
                    "errorMsg": n.error_msg,
                    "costMs": n.cost_ms,
                }
                for n in nodes
            ],
            "canConfirm": task.status == "pending_confirm",
            "canResume": task.status in ("failed", "interrupted"),
            "canCancel": task.status in ("pending", "running", "pending_confirm", "failed", "interrupted"),
        }

    # ============================================================
    # 69 POST /orchestrate/tasks/{id}/confirm —— 确认下发
    # ============================================================
    def confirm_task(self, ctx: PermContext, task_id: int) -> dict:
        task = self._load_task(ctx, task_id)
        if task.status != "pending_confirm":
            raise AppException(status_code=409, detail=f"当前状态 {task.status} 不可确认", code="40900")

        task.status = "done"
        task.confirmed_by = ctx.user_id
        task.confirmed_at = datetime.now()

        # 唯一的写操作：生成待办 + 通知（M7.4-附：Agent 只写任务与待办）
        created = self._dispatch_todos(task)

        self.db.commit()
        return {
            "id": str(task.id),
            "taskNo": task.task_no,
            "status": "done",
            "confirmedAt": task.confirmed_at.isoformat() + "+08:00",
            "dispatched": created,
        }

    def _dispatch_todos(self, task: OrchTask) -> list:
        """确认后下发：按任务类型生成待办。同 (source,biz_type,biz_id) 幂等。"""
        result = task.result or {}
        todos = []

        if task.type in (T1, T2):
            title = (
                f"入职包已确认：{result.get('profileName', task.target_id)}"
                if task.type == T1
                else f"推荐包已确认：{result.get('positionName', task.target_id)}"
            )
            todos.append(("m7_orch", f"{task.type}_done", task.target_id, title))
        elif task.type == T3:
            todos.append((
                "m7_orch", "quarterly_review_done", task.target_id,
                f"季度能力盘点已完成（{result.get('period', '')}），请查看缺口报告",
            ))

        created = []
        for source, biz_type, biz_id, title in todos:
            exists = (
                self.db.query(TodoItem)
                .filter(TodoItem.source == source, TodoItem.biz_type == biz_type,
                        TodoItem.biz_id == biz_id)
                .first()
            )
            if exists:
                continue
            self.db.add(TodoItem(
                tenant_id=1, source=source, biz_type=biz_type, biz_id=biz_id,
                title=title[:256], profile_id=task.target_id if task.type == T1 else None,
                dept_id=result.get("deptId"), urgency=3, due_at=None,
            ))
            created.append(title)

        self.db.add(Notification(
            user_id=task.created_by, type="system",
            title=f"{TASK_NAMES.get(task.type, task.type)}已确认下发",
            content=", ".join(created) if created else "已确认",
            link_url=f"/orchestrate/tasks/{task.id}", channel="inapp",
        ))
        return created

    # ============================================================
    # 70 POST /orchestrate/tasks/{id}/resume —— 从失败节点续跑
    # ============================================================
    def resume_task(self, ctx: PermContext, task_id: int) -> dict:
        task = self._load_task(ctx, task_id)
        if task.status not in ("failed", "interrupted"):
            raise AppException(status_code=409, detail=f"当前状态 {task.status} 不可续跑", code="40900")
        if task.failed_node is None and task.status == "failed":
            # 无失败节点的 failed（如整体超时）→ 从头跑，但已 success 的节点仍跳过
            pass

        # 重置「数据快照类」节点，只保留静态读取节点（M7.3-附：不全量重来，
        # 但也不能拿补数据前的陈旧快照去拼结果）
        from_node = task.failed_node
        keep = RESUME_KEEP.get(task.type, set())
        q = self.db.query(OrchNode).filter(OrchNode.task_id == task.id)
        if keep:
            q = q.filter(OrchNode.node_key.notin_(keep))
        for n in q.all():
            n.status = "pending"
            n.output_summary = None
            n.error_msg = None
        self.db.commit()

        task.status = "pending"
        task.failed_node = None
        self.db.commit()

        result = self._execute(task, ctx, from_node=from_node)
        return {
            "id": str(task.id),
            "taskNo": task.task_no,
            "status": result["status"],
            "resumedFrom": result.get("resumedFrom"),
            "result": result.get("result"),
            "nodes": result.get("nodes"),
        }

    # ============================================================
    # 71 POST /orchestrate/tasks/{id}/cancel —— 取消
    # ============================================================
    def cancel_task(self, ctx: PermContext, task_id: int) -> dict:
        task = self._load_task(ctx, task_id)
        if task.status in ("done", "cancelled"):
            raise AppException(status_code=409, detail=f"当前状态 {task.status} 不可取消", code="40900")
        task.status = "cancelled"
        task.finished_at = datetime.now()
        self.db.commit()
        return {"id": str(task.id), "taskNo": task.task_no, "status": "cancelled"}

    # ============================================================
    # 执行器
    # ============================================================
    def _execute(self, task: OrchTask, ctx: PermContext,
                 from_node: Optional[str] = None) -> dict:
        """按固定节点序列执行。已 success 的节点跳过并复用输出（续跑语义）。"""
        started = time.time()
        timeout = TIMEOUTS.get(task.type, 120)
        task.status = "running"
        task.started_at = task.started_at or datetime.now()
        self.db.commit()

        outputs: dict = {}
        resumed_from = None
        status = "pending_confirm"

        for node_key, node_name, seq in NODE_DEFS[task.type]:
            # 已成功 → 复用，不重算
            rec = (
                self.db.query(OrchNode)
                .filter(OrchNode.task_id == task.id, OrchNode.node_key == node_key)
                .first()
            )
            if rec and rec.status == "success" and rec.output_summary:
                outputs[node_key] = rec.output_summary
                continue

            # 超时检查
            if time.time() - started > timeout:
                self._mark_failed(task, node_key, f"任务超时（>{timeout}s）", None)
                status = "failed"
                break

            if rec is None:
                rec = OrchNode(task_id=task.id, node_key=node_key, seq=seq,
                               status="pending")
                self.db.add(rec)
                self.db.commit()
                self.db.refresh(rec)

            rec.status = "running"
            rec.started_at = datetime.now()
            self.db.commit()

            node_start = time.time()
            try:
                summary = self._run_node(node_key, task, ctx, outputs)
                rec.status = "success"
                rec.output_summary = _jsonable(summary)
                rec.error_msg = None
                rec.finished_at = datetime.now()
                rec.cost_ms = int((time.time() - node_start) * 1000)
                self.db.commit()
                outputs[node_key] = _jsonable(summary)
                if resumed_from is None and from_node == node_key:
                    resumed_from = node_key
            except DataInsufficient as exc:
                # 数据不足：不重试，直接中断
                rec.status = "failed"
                rec.error_msg = f"DATA_INSUFFICIENT: {exc.message}"[:512]
                rec.finished_at = datetime.now()
                self._mark_failed(task, node_key, exc.message, rec.cost_ms,
                                  retryable=False)
                status = "failed"
                break
            except Exception as exc:
                rec.status = "failed"
                rec.error_msg = f"{type(exc).__name__}: {exc}"[:512]
                rec.finished_at = datetime.now()
                rec.cost_ms = int((time.time() - node_start) * 1000)
                self._mark_failed(task, node_key, f"{type(exc).__name__}: {exc}", rec.cost_ms)
                status = "failed"
                break

        # 汇总结果
        task.result = _jsonable(self._compose_result(task, outputs))
        task.status = status
        task.finished_at = datetime.now() if status != "pending_confirm" else None
        task.cost_ms = int((time.time() - started) * 1000)
        self.db.commit()

        nodes = (
            self.db.query(OrchNode)
            .filter(OrchNode.task_id == task.id)
            .order_by(OrchNode.seq).all()
        )
        return {
            "status": status,
            "resumedFrom": resumed_from,
            "result": task.result,
            "nodes": [
                {"nodeKey": n.node_key, "seq": n.seq, "status": n.status,
                 "summary": n.output_summary, "errorMsg": n.error_msg}
                for n in nodes
            ],
        }

    def _mark_failed(self, task: OrchTask, node_key: str, msg: str, cost_ms,
                     retryable: bool = True) -> None:
        """标记失败并排下次重试。

        retry_count 语义 = **已自动重试次数**，所以这里不自增：
          首次失败 retry_count=0 → 隔 1 分钟（RETRY_INTERVALS[0]）
          调度器重试时把 retry_count +1 → 再失败则隔 5 分钟（[1]）
          第三次 → 15 分钟（[2]）；第四次超上限 → 不再重试
        自增动作放在 retry_failed_tasks()，避免「还没重试就先加计数」导致首次就跳 5 分钟。
        """
        task.status = "failed"
        task.failed_node = node_key
        task.finished_at = datetime.now()
        task.last_error = msg[:1024]
        if retryable:
            interval = _retry_interval(task.retry_count or 0)
            task.next_retry_at = (
                datetime.now() + timedelta(minutes=interval) if interval is not None else None
            )
        else:
            # 数据不足类：重试一万次结果相同，直接不再重试（M7.3-附）
            task.next_retry_at = None
        self.db.commit()

    def _run_node(self, node_key: str, task: OrchTask, ctx: PermContext, prev: dict) -> dict:
        handler = getattr(self, f"_node_{node_key}", None)
        if handler is None:
            raise AppException(status_code=500, detail=f"节点未实现：{node_key}", code="50000")
        return handler(task, ctx, prev)

    # ---------- T1 节点 ----------
    def _node_check_profile(self, task: OrchTask, ctx: PermContext, prev: dict) -> dict:
        prof = (
            self.db.query(TalentProfile)
            .filter(TalentProfile.id == task.target_id, TalentProfile.deleted_at.is_(None))
            .first()
        )
        if prof is None:
            raise DataInsufficient("员工档案不存在，请先完成档案入库")
        # L1：姓名 + 手机号或邮箱
        missing = []
        if not prof.name:
            missing.append("姓名")
        if not prof.phone and not prof.email:
            missing.append("手机号/邮箱")
        if missing:
            raise DataInsufficient(f"档案缺少 L1 字段（{'、'.join(missing)}），请补录后再编排")

        return {
            "profileId": str(prof.id),
            "name": prof.name,
            "deptId": prof.dept_id,
            "subjectType": prof.subject_type,
            "status": prof.status,
            "completeness": float(prof.data_completeness) if prof.data_completeness is not None else None,
            "expectPosition": prof.expect_position,
        }

    def _node_ability_baseline(self, task: OrchTask, ctx: PermContext, prev: dict) -> dict:
        profile_id = int(prev["check_profile"]["profileId"])
        scores, measured = latest_ability(self.db, profile_id)
        rating = latest_rating(self.db, profile_id)
        return {
            "hasAbility": bool(scores),
            "dimensions": [
                {"dimCode": k, "dimName": DIM_NAMES.get(k, k), "score": v}
                for k, v in scores.items()
            ],
            "rating": rating,
            "measuredAt": measured.isoformat() if measured else None,
            # 无测评数据不是错误，是业务分支：建议发起测评（不中断编排）
            "suggestion": None if scores else "该员工尚无测评数据，建议先发起一次测评以获得能力基线",
        }

    def _node_match_position(self, task: OrchTask, ctx: PermContext, prev: dict) -> dict:
        params = task.params or {}
        position_id = params.get("positionId")
        if not position_id:
            raise DataInsufficient("缺少目标岗位（params.positionId），请指定岗位后再编排")

        svc = MatchService(self.db)
        pos = svc._load_position(int(position_id))
        prof = (
            self.db.query(TalentProfile)
            .filter(TalentProfile.id == task.target_id, TalentProfile.deleted_at.is_(None))
            .first()
        )
        if prof is None:
            raise DataInsufficient("员工档案不存在")

        reqs = svc._load_requirements(int(position_id))
        # 只算不落库：Agent 不写业务数据（M7.4-附）
        r = svc.compute_one(pos, prof, reqs)

        # compute_one 的失败形态是 {"excluded": True, "reason": ...}，
        # 硬性门槛不过与「无能力数据」都走这里，统一按数据/条件不足中断
        if r.get("excluded") or r.get("abilityScore") is None:
            raise DataInsufficient(
                r.get("reason") or "该员工无能力数据，无法完成岗位匹配，请先发起测评"
            )

        return {
            "positionId": str(pos.id),
            "positionName": pos.name,
            "hardPass": r.get("hardPass"),
            "abilityScore": r.get("abilityScore"),
            "skillBonus": r.get("skillBonus"),
            "totalScore": r.get("totalScore"),
            "gradeBand": r.get("gradeBand"),
            "shortfalls": [
                b["dimCode"] for b in (r.get("breakdown") or [])
                if b.get("actual") is not None and b.get("expect") is not None
                and float(b["expect"]) - float(b["actual"]) >= 0.3
            ],
        }

    def _node_gap_summary(self, task: OrchTask, ctx: PermContext, prev: dict) -> dict:
        m = prev.get("match_position") or {}
        shortfalls = m.get("shortfalls") or []
        # 从 breakdown 推导分级（只给分级不给分差，M6.3 红线）
        gaps = []
        for code in shortfalls:
            gaps.append({"dimCode": code, "dimName": DIM_NAMES.get(code, code), "level": "obvious"})
        return {
            "gapCount": len(gaps),
            "gaps": gaps,
            "note": "缺口仅用于培训与发展规划，不作为绩效依据",
        }

    def _node_package_list(self, task: OrchTask, ctx: PermContext, prev: dict) -> dict:
        prof = prev["check_profile"]
        ability = prev.get("ability_baseline") or {}
        match = prev.get("match_position") or {}
        gaps = prev.get("gap_summary") or {}

        actions = []
        if not ability.get("hasAbility"):
            actions.append("发起首次能力测评（当前无能力基线）")
        if gaps.get("gapCount"):
            actions.append(f"针对 {gaps['gapCount']} 项能力缺口安排培训")
        actions.append("30 天后安排能力复测")

        return {
            "profileName": prof.get("name"),
            "deptId": prof.get("deptId"),
            "summary": {
                "档案完整度": f"{round((prof.get('completeness') or 0) * 100)}%",
                "能力基线": (
                    f"引自 {ability.get('measuredAt')} 测评" if ability.get("hasAbility")
                    else "暂无测评数据"
                ),
                "匹配岗位": match.get("positionName"),
                "匹配分": match.get("totalScore"),
                "匹配档位": match.get("gradeBand"),
                "缺口项": gaps.get("gapCount", 0),
            },
            "suggestedActions": actions,
            "needConfirm": True,
            "confirmHint": "以上清单须 HR 确认后才下发给员工与直属上级",
        }

    # ---------- T2 节点 ----------
    def _node_load_position(self, task: OrchTask, ctx: PermContext, prev: dict) -> dict:
        svc = MatchService(self.db)
        pos = svc._load_position(task.target_id)
        reqs = svc._load_requirements(task.target_id)
        return {
            "positionId": str(pos.id),
            "positionName": pos.name,
            "deptId": pos.dept_id,
            "level": pos.level,
            "status": pos.status,
            "requirementCount": len(reqs),
        }

    def _node_search_candidates(self, task: OrchTask, ctx: PermContext, prev: dict) -> dict:
        # 权限继承触发人：apply_scope 走 ctx（M7.4）
        q = self.db.query(TalentProfile).filter(
            TalentProfile.deleted_at.is_(None),
            TalentProfile.status.in_(("active", "incomplete")),
        )
        q = apply_scope(q, TalentProfile, ctx)
        rows = q.limit(200).all()
        return {
            "poolSize": len(rows),
            "profileIds": [str(r.id) for r in rows[:50]],
            "scope": "all" if ctx.scope_type == "all" else (
                f"dept:{ctx.dept_id}" if ctx.scope_type == "dept" else "self"
            ),
        }

    def _node_rank_candidates(self, task: OrchTask, ctx: PermContext, prev: dict) -> dict:
        pos_info = prev["load_position"]
        pool = prev["search_candidates"]
        profile_ids = [int(x) for x in pool.get("profileIds") or []]
        if not profile_ids:
            raise DataInsufficient("当前权限范围内没有可用候选人")

        svc = MatchService(self.db)
        pos = svc._load_position(int(pos_info["positionId"]))
        reqs = svc._load_requirements(int(pos_info["positionId"]))

        ranked, excluded = [], []
        for pid in profile_ids:
            prof = (
                self.db.query(TalentProfile)
                .filter(TalentProfile.id == pid, TalentProfile.deleted_at.is_(None))
                .first()
            )
            if prof is None:
                continue
            r = svc.compute_one(pos, prof, reqs)
            if r.get("excluded") or r.get("abilityScore") is None:
                excluded.append({"profileId": str(pid), "name": prof.name,
                                 "reason": r.get("reason") or "无能力数据"})
                continue
            ranked.append({
                "profileId": str(pid),
                "name": prof.name,
                "totalScore": r.get("totalScore"),
                "gradeBand": r.get("gradeBand"),
                "shortfalls": [
                    b["dimCode"] for b in (r.get("breakdown") or [])
                    if b.get("actual") is not None and b.get("expect") is not None
                    and float(b["expect"]) - float(b["actual"]) >= 0.3
                ],
            })

        ranked.sort(key=lambda x: -(x["totalScore"] or 0))
        return {
            "ranked": ranked[:10],
            "excluded": excluded[:10],
            "rankedCount": len(ranked),
            "excludedCount": len(excluded),
        }

    def _node_compare_summary(self, task: OrchTask, ctx: PermContext, prev: dict) -> dict:
        pos_info = prev["load_position"]
        rank = prev["rank_candidates"]
        top = rank.get("ranked") or []
        if not top:
            raise DataInsufficient("没有可排序的候选人（全部因硬性条件或无能力数据被排除）")

        return {
            "positionName": pos_info["positionName"],
            "deptId": pos_info.get("deptId"),
            "topCandidates": top[:5],
            "excludedCount": rank.get("excludedCount", 0),
            "needConfirm": True,
            "confirmHint": "对比摘要须 HR 确认后才下发；分数只是排序参考，用人决策由人做",
        }

    # ---------- T3 节点 ----------
    def _node_collect_ratings(self, task: OrchTask, ctx: PermContext, prev: dict) -> dict:
        # 只读：拉取已确认评级（M7.4：服务账号只读）
        q = (
            self.db.query(ExamRating, TalentProfile)
            .join(TalentProfile, TalentProfile.id == ExamRating.profile_id)
            .filter(
                ExamRating.final_grade.isnot(None),
                TalentProfile.deleted_at.is_(None),
            )
        )
        q = apply_scope(q, TalentProfile, ctx)
        rows = q.all()

        grades: dict = {}
        for r, p in rows:
            grades[r.final_grade] = grades.get(r.final_grade, 0) + 1
        return {
            "total": len(rows),
            "gradeDistribution": grades,
            "note": "只统计已确认评级，系统评级不计入（M5.5）",
        }

    def _node_aggregate_gaps(self, task: OrchTask, ctx: PermContext, prev: dict) -> dict:
        q = (
            self.db.query(GapRecord.level, func.count(GapRecord.id))
            .join(TalentProfile, TalentProfile.id == GapRecord.profile_id)
            .filter(TalentProfile.deleted_at.is_(None))
        )
        q = apply_scope(q, TalentProfile, ctx)
        rows = q.group_by(GapRecord.level).all()
        dist = {r[0]: r[1] for r in rows}
        return {"levelDistribution": dist, "total": sum(dist.values())}

    def _node_heatmap_data(self, task: OrchTask, ctx: PermContext, prev: dict) -> dict:
        q = (
            self.db.query(GapRecord.dim_code, GapRecord.level, func.count(GapRecord.id))
            .join(TalentProfile, TalentProfile.id == GapRecord.profile_id)
            .filter(TalentProfile.deleted_at.is_(None))
        )
        q = apply_scope(q, TalentProfile, ctx)
        rows = q.group_by(GapRecord.dim_code, GapRecord.level).all()

        matrix: dict = {}
        for dim, level, cnt in rows:
            matrix.setdefault(dim, {})[level] = cnt
        dims = [
            {
                "dimCode": d,
                "dimName": DIM_NAMES.get(d, d),
                "severe": v.get("severe", 0),
                "obvious": v.get("obvious", 0),
                "slight": v.get("slight", 0),
                "none": v.get("none", 0),
            }
            for d, v in matrix.items()
        ]
        return {"dimensions": dims, "dimCount": len(dims)}

    def _node_hr_todo(self, task: OrchTask, ctx: PermContext, prev: dict) -> dict:
        ratings = prev.get("collect_ratings") or {}
        gaps = prev.get("aggregate_gaps") or {}
        heat = prev.get("heatmap_data") or {}

        # 唯一的写操作：生成 HR 待办（不同步下发员工）
        season = f"{datetime.now().year}Q{(datetime.now().month - 1) // 3 + 1}"
        title = (
            f"{season} 季度能力盘点已完成：评级 {ratings.get('total', 0)} 人，"
            f"缺口 {gaps.get('total', 0)} 项，覆盖 {heat.get('dimCount', 0)} 个维度"
        )

        exists = (
            self.db.query(TodoItem)
            .filter(TodoItem.source == "m7_orch", TodoItem.biz_type == "quarterly_review_done",
                    TodoItem.biz_id == task.target_id)
            .first()
        )
        if not exists:
            self.db.add(TodoItem(
                tenant_id=1, source="m7_orch", biz_type="quarterly_review_done",
                biz_id=task.target_id, title=title[:256], dept_id=None,
                urgency=3, due_at=None,
            ))
            self.db.commit()

        return {
            "period": season,
            "todoTitle": title,
            "dispatched": not bool(exists),
            "note": "盘点结果进 HR 待办，不自动下发给员工；报表按查看人权限动态过滤",
        }

    # ---------- 结果汇总 ----------
    def _compose_result(self, task: OrchTask, outputs: dict) -> dict:
        if task.type == T1:
            pkg = outputs.get("package_list") or {}
            return {
                "profileName": pkg.get("profileName"),
                "deptId": pkg.get("deptId"),
                "summary": pkg.get("summary"),
                "suggestedActions": pkg.get("suggestedActions"),
            }
        if task.type == T2:
            cmp_ = outputs.get("compare_summary") or {}
            return {
                "positionName": cmp_.get("positionName"),
                "deptId": cmp_.get("deptId"),
                "topCandidates": cmp_.get("topCandidates"),
                "excludedCount": cmp_.get("excludedCount"),
            }
        if task.type == T3:
            hr = outputs.get("hr_todo") or {}
            return {
                "period": hr.get("period"),
                "summary": hr.get("todoTitle"),
                "gradeDistribution": (outputs.get("collect_ratings") or {}).get("gradeDistribution"),
                "gapDistribution": (outputs.get("aggregate_gaps") or {}).get("levelDistribution"),
                "dimensions": (outputs.get("heatmap_data") or {}).get("dimensions"),
            }
        return {}

    # ---------- 公共 ----------
    def _result_for_viewer(self, task: OrchTask, ctx: PermContext) -> dict:
        """按查看人权限返回结果。

        T1/T2 是单对象任务，结果不含跨部门数据，直接返回。
        T3 是全量聚合：落库快照按创建人 scope 生成，若查看人范围更窄，
        必须按查看人重算一次（只读），否则部门 HR 会看到别的部门缺口。
        """
        result = task.result or {}
        if task.type != T3 or ctx.scope_type == "all":
            return result

        ratings = self._node_collect_ratings(task, ctx, {})
        gaps = self._node_aggregate_gaps(task, ctx, {})
        heat = self._node_heatmap_data(task, ctx, {})
        season = result.get("period") or ""
        return {
            "period": season,
            "summary": (
                f"{season} 季度能力盘点（{ctx.dept_id} 部门）：评级 {ratings.get('total', 0)} 人，"
                f"缺口 {gaps.get('total', 0)} 项"
            ),
            "gradeDistribution": ratings.get("gradeDistribution"),
            "gapDistribution": gaps.get("levelDistribution"),
            "dimensions": heat.get("dimensions"),
            "_filteredByViewer": True,
        }

    def _load_task(self, ctx: PermContext, task_id: int) -> OrchTask:
        task = self.db.query(OrchTask).filter(OrchTask.id == task_id).first()
        if not task:
            raise AppException(status_code=404, detail="任务不存在", code="40401")
        # 权限：创建人本人 或 HR 负责人/管理员；其余按「不存在」处理
        if not (ctx.is_admin or ctx.is_hr_lead) and task.created_by != ctx.user_id:
            raise AppException(status_code=404, detail="任务不存在", code="40401")
        return task
