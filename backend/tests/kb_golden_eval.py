"""M3 知识问答标注样本评测（纯 HTTP，不改数据）。

前置：后端已启动且 KB_VECTOR_SEARCH=true、向量已回填（scripts/rebuild_kb_vectors.py）。
运行：D:/anaconda/python.exe tests/kb_golden_eval.py [admin_password] [employee_password]

评测口径：
  - 命中判定：expect_hit=true 时，answers.hit=true 且引用文档含期望文档
  - 未命中判定：expect_hit=false 时，answers.hit=false（正确拒绝库外问题）
  - 权限判定：restricted 问题用员工账号问，只要 restricted 文档不出现在引用中即通过
    （员工命中 internal 通用文档是正常行为；权限红线是"保密内容不泄漏"，不是"完全拒答"）
  - 统计：总体准确率、按 category / expect_doc 分组准确率
  - 阈值标定：输出所有命中 case 的 confidence 分布，供调整 VECTOR_MIN_SCORE_SEMANTIC
"""
import json
import os
import statistics
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:8013/api/v1"
DATASET = "tests/kb_golden_dataset.json"
ADMIN_PWD = sys.argv[1] if len(sys.argv) > 1 else "demo1234"
EMP_PWD = sys.argv[2] if len(sys.argv) > 2 else "demo1234"


def api(method, path, token=None, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=int(os.environ.get("KB_EVAL_TIMEOUT", "40"))) as r:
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
    return st, d.get("data", {}) if st == 200 else {}


def main():
    ds = json.load(open(DATASET, encoding="utf-8"))
    cases = ds["cases"]
    t_admin = login("admin", ADMIN_PWD)
    t_emp = login("zhangsan", EMP_PWD)

    results = []
    for i, case in enumerate(cases, 1):
        q = case["q"]
        # 主判定统一用管理员：验证"该命中且引用含期望文档"
        st, ans = ask(t_admin, q)
        hit = bool(ans.get("hit"))
        cites = [c.get("docTitle") for c in ans.get("citations", [])]
        if case["expect_hit"]:
            ok = hit and case["expect_doc"] in cites
            # 权限用例：额外用员工账号验证被挡回
            perm_ok = None
            if case["access_level"] == "restricted":
                st2, ans2 = ask(t_emp, q)
                cites2 = [c.get("docTitle") for c in ans2.get("citations", [])]
                # 权限红线：restricted 文档不能出现在员工引用里。
                # 员工命中 internal 通用文档属正常，不要求完全拒答。
                perm_ok = case["expect_doc"] not in cites2
                ok = ok and perm_ok
        else:
            ok = not hit
        results.append({
            "q": q, "cat": case["category"], "expect": case["expect_hit"],
            "hit": hit, "ok": ok, "conf": ans.get("confidence"),
            "retrieval": ans.get("retrieval"), "cites": cites,
            "perm_ok": None,
            # 记录答案生成模式，便于核对 LLM 是否真正生效（断言本身只看 hit/引用/权限）
            "answerMode": ans.get("answerMode"), "llmStatus": ans.get("llmStatus"),
        })
        # 权限结果记录到对应 case
        if case["category"] == "permission" and case["access_level"] == "restricted":
            results[-1]["perm_ok"] = perm_ok
        flag = "OK " if ok else "FAIL"
        print(f"{i:2d}. {flag} [{case['category']:10s}] {q[:26]:28s} "
              f"hit={hit} conf={ans.get('confidence')} cites={cites[:2]}")

    n = len(results)
    passed = sum(1 for r in results if r["ok"])
    print(f"\n== 总体: {passed}/{n} = {passed/n:.1%} ==")

    from collections import defaultdict
    by_cat = defaultdict(lambda: [0, 0])
    for r in results:
        by_cat[r["cat"]][1] += 1
        if r["ok"]:
            by_cat[r["cat"]][0] += 1
    for cat, (p, t) in sorted(by_cat.items()):
        print(f"  {cat:10s}: {p}/{t} = {p/t:.1%}")

    modes = {}
    for r in results:
        m = r.get("answerMode") or "-"
        modes[m] = modes.get(m, 0) + 1
    print("  答案模式分布: " + ", ".join(f"{k}={v}" for k, v in sorted(modes.items())))

    confs = [r["conf"] for r in results if r["hit"] and r["conf"] is not None]
    if confs:
        print(f"\n命中置信度: min={min(confs):.3f} median={statistics.median(confs):.3f} max={max(confs):.3f}")
        low = sorted(confs)[:8]
        print(f"最低 8 个: {[round(x,3) for x in low]}")
    fails = [r for r in results if not r["ok"]]
    if fails:
        print(f"\n未通过 {len(fails)} 条:")
        for r in fails:
            print(f"  - {r['q']} (expect_hit={r['expect']}, hit={r['hit']}, conf={r['conf']}, cites={r['cites'][:2]})")

    # 写出详细结果供复核
    out = "tests/kb_golden_eval_result.json"
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"summary": {"passed": passed, "total": n}, "results": results}, f, ensure_ascii=False, indent=2)
    print(f"\n详细结果: {out}")
    sys.exit(0 if passed == n else 1)


if __name__ == "__main__":
    main()
