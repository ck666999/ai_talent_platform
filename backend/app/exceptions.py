"""
统一异常处理
"""
import logging

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from app.core.config import settings
from typing import Optional

logger = logging.getLogger("app.error")


class AppException(HTTPException):
    """应用自定义异常基类"""
    def __init__(self, status_code: int, detail: str, code: Optional[str] = None):
        super().__init__(status_code=status_code, detail=detail)
        self.code = code or f"{status_code}00"


async def app_exception_handler(request: Request, exc: AppException):
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "code": exc.code,
            "message": exc.detail,
            "data": None,
        },
    )


async def http_exception_handler(request: Request, exc: HTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "code": exc.status_code,
            "message": exc.detail,
            "data": None,
        },
    )


async def validation_exception_handler(request: Request, exc: Exception):
    # 首个字段错误的具体原因直接作为 message 返回（如"初始口令须同时包含字母和数字"），
    # 只回"参数校验失败"会让调用方无从判断。
    detail_msg = "参数校验失败"
    try:
        errs = getattr(exc, "errors", lambda: [])()
        if errs:
            raw = str(errs[0].get("msg") or "")
            detail_msg = raw.replace("Value error, ", "") or detail_msg
    except Exception:  # noqa: BLE001 校验异常结构变化时退回通用文案
        pass
    return JSONResponse(
        status_code=400,
        content={
            "code": 40000,
            "message": detail_msg,
            "data": {"errors": str(exc)},
        },
    )


async def unhandled_exception_handler(request: Request, exc: Exception):
    # 必须留栈：否则 500 只剩一句"系统内部错误"，线上无法定位
    logger.exception("未处理异常 %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={
            "code": 50000,
            "message": "系统内部错误",
            "data": None,
        },
    )