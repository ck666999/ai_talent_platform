"""
智能工作台 - M8.1 / M8.5，接口契约 72

两条硬约束（M8.5-附，列为必做项而非优化项）：
    1. **卡片级隔离**：首页只返回布局（结构固定：上待办/中数据/下入口），
       数据卡片必须逐卡单独请求，前端并发拉取 + 单卡 3 秒超时降级。
       若在这里一次性串行查 4 张卡，任一模块慢就整页白屏。
    2. **数据卡片缓存 5 分钟，待办不缓存**：待办缓存会导致「处理了还显示」。

其余约定：
    - 四套默认布局按角色预置；卡片本身再按权限点增删（M8.1「卡片可按权限增删」）。
    - 空状态必须带引导文案 + 入口按钮（M8.5：全新环境首登不出空白块）。
    - 数据缺失时返回 available=false + reason，**不返回 0**——
      0 会被读成「真的是零」，缺数据与零值是两件事（同 M6 的能力分处理）。
"""
from datetime import date, datetime, timedelta
from typing import Optional

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core import cache
from app.core.permission_context import PermContext, apply_scope
from app.exceptions import AppException
from app.models.exam_rating import ExamRating
from app.models.gap_record import GapRecord
from app.models.notification import Notification
from app.models.talent_profile import TalentProfile
from app.models.todo_item import TodoItem
from app.models.training_record import TrainingRecord

CARD_TTL = 300

ROLE_PRIORITY = ["sys_admin", "hr_lead", "hr_specialist", "biz_lead", "employee"]
ROLE_NAMES = {
    "sys_admin": "系统管理员",
    "hr_lead": "HR 负责人",
    "hr_specialist": "HR 专员",
    "biz_lead": "业务负责人",
    "employee": "员工",
}

# 每张数据卡片的元信息：标题、空状态文案、空状态入口
CARD_META = {
    "headcount": {
        "title": "在职与净增", "unit": "人", "size": "sm",
        "emptyText": "还没有在职员工档案",
        "emptyAction": {"text": "去批量导入", "url": "/talent/import"},
    },
    "attrition": {
        "title": "流失率", "unit": "%", "size": "sm",
        "emptyText": "尚未接入离职流程，无法计算流失率",
        "emptyAction": {"text": "查看口径说明", "url": "/help/metrics"},
    },
    "gap_heatmap": {
        "title": "能力缺口热力图", "unit": None, "size": "lg",
        "emptyText": "还没有测评数据，缺口热力图需要至少 3 人的能力分",
        "emptyAction": {"text": "发起测评", "url": "/exam/tasks/new"},
    },
    "exam_coverage": {
        "title": "测评覆盖率", "unit": "%", "size": "sm",
        "emptyText": "本月还没有测评记录",
        "emptyAction": {"text": "发起测评", "url": "/exam/tasks/new"},
    },
    "dept_headcount": {
        "title": "本部门在库人数", "unit": "人", "size": "sm",
        "emptyText": "本部门暂无档案",
        "emptyAction": {"text": "批量导入", "url": "/talent/import"},
    },
    "queue_count": {
        "title": "待处理队列", "unit": "条", "size": "sm",
        "emptyText": "队列已清空",
        "emptyAction": {"text": "查看档案列表", "url": "/talent"},
    },
    "month_onboard": {
        "title": "本月入职", "unit": "人", "size": "sm",
        "emptyText": "本月暂无新入职",
        "emptyAction": {"text": "查看全部档案", "url": "/talent"},
    },
    "team_gap_top3": {
        "title": "团队缺口 TOP3", "unit": None, "size": "md",
        "emptyText": "团队还没有测评数据",
        "emptyAction": {"text": "发起测评", "url": "/exam/tasks/new"},
    },
    "pending_training": {
        "title": "待确认培训", "unit": "条", "size": "sm",
        "emptyText": "没有待确认的培训记录",
        "emptyAction": {"text": "查看培训记录", "url": "/training"},
    },
    "ability_radar": {
        "title": "能力雷达", "unit": None, "size": "md",
        "emptyText": "你还没有完成测评，完成一次测评即可看到六维能力",
        "emptyAction": {"text": "查看我的测评", "url": "/exam/my"},
    },
    "my_gap_top3": {
        "title": "我的缺口 TOP3", "unit": None, "size": "md",
        "emptyText": "暂无缺口数据，需先完成测评并匹配岗位",
        "emptyAction": {"text": "查看我的档案", "url": "/talent/me"},
    },
    "learning_progress": {
        "title": "学习进度", "unit": None, "size": "sm",
        "emptyText": "还没有培训记录",
        "emptyAction": {"text": "提交培训记录", "url": "/training/new"},
    },
}

QUICK_META = {
    "new_position": ("新建岗位", "/positions/new", "position:write"),
    "launch_exam": ("发起测评", "/exam/tasks/new", "exam:task"),
    "ask_bi": ("智能问数", "/bi", "bi:ask"),
    "kb": ("知识库", "/kb", "kb:read"),
    "bulk_import": ("批量导入", "/talent/import", "talent:import"),
    "search": ("档案检索", "/talent", "talent:read"),
    "dup_handle": ("查重处理", "/talent/duplicate", "talent:write"),
    "position_match": ("岗位匹配", "/match", "match:compute"),
    "team_ability": ("团队能力视图", "/gap/team", "gap:read"),
    "my_profile": ("我的档案", "/talent/me", "talent:read"),
    "my_training": ("我的培训", "/training/me", "training:read"),
    "my_exam": ("我的测评", "/exam/my", "exam:take"),
}

# 四套默认布局（M8.1-附）：结构固定「上待办 / 中数据 / 下入口」
LAYOUTS = {
    "hr_lead": {
        "data": ["headcount", "attrition", "gap_heatmap", "exam_coverage"],
        "quick": ["new_position", "launch_exam", "ask_bi", "kb"],
    },
    "hr_specialist": {
        "data": ["dept_headcount", "queue_count", "month_onboard"],
        "quick": ["bulk_import", "search", "dup_handle"],
    },
    "biz_lead": {
        "data": ["dept_headcount", "team_gap_top3", "pending_training"],
        "quick": ["position_match", "team_ability"],
    },
    "employee": {
        "data": ["ability_radar", "my_gap_top3", "learning_progress"],
        "quick": ["my_profile", "kb", "my_training"],
    },
}
# 管理员沿用 HR 负责人布局（M8.1 未单列管理员首页；其权限更宽，卡片自然全出）
LAYOUTS["sys_admin"] = LAYOUTS["hr_lead"]


def current_role(ctx: PermContext) -> str:
    for r in ROLE_PRIORITY:
        if r in ctx.roles:
            return r
    return "employee"


class WorkbenchService:
    def __init__(self, db: Session):
        self.db = db

    # ==========================================================
    # 72 首页（布局 + 待办摘要 + 未读数；不含数据卡片）
    # ==========================================================
    def home(self, ctx: PermContext) -> dict:
        role = current_role(ctx)
        layout = LAYOUTS.get(role, LAYOUTS["employee"])

        data_cards = []
        for key in layout["data"]:
            meta = CARD_META[key]
            data_cards.append({
                "key": key,
                "title": meta["title"],
                "unit": meta["unit"],
                "size": meta["size"],
                "dataUrl": f"/workbench/home?card={key}",
                "emptyState": {"text": meta["emptyText"], "action": meta["emptyAction"]},
            })

        quick_cards = []
        for key in layout["quick"]:
            title, url, perm = QUICK_META[key]
            if not ctx.has_perm(perm):
                continue  # 无权限的入口直接不出现，不置灰（M8.1：置灰本身是信息泄露）
            quick_cards.append({"key": key, "title": title, "url": url})

        return {
            "role": role,
            "roleName": ROLE_NAMES.get(role, role),
            "sections": [
                {
                    "section": "todo",
                    "title": "待办",
                    "realtime": True,
                    "hint": "按 逾期→今日→本周→以后 排序；简单待办可卡片内直接处理",
                },
                {
                    "section": "data",
                    "title": "数据",
                    "realtime": False,
                    "cacheTtlSeconds": CARD_TTL,
                    "cards": data_cards,
                },
                {
                    "section": "quick",
                    "title": "快捷入口",
                    "realtime": True,
                    "cards": quick_cards,
                },
            ],
            "todoSummary": self._todo_summary(ctx),
            "unreadNotices": self._unread(ctx),
            "generatedAt": datetime.now().isoformat() + "+08:00",
        }

    # ==========================================================
    # 72 单卡数据（前端逐卡并发请求）
    # ==========================================================
    def card(self, ctx: PermContext, key: str, use_cache: bool = True) -> dict:
        if key not in CARD_META:
            raise AppException(status_code=404, detail="卡片不存在", code="40401")

        role = current_role(ctx)
        if key not in LAYOUTS.get(role, LAYOUTS["employee"])["data"]:
            # 不属于本角色的卡片一律 404：返回空卡片会让前端误以为「有权限但没数据」
            raise AppException(status_code=404, detail="卡片不存在", code="40401")

        cache_key = f"home:{ctx.user_id}:{key}"
        if use_cache:
            hit = cache.get(cache_key)
            if hit is not None:
                return {**hit, "cached": True}

        meta = CARD_META[key]
        try:
            data = getattr(self, f"_card_{key}")(ctx)
            degraded = False
        except AppException:
            raise
        except Exception as exc:  # 单卡故障不拖垮首页
            data = {
                "available": False,
                "reason": f"卡片数据加载失败：{type(exc).__name__}",
                "emptyState": {"text": meta["emptyText"], "action": meta["emptyAction"]},
            }
            degraded = True

        result = {
            "key": key,
            "title": meta["title"],
            "unit": meta["unit"],
            "data": data,
            "cached": False,
            "degraded": degraded,
            "generatedAt": datetime.now().isoformat() + "+08:00",
        }
        if not degraded and use_cache:
            cache.set(cache_key, result, CARD_TTL)
        return result

    # ---------- 待办摘要（实时，不缓存） ----------
    def _todo_summary(self, ctx: PermContext) -> dict:
        from app.services.todo_service import TodoService

        data = TodoService(self.db).list(ctx, status="open", page=1, page_size=1)
        return data["summary"]

    def _unread(self, ctx: PermContext) -> int:
        return (
            self.db.query(func.count(Notification.id))
            .filter(Notification.user_id == ctx.user_id, Notification.read_at.is_(None))
            .scalar()
        ) or 0

    # ==========================================================
    # 卡片实现
    # ==========================================================
    def _employee_q(self):
        # 在职 = 员工 + 活动状态 + 未离职（leave_date 非空即已离职，与 bi_service 口径一致）
        return self.db.query(TalentProfile).filter(
            TalentProfile.subject_type == "employee",
            TalentProfile.status.in_(("active", "incomplete")),
            TalentProfile.leave_date.is_(None),
            TalentProfile.deleted_at.is_(None),
        )

    def _month_start(self) -> datetime:
        now = datetime.now()
        return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    def _month_bounds(self) -> tuple:
        """本月区间 [月初, 下月初)"""
        now = datetime.now()
        start = date(now.year, now.month, 1)
        end = date(now.year + (1 if now.month == 12 else 0), (now.month % 12) + 1, 1)
        return start, end

    def _card_headcount(self, ctx: PermContext) -> dict:
        q = self._employee_q()
        q = apply_scope(q, TalentProfile, ctx)
        total = q.count()
        month_new = q.filter(TalentProfile.created_at >= self._month_start()).count()
        cand = apply_scope(
            self.db.query(TalentProfile).filter(
                TalentProfile.subject_type == "candidate",
                TalentProfile.status.in_(("active", "incomplete")),
                TalentProfile.deleted_at.is_(None),
            ),
            TalentProfile, ctx,
        ).count()

        if total == 0:
            return {
                "available": True,
                "value": 0,
                "empty": True,
                "emptyState": {
                    "text": CARD_META["headcount"]["emptyText"],
                    "action": CARD_META["headcount"]["emptyAction"],
                },
            }
        # 净增 = 本月入职 - 本月离职（口径同 bi_service：hire_date/leave_date 落在本月）
        month_start, month_end = self._month_bounds()
        base_q = self.db.query(TalentProfile).filter(
            TalentProfile.subject_type == "employee",
            TalentProfile.deleted_at.is_(None),
        )
        base_q = apply_scope(base_q, TalentProfile, ctx)
        onboarded = base_q.filter(
            TalentProfile.hire_date >= month_start, TalentProfile.hire_date < month_end
        ).count()
        departed = base_q.filter(
            TalentProfile.leave_date >= month_start, TalentProfile.leave_date < month_end
        ).count()
        has_leave_flow = (
            self.db.query(func.count(TalentProfile.id))
            .filter(TalentProfile.leave_date.isnot(None), TalentProfile.deleted_at.is_(None))
            .scalar()
        ) > 0
        return {
            "available": True,
            "value": total,
            "monthNew": month_new,
            "netChange": onboarded - departed if has_leave_flow else None,
            "candidateCount": cand,
            "note": None if has_leave_flow else "净增需离职数据，当前未接入离职流程",
        }

    def _card_attrition(self, ctx: PermContext) -> dict:
        """本月流失率 = 本月离职 ÷ 期初在职（口径同 bi_service turnover_rate）。
        全库无任何离职记录（离职流程未接入）时保持 unavailable，不返回 0。"""
        has_leave_flow = (
            self.db.query(func.count(TalentProfile.id))
            .filter(TalentProfile.leave_date.isnot(None), TalentProfile.deleted_at.is_(None))
            .scalar()
        ) > 0
        if not has_leave_flow:
            return {
                "available": False,
                "reason": "尚未接入离职流程（M1 未建离职记录），无法计算流失率",
                "emptyState": {
                    "text": CARD_META["attrition"]["emptyText"],
                    "action": CARD_META["attrition"]["emptyAction"],
                },
            }
        month_start, month_end = self._month_bounds()
        q = self.db.query(TalentProfile).filter(TalentProfile.deleted_at.is_(None))
        q = apply_scope(q, TalentProfile, ctx)
        departed = q.filter(
            TalentProfile.leave_date >= month_start, TalentProfile.leave_date < month_end
        ).count()
        base = q.filter(
            TalentProfile.hire_date < month_start,
            or_(TalentProfile.leave_date.is_(None), TalentProfile.leave_date >= month_start),
        ).count()
        if base == 0:
            return {
                "available": False,
                "reason": "期初在职人数为 0（无入职记录），无法计算流失率",
                "emptyState": {
                    "text": CARD_META["attrition"]["emptyText"],
                    "action": CARD_META["attrition"]["emptyAction"],
                },
            }
        return {
            "available": True,
            "value": round(departed / base * 100, 1),
            "monthDeparted": departed,
            "headcountAtStart": base,
        }

    def _card_gap_heatmap(self, ctx: PermContext) -> dict:
        from app.services.gap_service import GapService

        view = "org" if ctx.scope_type == "all" else "team"
        data = GapService(self.db).query(ctx, view=view)
        if not data.get("dimensions"):
            return {
                "available": False,
                "reason": "没有足够的测评数据生成热力图",
                "emptyState": {
                    "text": CARD_META["gap_heatmap"]["emptyText"],
                    "action": CARD_META["gap_heatmap"]["emptyAction"],
                },
            }
        return {
            "available": True,
            "view": view,
            "headcountWithData": data.get("headcountWithData"),
            "headcountNoData": data.get("headcountNoData"),
            "dimensions": data["dimensions"],
            "note": data.get("note"),
        }

    def _card_exam_coverage(self, ctx: PermContext) -> dict:
        base = apply_scope(self._employee_q(), TalentProfile, ctx)
        total = base.count()

        sub = (
            self.db.query(TalentProfile.id)
            .join(ExamRating, ExamRating.profile_id == TalentProfile.id)
            .filter(
                TalentProfile.subject_type == "employee",
                TalentProfile.status.in_(("active", "incomplete")),
                TalentProfile.deleted_at.is_(None),
                ExamRating.created_at >= self._month_start(),
            )
        )
        sub = apply_scope(sub, TalentProfile, ctx)
        covered = sub.distinct().count()

        if total == 0:
            return {
                "available": False,
                "reason": "没有在职档案",
                "emptyState": {
                    "text": CARD_META["exam_coverage"]["emptyText"],
                    "action": CARD_META["exam_coverage"]["emptyAction"],
                },
            }
        return {
            "available": True,
            "value": round(covered / total * 100, 1),
            "covered": covered,
            "total": total,
            "period": "本月",
        }

    def _card_dept_headcount(self, ctx: PermContext) -> dict:
        """标题是「本部门在库人数」，就按在库（员工 + 候选人）算。
        只算在职员工会让只有候选人的部门显示 0，业务负责人会以为模块没接数据。"""
        base = apply_scope(
            self.db.query(TalentProfile).filter(
                TalentProfile.status.in_(("active", "incomplete")),
                TalentProfile.deleted_at.is_(None),
                TalentProfile.subject_type.in_(ctx.subject_types or ["employee", "candidate"]),
            ),
            TalentProfile, ctx,
        )
        total = base.count()
        on_duty = base.filter(TalentProfile.subject_type == "employee").count()
        return {
            "available": True,
            "value": total,
            "onDuty": on_duty,
            "candidate": total - on_duty,
            "empty": total == 0,
            "emptyState": {
                "text": CARD_META["dept_headcount"]["emptyText"],
                "action": CARD_META["dept_headcount"]["emptyAction"],
            },
        }

    def _card_queue_count(self, ctx: PermContext) -> dict:
        base = apply_scope(
            self.db.query(TalentProfile).filter(TalentProfile.deleted_at.is_(None)),
            TalentProfile, ctx,
        )
        incomplete = base.filter(TalentProfile.status == "incomplete").count()
        parsing = base.filter(TalentProfile.status.in_(("pending_parse", "parsing"))).count()
        return {
            "available": True,
            "value": incomplete + parsing,
            "incomplete": incomplete,
            "parsing": parsing,
            "empty": (incomplete + parsing) == 0,
            "emptyState": {
                "text": CARD_META["queue_count"]["emptyText"],
                "action": CARD_META["queue_count"]["emptyAction"],
            },
        }

    def _card_month_onboard(self, ctx: PermContext) -> dict:
        q = apply_scope(self._employee_q(), TalentProfile, ctx)
        n = q.filter(TalentProfile.created_at >= self._month_start()).count()
        return {
            "available": True,
            "value": n,
            "empty": n == 0,
            "emptyState": {
                "text": CARD_META["month_onboard"]["emptyText"],
                "action": CARD_META["month_onboard"]["emptyAction"],
            },
        }

    def _card_team_gap_top3(self, ctx: PermContext) -> dict:
        from app.services.gap_service import GapService

        if not ctx.dept_id:
            return {
                "available": False,
                "reason": "当前账号未归属部门",
                "emptyState": {
                    "text": CARD_META["team_gap_top3"]["emptyText"],
                    "action": CARD_META["team_gap_top3"]["emptyAction"],
                },
            }
        data = GapService(self.db).query(ctx, view="team", dept_id=str(ctx.dept_id))
        dims = data.get("dimensions") or []
        if not dims:
            return {
                "available": False,
                "reason": data.get("insufficientSample") and "团队样本不足 3 人" or "暂无缺口数据",
                "emptyState": {
                    "text": CARD_META["team_gap_top3"]["emptyText"],
                    "action": CARD_META["team_gap_top3"]["emptyAction"],
                },
            }
        top = sorted(dims, key=lambda d: (d.get("severe", 0) + d.get("obvious", 0)), reverse=True)[:3]
        return {
            "available": True,
            "items": [
                {
                    "dimCode": d["dimCode"],
                    "dimName": d["dimName"],
                    "severe": d.get("severe", 0),
                    "obvious": d.get("obvious", 0),
                    "slight": d.get("slight", 0),
                }
                for d in top
            ],
            "note": data.get("note"),
        }

    def _card_pending_training(self, ctx: PermContext) -> dict:
        q = (
            self.db.query(func.count(TrainingRecord.id))
            .join(TalentProfile, TalentProfile.id == TrainingRecord.profile_id)
            .filter(TrainingRecord.status == "pending", TalentProfile.deleted_at.is_(None))
        )
        q = apply_scope(q, TalentProfile, ctx)
        n = q.scalar() or 0
        return {
            "available": True,
            "value": n,
            "empty": n == 0,
            "emptyState": {
                "text": CARD_META["pending_training"]["emptyText"],
                "action": CARD_META["pending_training"]["emptyAction"],
            },
        }

    def _card_ability_radar(self, ctx: PermContext) -> dict:
        from app.services.ability_service import DIM_NAMES, latest_ability, latest_rating

        if ctx.profile_id is None:
            return {
                "available": False,
                "reason": "当前账号未绑定档案",
                "emptyState": {
                    "text": CARD_META["ability_radar"]["emptyText"],
                    "action": CARD_META["ability_radar"]["emptyAction"],
                },
            }
        scores, measured = latest_ability(self.db, ctx.profile_id)
        if not scores:
            return {
                "available": False,
                "reason": "还没有测评数据",
                "emptyState": {
                    "text": CARD_META["ability_radar"]["emptyText"],
                    "action": CARD_META["ability_radar"]["emptyAction"],
                },
            }
        rating = latest_rating(self.db, ctx.profile_id)
        return {
            "available": True,
            "dimensions": [
                {"dimCode": k, "dimName": DIM_NAMES.get(k, k), "score": v}
                for k, v in scores.items()
            ],
            "rating": rating,
            "measuredAt": measured.isoformat() if measured else None,
        }

    def _card_my_gap_top3(self, ctx: PermContext) -> dict:
        from app.models.gap_record import GapRecord as GR
        from app.services.ability_service import DIM_NAMES

        if ctx.profile_id is None:
            return {
                "available": False,
                "reason": "当前账号未绑定档案",
                "emptyState": {
                    "text": CARD_META["my_gap_top3"]["emptyText"],
                    "action": CARD_META["my_gap_top3"]["emptyAction"],
                },
            }
        latest_at = (
            self.db.query(func.max(GR.computed_at)).filter(GR.profile_id == ctx.profile_id).scalar()
        )
        if latest_at is None:
            return {
                "available": False,
                "reason": "暂无缺口数据",
                "emptyState": {
                    "text": CARD_META["my_gap_top3"]["emptyText"],
                    "action": CARD_META["my_gap_top3"]["emptyAction"],
                },
            }
        rows = (
            self.db.query(GR)
            .filter(
                GR.profile_id == ctx.profile_id,
                GR.computed_at == latest_at,
                GR.level != "none",
            )
            .order_by(GR.delta.desc())
            .limit(3)
            .all()
        )
        if not rows:
            return {
                "available": True,
                "items": [],
                "empty": True,
                "emptyState": {
                    "text": "当前岗位没有明显缺口",
                    "action": {"text": "查看岗位匹配", "url": "/match"},
                },
            }
        # 红线（M6.3）：本人视图只给分级，不给分差 delta——避免被当成绩效差距
        return {
            "available": True,
            "items": [
                {
                    "dimCode": r.dim_code,
                    "dimName": DIM_NAMES.get(r.dim_code, r.dim_code),
                    "level": r.level,
                }
                for r in rows
            ],
            "note": "仅用于培训与发展规划，不作为绩效依据",
        }

    def _card_learning_progress(self, ctx: PermContext) -> dict:
        if ctx.profile_id is None:
            return {
                "available": False,
                "reason": "当前账号未绑定档案",
                "emptyState": {
                    "text": CARD_META["learning_progress"]["emptyText"],
                    "action": CARD_META["learning_progress"]["emptyAction"],
                },
            }
        rows = (
            self.db.query(TrainingRecord)
            .filter(TrainingRecord.profile_id == ctx.profile_id)
            .all()
        )
        if not rows:
            return {
                "available": True,
                "records": 0,
                "empty": True,
                "emptyState": {
                    "text": CARD_META["learning_progress"]["emptyText"],
                    "action": CARD_META["learning_progress"]["emptyAction"],
                },
            }
        active = [r for r in rows if r.status == "active"]
        return {
            "available": True,
            "records": len(rows),
            "confirmed": len(active),
            "pending": len([r for r in rows if r.status == "pending"]),
            # 申报学时与已校验学时分开报，混算会让数据不可比（M6.7）
            "declaredHours": round(sum(float(r.hours or 0) for r in rows), 1),
            "verifiedHours": round(sum(float(r.verified_hours or 0) for r in rows), 1),
        }
