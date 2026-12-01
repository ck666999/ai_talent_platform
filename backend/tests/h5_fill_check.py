"""
H5 候选人自助补录（purpose=fill_profile）回归：
1) token 携带服务端签发的 purpose；档案接口按用途下发 fillable 字段
2) 补录只写白名单字段，重算完整度与 L2 状态，写变更日志（source=candidate_self）
3) PC 端档案详情可见更新值（同一份数据）
4) upload_resume 用途不能补录（403），且不下发 fillable
5) 测后恢复档案原始值，不留测试数据
"""
import json
import os
import urllib.request
import urllib.error

os.environ["NO_PROXY"] = "*"
import pymysql
from sms_test_helper import issue_dev_code

BASE = "http://127.0.0.1:8013/api/v1"
PROFILE_ID = 129
OK, FAIL = [], []


def check(name, cond, detail=""):
    (OK if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  | " + str(detail)) if detail else ""))


def api(method, path, token=None, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode() or "{}")


def login(u):
    st, d = api("POST", "/auth/login", body={"username": u, "password": "demo1234"})
    return (d.get("data") or {}).get("access_token")


def db():
    return pymysql.connect(host="127.0.0.1", port=3306, user="root",
                           password="123456", database="talent_db", charset="utf8mb4")


def snapshot(cur):
    cur.execute(
        "SELECT city,work_years,status,data_completeness,version,updated_at "
        "FROM talent_profile WHERE id=%s", (PROFILE_ID,))
    return cur.fetchone()


def restore(cur, conn, snap):
    cur.execute(
        "UPDATE talent_profile SET city=%s,work_years=%s,status=%s,data_completeness=%s,"
        "version=%s,updated_at=%s WHERE id=%s", (*snap, PROFILE_ID))
    cur.execute("DELETE FROM talent_change_log WHERE profile_id=%s AND source='candidate_self'", (PROFILE_ID,))
    conn.commit()


def candidate_token(hr, admin, profile_id, purpose):
    """创建邀请 → 发码（helper）→ 换 token，返回 (token, profile_id)"""
    st, d = api("POST", f"/talent/{profile_id}/invite", hr,
                {"purpose": purpose})
    assert d.get("code") == 0, d
    raw = d["data"]["inviteToken"]
    phone = d["data"]["phone"]
    code, _ = issue_dev_code(api, raw, phone, admin)
    st, d = api("POST", "/h5/token", None,
                {"inviteToken": raw, "phone": phone, "smsCode": code})
    assert d.get("code") == 0, d
    return d["data"]["access_token"]


def main():
    admin, hr = login("admin"), login("hrlead")
    conn = db()
    cur = conn.cursor()
    snap = snapshot(cur)
    try:
        # ---- 1. fill_profile 链路 ----
        tok = candidate_token(hr, admin, PROFILE_ID, "fill_profile")
        st, d = api("GET", "/h5/profile", tok)
        check("档案接口返回 purpose=fill_profile", d.get("data", {}).get("purpose") == "fill_profile")
        check("fill_profile 下发 fillable 字段", bool(d.get("data", {}).get("fillable", {}).get("latestCompany")))

        st, d = api("PUT", "/h5/profile", tok,
                    {"basic": {"city": "广州"}, "work": {"workYears": "6.5"}})
        result = d.get("data") or {}
        check("补录接口成功", d.get("code") == 0, d.get("message"))
        check("更新字段含 city/work_years",
              {"city", "work_years"}.issubset(set(result.get("updatedFields", []))),
              result.get("updatedFields"))
        check("版本递增", result.get("version") == snap[4] + 1, f"{snap[4]} -> {result.get('version')}")

        st, d = api("GET", f"/talent/{PROFILE_ID}", admin)
        detail = d.get("data") or {}
        check("PC 详情 city 已更新", detail.get("basic", {}).get("city") == "广州", detail.get("basic", {}).get("city"))
        check("PC 详情 workYears 已更新", float(detail.get("work", {}).get("workYears") or 0) == 6.5,
              detail.get("work", {}).get("workYears"))
        check("L2 齐全后状态转 active", detail.get("status") == "active", detail.get("status"))

        # 用新连接查询，避免本脚本旧事务快照看不到 API 端已提交的变更
        conn2 = db()
        with conn2.cursor() as cur2:
            cur2.execute("SELECT COUNT(*) FROM talent_change_log WHERE profile_id=%s AND source='candidate_self'", (PROFILE_ID,))
            log_count = cur2.fetchone()[0]
        conn2.close()
        check("变更日志落库", log_count >= 2, f"count={log_count}")

        # ---- 2. upload_resume 用途隔离（换档案1，避免手机号冲突）----
        tok2 = candidate_token(hr, admin, 1, "upload_resume")
        st, d = api("GET", "/h5/profile", tok2)
        check("upload_resume 用途正确", d.get("data", {}).get("purpose") == "upload_resume")
        check("upload_resume 不下发 fillable", d.get("data", {}).get("fillable") is None)
        st, d = api("PUT", "/h5/profile", tok2, {"basic": {"city": "不应写入"}})
        check("upload_resume 补录被拒 403", st == 403, f"{st} {d.get('message')}")
    finally:
        restore(cur, conn, snap)
        conn.close()

    print(f"\n通过 {len(OK)} 项，失败 {len(FAIL)} 项")
    if FAIL:
        print("失败清单：")
        for f in FAIL:
            print(" -", f)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
