"""
路由包 - 导出所有路由模块
"""
from app.routers import auth, users, role, dept, log, h5, sms, export
from app.routers import workbench
from app.routers import kb
from app.routers import bi
from app.routers import orch

__all__ = ["auth", "users", "role", "dept", "log", "h5", "sms", "export", "workbench", "kb", "bi", "orch"]