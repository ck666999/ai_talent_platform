"""
FastAPI 主入口
注册所有路由、中间件、异常处理器
"""
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings, assert_production_ready
from app.exceptions import (
    AppException,
    app_exception_handler,
    http_exception_handler,
    validation_exception_handler,
    unhandled_exception_handler,
)
from app.routers import auth, users, role, dept, log, h5, sms, export
from app.routers import talent, tags
from app.routers import position, match
from app.routers import exam
from app.routers import workbench
from app.routers import kb
from app.routers import bi
from app.routers import orch, agent, agent_memory, graph

logger = logging.getLogger(__name__)


async def _scheduler_loop() -> None:
    """M7 内置调度循环：每分钟扫一次。

    三类工作：
      1. 超时扫描：running 且超过类型超时的任务标记 interrupted
      2. 失败重试：1/5/15 分钟递增，上限 3 次；数据不足不重试
      3. T3 季度定时：季度首日自动创建全公司盘点
    run_scheduler 是同步阻塞的（DB 操作），放到线程里跑，不堵事件循环。
    """
    from app.db.session import SessionLocal
    from app.services.orch_scheduler import run_scheduler

    interval = max(10, settings.SCHEDULER_INTERVAL_SEC)

    # 服务重启时先扫一次：把上次崩溃留下的「执行中」僵尸任务标记为中断（M7.5-附：不自动重跑）
    try:
        await asyncio.to_thread(run_scheduler)
        logger.info("[scheduler] 启动首次扫描完成")
    except Exception as exc:  # 调度失败不能拖垮主服务
        logger.warning("[scheduler] 启动首次扫描失败：%s", exc)

    while True:
        try:
            await asyncio.sleep(interval)
            result = await asyncio.to_thread(run_scheduler)
            retry = (result or {}).get("retry") or {}
            timeout = (result or {}).get("timeout") or {}
            if retry.get("retried") or timeout.get("interrupted"):
                logger.info("[scheduler] %s", result)
        except asyncio.CancelledError:
            logger.info("[scheduler] 已停止")
            raise
        except Exception as exc:
            logger.warning("[scheduler] 本轮调度异常：%s", exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    task: Optional[asyncio.Task] = None
    if settings.SCHEDULER_ENABLED:
        task = asyncio.create_task(_scheduler_loop())
        logger.info("M7 调度器已启动（间隔 %ss）", settings.SCHEDULER_INTERVAL_SEC)
    else:
        logger.info("M7 调度器已关闭（SCHEDULER_ENABLED=false）")

    # RAG v2：后台预热本地 Qwen3 向量/精排模型。首次加载两个 0.6B 模型
    # （含量化）在本机 CPU 上约需 3~4 分钟，若让第一个用户请求来触发，
    # 页面会像卡死一样；改成启动后异步加载，服务照常可用。
    # 预热期间的问答会自动降级为「规则重排 / LIKE」，就绪后自动走完整链路。
    def _warmup_rag_models() -> None:
        try:
            from app.core.qwen_local import get_embedder, get_reranker, models_available
            if not models_available():
                logger.warning("[rag-v2] 本地 Qwen3 模型文件不齐，跳过预热")
                return
            if settings.EMBED_PROVIDER == "qwen3":
                get_embedder()
                logger.info("[rag-v2] Qwen3-Embedding 预热完成")
            if settings.KB_RERANK_ENABLED:
                get_reranker()
                logger.info("[rag-v2] Qwen3-Reranker 预热完成")
        except Exception as exc:
            logger.warning("[rag-v2] 模型预热失败（检索将自动降级）：%s", exc)

    import threading
    threading.Thread(target=_warmup_rag_models, name="rag-v2-warmup", daemon=True).start()

    yield

    if task:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


# 生产环境配置自检：弱密钥 / 通配 CORS 直接拒绝启动（dev/test 跳过）
assert_production_ready()

app = FastAPI(
    title=settings.APP_NAME,
    version="2.0.0",
    description="AI 数字化人才平台 - 后端 API",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# CORS 中间件：白名单来自配置（逗号分隔），不再使用通配 *
# 注意：allow_credentials=True 与 allow_origins=["*"] 组合会被浏览器拒绝，
# 生产环境由 assert_production_ready() 强制要求具体域名。
_cors_origins = [o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 操作审计中间件：对 POST/PUT/PATCH/DELETE 统一落 sys_operation_log。
# 放在 CORS 之后添加（即包在 CORS 外层），保证被 CORS 拒绝的跨域请求也能留痕。
from app.core.audit import AuditMiddleware  # noqa: E402

app.add_middleware(AuditMiddleware)

# [M1-OPT-001] 响应压缩：对大于 500 字节的响应启用 gzip，减少列表接口带宽占用。
# 最后添加 → 位于中间件栈最外层，保证 CORS/审计产出的响应也被压缩。
from starlette.middleware.gzip import GZipMiddleware  # noqa: E402

app.add_middleware(GZipMiddleware, minimum_size=500)

# 异常处理器
# 注意：AppException 必须单独注册。Starlette 按 type(exc).__mro__ 找 handler，
# 只注册 HTTPException 时 AppException(code="40401") 会被转成 code=404，
# 前端拿不到业务错误码，只能靠 message 猜。
app.add_exception_handler(AppException, app_exception_handler)
app.add_exception_handler(Exception, unhandled_exception_handler)
app.add_exception_handler(HTTPException, http_exception_handler)
# 参数校验失败统一转 400 {code:40000,...}（不注册会走 FastAPI 默认 422，破坏响应契约）
app.add_exception_handler(RequestValidationError, validation_exception_handler)

# 注册路由
app.include_router(auth.router, prefix="/api/v1")
app.include_router(users.router, prefix="/api/v1")
app.include_router(role.router, prefix="/api/v1")
app.include_router(dept.router, prefix="/api/v1")
app.include_router(log.router, prefix="/api/v1")
app.include_router(h5.router, prefix="/api/v1")
app.include_router(sms.router, prefix="/api/v1")
app.include_router(export.router, prefix="/api/v1")
# 导出产物下载
from app.routers import files as files_router
from typing import Optional
app.include_router(files_router.router, prefix="/api/v1")
# M2 人才档案与画像
app.include_router(talent.router, prefix="/api/v1")
app.include_router(tags.router, prefix="/api/v1")
# M6 岗位匹配与培训
app.include_router(position.router, prefix="/api/v1")
app.include_router(match.router, prefix="/api/v1")
# M5 智能测评
app.include_router(exam.router, prefix="/api/v1")
# M8 智能工作台
app.include_router(workbench.router, prefix="/api/v1")
# M3 知识库
app.include_router(kb.router, prefix="/api/v1")
# M4 数据决策问数
app.include_router(bi.router, prefix="/api/v1")
# M7 多智能体编排
app.include_router(orch.router, prefix="/api/v1")
# 受控 Agent / 长期记忆 / 关系图谱：独立路由、独立权限、默认关闭
app.include_router(agent.router, prefix="/api/v1")
app.include_router(agent_memory.router, prefix="/api/v1")
app.include_router(graph.router, prefix="/api/v1")
# M1 权限审批流（申请单）
from app.routers import auth_application
app.include_router(auth_application.router, prefix="/api/v1")


@app.get("/health", summary="健康检查")
def health():
    return {"status": "ok", "service": settings.APP_NAME}


@app.post("/api/v1/admin/scheduler/run", summary="手动触发一次 M7 调度（运维排查用）")
def trigger_scheduler():
    """手动跑一轮调度：超时扫描 → 失败重试 → T3 定时。

    生产应只由内部定时器调用；这里保留接口是为了出问题时能立刻验证，
    不必等到下一个分钟点。
    """
    from app.services.orch_scheduler import run_scheduler

    result = run_scheduler()
    return {"code": 0, "message": "success", "data": result}


@app.get("/api/v1/", summary="API 根路径")
def root():
    return {
        "code": 0,
        "message": f"{settings.APP_NAME} API v2.0",
        "data": None,
    }