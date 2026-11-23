"""
敏感字段加解密（身份证、详细住址）

生产要求：AES-GCM，密钥来自 KMS / 环境变量，不入代码库。
降级策略：未安装 cryptography 时用 base64 + `plain:` 前缀标记，
        并打日志告警——仅允许开发环境，生产必须装 cryptography。
"""
import base64
import hashlib
import logging
from typing import Optional

from app.core.config import settings

logger = logging.getLogger(__name__)

_PREFIX_ENC = "gcm1:"
_PREFIX_PLAIN = "plain:"
_PREFIX_B64 = "b64:"


def _key() -> bytes:
    # 从 SECRET_KEY 派生 32 字节密钥（生产应换成独立 FIELD_ENC_KEY）
    return hashlib.sha256(("field:" + settings.SECRET_KEY).encode()).digest()


def _aes():
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        return AESGCM(_key())
    except Exception:
        return None


def encrypt_field(value: Optional[str]) -> Optional[str]:
    """加密为可存 varchar 的字符串（base64）"""
    if value is None or value == "":
        return None
    aes = _aes()
    if aes is None:
        logger.warning("cryptography 未安装，敏感字段以 base64 明文存储（仅限开发环境）")
        return _PREFIX_PLAIN + base64.b64encode(value.encode()).decode()
    import os
    nonce = os.urandom(12)
    ct = aes.encrypt(nonce, value.encode(), None)
    return _PREFIX_ENC + base64.b64encode(nonce + ct).decode()


def reveal_field(enc: Optional[str]) -> Optional[str]:
    """解密；无法解密时返回 None（宁可少显示，不返回乱码）"""
    if not enc:
        return None
    # MySQL varbinary 列会以 bytes 返回，先统一成 str
    if isinstance(enc, (bytes, bytearray)):
        try:
            enc = enc.decode("utf-8")
        except UnicodeDecodeError:
            return None
    s = str(enc)
    if s.startswith(_PREFIX_PLAIN):
        try:
            return base64.b64decode(s[len(_PREFIX_PLAIN):]).decode()
        except Exception:
            return None
    if s.startswith(_PREFIX_ENC):
        aes = _aes()
        if aes is None:
            return None
        try:
            raw = base64.b64decode(s[len(_PREFIX_ENC):])
            return aes.decrypt(raw[:12], raw[12:], None).decode()
        except Exception:
            return None
    if s.startswith(_PREFIX_B64):
        try:
            return base64.b64decode(s[len(_PREFIX_B64):]).decode()
        except Exception:
            return None
    # 兼容历史明文数据
    return s


def mask_revealed(value: Optional[str]) -> Optional[str]:
    """先解密再脱敏，用于「有脱敏展示需求但无明文权限」的场景"""
    from app.utils.masking import mask_id_card
    return mask_id_card(reveal_field(value))
