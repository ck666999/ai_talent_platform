"""
字段脱敏与响应裁剪 - M2 D7.1 + 接口契约 2.4/2.5

两条硬规则：
1. 无权限的字段「不存在」，不是值为 null —— null 会让前端以为待补全
2. 列表页永不返回身份证、薪资、详细住址（浏览场景最小必要）
"""
from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from app.core.permission_context import PermContext


# ---------- 基础脱敏 ----------
def mask_phone(phone: Optional[str]) -> Optional[str]:
    """13812345678 -> 138****5678；长度不足则整体打码"""
    if not phone:
        return None
    s = str(phone)
    if len(s) < 7:
        return "*" * len(s)
    return f"{s[:3]}{'*' * (len(s) - 7)}{s[-4:]}"


def mask_email(email: Optional[str]) -> Optional[str]:
    """lisi@example.com -> l***@example.com"""
    if not email:
        return None
    s = str(email)
    if "@" not in s:
        return "***"
    local, domain = s.split("@", 1)
    keep = local[:1] if local else ""
    return f"{keep}{'*' * max(1, len(local) - 1)}@{domain}"


def mask_id_card(no: Optional[str]) -> Optional[str]:
    """440301199506123456 -> 4403**********3456"""
    if not no:
        return None
    s = str(no)
    if len(s) < 8:
        return "*" * len(s)
    return f"{s[:4]}{'*' * (len(s) - 8)}{s[-4:]}"


# ---------- 类型转换（契约：金额字符串、时间 ISO 8601、ID 字符串）----------
def dec2str(v) -> Optional[str]:
    if v is None:
        return None
    if isinstance(v, Decimal):
        return format(v, "f")
    return str(v)


def dt2iso(v) -> Optional[str]:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.astimezone().isoformat() if v.tzinfo else v.isoformat() + "+08:00"
    if isinstance(v, date):
        return v.isoformat()
    return str(v)


def is_self(ctx: PermContext, profile) -> bool:
    """目标档案是否为当前用户本人（员工/候选人本人）"""
    return ctx.profile_id is not None and int(profile.id) == ctx.profile_id


# ---------- 列表项（2.4）----------
def build_list_item(p, ctx: PermContext, match_grade: Optional[str] = None) -> dict:
    """
    列表页：不含身份证、薪资、详细住址。
    手机号按角色决定明文/脱敏，字段名带 Masked 后缀表示脱敏。
    """
    item = {
        "id": str(p.id),
        "name": p.name,
        "subjectType": p.subject_type,
        "status": p.status,
        "city": p.city,
        "latestCompany": p.latest_company,
        "latestPosition": p.latest_position,
        "highestEdu": p.highest_edu,
        "major": p.major,
        "matchGrade": match_grade,
        "updatedAt": dt2iso(p.updated_at),
    }

    own = is_self(ctx, p)
    if own or ctx.can_see_l2_plain():
        # 明文：用 phone；同时保留 phoneMasked 便于前端统一渲染
        item["phoneMasked"] = mask_phone(p.phone)
    else:
        item["phoneMasked"] = mask_phone(p.phone)
    return item


# ---------- 详情（2.5）----------
def build_detail(
    p,
    ctx: PermContext,
    work_exps: Optional[list] = None,
    edus: Optional[list] = None,
    tags: Optional[list] = None,
) -> dict:
    """
    详情页按角色裁剪：
      - 管理员/HR负责人：身份证明文、薪资明文、详细地址
      - HR专员：无身份证、无薪资、有区、手机号明文
      - 业务负责人：无身份证、无薪资、有区、手机号脱敏
      - 本人：全明文
    """
    own = is_self(ctx, p)
    plain_l2 = own or ctx.can_see_l2_plain()
    plain_l3 = own or ctx.can_see_l3_plain()
    show_salary = own or ctx.can_see_salary()

    basic = {
        "gender": p.gender,
        "birthMonth": p.birth_month,
        "city": p.city,
    }
    # 手机号：本人或 L2 权限明文，否则脱敏
    if plain_l2:
        basic["phone"] = p.phone
        basic["email"] = p.email
    else:
        basic["phoneMasked"] = mask_phone(p.phone)
        basic["emailMasked"] = mask_email(p.email)

    # 身份证：明文键名 idCard，脱敏键名 idCardMasked，无权限则两个键都不出现
    from app.utils.crypto import reveal_field
    if plain_l3:
        revealed = reveal_field(p.id_card_enc)
        if revealed:
            basic["idCard"] = revealed
    elif ctx.is_hr_specialist or ctx.is_biz_lead:
        pass  # HR 专员 / 业务负责人：不返回，连脱敏值都不给（减少 UI 噪音，M1.3）

    work = {
        "hasWorkExp": bool(p.has_work_exp),
        "workYears": float(p.work_years) if p.work_years is not None else None,
        "latestCompany": p.latest_company,
        "latestPosition": p.latest_position,
        "industry": p.industry,
        "experiences": [
            {
                "company": e.company,
                "position": e.position,
                "industry": e.industry,
                "startMonth": e.start_month,
                "endMonth": e.end_month,
                "isCurrent": bool(e.is_current),
                "description": e.description,
            }
            for e in (work_exps or [])
        ],
    }

    expectation = {
        "position": p.expect_position,
        "city": p.expect_city,
        "availableDate": p.available_date.isoformat() if p.available_date else None,
    }
    if show_salary:
        expectation["salaryMin"] = dec2str(p.expect_salary_min)
        expectation["salaryMax"] = dec2str(p.expect_salary_max)
        if own or ctx.can_see_l3_plain():
            expectation["currentSalary"] = dec2str(p.current_salary)

    address = {"city": p.address_city or p.city, "district": p.address_district}
    # 详细住址只有 L3 权限才给
    if plain_l3:
        detail = reveal_field(p.address_detail_enc)
        if detail:
            address["detail"] = detail

    return {
        "id": str(p.id),
        "name": p.name,
        "subjectType": p.subject_type,
        "status": p.status,
        "basic": basic,
        "education": {
            "highestEdu": p.highest_edu,
            "major": p.major,
            "gradMonth": p.grad_month,
            "schools": [
                {
                    "school": e.school, "major": e.major, "degree": e.degree,
                    "startMonth": e.start_month, "endMonth": e.end_month,
                }
                for e in (edus or [])
            ],
        },
        "work": work,
        "expectation": expectation,
        "address": address,
        "tags": tags or [],
        "completeness": float(p.data_completeness) if p.data_completeness is not None else None,
        "parseConfidence": float(p.parse_confidence) if p.parse_confidence is not None else None,
        "fieldConfidence": p.field_confidence or {},
        "dataAsOf": dt2iso(p.updated_at),
        "sourceBatch": p.source_batch,
        "version": p.version,
        "createdAt": dt2iso(p.created_at),
    }
