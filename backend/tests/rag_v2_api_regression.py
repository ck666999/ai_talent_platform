"""
RAG v2 链路端到端 HTTP 回归（2026-12-05）。

覆盖：双路混合检索、Qwen3 精排、千问大模型生成、库外拒答、三档权限、
降级链可用性。小样本（约 8 题），因为本机 CPU 上每题要跑
Qwen3 向量 + 双路召回 + Qwen3-Reranker + 3B 生成，全量 61 题不现实。

运行：后端已启动后  D:/anaconda/python.exe tests/rag_v2_api_regression.py
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request

BASE = os.environ.get("RAG_API_BASE", "http://127.0.0.1:8013/api/v1")
TIMEOUT = int(os.environ.get("RAG_API_TIMEOUT", "300"))
OUT = "tests/rag_v2_api_regression_result.json"


def api(method, path, token=None, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.status, json.loads(r.read().decode() or "{}")


def login(user, pwd="demo1234"):
    st, d = api("POST", "/auth/login", body={"username": user, "password": pwd})
    if st != 200 or d.get("code") != 0:
        raise RuntimeError(f"登录失败 {user}: {d}")
    return d["data"]["access_token"]


def ask(token, q):
    t = time.time()
    st, d = api("POST", "/kb/ask?question=" + urllib.parse.quote(q), token=token)
    return round(time.time() - t, 2), (d.get("data", {}) if st == 200 else {})


CASES = [
    # (说明, 账号, 问题, 期望命中, 备注)
    ("正例-年假折现", "admin", "年假没休完能折现吗？", True, ""),
    ("正例-入职流程", "admin", "查询下公司的入职流程", True, ""),
    ("正例-迟到认定", "admin", "弹性打卡迟到怎么认定？", True, ""),
    ("负例-库外问题", "admin", "量子计算补贴怎么申请？", False, ""),
    ("权限-员工问薪酬保密", "zhangsan", "薪酬保密制度具体规定是什么？", None, "restricted 不出现在引用"),
    ("正例-员工问考勤", "zhangsan", "考勤周期是怎么算的？", True, ""),
    ("负例-无关话题", "admin", "公司附近哪家咖啡好喝？", False, ""),
    ("正例-培训学分", "admin", "培训学分怎么认定？", True, ""),
]


def main():
    tokens = {u: login(u) for u in sorted({c[1] for c in CASES})}
    results = []
    for name, user, q, expect_hit, note in CASES:
        elapsed, ans = ask(tokens[user], q)
        hit = bool(ans.get("hit"))
        detail = ans.get("retrievalDetail", {})
        cites = [c.get("docTitle") for c in ans.get("citations", [])]
        if expect_hit is None:
            ok = "薪酬保密制度" not in cites
        else:
            ok = hit == expect_hit
        row = {
            "name": name, "user": user, "question": q, "expect_hit": expect_hit,
            "hit": hit, "ok": ok, "elapsed_s": elapsed,
            "retrieval": ans.get("retrieval"), "score_type": ans.get("scoreType"),
            "answer_mode": ans.get("answerMode"), "llm_status": ans.get("llmStatus"),
            "confidence": ans.get("confidence"),
            "rerank_mode": detail.get("rerankMode"),
            "rerank_scores": detail.get("rerankScores", [])[:3],
            "vector_hits": detail.get("vectorHits"),
            "keyword_hits": detail.get("keywordHits"),
            "coarse_count": detail.get("coarseCount"),
            "notes": detail.get("notes", []),
            "citations": cites[:3], "answer": (ans.get("answer") or "")[:120],
        }
        results.append(row)
        print(f"[{'OK ' if ok else 'FAIL'}] {name:<22s} {elapsed:>6.1f}s "
              f"hit={hit} mode={row['retrieval']}/{row['rerank_mode']} "
              f"ans={row['answer_mode']} conf={row['confidence']} cites={cites[:2]}")

    passed = sum(1 for r in results if r["ok"])
    print(f"\n== 总体: {passed}/{len(results)} = {passed / len(results):.1%} ==")
    modes = {}
    for r in results:
        k = f"{r['retrieval']}/{r['rerank_mode']}/{r['answer_mode']}"
        modes[k] = modes.get(k, 0) + 1
    print("链路模式分布:", json.dumps(modes, ensure_ascii=False))
    lat = [r["elapsed_s"] for r in results]
    print(f"单题耗时: min={min(lat):.1f}s max={max(lat):.1f}s avg={sum(lat)/len(lat):.1f}s")
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({"summary": {"passed": passed, "total": len(results)},
                   "results": results}, f, ensure_ascii=False, indent=2)
    print("详细结果:", OUT)
    sys.exit(0 if passed == len(results) else 1)


if __name__ == "__main__":
    main()
