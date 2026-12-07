"""
岗位匹配服务 - M6.2 / M6.3 / M6.4，接口契约 3.5-3.7

三段式（详细设计 §2.1）：
    ① 硬性门槛过滤：不满足直接进 excluded，不出分
    ② 能力加权：Σ(min(实际/期望, 1.2) × 权重) / Σ权重 × 100，封顶 100
    ③ 技能加分：每命中 +2，上限 10；最终 = 能力分 × 0.9 + 技能加分

三条红线：
    - 证书缺失不淘汰，只标"待确认"（M6.1）
    - 无测评数据的维度不计权重，不补默认值（M6.4）
    - 匹配分不展示给候选人，列表只给档位（M6.2）
"""
from datetime import datetime, date
from decimal import Decimal
from typing import Optional

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.core.permission_context import PermContext, apply_scope
from app.exceptions import AppException
from app.models.match_result import MatchResult
from app.models.gap_record import GapRecord
from app.models.position_model import PositionModel
from app.models.position_requirement import PositionRequirement
from app.models.talent_profile import TalentProfile
from app.models.talent_skill import TalentSkill
from app.models.talent_tag_rel import TalentTagRel
from app.models.talent_tag import TalentTag
from app.services.ability_service import DIM_NAMES, latest_ability

# 学历等级（硬性门槛比较用）
EDU_RANK = {"高中": 0, "中专": 1, "大专": 2, "专科": 2, "本科": 3, "硕士": 4, "博士": 5}
# 单维超额封顶，防止一项突出掩盖全面不足
RATIO_CAP = Decimal("1.2")
# 技能加分：每项 2 分，上限 10
SKILL_BONUS_PER = 2
SKILL_BONUS_CAP = 10


def to_grade_band(score: float) -> str:
    """≥85 high / 70-84 medium / 60-69 normal / <60 low"""
    if score >= 85:
        return "high"
    if score >= 70:
        return "medium"
    if score >= 60:
        return "normal"
    return "low"


def to_gap_level(delta: Decimal) -> str:
    """
    左闭右开：<0.3 none | [0.3,0.8) slight | [0.8,1.5) obvious | >=1.5 severe
    必须用 Decimal 比较，避免浮点边界歧义（TC-M6-D017）
    """
    if delta < Decimal("0.3"):
        return "none"
    if delta < Decimal("0.8"):
        return "slight"
    if delta < Decimal("1.5"):
        return "obvious"
    return "severe"


def _edu_ok(required: Optional[str], actual: Optional[str]) -> bool:
    if not required:
        return True
    if not actual:
        return False
    return EDU_RANK.get(actual, 0) >= EDU_RANK.get(required, 0)


def _major_ok(required: Optional[str], actual: Optional[str]) -> bool:
    """「计算机相关」这类表述用包含匹配；空值不判失败（信息缺失不等于不匹配）"""
    if not required:
        return True
    if not actual:
        return True
    req = str(required).replace("相关", "").strip()
    if not req:
        return True
    return req in str(actual) or str(actual) in req


# ---------- B 方案：期望岗位 vs 岗位名 的"应聘对应"判定 ----------
# 只用于列表层"仅看应聘本岗位"筛选，不参与打分、不写库。
# 规则克制：能对应才放行，宁可漏不要滥，避免把"市场总监"误判成"销售总监"。
_EXPECT_NOISE = ("demo_", "demo", "（待发布）", "(待发布)", "-验证用", "验证用")
_EXPECT_SUFFIX = ("工程师", "专家", "总监", "经理", "专员", "主管", "分析师", "架构师", "顾问", "师")


def _norm_position(text: Optional[str]) -> str:
    """岗位名归一化：去 demo 前缀/状态后缀/空白，保留核心词。"""
    if not text:
        return ""
    s = str(text).strip()
    for n in _EXPECT_NOISE:
        s = s.replace(n, "")
    return "".join(s.split()).lower()


def _expect_core(text: Optional[str]) -> str:
    """取岗位核心词：去掉通用职级后缀，如『后端开发工程师』→『后端开发』。"""
    s = _norm_position(text)
    for suf in _EXPECT_SUFFIX:
        if s.endswith(suf) and len(s) > len(suf):
            return s[:-len(suf)]
    return s


def expectation_matches(position_name: Optional[str], expect_position: Optional[str]) -> bool:
    """
    判断某人期望岗位是否"对应"当前岗位。
    命中任一：①归一化后相等 ②一方包含另一方 ③去通用后缀的核心词相等/包含。
    例：后端技术专家~后端工程师(核心后端技术/后端含"后端"?) 需核心包含；demo_前端开发工程师~前端开发工程师(相等)。
    反例：市场总监 vs 销售总监（核心 市场 vs 销售，互不包含）→ False。
    """
    pn = _norm_position(position_name)
    ep = _norm_position(expect_position)
    if not pn or not ep:
        return False
    if pn == ep or pn in ep or ep in pn:
        return True
    pc, ec = _expect_core(position_name), _expect_core(expect_position)
    if not pc or not ec:
        return False
    return pc == ec or pc in ec or ec in pc


class MatchService:
    def __init__(self, db: Session):
        self.db = db

    # ---------- 岗位与要求 ----------
    def _load_position(self, position_id: int) -> PositionModel:
        pos = (
            self.db.query(PositionModel)
            .filter(PositionModel.id == position_id, PositionModel.deleted_at.is_(None))
            .first()
        )
        if not pos:
            raise AppException(status_code=404, detail="岗位不存在", code="40401")
        return pos

    def _load_requirements(self, position_id: int) -> list:
        return (
            self.db.query(PositionRequirement)
            .filter(PositionRequirement.position_id == position_id)
            .all()
        )

    # ---------- 硬性门槛 ----------
    def check_hard_gates(self, pos: PositionModel, prof: TalentProfile) -> tuple[bool, list[str], list[dict]]:
        gates = pos.hard_gates or {}
        reasons: list[str] = []
        detail: list[dict] = []

        edu_req = gates.get("edu")
        edu_ok = _edu_ok(edu_req, prof.highest_edu)
        detail.append({
            "item": "学历", "required": edu_req, "actual": prof.highest_edu, "passed": edu_ok,
        })
        if not edu_ok:
            reasons.append(f"学历不满足（要求{edu_req}，实际{prof.highest_edu or '未填'}）")

        years_req = gates.get("workYears")
        years_ok = True
        if years_req is not None:
            actual_years = float(prof.work_years) if prof.work_years is not None else 0.0
            years_ok = actual_years >= float(years_req)
            if not years_ok:
                reasons.append(f"工作年限不满足（要求{years_req}年，实际{actual_years}年）")
        detail.append({
            "item": "工作年限",
            "required": f"{years_req} 年" if years_req is not None else None,
            "actual": f"{float(prof.work_years)} 年" if prof.work_years is not None else None,
            "passed": years_ok,
        })

        major_req = gates.get("major")
        major_ok = _major_ok(major_req, prof.major)
        # 专业是否"相关"不是可精确判断的事实：专业名称千差万别，
        # 用规则判定会把"软件工程/通信工程"这类明显相关的判成不匹配（实测 9 人误排除 8 人）。
        # 因此专业不匹配只标记待确认，不进入淘汰理由（M6.1「硬性门槛是事实判断」）。
        detail.append({
            "item": "专业",
            "required": major_req,
            "actual": prof.major,
            "passed": major_ok,
            "note": None if major_ok else "专业名称无法精确判定，需人工确认（不自动排除）",
        })

        # 证书：默认不启用；启用时缺失只标"待确认"，不淘汰（M6.1 决议）
        certs = gates.get("certs") or []
        certs_enabled = bool(gates.get("certsHardEnabled"))
        cert_detail = {
            "item": "必备证书",
            "required": "、".join(certs) if (certs_enabled and certs) else None,
            "actual": None,
            "passed": True,
            "note": "该岗位未启用" if not certs_enabled else "证书信息待确认（不淘汰，需人工核实）",
        }
        detail.append(cert_detail)

        return len(reasons) == 0, reasons, detail

    # ---------- 技能命中 ----------
    def _matched_skills(self, pos: PositionModel, prof: TalentProfile) -> list[str]:
        prefs = (pos.skill_prefs or {}).get("skills") or []
        if not prefs:
            return []

        names = {s.skill_name for s in (
            self.db.query(TalentSkill)
            .filter(TalentSkill.profile_id == prof.id, TalentSkill.deleted_at.is_(None))
            .all()
        )}
        # 标签也算（M2 的 skill 类标签）
        tag_names = {
            t[0] for t in (
                self.db.query(TalentTag.name)
                .join(TalentTagRel, TalentTagRel.tag_id == TalentTag.id)
                .filter(TalentTagRel.profile_id == prof.id)
                .all()
            )
        }
        corpus = " ".join(names | tag_names).lower()

        hits = []
        for s in prefs:
            if str(s).lower() in corpus:
                hits.append(str(s))
        return hits

    # ---------- 单人对单岗 ----------
    def compute_one(self, pos: PositionModel, prof: TalentProfile, requirements: list) -> dict:
        hard_pass, reasons, gate_detail = self.check_hard_gates(pos, prof)
        if not hard_pass:
            return {
                "excluded": True,
                "profileId": str(prof.id),
                "reason": "；".join(reasons),
            }

        scores, measured_at = latest_ability(self.db, prof.id)

        ability = Decimal("0")
        total_weight = Decimal("0")
        breakdown = []

        for req in requirements:
            dim = req.dim_code
            actual = scores.get(dim)
            item = {
                "dimCode": dim,
                "dimName": DIM_NAMES.get(dim, dim),
                "actual": actual,
                "expect": float(req.expect_score),
                "minScore": float(req.min_score) if req.min_score is not None else None,
                "weight": float(req.weight),
                "contribution": None,
                "dataAsOf": measured_at.isoformat() if measured_at else None,
            }
            if actual is None:
                # 无数据不计入权重，不补默认值（M6.4）
                item["note"] = "无测评数据，不计入"
                breakdown.append(item)
                continue

            ratio = min(Decimal(str(actual)) / Decimal(str(req.expect_score)), RATIO_CAP)
            contribution = ratio * Decimal(str(req.weight))
            ability += contribution
            total_weight += Decimal(str(req.weight))
            item["contribution"] = round(float(contribution), 2)
            breakdown.append(item)

        if total_weight > 0:
            ability_score = ability / total_weight * 100
        else:
            # 所有维度都无数据：不能给 0 分。0 分会被读成"能力为零"，
            # 实际是"没测过"。M6.4 要求标记数据缺失，不估测、不排名。
            return {
                "excluded": True,
                "profileId": str(prof.id),
                "reason": "能力数据缺失（未参加测评），暂不参与匹配",
                "noData": True,
            }
        ability_score = min(ability_score, Decimal("100"))

        hits = self._matched_skills(pos, prof)
        skill_bonus = Decimal(min(len(hits) * SKILL_BONUS_PER, SKILL_BONUS_CAP))

        total = min(ability_score * Decimal("0.9") + skill_bonus, Decimal("100"))
        total = round(total, 2)
        grade = to_grade_band(float(total))

        # 短板 TOP3：expect - actual 降序，只取有数据的维度
        shortfalls = []
        for b in breakdown:
            if b["actual"] is None:
                continue
            delta = Decimal(str(b["expect"])) - Decimal(str(b["actual"]))
            if delta > 0:
                shortfalls.append({
                    "dimCode": b["dimCode"],
                    "dimName": b["dimName"],
                    "delta": round(float(delta), 2),
                    "level": to_gap_level(delta),
                })
        shortfalls.sort(key=lambda x: -x["delta"])

        return {
            "excluded": False,
            "profileId": str(prof.id),
            "hardPass": True,
            "abilityScore": round(float(ability_score), 2),
            "skillBonus": float(skill_bonus),
            "totalScore": float(total),
            "gradeBand": grade,
            "surplus": float(ability_score) > 100,  # 内部用，不返给前端
            "shortfalls": shortfalls[:3],
            "dataAsOf": measured_at.isoformat() if measured_at else None,
            "breakdown": breakdown,
            "gateDetail": gate_detail,
            "skillHits": hits,
            "weightVersion": pos.weight_version,
            "noData": total_weight == 0,
        }

    # ---------- 3.5 批量计算 ----------
    def compute(
        self,
        ctx: PermContext,
        position_id: int,
        profile_ids: Optional[list] = None,
        limit: int = 200,
    ) -> dict:
        pos = self._load_position(position_id)
        if pos.status != "published":
            raise AppException(
                status_code=400, detail="岗位未发布，不能计算匹配", code="40000"
            )
        requirements = self._load_requirements(position_id)
        if len(requirements) < 3:
            raise AppException(
                status_code=400,
                detail=f"岗位能力要求不足 3 项（当前 {len(requirements)} 项），请先补全岗位模型",
                code="40000",
            )

        # 候选人范围：受行级权限约束（HR 专员只能算本部门）
        q = self.db.query(TalentProfile).filter(
            TalentProfile.deleted_at.is_(None),
            TalentProfile.status.in_(["active", "incomplete"]),
        )
        q = apply_scope(q, TalentProfile, ctx)

        if profile_ids:
            ids = [int(x) for x in profile_ids]
            q = q.filter(TalentProfile.id.in_(ids))
        else:
            q = q.limit(limit)

        profiles = q.all()
        if not profiles:
            return {
                "results": [], "excluded": [],
                "weightVersion": pos.weight_version,
                "computedAt": datetime.now().isoformat() + "+08:00",
            }

        results, excluded = [], []
        now = datetime.now()

        for prof in profiles:
            r = self.compute_one(pos, prof, requirements)
            if r["excluded"]:
                excluded.append({"profileId": r["profileId"], "reason": r["reason"]})
                # 硬性不通过：清掉历史结果，避免旧的"高分"残留误导
                self.db.query(MatchResult).filter(
                    MatchResult.position_id == position_id,
                    MatchResult.profile_id == prof.id,
                ).delete(synchronize_session=False)
                continue

            mr = self._upsert_match(pos, prof, r, now)
            self._write_gaps(pos, prof, r)

            results.append({
                "matchId": str(mr.id),
                "profileId": r["profileId"],
                "hardPass": True,
                "abilityScore": r["abilityScore"],
                "skillBonus": r["skillBonus"],
                "totalScore": r["totalScore"],
                "gradeBand": r["gradeBand"],
                "shortfalls": [s["dimCode"] for s in r["shortfalls"]],
                "dataAsOf": r["dataAsOf"],
            })

        self.db.commit()

        return {
            "results": results,
            "excluded": excluded,
            "weightVersion": pos.weight_version,
            "computedAt": now.isoformat() + "+08:00",
        }

    def _upsert_match(self, pos, prof, r, now) -> MatchResult:
        mr = (
            self.db.query(MatchResult)
            .filter(MatchResult.position_id == pos.id, MatchResult.profile_id == prof.id)
            .first()
        )
        payload = dict(
            hard_pass=1,
            hard_fail_reason=None,
            ability_score=Decimal(str(r["abilityScore"])),
            skill_bonus=Decimal(str(r["skillBonus"])),
            total_score=Decimal(str(r["totalScore"])),
            grade_band=r["gradeBand"],
            breakdown=r["breakdown"],
            weight_version=pos.weight_version,
            data_as_of=date.fromisoformat(r["dataAsOf"]) if r["dataAsOf"] else None,
            computed_at=now,
        )
        if mr:
            for k, v in payload.items():
                setattr(mr, k, v)
        else:
            mr = MatchResult(position_id=pos.id, profile_id=prof.id, **payload)
            self.db.add(mr)
        self.db.flush()
        return mr

    def _write_gaps(self, pos, prof, r):
        """重算时先清旧缺口，再写新的（同岗位同人只保留一份当前缺口）"""
        self.db.query(GapRecord).filter(
            GapRecord.profile_id == prof.id,
            GapRecord.position_id == pos.id,
        ).delete(synchronize_session=False)

        for b in r["breakdown"]:
            if b["actual"] is None:
                continue
            delta = Decimal(str(b["expect"])) - Decimal(str(b["actual"]))
            self.db.add(GapRecord(
                profile_id=prof.id,
                position_id=pos.id,
                dim_code=b["dimCode"],
                expect_score=Decimal(str(b["expect"])),
                actual_score=Decimal(str(b["actual"])),
                delta=round(delta, 2),
                level=to_gap_level(delta),
            ))

    # ---------- 3.6 列表 ----------
    def list_matches(
        self,
        ctx: PermContext,
        position_id: int,
        page: int,
        page_size: int,
        grade_band: Optional[str] = None,
        sort_by: str = "score",
        only_applicants: bool = False,
    ) -> dict:
        pos = self._load_position(position_id)

        q = (
            self.db.query(MatchResult, TalentProfile)
            .join(TalentProfile, TalentProfile.id == MatchResult.profile_id)
            .filter(MatchResult.position_id == position_id)
        )
        # 候选人也要受行级权限约束
        q = apply_scope(q, TalentProfile, ctx)

        if grade_band:
            q = q.filter(MatchResult.grade_band == grade_band)

        # B 方案：仅看应聘本岗位。列表层过滤，不重算、不写库、不改分数。
        # 用 Python 侧判定"期望岗位是否与本岗位对应"，保证规则可解释、可单测。
        if only_applicants:
            candidates = q.all()
            rows = [
                (mr, p) for mr, p in candidates
                if expectation_matches(pos.name, p.expect_position)
            ]
            total = len(rows)
            rows = rows[(page - 1) * page_size:page * page_size]
        else:
            if sort_by == "shortfalls":
                q = q.order_by(MatchResult.total_score.asc())
            else:
                q = q.order_by(MatchResult.total_score.desc())
            total = q.count()
            rows = q.offset((page - 1) * page_size).limit(page_size).all()

        items = []
        for mr, p in rows:
            shortfall_count = sum(
                1 for b in (mr.breakdown or [])
                if b.get("actual") is not None
                and b.get("expect") is not None
                and float(b["expect"]) - float(b["actual"]) >= 0.3
            )
            items.append({
                "matchId": str(mr.id),
                "profileId": str(p.id),
                "name": p.name,
                "city": p.city,
                "latestCompany": p.latest_company,
                "highestEdu": p.highest_edu,
                "workYears": float(p.work_years) if p.work_years is not None else None,
                "gradeBand": mr.grade_band,
                "shortfallCount": shortfall_count,
                "dataAsOf": mr.data_as_of.isoformat() if mr.data_as_of else None,
                # B 方案：暴露期望岗位，界面可直接看出"这个人想应聘什么"
                "expectPosition": p.expect_position,
                "expectMatches": expectation_matches(pos.name, p.expect_position),
            })

        # 被排除人数：同岗位下，有档案但无 match_result 的（硬性不过）
        excluded_count = self._count_excluded(ctx, position_id)

        # 本岗位期望对口人数（不分页、不受开关影响），供界面提示"有多少人真正想应聘"
        applicant_count = sum(
            1 for mr, p in q.all()
            if expectation_matches(pos.name, p.expect_position)
        ) if not only_applicants else total

        return {
            "list": items,
            "total": total,
            "page": page,
            "pageSize": page_size,
            "excludedCount": excluded_count,
            "applicantCount": applicant_count,
            "onlyApplicants": only_applicants,
        }

    def _count_excluded(self, ctx: PermContext, position_id: int) -> int:
        scope_q = self.db.query(TalentProfile.id).filter(
            TalentProfile.deleted_at.is_(None),
            TalentProfile.status.in_(["active", "incomplete"]),
        )
        scope_q = apply_scope(scope_q, TalentProfile, ctx)
        scope_ids = [r[0] for r in scope_q.all()]
        if not scope_ids:
            return 0
        matched_ids = {
            r[0] for r in self.db.query(MatchResult.profile_id)
            .filter(MatchResult.position_id == position_id,
                    MatchResult.profile_id.in_(scope_ids)).all()
        }
        return len([i for i in scope_ids if i not in matched_ids])

    # ---------- 3.7 详情 ----------
    def get_detail(self, ctx: PermContext, match_id: int) -> dict:
        mr = self.db.query(MatchResult).get(match_id)
        if not mr:
            raise AppException(status_code=404, detail="匹配记录不存在", code="40401")

        # 候选人权限：行级不可见 → 404（防泄露存在性）
        q = self.db.query(TalentProfile).filter(
            TalentProfile.id == mr.profile_id, TalentProfile.deleted_at.is_(None)
        )
        q = apply_scope(q, TalentProfile, ctx)
        prof = q.first()
        if not prof:
            raise AppException(status_code=404, detail="匹配记录不存在", code="40401")

        pos = self._load_position(mr.position_id)
        breakdown = mr.breakdown or []

        # 数据陈旧天数
        age_days = None
        if mr.data_as_of:
            age_days = (date.today() - mr.data_as_of).days

        shortfalls = []
        for b in breakdown:
            if b.get("actual") is None or b.get("expect") is None:
                continue
            delta = Decimal(str(b["expect"])) - Decimal(str(b["actual"]))
            if delta > 0:
                shortfalls.append({
                    "dimCode": b["dimCode"],
                    "dimName": b.get("dimName") or DIM_NAMES.get(b["dimCode"], b["dimCode"]),
                    "delta": round(float(delta), 2),
                    "level": to_gap_level(delta),
                })
        shortfalls.sort(key=lambda x: -x["delta"])

        # 硬性门槛明细：重算一次（不落库，避免存冗余快照）
        _, _, gate_detail = self.check_hard_gates(pos, prof)

        hits = self._matched_skills(pos, prof)
        bonus_total = float(mr.skill_bonus or 0)

        return {
            "matchId": str(mr.id),
            "profileId": str(mr.profile_id),
            "positionId": str(mr.position_id),
            "positionName": pos.name,
            "totalScore": float(mr.total_score) if mr.total_score is not None else None,
            "gradeBand": mr.grade_band,
            "hardGates": gate_detail,
            "dimensions": [
                {
                    **{k: b.get(k) for k in ("dimCode", "dimName", "actual", "expect", "minScore", "weight", "contribution", "dataAsOf")},
                    "dataAgeDays": age_days,
                }
                for b in breakdown
            ],
            "skillBonus": {
                "total": bonus_total,
                "cap": SKILL_BONUS_CAP,
                "hits": [{"skill": s, "bonus": SKILL_BONUS_PER} for s in hits],
            },
            "shortfalls": shortfalls[:3],
            "weightVersion": mr.weight_version,
            "formula": (
                f"能力分 {float(mr.ability_score or 0)} × 0.9 + 技能 {bonus_total} = "
                f"{float(mr.total_score or 0)}"
            ),
        }
