"""
采集 RAG v2 贯穿示例的真实中间结果（供《RAG业务流程说明.md》使用）。

跑一题「年假没休完能折现吗？」，把后端返回的链路诊断、引用、答案，
以及本地复现出来的完整 system/user 提示词，全部落到一个 JSON 里。
不加载任何模型（提示词是纯字符串组装），所以很快。

运行：后端已启动且预热完成后
    D:/anaconda/python.exe tests/rag_v2_trace.py
"""
import json
import os
import sys
import urllib.parse

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.kb_chunk import KbChunk
from app.services.kb_answer import GroundedAnswerGenerator, SYSTEM_PROMPT

BASE = os.environ.get("RAG_API_BASE", "http://127.0.0.1:8013/api/v1")
Q = "年假没休完能折现吗？"
OUT = "tests/rag_v2_trace_result.json"


def main():
    s = requests.Session()
    login = s.post(BASE + "/auth/login",
                   json={"username": "admin", "password": "demo1234"}, timeout=30).json()
    h = {"Authorization": "Bearer " + login["data"]["access_token"]}
    resp = s.post(BASE + "/kb/ask?question=" + urllib.parse.quote(Q),
                  headers=h, timeout=300).json()
    data = resp.get("data", {})
    detail = data.get("retrievalDetail", {})
    citations = data.get("citations", [])

    # 复现第 5、6 步的提示词：按引用 ID 回查真实切片
    db = SessionLocal()
    top = []
    for c in citations:
        chunk = db.query(KbChunk).get(int(c["chunkId"]))
        if chunk:
            top.append((float(c["score"]), chunk))
    msgs = GroundedAnswerGenerator().build_messages(Q, top, citations)
    chunk_rows = [
        {"chunkId": c["chunkId"], "docTitle": c["docTitle"],
         "chapterPath": c["chapterPath"], "score": c["score"],
         "content": c["content"]}
        for c in citations
    ]
    db.close()

    payload = {
        "question": Q,
        "config": {
            "embedProvider": settings.EMBED_PROVIDER,
            "embedModel": settings.EMBED_MODEL,
            "embedDim": settings.EMBED_DIM,
            "chunkSize": settings.KB_CHUNK_SIZE,
            "chunkOverlap": settings.KB_CHUNK_OVERLAP,
            "chunkMinSize": settings.KB_CHUNK_MIN_SIZE,
            "retrievalMode": settings.KB_RETRIEVAL_MODE,
            "rrfK": settings.KB_RRF_K,
            "perRouteTopN": settings.KB_PER_ROUTE_TOP_N,
            "coarseTopN": settings.KB_COARSE_TOP_N,
            "rerankModel": settings.RERANK_MODEL_NAME,
            "rerankTopN": settings.RERANK_TOP_N,
            "rerankMinScore": settings.RERANK_MIN_SCORE,
            "answerMode": settings.KB_ANSWER_MODE,
            "answerModel": settings.KB_ANSWER_MODEL,
            "llmMaxTokens": settings.KB_LLM_MAX_TOKENS,
            "llmTemperature": settings.KB_LLM_TEMPERATURE,
        },
        "detail": detail,
        "citations": chunk_rows,
        "systemPrompt": msgs[0]["content"],
        "userPrompt": msgs[1]["content"],
        "answer": data.get("answer"),
        "hit": data.get("hit"),
        "confidence": data.get("confidence"),
        "retrieval": data.get("retrieval"),
        "scoreType": data.get("scoreType"),
        "answerMode": data.get("answerMode"),
        "llmStatus": data.get("llmStatus"),
        "llmError": data.get("llmError"),
        "modelVersion": data.get("modelVersion"),
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print("问题:", Q)
    print("配置:", json.dumps(payload["config"], ensure_ascii=False))
    print("\n--- 粗排：向量路 Top5 ---")
    for x in detail.get("vectorTop", []):
        print("  ", x)
    print("--- 粗排：BM25 关键词路 Top5 ---")
    for x in detail.get("keywordTop", []):
        print("  ", x)
    print("--- 粗排：RRF 融合 Top8 ---")
    for x in detail.get("rrfTop", []):
        print("  ", x)
    print("--- 精排：Qwen3-Reranker 后 Top8 ---")
    for x in detail.get("finalTop", []):
        print("  ", x)
    print("\nrerankScores:", detail.get("rerankScores"))
    print("minScore:", detail.get("minScore"), "mode:", detail.get("rerankMode"))
    print("elapsedMs:", detail.get("elapsedMs"), "notes:", detail.get("notes"))
    print("\n--- Top-k 引用 ---")
    for c in chunk_rows:
        print("  ", c["chunkId"], c["score"], c["chapterPath"])
    print("\n--- system 提示词 (%d 字) ---\n%s" % (len(payload["systemPrompt"]), payload["systemPrompt"]))
    print("\n--- user 提示词 (%d 字) ---\n%s" % (len(payload["userPrompt"]), payload["userPrompt"]))
    print("\n--- 回复 ---")
    print("hit=", payload["hit"], "retrieval=", payload["retrieval"],
          "answerMode=", payload["answerMode"], "llmStatus=", payload["llmStatus"],
          "confidence=", payload["confidence"])
    print(payload["answer"])
    print("\n结果已写入:", OUT)


if __name__ == "__main__":
    main()
