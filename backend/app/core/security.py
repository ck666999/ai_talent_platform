"""
安全模块 - JWT 认证、密码哈希
严格遵循接口契约：accessToken 2 小时，refreshToken 7 天

【为什么不用 passlib】
passlib 1.7.4 读取 bcrypt.__about__.__version__，在 bcrypt>=4.1 上抛 AttributeError
并进一步触发 "password cannot be longer than 72 bytes"。直接调用 bcrypt 更稳，
也少一层版本耦合。bcrypt 只使用前 72 字节，超长口令按此截断。
"""
from datetime import datetime, timedelta, timezone
from typing import Any, Optional, Union

import bcrypt
from jose import JWTError, jwt

from app.core.config import settings

_BCRYPT_ROUNDS = 12
_MAX_PW_BYTES = 72


def _pw_bytes(password: str) -> bytes:
    return password.encode("utf-8")[:_MAX_PW_BYTES]


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """验证明文密码与哈希是否匹配"""
    if not hashed_password:
        return False
    try:
        return bcrypt.checkpw(_pw_bytes(plain_password), hashed_password.encode("utf-8"))
    except (ValueError, TypeError):
        return False


def get_password_hash(password: str) -> str:
    """生成 bcrypt 哈希（$2b$12$...）"""
    return bcrypt.hashpw(_pw_bytes(password), bcrypt.gensalt(rounds=_BCRYPT_ROUNDS)).decode("utf-8")


def create_access_token(
    subject: Union[str, Any], expires_delta: Optional[int] = None, scope: str = "staff"
) -> str:
    """创建访问令牌（accessToken，默认 2 小时）。
    - scope="staff"：员工/管理端 token，sub=用户名
    - scope="candidate"：候选人 H5 token，sub=profile_id
    带 jti：登出/黑名单按 jti 作废单个 token。"""
    import uuid

    if expires_delta:
        expire = datetime.now(timezone.utc) + timedelta(minutes=expires_delta)
    else:
        expire = datetime.now(timezone.utc) + timedelta(
            minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES
        )
    to_encode = {"exp": expire, "sub": str(subject), "jti": uuid.uuid4().hex, "scope": scope}
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def create_candidate_token(subject: Union[str, Any], purpose: str) -> str:
    """候选人 H5 token：在标准 accessToken 上附服务端签发的用途声明。

    purpose 来自邀请记录（HR 创建时选定），客户端无法伪造；H5 补录接口据此
    区分「补全档案信息」与「上传简历文件」两种用途。
    """
    import uuid

    expire = datetime.now(timezone.utc) + timedelta(
        minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES
    )
    to_encode = {
        "exp": expire, "sub": str(subject), "jti": uuid.uuid4().hex,
        "scope": "candidate", "purpose": purpose,
    }
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def create_refresh_token(subject: Union[str, Any]) -> str:
    """创建刷新令牌（refreshToken，默认 7 天）。
    带 jti：刷新轮换时作废旧 refreshToken，防止重放。"""
    import uuid

    expire = datetime.now(timezone.utc) + timedelta(
        days=settings.REFRESH_TOKEN_EXPIRE_DAYS
    )
    to_encode = {
        "exp": expire,
        "sub": str(subject),
        "type": "refresh",
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_token(token: str) -> Optional[dict]:
    """解码令牌，返回 payload 或 None"""
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except JWTError:
        return None
