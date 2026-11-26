"""需要 MySQL 的集成级单元测试：日志留存清理 + 邀请链接服务。

数据库配置与 app.core.config / SessionLocal 同源：环境变量 > backend/.env > 容器默认值。
本地 .env 切换到本机 3306 后测试自动跟随，避免「写旧库、读新库」导致假失败。
"""
import hashlib
import os
from datetime import datetime, timedelta
from pathlib import Path

import pytest

pytest.importorskip("pymysql", reason="pymysql 未安装")


def _db_config() -> dict:
    """环境变量优先，其次读 backend/.env，最后回落到容器默认值（CI 可用环境变量覆盖）。"""
    env = {}
    p = Path(__file__).resolve().parents[2] / ".env"
    if p.exists():
        for ln in p.read_text(encoding="utf-8").splitlines():
            ln = ln.strip()
            if ln and not ln.startswith("#") and "=" in ln:
                k, _, v = ln.partition("=")
                env[k.strip()] = v.strip()
    return {
        "host": os.getenv("MYSQL_HOST", env.get("MYSQL_HOST", "127.0.0.1")),
        "port": int(os.getenv("MYSQL_PORT", env.get("MYSQL_PORT", "3307"))),
        "user": os.getenv("MYSQL_USER", env.get("MYSQL_USER", "talent")),
        "password": os.getenv("MYSQL_PASSWORD", env.get("MYSQL_PASSWORD", "talent_dev_pwd")),
        "database": os.getenv("MYSQL_DB", env.get("MYSQL_DB", "talent_db")),
    }


def _db_available() -> bool:
    try:
        import pymysql

        conn = pymysql.connect(connect_timeout=3, **_db_config())
        conn.close()
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not _db_available(), reason="MySQL 不可用（按环境变量或 backend/.env 探测）")


# ============================================================
# 日志留存清理（R-005）
# ============================================================
def _conn():
    """与 _db_available() / SessionLocal 同一套连接口径。"""
    import pymysql

    return pymysql.connect(charset="utf8mb4", **_db_config())


def _exec(sql):
    conn = _conn()
    with conn.cursor() as cur:
        cur.execute(sql)
        conn.commit()
    conn.close()


def _fetchone(sql):
    conn = _conn()
    with conn.cursor() as cur:
        cur.execute(sql)
        row = cur.fetchone()
    conn.close()
    return row


def test_purge_expired_logs_deletes_old_rows():
    from app.db.session import SessionLocal
    from app.services.orch_scheduler import purge_expired_logs

    _exec("INSERT INTO sys_operation_log (tenant_id, user_id, action, module, target_type, result, created_at) "
          "VALUES (1, 1, 'update', 'm1', 'pytest_purge_probe', 'success', NOW() - INTERVAL 400 DAY)")

    r = purge_expired_logs(SessionLocal(), force=True)
    assert r["ran"] is True
    assert r["deleted"] >= 1
    row = _fetchone("SELECT id FROM sys_operation_log WHERE target_type='pytest_purge_probe'")
    assert row is None

    # force=False 时当日已跑过则跳过
    r2 = purge_expired_logs(SessionLocal())
    assert r2.get("ran") is False


def test_purge_keeps_recent_logs():
    from app.db.session import SessionLocal
    from app.services.orch_scheduler import purge_expired_logs

    _exec("INSERT INTO sys_operation_log (tenant_id, user_id, action, module, target_type, result, created_at) "
          "VALUES (1, 1, 'update', 'm1', 'pytest_keep_probe', 'success', NOW())")
    purge_expired_logs(SessionLocal(), force=True)
    row = _fetchone("SELECT id FROM sys_operation_log WHERE target_type='pytest_keep_probe'")
    assert row is not None
    _exec("DELETE FROM sys_operation_log WHERE target_type='pytest_keep_probe'")


# ============================================================
# 邀请链接服务（契约 1.13）
# ============================================================
@pytest.fixture()
def db_session():
    from app.db.session import SessionLocal

    db = SessionLocal()
    yield db
    db.close()


@pytest.fixture()
def all_scope_ctx():
    from app.core.permission_context import PermContext

    return PermContext(
        user_id=1, username="admin", real_name="系统管理员",
        roles=["sys_admin"], perms={"talent:write"}, scope_type="all",
    )


def _cleanup_invites(profile_id):
    _exec(f"DELETE FROM candidate_invite WHERE profile_id={profile_id}")


def test_create_invite_hash_only(db_session, all_scope_ctx):
    from app.services.h5_service import H5Service

    row = _fetchone("SELECT id, phone FROM talent_profile WHERE subject_type='candidate' "
                    "AND deleted_at IS NULL AND phone<>'' ORDER BY id LIMIT 1")
    pid, phone = row
    _cleanup_invites(pid)

    data = H5Service(db_session).create_invite(all_scope_ctx, pid, "upload_resume")
    raw = data["inviteToken"]
    assert len(raw) >= 24
    assert data["inviteUrl"].endswith(raw)
    assert data["phone"] == phone

    stored = _fetchone(f"SELECT token_hash, expires_at FROM candidate_invite WHERE id={data['inviteId']}")
    assert stored[0] == hashlib.sha256(raw.encode()).hexdigest()
    # 明文绝不落库
    assert raw.encode() not in str(stored).encode()
    assert (stored[1] - datetime.now()).total_seconds() > 6.9 * 86400
    _cleanup_invites(pid)


def test_resend_revokes_old_invite(db_session, all_scope_ctx):
    from app.models.candidate_invite import CandidateInvite
    from app.services.h5_service import H5Service

    row = _fetchone("SELECT id FROM talent_profile WHERE subject_type='candidate' "
                    "AND deleted_at IS NULL AND phone<>'' ORDER BY id LIMIT 1")
    pid = row[0]
    _cleanup_invites(pid)
    svc = H5Service(db_session)

    first = svc.create_invite(all_scope_ctx, pid, "fill_profile")
    second = svc.create_invite(all_scope_ctx, pid, "fill_profile")
    assert first["inviteToken"] != second["inviteToken"]

    active = db_session.query(CandidateInvite).filter(
        CandidateInvite.profile_id == pid,
        CandidateInvite.used_at.is_(None),
        CandidateInvite.revoked_at.is_(None),
    ).count()
    assert active == 1

    old = db_session.query(CandidateInvite).get(int(first["inviteId"]))
    assert old.revoked_at is not None
    _cleanup_invites(pid)


def test_invite_rejects_employee_profile(db_session, all_scope_ctx):
    from app.exceptions import AppException
    from app.services.h5_service import H5Service

    row = _fetchone("SELECT id FROM talent_profile WHERE subject_type='employee' AND deleted_at IS NULL ORDER BY id LIMIT 1")
    with pytest.raises(AppException) as e:
        H5Service(db_session).create_invite(all_scope_ctx, row[0], "fill_profile")
    assert "仅候选人" in e.value.detail


def test_invite_rejects_bad_purpose(db_session, all_scope_ctx):
    from app.exceptions import AppException
    from app.services.h5_service import H5Service

    row = _fetchone("SELECT id FROM talent_profile WHERE subject_type='candidate' AND deleted_at IS NULL ORDER BY id LIMIT 1")
    with pytest.raises(AppException):
        H5Service(db_session).create_invite(all_scope_ctx, row[0], "bad")
