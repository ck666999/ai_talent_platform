"""
M8 工作台 Schema - 对应接口契约 3.8（72-77）

响应体里卡片数据随角色/数据源变化，用 dict 承载，
避免 Pydantic 把「本角色没有的卡片」补成 null（同 M2 的约定）。
"""
from typing import Optional, List

from pydantic import BaseModel, Field


# ---------- 74 处理待办 ----------
class TodoHandleRequest(BaseModel):
    action: str = Field(
        ...,
        description=(
            "就地操作类型：confirm_fields|confirm_training|confirm_rating|"
            "confirm_orch|dismiss；其余类型视为「复杂待办」，返回 jumpUrl 由前端跳转"
        ),
    )
    payload: Optional[dict] = None


# ---------- 77 通知开关 ----------
class NoticeSettingRequest(BaseModel):
    dailyDigestEnabled: Optional[bool] = Field(
        None, description="每日 9 点摘要开关；instant 类不接受关闭"
    )
    instantEnabled: Optional[bool] = Field(
        None, description="仅用于回显校验：传 false 会被拒绝（M8.4-附）"
    )


# ---------- 75 全局搜索 ----------
class SearchResultItem(BaseModel):
    type: str
    id: str
    title: str
    subtitle: Optional[str] = None
    extra: Optional[dict] = None
