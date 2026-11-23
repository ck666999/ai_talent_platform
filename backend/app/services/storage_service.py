"""
对象存储适配层

优先写 MinIO；MinIO 不可用时落本地 ./storage（开发/离线可用），
避免「环境没起就整条导入链路走不通」。
"""
import hashlib
import os
import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.sys_file import SysFile

LOCAL_ROOT = os.path.join(os.getcwd(), "storage")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _ext(filename: str) -> str:
    return os.path.splitext(filename)[1].lower()


def _save_local(data: bytes, object_key: str) -> None:
    path = os.path.join(LOCAL_ROOT, object_key)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def _local_path(object_key: str) -> str:
    return os.path.join(LOCAL_ROOT, object_key)


def _try_minio():
    try:
        from minio import Minio
        client = Minio(
            settings.MINIO_ENDPOINT.replace("http://", "").replace("https://", ""),
            access_key=settings.MINIO_ACCESS_KEY,
            secret_key=settings.MINIO_SECRET_KEY,
            secure=settings.MINIO_ENDPOINT.startswith("https"),
        )
        if not client.bucket_exists(settings.MINIO_BUCKET):
            client.make_bucket(settings.MINIO_BUCKET)
        return client
    except Exception:
        return None


def save_upload(
    db: Session,
    data: bytes,
    filename: str,
    biz_type: str = "resume",
    uploaded_by: Optional[int] = None,
) -> SysFile:
    """保存上传文件，返回 sys_file 记录"""
    digest = _sha256(data)
    ext = _ext(filename)
    object_key = f"{biz_type}/{datetime.now():%Y%m}/{digest[:2]}/{uuid.uuid4().hex}{ext}"

    client = _try_minio()
    if client is not None:
        import io
        client.put_object(
            settings.MINIO_BUCKET, object_key, io.BytesIO(data), len(data),
            content_type="application/octet-stream",
        )
    else:
        _save_local(data, object_key)

    rec = SysFile(
        tenant_id=1,
        biz_type=biz_type,
        biz_id=None,
        object_key=object_key,
        file_name=filename,
        content_type="application/octet-stream",
        size_bytes=len(data),
        sha256=digest,
        uploaded_by=uploaded_by,
    )
    db.add(rec)
    db.flush()
    return rec


def read_object(object_key: str) -> Optional[bytes]:
    """读取文件内容（解析用）"""
    client = _try_minio()
    if client is not None:
        try:
            resp = client.get_object(settings.MINIO_BUCKET, object_key)
            try:
                return resp.read()
            finally:
                resp.close()
                resp.release_conn()
        except Exception:
            pass
    path = _local_path(object_key)
    if os.path.exists(path):
        with open(path, "rb") as f:
            return f.read()
    return None
