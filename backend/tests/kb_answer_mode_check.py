"""知识问答 answerMode / 兜底近似条款端到端检查（HTTP，不改数据）。

运行：D:/anaconda/python.exe tests/kb_answer_mode_check.py
前置：后端 8013 已启动，KB_VECTOR_SEARCH=true。
"""
import json
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:8013/api/v1"


def api(method, path, token=None, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode() or "{}")


def login(user, pwd):
    st, d = api("POST", "/auth/login", body={"username": user, "password": pwd})
    if st != 200 or d.get("code") != 0:
        raise RuntimeError(f"登录失败 {user}: {d}")
    return d["data"]["access_token"]


def ask(token, q):
    st, d = api("POST", "/kb/ask?question=" + urllib.parse.quote(q), token=token)
    if st != 200 or d.get("code") != 0:
        raise RuntimeError(f"问答失败 {q}: {d}")
    return d["data"]


def main():
    pwd = sys.argv[1] if len(sys.argv) > 1 else "demo1234"
    admin = login("admin", pwd)
    employee = login("zhangsan", pwd)
    checks = []

    hit = ask(admin, "年休假按工龄怎么算")
    ok = (
        hit.get("hit") is True
        and hit.get("answerMode") == "rule"
        and hit.get("modelVersion") == "rule-based-v1"
        and bool(hit.get("citations"))
    )
    print(f"{'OK ' if ok else 'FAIL'} 命中基线: answerMode={hit.get('answerMode')} "
          f"modelVersion={hit.get('modelVersion')} citations={len(hit.get('citations', []))}")
    checks.append(ok)

    miss = ask(admin, "量子计算相关的差旅补贴政策")
    approx = miss.get("approximateClauses") or []
    ok = (
        miss.get("hit") is False
        and miss.get("answer") == "未找到相关规定。"
        and miss.get("answerMode") == "rule-miss"
        and len(approx) <= 3
    )
    print(f"{'OK ' if ok else 'FAIL'} 未命中兜底: hit={miss.get('hit')} "
          f"answerMode={miss.get('answerMode')} approx={len(approx)}")
    checks.append(ok)

    restricted = ask(employee, "薪酬信息包括哪些内容")
    cites = [c.get("docTitle") for c in restricted.get("citations", [])]
    ok = restricted.get("hit") is True and "薪酬保密制度" not in cites
    print(f"{'OK ' if ok else 'FAIL'} 权限隔离: 员工引用={cites}")
    checks.append(ok)

    passed = sum(1 for x in checks if x)
    print(f"\n== answerMode 端到端: {passed}/{len(checks)} ==")
    sys.exit(0 if passed == len(checks) else 1)


if __name__ == "__main__":
    main()
