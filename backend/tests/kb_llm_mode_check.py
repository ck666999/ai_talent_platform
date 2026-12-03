"""知识问答 LLM 重组模式端到端检查（HTTP，不改数据）。

运行：D:/anaconda/python.exe tests/kb_llm_mode_check.py
前置：.env 中 KB_ANSWER_MODE=llm，KB_ANSWER_MODEL 已 pull，后端已重启。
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
        with urllib.request.urlopen(req, timeout=90) as r:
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
    token = login("admin", pwd)
    checks = []

    hit = ask(token, "工作满10年有多少天年假")
    mode = hit.get("answerMode")
    first_cite = (hit.get("citations") or [{}])[0].get("chunkId")
    print(f"命中问答: mode={mode} status={hit.get('llmStatus')} "
          f"error={hit.get('llmError')} model={hit.get('modelVersion')} "
          f"chunkId={first_cite} citations={len(hit.get('citations', []))}")
    print(f"答案: {hit.get('answer')}")
    ok = (
        hit.get("hit") is True
        and mode in ("llm", "rule-fallback")
        and bool(hit.get("citations"))
        and bool(hit.get("answer"))
    )
    checks.append(ok)

    miss = ask(token, "量子计算相关的差旅补贴政策")
    ok = (
        miss.get("hit") is False
        and miss.get("answer") == "未找到相关规定。"
        and miss.get("answerMode") == "rule-miss"
        and "llmStatus" not in miss
    )
    print(f"{'OK ' if ok else 'FAIL'} 未命中不调用模型: mode={miss.get('answerMode')} "
          f"llmStatus={miss.get('llmStatus')}")
    checks.append(ok)

    passed = sum(1 for x in checks if x)
    print(f"\n== LLM 模式端到端: {passed}/{len(checks)} ==")
    sys.exit(0 if passed == len(checks) else 1)


if __name__ == "__main__":
    main()
