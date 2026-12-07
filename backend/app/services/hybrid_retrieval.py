"""
混合检索 + 粗排 / 精排（2026-12-05 升级）。

改动前（老链路）：
    向量路先跑，跑不出结果才换 MySQL LIKE 关键词 —— 是「分叉式兜底」，
    两路从不同时参与排序，也没有 RRF 融合，更没有重排序模型。

改动后（本模块）：
    粗排阶段：向量路 + BM25 关键词路 **同时** 召回，用 RRF（倒数排名融合）
              把两路结果合成一个候选列表，取前 KB_COARSE_TOP_N 条。
    精排阶段：Qwen3-Reranker-0.6B 对「问题-切片」逐对打 0~1 相关性分数，
              按分数重排；过 RERANK_MIN_SCORE 才进入 Top-k、才允许交给大模型。
    降级链：Qwen3 精排不可用 → 规则重排（RRF + 关键词命中加权）；
            Milvus 不可用 → 单路 BM25；两路都空 → 交回 kb_service 的 LIKE 兜底。

权限红线（M3 硬要求 #2）：两路候选都从「已经过 SQL 权限/状态过滤」的切片集合里取，
受限档位的内容绝不会进入模型上下文。
"""
from __future__ import annotations

import math
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.vector_store import vector_store
from app.models.kb_chunk import KbChunk
from app.models.kb_doc_version import KbDocVersion
from app.models.kb_document import KbDocument
from app.services.chunking import build_index_text

_TOKEN_OK = re.compile(r"[\w\u4e00-\u9fff]")
_CN_RUN = re.compile(r"[\u4e00-\u9fff]{2,}")


def tokenize(text: str) -> List[str]:
    """
    中文分词：jieba 词 + 汉字 2-gram 兜底。

    为什么加 2-gram：制度里「年假」「折现」这类词，jieba 有时切成一个长词，
    用户问法稍微变一点就对不上；2-gram 能保证「年假」这种两字词至少部分命中。
    """
    try:
        import jieba
        words = [w for w in jieba.lcut((text or "").lower())
                 if w.strip() and _TOKEN_OK.search(w)]
    except ImportError:
        words = list(re.findall(r"[\u4e00-\u9fff]|[a-zA-Z0-9]+", (text or "").lower()))
    grams: List[str] = []
    for seg in _CN_RUN.findall((text or "").lower()):
        grams.extend(seg[i:i + 2] for i in range(len(seg) - 1))
    return words + grams


def bm25_scores(query: str, docs: List[List[str]], k1: float, b: float) -> List[float]:
    """
    标准 BM25（Okapi）打分，纯 Python 实现，不依赖 rank_bm25。

    大白话：一个词在「这条切片」里出现次数越多、在「全部切片」里越少见，
    这条切片就越相关；还按切片长度做了惩罚，避免长切片无脑占便宜。
    """
    n = len(docs)
    if n == 0:
        return []
    q_terms = set(tokenize(query))
    if not q_terms:
        return [0.0] * n
    lengths = [max(1, len(d)) for d in docs]
    avgdl = sum(lengths) / n
    df: Dict[str, int] = {}
    for d in docs:
        for t in set(d):
            df[t] = df.get(t, 0) + 1
    out: List[float] = []
    for d, dl in zip(docs, lengths):
        tf: Dict[str, int] = {}
        for t in d:
            tf[t] = tf.get(t, 0) + 1
        score = 0.0
        for t in q_terms:
            f = tf.get(t, 0)
            if not f:
                continue
            idf = math.log(1 + (n - df.get(t, 0) + 0.5) / (df.get(t, 0) + 0.5))
            score += idf * (f * (k1 + 1)) / (f + k1 * (1 - b + b * dl / avgdl))
        out.append(score)
    return out


@dataclass
class RetrievalDiagnostics:
    """给日志/文档用的链路诊断信息（不影响业务返回结构）。"""
    vector_hits: int = 0
    keyword_hits: int = 0
    rrf_candidates: int = 0
    coarse_count: int = 0
    rerank_mode: str = "off"
    rerank_scores: List[float] = field(default_factory=list)
    min_score: float = 0.0
    elapsed_ms: int = 0
    notes: List[str] = field(default_factory=list)
    # 逐阶段明细（供文档/排查用，只留前几条、路径与分数，不放长正文）
    vector_top: List[dict] = field(default_factory=list)
    keyword_top: List[dict] = field(default_factory=list)
    rrf_top: List[dict] = field(default_factory=list)
    final_top: List[dict] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "vectorHits": self.vector_hits,
            "keywordHits": self.keyword_hits,
            "rrfCandidates": self.rrf_candidates,
            "coarseCount": self.coarse_count,
            "rerankMode": self.rerank_mode,
            "rerankScores": [round(x, 4) for x in self.rerank_scores],
            "minScore": self.min_score,
            "elapsedMs": self.elapsed_ms,
            "notes": self.notes,
            "vectorTop": self.vector_top,
            "keywordTop": self.keyword_top,
            "rrfTop": self.rrf_top,
            "finalTop": self.final_top,
        }


class HybridRetriever:
    def __init__(self, db: Session, embedder, levels: List[str]):
        self.db = db
        self.embedder = embedder
        self.levels = levels
        self.chunks: List[KbChunk] = self._load_visible_chunks()

    # ------------------------------------------------------------
    # 0. 权限内 active 切片（两路共用同一个候选池，保证权限一致）
    # ------------------------------------------------------------
    def _load_visible_chunks(self) -> List[KbChunk]:
        return (
            self.db.query(KbChunk)
            .join(KbDocVersion, KbDocVersion.id == KbChunk.version_id)
            .join(KbDocument, KbDocument.id == KbDocVersion.doc_id)
            .filter(
                KbDocVersion.status == "active",
                KbDocument.status == "active",
                KbDocument.deleted_at.is_(None),
                KbDocument.access_level.in_(self.levels),
            )
            .all()
        )

    # ------------------------------------------------------------
    # 粗排 · 第 1 路：向量检索（Qwen3-Embedding → Milvus）
    # ------------------------------------------------------------
    def _vector_route(self, query: str, diag: RetrievalDiagnostics) -> List[Tuple[float, KbChunk]]:
        if not (settings.KB_VECTOR_SEARCH and vector_store.available()):
            diag.notes.append("向量路跳过：KB_VECTOR_SEARCH=false 或 Milvus 不可用")
            return []
        try:
            qvec = self.embedder.embed_query(query)
            hits = vector_store.search(qvec, self.levels, settings.KB_PER_ROUTE_TOP_N)
        except Exception as e:
            diag.notes.append(f"向量路失败：{type(e).__name__}: {e}")
            return []
        by_vid = {c.vector_id: c for c in self.chunks if c.vector_id}
        ranked = [(float(h["score"]), by_vid[h["id"]]) for h in hits if h["id"] in by_vid]
        ranked.sort(key=lambda x: -x[0])
        diag.vector_hits = len(ranked)
        diag.vector_top = [
            {"id": c.vector_id, "score": round(s, 4), "path": c.chapter_path}
            for s, c in ranked[:5]
        ]
        return ranked

    # ------------------------------------------------------------
    # 粗排 · 第 2 路：BM25 关键词检索（jieba + 2-gram）
    # ------------------------------------------------------------
    def _keyword_route(self, query: str, diag: RetrievalDiagnostics) -> List[Tuple[float, KbChunk]]:
        docs = [tokenize(build_index_text(c.chapter_path, c.content)) for c in self.chunks]
        scores = bm25_scores(query, docs, settings.KB_BM25_K1, settings.KB_BM25_B)
        ranked = [(s, c) for s, c in zip(scores, self.chunks) if s > 0]
        ranked.sort(key=lambda x: -x[0])
        ranked = ranked[:settings.KB_PER_ROUTE_TOP_N]
        diag.keyword_hits = len(ranked)
        diag.keyword_top = [
            {"id": c.id, "score": round(s, 4), "path": c.chapter_path}
            for s, c in ranked[:5]
        ]
        return ranked

    # ------------------------------------------------------------
    # 粗排 · RRF 倒数排名融合
    # ------------------------------------------------------------
    def _rrf_fuse(self, vector_ranked, keyword_ranked,
                  diag: RetrievalDiagnostics) -> List[Tuple[float, KbChunk]]:
        k = settings.KB_RRF_K
        rank_v = {c.id: i + 1 for i, (_, c) in enumerate(vector_ranked)}
        rank_k = {c.id: i + 1 for i, (_, c) in enumerate(keyword_ranked)}
        by_id = {c.id: c for c in self.chunks}
        fused: Dict[int, float] = {}
        for cid in set(rank_v) | set(rank_k):
            s = 0.0
            if cid in rank_v:
                s += 1.0 / (k + rank_v[cid])
            if cid in rank_k:
                s += 1.0 / (k + rank_k[cid])
            fused[cid] = s
        diag.rrf_candidates = len(fused)
        out = [(s, by_id[cid]) for cid, s in fused.items() if cid in by_id]
        out.sort(key=lambda x: -x[0])
        coarse = out[:settings.KB_COARSE_TOP_N]
        diag.coarse_count = len(coarse)
        diag.rrf_top = [
            {"id": c.id, "rrf": round(s, 6), "path": c.chapter_path}
            for s, c in coarse[:8]
        ]
        return coarse

    # ------------------------------------------------------------
    # 精排 · Qwen3-Reranker（带超时降级）
    # ------------------------------------------------------------
    def _rerank(self, query: str, coarse,
                diag: RetrievalDiagnostics) -> List[Tuple[float, KbChunk]]:
        if not settings.KB_RERANK_ENABLED or not coarse:
            diag.rerank_mode = "off"
            return self._rule_rerank(query, coarse)

        top_pairs = coarse[:settings.RERANK_TOP_N]
        docs = [build_index_text(c.chapter_path, c.content) for _, c in top_pairs]

        def _run() -> List[float]:
            from app.core.qwen_local import get_reranker
            return get_reranker().score(query, docs)

        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(_run)
                scores = future.result(timeout=settings.RERANK_TIMEOUT_SEC)
            if len(scores) != len(top_pairs):
                raise RuntimeError("rerank 分数数量不匹配")
            diag.rerank_mode = "qwen3"
            diag.rerank_scores = scores
            ranked = [(s, c) for s, (_, c) in zip(scores, top_pairs)]
            ranked.sort(key=lambda x: -x[0])
            # 未被精排覆盖的粗排候选：给一个低于任何精排分的保底分，排在其后
            rest = [(min(scores) * 0.5 if scores else 0.0, c)
                    for _, c in coarse[settings.RERANK_TOP_N:]]
            return ranked + rest
        except Exception as e:
            diag.rerank_mode = "rule"
            diag.notes.append(f"Qwen3 精排不可用，降级规则重排：{type(e).__name__}: {e}")
            return self._rule_rerank(query, coarse)

    def _rule_rerank(self, query: str, coarse) -> List[Tuple[float, KbChunk]]:
        """降级用：RRF 分数 + 关键词命中加权，归一化到 0~1。"""
        if not coarse:
            return []
        max_rrf = max(s for s, _ in coarse) or 1.0
        q_terms = set(tokenize(query))
        out = []
        for rrf, c in coarse:
            text = build_index_text(c.chapter_path, c.content).lower()
            hit = sum(1 for t in q_terms if t in text)
            base = rrf / max_rrf
            out.append((min(0.99, base * 0.8 + min(hit, 5) * 0.04), c))
        out.sort(key=lambda x: -x[0])
        return out

    # ------------------------------------------------------------
    # 主入口：返回 (已过线 scored, 模式, 未过线 low_scored, 诊断)
    # ------------------------------------------------------------
    def retrieve(self, query: str) -> Tuple[List[Tuple[float, KbChunk]], str,
                                            List[Tuple[float, KbChunk]], RetrievalDiagnostics]:
        started = time.time()
        diag = RetrievalDiagnostics()
        mode = settings.KB_RETRIEVAL_MODE.lower()

        vector_ranked = self._vector_route(query, diag) if mode in ("hybrid", "vector") else []
        keyword_ranked = self._keyword_route(query, diag) if mode in ("hybrid", "keyword") else []

        if not vector_ranked and not keyword_ranked:
            diag.notes.append("两路均无候选，交回 kb_service 的 LIKE 兜底")
            diag.elapsed_ms = int((time.time() - started) * 1000)
            return [], "empty", [], diag

        coarse = self._rrf_fuse(vector_ranked, keyword_ranked, diag)
        ranked = self._rerank(query, coarse, diag)
        diag.final_top = [
            {"id": c.id, "score": round(s, 4), "path": c.chapter_path}
            for s, c in ranked[:8]
        ]

        # 按精排模式选阈值
        if diag.rerank_mode == "qwen3":
            min_score = settings.RERANK_MIN_SCORE
            retrieval_mode = "hybrid-rerank"
        elif diag.rerank_mode == "off":
            min_score = (
                settings.VECTOR_MIN_SCORE_HASH
                if self.embedder.provider == "hash"
                else settings.VECTOR_MIN_SCORE_SEMANTIC
            )
            retrieval_mode = "hybrid-rule"
        else:
            min_score = (
                settings.VECTOR_MIN_SCORE_HASH
                if self.embedder.provider == "hash"
                else settings.VECTOR_MIN_SCORE_SEMANTIC
            )
            retrieval_mode = "hybrid-rule"
        diag.min_score = min_score

        scored = [(s, c) for s, c in ranked if s >= min_score]
        low = [(s, c) for s, c in ranked if 0 < s < min_score]
        diag.elapsed_ms = int((time.time() - started) * 1000)
        return scored, retrieval_mode, low, diag
