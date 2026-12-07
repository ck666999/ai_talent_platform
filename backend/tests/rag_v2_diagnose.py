"""
RAG v2 链路逐条诊断（不改功能代码）。

用途：修复 Qwen3-Reranker 模板后，部分正例 top1 分数异常低（0.006~0.02），
需要判断是「粗排没把相关切片送进 RERANK_TOP_N」还是「精排对相关切片打分低」。
本脚本打印向量路、BM25 路、RRF 粗排、精排逐条明细，并对比中英文 instruction。

用法：D:/anaconda/python.exe tests/rag_v2_diagnose.py
输出：tests/rag_v2_diagnose_result.json
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
os.chdir(BACKEND)

from app.core.config import settings  # noqa: E402
from app.core.embedding import EmbeddingClient  # noqa: E402
from app.core.qwen_local import get_embedder, get_reranker  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.services.chunking import build_index_text  # noqa: E402
from app.services.hybrid_retrieval import HybridRetriever, RetrievalDiagnostics  # noqa: E402

LEVELS = ["public", "internal", "restricted"]
QUESTIONS = [
    "年假没休完能折现吗？",
    "工作满10年有多少天年假",
    "年休假按工龄怎么算",
    "带薪休假的天数规定",
    "公司有食堂吗",
]
INSTRUCTION_EN = "Given a web search query, retrieve relevant passages that answer the query"


def main():
    print("预热 Qwen3-Embedding / Qwen3-Reranker（避免首次调用超时降级）...")
    get_embedder()
    reranker = get_reranker()
    print(f"rerank_top_n={settings.RERANK_TOP_N} min_score={settings.RERANK_MIN_SCORE}\n")

    db = SessionLocal()
    embedder = EmbeddingClient()
    out = []

    for q in QUESTIONS:
        r = HybridRetriever(db, embedder, LEVELS)
        diag = RetrievalDiagnostics()
        v = r._vector_route(q, diag)
        k = r._keyword_route(q, diag)
        coarse = r._rrf_fuse(v, k, diag)
        top = coarse[:settings.RERANK_TOP_N]
        docs = [build_index_text(c.chapter_path, c.content) for _, c in top]

        scores_cn = reranker.score(q, docs)
        reranker.instruction = INSTRUCTION_EN
        try:
            scores_en = reranker.score(q, docs)
        finally:
            reranker.instruction = settings.QWEN3_RERANK_INSTRUCTION

        print(f"=== {q} ===")
        print("  向量Top5:", [(round(s, 4), c.id) for s, c in v[:5]])
        print("  BM25Top5:", [(round(s, 3), c.id) for s, c in k[:5]])
        pairs = sorted(zip(scores_cn, scores_en, [c for _, c in top]),
                       key=lambda x: -x[0])
        rows = []
        for scn, sen, c in pairs:
            print(f"  {scn:.4f}/{sen:.4f} id={c.id:<4} {c.chapter_path[:30]:<32} | {c.content[:62]}")
            rows.append({"id": c.id, "scoreCn": round(scn, 4), "scoreEn": round(sen, 4),
                         "path": c.chapter_path, "contentHead": c.content[:80]})
        out.append({"q": q, "vectorTop5": [{"id": c.id, "score": round(s, 4)} for s, c in v[:5]],
                    "bm25Top5": [{"id": c.id, "score": round(s, 3)} for s, c in k[:5]],
                    "coarseTop8": [{"id": c.id, "rrf": round(s, 6)} for s, c in coarse[:8]],
                    "rerank": rows})
        print()

    db.close()
    path = os.path.join(HERE, "rag_v2_diagnose_result.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print("明细已写入:", path)


if __name__ == "__main__":
    main()
