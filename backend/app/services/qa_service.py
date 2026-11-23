"""
档案问答 - M2 D6.1 / D6.2，接口契约 2.14

【边界（红线）】
只回答「本档案内的事实」：
  - 跨档案比较 → 拒答 not_supported_cross_profile
  - 评价性判断（能力强不强、适不适合） → 拒答 not_evaluative
  - 档案内没有 → 拒答 not_in_profile
答案必须带引用，无引用不返回成功（M2 D6.2）。

【实现说明】
当前为关键词检索式实现，用于打通链路；接入 ai-rag / ai-parse 后
只替换 `_answer` 内部，契约与拒答策略不变。
"""
import re
from typing import Optional

from sqlalchemy.orm import Session

from app.models.talent_profile import TalentProfile
from app.models.talent_work_exp import TalentWorkExp
from app.models.talent_edu import TalentEdu
from app.models.talent_skill import TalentSkill

# 跨档案比较信号
CROSS_PROFILE_PATTERNS = [
    r"谁(更|最)", r"哪(个|位)人?更", r"对比", r"比较一下", r"和.{1,6}比",
    r"两人", r"他们中", r"排名", r"排序",
]
# 评价性判断信号
EVALUATIVE_PATTERNS = [
    r"怎么样", r"好不好", r"强不强", r"行不行", r"适合", r"推荐吗",
    r"能力如何", r"水平如何", r"值不值得", r"靠谱吗", r"优秀吗",
]


def _stopwords(q: str) -> list[str]:
    """把问题切成关键词：去掉疑问词与虚词，保留 2 字以上中文与英文技术词"""
    q = re.sub(r"[？?。，,！!、\s]+", " ", q)
    tokens = re.findall(r"[A-Za-z][A-Za-z0-9+#.]{1,}|[\u4e00-\u9fa5]{2,}", q)
    stop = {
        "他是", "她有", "是否", "有没", "没有", "什么", "哪些", "这个", "那个",
        "请问", "帮我", "看看", "一下", "经验", "相关", "方面", "情况", "了解",
    }
    return [t for t in tokens if t not in stop]


class QaService:
    def __init__(self, db: Session):
        self.db = db

    def ask(self, profile: TalentProfile, question: str) -> dict:
        q = question.strip()

        # ---- 边界一：跨档案比较 ----
        for pat in CROSS_PROFILE_PATTERNS:
            if re.search(pat, q):
                return {
                    "refused": True,
                    "reason": "not_supported_cross_profile",
                    "answer": "系统不支持跨档案比较，仅可回答当前档案内的事实。",
                    "citations": [],
                    "confidence": None,
                }

        # ---- 边界二：评价性判断 ----
        for pat in EVALUATIVE_PATTERNS:
            if re.search(pat, q):
                return {
                    "refused": True,
                    "reason": "not_evaluative",
                    "answer": "系统不做能力评价或录用建议，仅提供档案内已记录的事实。",
                    "citations": [],
                    "confidence": None,
                }

        # ---- 事实检索 ----
        hit = self._answer(profile, q)
        if hit is None:
            return {
                "refused": True,
                "reason": "not_in_profile",
                "answer": "档案内未提及该信息。",
                "citations": [],
                "confidence": None,
            }

        answer, citations, score = hit
        return {
            "refused": False,
            "answer": answer,
            "citations": citations,
            "confidence": score,
        }

    # ---------- 内部 ----------
    def _answer(self, p: TalentProfile, q: str):
        keywords = _stopwords(q)
        if not keywords:
            return None

        # 1) 工作经历描述（信息密度最高，优先匹配）
        exps = (
            self.db.query(TalentWorkExp)
            .filter(TalentWorkExp.profile_id == p.id, TalentWorkExp.deleted_at.is_(None))
            .all()
        )
        best = None
        best_score = 0.0
        for e in exps:
            text = f"{e.company or ''} {e.position or ''} {e.description or ''}"
            score = self._score(keywords, text)
            if score > best_score:
                best_score = score
                best = e

        if best and best_score >= 0.5:
            period = f"{best.start_month or '?'} 至 {best.end_month or '至今'}"
            desc = (best.description or "").strip()
            answer = f"有。{period} 在 {best.company or '—'} 任 {best.position or '—'}"
            if desc:
                answer += f"，{desc[:80]}"
            return (
                answer,
                [{
                    "section": "work_experience",
                    "refId": f"we_{best.id}",
                    "snippet": desc or f"{best.company} {best.position}",
                }],
                round(min(0.95, 0.55 + best_score * 0.4), 2),
            )

        # 2) 技能
        skills = (
            self.db.query(TalentSkill)
            .filter(TalentSkill.profile_id == p.id, TalentSkill.deleted_at.is_(None))
            .all()
        )
        for s in skills:
            if self._score(keywords, s.skill_name or "") >= 0.5:
                return (
                    f"档案中记录了技能「{s.skill_name}」"
                    + (f"，熟练度 {s.level}" if s.level else "")
                    + "。",
                    [{
                        "section": "skill",
                        "refId": f"sk_{s.id}",
                        "snippet": s.skill_name,
                    }],
                    0.85,
                )

        # 3) 教育
        edus = (
            self.db.query(TalentEdu)
            .filter(TalentEdu.profile_id == p.id, TalentEdu.deleted_at.is_(None))
            .all()
        )
        for e in edus:
            text = f"{e.school or ''} {e.major or ''} {e.degree or ''}"
            if self._score(keywords, text) >= 0.5:
                return (
                    f"教育经历：{e.school or '—'} {e.major or ''} {e.degree or ''}"
                    f"（{e.start_month or '?'} 至 {e.end_month or '?'}）。",
                    [{
                        "section": "education",
                        "refId": f"te_{e.id}",
                        "snippet": text.strip(),
                    }],
                    0.85,
                )

        # 4) 基本字段
        field_map = {
            "学历": ("highest_edu", p.highest_edu, "education"),
            "专业": ("major", p.major, "education"),
            "城市": ("city", p.city, "basic"),
            "现居": ("city", p.city, "basic"),
            "公司": ("latest_company", p.latest_company, "basic"),
            "职位": ("latest_position", p.latest_position, "basic"),
            "岗位": ("latest_position", p.latest_position, "basic"),
            "行业": ("industry", p.industry, "basic"),
            "年限": ("work_years", p.work_years, "basic"),
            "薪资": ("expect_salary_min", p.expect_salary_min, "expectation"),
            "到岗": ("available_date", p.available_date, "expectation"),
        }
        for kw, (field, value, section) in field_map.items():
            if kw in q and value not in (None, ""):
                return (
                    f"档案中记录：{kw}为 {value}。",
                    [{
                        "section": section,
                        "refId": f"tp_{field}",
                        "snippet": f"{field}={value}",
                    }],
                    0.9,
                )

        return None

    @staticmethod
    def _score(keywords: list[str], text: str) -> float:
        if not text:
            return 0.0
        t = text.lower()
        hits = sum(1 for k in keywords if k.lower() in t)
        return hits / max(len(keywords), 1)
