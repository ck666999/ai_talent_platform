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
    # MILVUS_ENDPOINT 两种形态：
    #   服务器模式：http://localhost:19530（MILVUS_HOST/PORT 保留兼容）
    #   嵌入式模式（milvus-lite，Python>=3.10，本地开发/测试）：本地文件路径
    MILVUS_ENDPOINT: str = "http://localhost:19530"
    MILVUS_HOST: str = "localhost"
    MILVUS_PORT: int = 19530
    MILVUS_COLLECTION: str = "kb_chunks"
    # 向量索引类型：milvus-lite 嵌入式下 HNSW 索引文件在 Windows 中文路径会落盘失败，
    # 本地开发改用 FLAT（小规模切片暴力检索足够）；Milvus 服务器生产仍用 HNSW。
    MILVUS_INDEX_TYPE: str = "HNSW"
    # 知识库向量检索开关：false=保持 MySQL LIKE 关键词降级模式（既有回归基线）
    KB_VECTOR_SEARCH: bool = False
    # 向量检索最低置信度（相似度过滤）：openai(语义模型) 经 61 条自造标注样本标定为 0.54
    # （负例最高 0.536、正例次低 0.5406，0.54 是正负例最优分离点：
    #   0.5 会放行 4 条库外问题违反"无高置信必须拒答"红线；0.55 误杀 5 条真实相关问题。
    #  评测脚本 tests/kb_golden_eval.py；正式验收须用甲方 60 题重新标定）。
    # hash 开发向量无语义能力，short query vs 长切片典型相似度 ~0.1-0.3，阈值须下调
    VECTOR_MIN_SCORE_SEMANTIC: float = 0.54
    VECTOR_MIN_SCORE_HASH: float = 0.05

    # ===== 知识问答答案生成策略 =====
    # rule=保持现有模板拼接（默认，零行为变化）；llm=命中后尝试受约束大模型重组，失败自动回退。
    KB_ANSWER_MODE: str = "rule"
    KB_ANSWER_MODEL: str = "qwen2.5:7b-instruct"
    KB_LLM_PROMPT_VERSION: str = "grounded-v1"
    KB_LLM_TIMEOUT_SEC: float = 20.0
    # 答案仅要求 2-4 句 + 引用 ID，短输出即可；过大值会显著拖慢 CPU 本地模型
    KB_LLM_MAX_TOKENS: int = 160
    KB_LLM_TEMPERATURE: float = 0.1
    KB_LLM_MAX_CONTEXT_CHARS: int = 5000
    # 答案中的阿拉伯数字必须出现在引用切片中，否则视为越界并回退规则答案。
    KB_LLM_STRICT_NUMBER_CHECK: bool = True
    # 未命中时优先用向量低分结果生成 approximateClauses；关闭则退回前缀 LIKE。
    KB_APPROX_USE_VECTOR: bool = True

    # ===== Embedding（向量检索开启时生效）=====
    # openai=调用 LLM_BASE_URL 的 /embeddings（生产，vLLM bge-m3）
    # hash=开发用确定性 n-gram 哈希向量（无 GPU/模型也能端到端验证链路，禁用于生产）
    EMBED_PROVIDER: str = "hash"
    EMBED_DIM: int = 1024
    EMBED_BATCH_SIZE: int = 32

    # ===== 缓存（Redis）=====
    # 后端开关：local=进程内 dict（默认，零依赖）；redis=本地/远程 Redis。
    # Redis 不可用时自动回退到 local，缓存永远不会成为故障源。
    CACHE_BACKEND: str = "local"
    CACHE_KEY_PREFIX: str = "talent:cache:v1:"
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_DB: int = 0
    REDIS_PASSWORD: str = ""
    REDIS_SOCKET_TIMEOUT: float = 1.0
    REDIS_CONNECT_TIMEOUT: float = 1.0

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
    # ===== 短信验证码 =====
    # 动态 6 位码；库里只存加盐哈希，明文仅通过短信发送。
    # 开发/测试环境把 dev_code 写进 sms_message，供系统「短信消息」页查看。
    SMS_CODE_TTL: int = 300          # 5 分钟有效
    SMS_RESEND_SECONDS: int = 60     # 同一邀请重发间隔
    SMS_MAX_PER_HOUR: int = 5        # 同一手机号每小时上限
    SMS_MAX_ATTEMPTS: int = 5        # 同一验证码最多尝试次数
    SMS_DEV_SHOW_CODE: bool = True   # 仅非生产环境生效，生产强制脱敏

    # ===== 短信网关 =====
    # mock：只写 sms_message（系统消息页可见），不调用外部服务；
    # aliyun/tencent：预留真实网关，配置齐备后由 SmsService 调用。
    SMS_PROVIDER: str = "mock"
    SMS_ACCESS_KEY: str = ""
    SMS_SECRET_KEY: str = ""
    SMS_SIGN_NAME: str = ""
    SMS_TEMPLATE_CODE: str = ""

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

    # H5 验证码必须走真实短信网关；mock 只写本地消息表，候选人收不到短信
    if (settings.SMS_PROVIDER or "").strip().lower() in ("", "mock"):
        raise RuntimeError(
            "生产环境 SMS_PROVIDER 必须配置为真实短信网关（aliyun/tencent），不能用 mock"
        )