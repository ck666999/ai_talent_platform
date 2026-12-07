"""
离线标定 RERANK_MIN_SCORE（2026-12-05 新增链路专用）。

为什么单独写一个：
    老的 tests/kb_golden_eval.py 走 HTTP、每题还会触发受约束大模型生成；
    新链路单题 CPU 上要跑 Qwen3 向量 + 双路召回 + Qwen3-Reranker + 3B 生成，
    61 题全量跑一遍不现实。本脚本**只算精排分数、不调生成模型**，直接调
    HybridRetriever 的内部步骤，拿到每个标注问题的 top1 rerank 分数，
    再用网格搜索找「正例尽量全中、负例尽量全拒」的最优阈值。

用法：
    D:/anaconda/python.exe tests/kb_rerank_threshold_eval.py [样本数，默认 20]
样本数=0 表示跑全部 61 条。结果写到 tests/kb_rerank_threshold_eval_result.json。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import settings
from app.core.embedding import EmbeddingClient
from app.core.qwen_local import models_available
from app.db.session import SessionLocal
from app.services.hybrid_retrieval import HybridRetriever, RetrievalDiagnostics

DATASET = "tests/kb_golden_dataset.json"
OUT = "tests/kb_rerank_threshold_eval_result.json"
LEVELS = ["public", "internal", "restricted"]


def top1_score(retriever: HybridRetriever, question: str):
    diag = RetrievalDiagnostics()
    vector_ranked = retriever._vector_route(question, diag)
    keyword_ranked = retriever._keyword_route(question, diag)
    coarse = retriever._rrf_fuse(vector_ranked, keyword_ranked, diag)
    ranked = retriever._rerank(question, coarse, diag)
    return (ranked[0][0] if ranked else 0.0), diag


def select_cases(all_cases, limit):
    """分层抽样：正例按步长均匀取（覆盖考勤/招聘/薪酬不同文档），负例全取。

    数据集前 53 题全是正例、最后 8 题全是负例；直接取前 N 题会一个负例都没有，
    网格搜索出来的阈值没有意义。
    """
    pos = [c for c in all_cases if c["expect_hit"]]
    neg = [c for c in all_cases if not c["expect_hit"]]
    if not limit:
        return pos + neg
    # 正负各半，保证小样本也能网格搜索阈值（全负例或全正例都定不出阈值）
    n_neg = min(len(neg), max(1, limit // 2))
    n_pos = max(1, limit - n_neg)
    step = max(1, len(pos) // max(1, n_pos))
    picked = [pos[min(i * step, len(pos) - 1)] for i in range(n_pos)]
    return picked + neg[:n_neg]


def main():
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    if not models_available():
        print("ERROR: Qwen3 模型文件/依赖未就绪，先跑安装脚本")
        sys.exit(2)
    ds = json.load(open(DATASET, encoding="utf-8"))
    cases = select_cases(ds["cases"], limit)
    print(f"样本数={len(cases)}（正 {sum(1 for c in cases if c['expect_hit'])} / "
          f"负 {sum(1 for c in cases if not c['expect_hit'])}）| "
          f"provider={settings.EMBED_PROVIDER} | rerank_top_n={settings.RERANK_TOP_N}")

    # 预热：Qwen3-Reranker 首次加载约 2 分钟，超过 RERANK_TIMEOUT_SEC=90 会让
    # 第一题降级成 rule，污染标定结果。
    from app.core.qwen_local import get_embedder, get_reranker
    if settings.EMBED_PROVIDER == "qwen3":
        get_embedder()
    if settings.KB_RERANK_ENABLED:
        get_reranker()
    print("模型预热完成\n")

    db = SessionLocal()
    embedder = EmbeddingClient()
    rows = []
    for i, c in enumerate(cases, 1):
        r = HybridRetriever(db, embedder, LEVELS)
        score, diag = top1_score(r, c["q"])
        rows.append({"q": c["q"], "expect_hit": c["expect_hit"],
                     "category": c["category"], "score": score,
                     "rerank_mode": diag.rerank_mode,
                     "vector_hits": diag.vector_hits,
                     "keyword_hits": diag.keyword_hits,
                     "coarse_count": diag.coarse_count})
        print(f"{i:2d}. {'正' if c['expect_hit'] else '负'} "
              f"score={score:.4f} mode={diag.rerank_mode} "
              f"v={diag.vector_hits} k={diag.keyword_hits} | {c['q'][:26]}")
    db.close()

    pos = [x["score"] for x in rows if x["expect_hit"]]
    neg = [x["score"] for x in rows if not x["expect_hit"]]
    print(f"\n正例 n={len(pos)} min={min(pos):.4f} max={max(pos):.4f}" if pos else "\n正例=0")
    print(f"负例 n={len(neg)} min={min(neg):.4f} max={max(neg):.4f}" if neg else "负例=0")

    best = None
    for step in range(1, 100):
        t = step / 100
        passed = sum(1 for x in rows if (x["score"] >= t) == x["expect_hit"])
        if best is None or passed > best["passed"]:
            best = {"threshold": round(t, 2), "passed": passed, "total": len(rows)}
    print(f"最优阈值: {best['threshold']} -> {best['passed']}/{best['total']} "
          f"= {best['passed'] / len(rows):.1%}")
    print("负例最高分 / 正例最低分：",
          round(max(neg), 4) if neg else None, "/", round(min(pos), 4) if pos else None)

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({
            "config": {
                "rerankInstruction": settings.QWEN3_RERANK_INSTRUCTION,
                "rerankTopN": settings.RERANK_TOP_N,
                "currentMinScore": settings.RERANK_MIN_SCORE,
                "embedProvider": settings.EMBED_PROVIDER,
                "sampleCount": len(cases),
                "disclaimer": "本地自造小样本经验值；正式阈值须用甲方 ≥60 条标注样本重新标定",
            },
            "best": best,
            "negMax": round(max(neg), 4) if neg else None,
            "posMin": round(min(pos), 4) if pos else None,
            "rows": rows,
        }, f, ensure_ascii=False, indent=2)
    print("详细结果:", OUT)


if __name__ == "__main__":
    main()
