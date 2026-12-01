"""
M5 测评 Schema - 对应接口清单 45-54（接口设计文档）
请求/响应形状按确认单 M5.1-M5.7 的决议定义
"""
from typing import Optional, List
from pydantic import BaseModel, Field, model_validator


# ---------- 45/46 题库 ----------
class QuestionOptionIn(BaseModel):
    key: str = Field(..., max_length=2, description="A/B/C/D")
    content: str


class QuestionCreateRequest(BaseModel):
    category: str = Field(..., description="tech|sales|function|management")
    qtype: str = Field(..., description="single|multiple|judge|subjective")
    difficulty: str = Field(..., description="easy|medium|hard")
    stem: str = Field(..., min_length=1)
    answer: Optional[str] = Field(None, description="单选=A；多选=A,C；判断=正确/错误；主观题=参考答案")
    knowledgePoint: Optional[str] = None
    dimCode: Optional[str] = Field(None, description="六维之一，必填才能算能力画像")
    score: float = Field(5.0, gt=0, le=100)
    options: List[QuestionOptionIn] = Field(default_factory=list)


# ---------- 47 组卷 ----------
class PaperGenerateRequest(BaseModel):
    category: str
    questionCount: int = Field(10, ge=3, le=100)
    name: Optional[str] = None
    # 难度比例：默认 5:3:2（M5.4）；三档显式传入，总和须≈1（±0.05 容差）
    easyRatio: float = Field(0.5, ge=0, le=1)
    mediumRatio: float = Field(0.3, ge=0, le=1)
    hardRatio: float = Field(0.2, ge=0, le=1)
    includeSubjective: bool = Field(True, description="是否包含主观题（有主观题则需复核）")

    @model_validator(mode="after")
    def _check_ratio_sum(self):
        total = self.easyRatio + self.mediumRatio + self.hardRatio
        if not (0.95 <= total <= 1.05):
            raise ValueError(
                f"难度比例之和须≈1（当前 easy+medium+hard={total:.2f}）"
            )
        return self


# ---------- 48 发起测评 ----------
class TaskCreateRequest(BaseModel):
    batchName: str = Field(..., max_length=64)
    paperId: Optional[str] = None
    category: Optional[str] = Field(None, description="未传 paperId 时按类别自动组卷")
    questionCount: int = Field(10, ge=3, le=100)
    profileIds: List[str] = Field(..., min_length=1)
    deadlineAt: Optional[str] = None
    force: bool = Field(False, description="跳过 90 天冷却期（HR 指派场景，M5.6）")


# ---------- 50 提交答卷 ----------
class AnswerItem(BaseModel):
    questionId: str
    answer: Optional[str] = None


class TaskSubmitRequest(BaseModel):
    token: str
    answers: List[AnswerItem] = Field(default_factory=list)
    durationSec: Optional[int] = Field(None, ge=0)
    switchCount: int = Field(0, ge=0, description="切屏次数，只记录不判无效")


# ---------- 52 复核 ----------
class ReviewScoreItem(BaseModel):
    questionId: str
    score: float = Field(..., ge=0)
    reason: Optional[str] = None


class ReviewSubmitRequest(BaseModel):
    scores: List[ReviewScoreItem] = Field(default_factory=list)
    reason: Optional[str] = None


# ---------- 53 确认评级 ----------
class RatingConfirmRequest(BaseModel):
    grade: Optional[str] = Field(None, description="S|A|B|C|D；不传则沿用系统评级")
    reason: Optional[str] = Field(None, description="与系统评级不同时必须填写")
