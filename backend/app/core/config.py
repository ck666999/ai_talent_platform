"""
应用配置 - 从 .env 加载环境变量
严格遵循开发规范文档：所有敏感配置统一放在 .env，代码中不硬编码
"""
from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    # ===== 应用 =====
    APP_NAME: str = "AI数字化人才平台"
    APP_ENV: str = "development"
    APP_DEBUG: bool = True

    # ===== CORS（逗号分隔白名单；生产环境必须显式配置）=====
    CORS_ORIGINS: str = "http://127.0.0.1:5173,http://localhost:5173"

    # H5 邀请链接的前端基地址（HR 创建邀请时拼完整链接用；生产由 .env 覆盖）
    FRONTEND_BASE_URL: str = "http://127.0.0.1:5173"

    # ===== 服务器 =====
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    # ===== 数据库（MySQL 8.0） =====
    MYSQL_HOST: str = "localhost"
    MYSQL_PORT: int = 3306
    MYSQL_USER: str = "talent"
    MYSQL_PASSWORD: str = "talent_dev_pwd"
    MYSQL_DB: str = "talent_db"

    @property
    def DATABASE_URL(self) -> str:
        return (
            f"mysql+pymysql://{self.MYSQL_USER}:{self.MYSQL_PASSWORD}"
            f"@{self.MYSQL_HOST}:{self.MYSQL_PORT}/{self.MYSQL_DB}"
            f"?charset=utf8mb4"
        )

    # ===== 向量数据库（Milvus）=====
    MILVUS_HOST: str = "localhost"
    MILVUS_PORT: int = 19530

    # ===== 缓存（Redis）=====
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_PASSWORD: str = ""

    # ===== 对象存储（MinIO）=====
    MINIO_ENDPOINT: str = "http://localhost:9000"
    MINIO_ACCESS_KEY: str = "minioadmin"
    MINIO_SECRET_KEY: str = "minioadmin123"
    MINIO_BUCKET: str = "talent-files"

    # ===== 安全 =====
    SECRET_KEY: str = "change-this-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 120
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    # 短信验证码 mock：外部短信网关未接，H5 候选人链接联调用固定码
    MOCK_SMS_CODE: str = "123456"

    # ===== 模型（可选，mock 模式下不需要）=====
    LLM_BASE_URL: str = "http://localhost:8000/v1"
    LLM_MODEL: str = "qwen2.5-32b"
    EMBED_MODEL: str = "BAAI/bge-m3"

    # ===== M7 内置调度器 =====
    # 关闭方式：.env 里设 SCHEDULER_ENABLED=false
    # 多实例部署时必须只用其中一个实例开启，否则同一任务会被并发重试
    SCHEDULER_ENABLED: bool = True
    SCHEDULER_INTERVAL_SEC: int = 60  # 扫描间隔（秒）

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


@lru_cache()
def get_settings() -> Settings:
    return Settings()


settings = get_settings()

# 已知弱密钥（仓库里出现过 / 常见示例值），生产环境出现即拒绝启动
WEAK_SECRET_KEYS = {
    "",
    "secret",
    "change-this-in-production",
    "dev-only-change-me-in-production",
    "changeme",
}


def assert_production_ready() -> None:
    """生产环境启动前的配置自检（dev/test 直接跳过）。

    - SECRET_KEY 不能是已知弱值，长度 ≥ 32（否则 JWT 可被伪造）
    - CORS_ORIGINS 必须是具体域名白名单，不能是 *
    """
    if settings.APP_ENV != "production":
        return

    key = (settings.SECRET_KEY or "").strip()
    if key in WEAK_SECRET_KEYS or len(key) < 32:
        raise RuntimeError(
            "生产环境 SECRET_KEY 不安全：不能使用默认/示例值，且长度需 ≥32 位随机串"
        )

    origins = [o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()]
    if not origins or "*" in origins:
        raise RuntimeError(
            "生产环境 CORS_ORIGINS 必须配置为具体域名白名单（逗号分隔），不允许通配 *"
        )

    # 邀请链接直接用这个地址拼接：生产指向 localhost 意味着发给候选人的链接打不开
    base = (settings.FRONTEND_BASE_URL or "").strip().lower()
    if not base or "127.0.0.1" in base or "localhost" in base:
        raise RuntimeError(
            "生产环境 FRONTEND_BASE_URL 必须配置为对外可访问的域名"
            "（当前为本地地址，发出去的候选人链接将无法打开）"
        )