"""
候选人临时链接路由 - 对应接口契约 1.13 / RTM R-006 R-007
POST /h5/sms/send       获取验证码（无需登录）
POST /h5/token          链接换 token（无需登录）
GET  /h5/profile        候选人查看本人档案摘要（token 需 scope=candidate）
PUT  /h5/profile        候选人自助补录字段（仅 purpose=fill_profile）
POST /h5/upload         候选人自助上传简历（同一解析管线，回填本人档案）
GET  /h5/upload/{id}    候选人轮询自己上传的解析进度

候选人端与员工端鉴权完全隔离：候选 token 只能用 /h5/*，
员工 token 也不能访问 /h5/*（scope 校验）。
AppException 由全局异常处理器统一转成 {code, message, data} JSON。
"""
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Header, UploadFile
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.deps import (
    get_candidate_profile, get_candidate_purpose, require_candidate_purpose,
)
from app.services.h5_service import H5Service
from app.schemas.h5 import (
    H5FillRequest, H5SmsSendRequest, H5TokenRequest, H5TokenResponse, ApiResponse,
)

router = APIRouter(prefix="/h5", tags=["候选人临时链接"])


@router.post("/sms/send", summary="候选人获取验证码")
def h5_sms_send(req: H5SmsSendRequest, db: Session = Depends(get_db)):
    """候选人点「获取验证码」：校验邀请有效后下发动态码（mock 只落本地消息表）。"""
    data = H5Service(db).send_sms_code(invite_token=req.invite_token, phone=req.phone)
    return ApiResponse(code=0, data=data)


@router.post("/token", response_model=H5TokenResponse, summary="候选人链接换 token")
def h5_token(
    req: H5TokenRequest,
    db: Session = Depends(get_db),
):
    """候选人用 HR 发送的临时链接换取访问 token。
    权限：链接有效（无需登录）
    失效/过期/手机不符/验证码错误 → HTTP 401（AppException 全局处理）
    """
    result = H5Service(db).exchange_token(
        invite_token=req.invite_token,
        phone=req.phone,
        sms_code=req.sms_code,
    )
    return H5TokenResponse(code=0, message="success", data=result, trace_id=None)


@router.get("/profile", summary="候选人查看本人档案摘要")
def h5_profile(
    profile=Depends(get_candidate_profile),
    purpose=Depends(get_candidate_purpose),
):
    """候选人自查：只返回本人档案的摘要事实，手机号脱敏，不含身份证/薪资/住址。"""
    phone = profile.phone or ""
    return ApiResponse(code=0, data={
        "profileId": str(profile.id),
        # 用途由服务端签发，前端据此决定展示补录表单还是上传区
        "purpose": purpose,
        "name": profile.name,
        "phoneMasked": f"{phone[:3]}****{phone[-4:]}" if len(phone) >= 7 else "",
        "status": profile.status,
        "highestEdu": profile.highest_edu,
        "major": profile.major,
        "latestCompany": profile.latest_company,
        "latestPosition": profile.latest_position,
        "workYears": float(profile.work_years) if profile.work_years is not None else None,
        "city": profile.city,
        # 完整度字段名为 data_completeness；数据时效沿用 updated_at（与员工端详情口径一致）
        "completeness": float(profile.data_completeness) if profile.data_completeness is not None else None,
        "dataAsOf": profile.updated_at.isoformat() if profile.updated_at else None,
        # 可补录字段当前值：仅 fill_profile 用途下发；只含非敏感字段
        # （手机号维持脱敏、薪资/住址不下发）
        "fillable": ({
            "email": profile.email,
            "city": profile.city,
            "gender": profile.gender,
            "birthMonth": profile.birth_month,
            "highestEdu": profile.highest_edu,
            "major": profile.major,
            "gradMonth": profile.grad_month,
            "latestCompany": profile.latest_company,
            "latestPosition": profile.latest_position,
            "workYears": float(profile.work_years) if profile.work_years is not None else None,
            "industry": profile.industry,
            "position": profile.expect_position,
            "expectCity": profile.expect_city,
            "availableDate": profile.available_date.isoformat() if profile.available_date else None,
        } if purpose == "fill_profile" else None),
    })


@router.put("/profile", summary="候选人自助补录档案字段")
def h5_fill_profile(
    payload: H5FillRequest,
    profile=Depends(get_candidate_profile),
    _purpose=Depends(require_candidate_purpose("fill_profile")),
    db: Session = Depends(get_db),
):
    """仅 fill_profile 用途的链接可调用；只写白名单字段并重算完整度/L2 状态。
    upload_resume 链接调用一律 403（用途由服务端签发在 token 里，客户端无法伪造）。
    """
    data = H5Service(db).fill_profile(profile, payload)
    return ApiResponse(code=0, data=data)


@router.post("/upload", summary="候选人自助上传简历")
def h5_upload(
    background: BackgroundTasks,
    files: List[UploadFile] = File(..., description="简历文件，单次 ≤3 个"),
    profile=Depends(get_candidate_profile),
    db: Session = Depends(get_db),
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
):
    """R-007 自助入口：走与 HR 批量导入同一 parser_service 管线。
    解析结果只回填本人档案的空字段，不覆盖已有值，不新建档案。
    格式/大小/空文件逐个校验，不合格的进 rejectedList 不中断其余文件。

    幂等：前端 axios 对每个 POST 自动带 Idempotency-Key，
    网络重试/连点时同 key 直接返回首次响应，不重复落文件与解析任务。
    """
    from app.core.idempotency import run_idempotent

    def _do():
        return H5Service(db).self_upload(profile, files, background)

    data = run_idempotent(db, idempotency_key, int(profile.id), "h5.self_upload", _do)
    return ApiResponse(code=0, data=data)


@router.get("/upload/{task_id}", summary="候选人轮询本人上传的解析进度")
def h5_upload_status(
    task_id: int,
    profile=Depends(get_candidate_profile),
    db: Session = Depends(get_db),
):
    """只能查本人的任务；查他人的一律 404（不暴露存在性）。"""
    data = H5Service(db).self_upload_status(profile, task_id)
    return ApiResponse(code=0, data=data)


