"""
Embedding 客户端 - M3 知识库向量化

两种提供者（EMBED_PROVIDER）：
    openai  调用 LLM_BASE_URL 的 /embeddings（OpenAI 兼容协议，生产用 vLLM + bge-m3）
    hash    开发用确定性 n-gram 哈希向量：无需 GPU/模型即可端到端验证
            「切片入库 → 向量检索 → 引用召回」全链路。仅用于开发/测试，禁用于生产。

失败语义：embed() 抛异常由调用方捕获 → 知识库自动退化为 MySQL LIKE 关键词模式。
"""
import hashlib
import math
from typing import List

import requests

from app.core.config import settings

# hash 提供者参数：字符 bigram 哈希到 EMBED_DIM 维
_HASH_NGRAM = 2


class EmbeddingClient:
    def __init__(self, provider: str | None = None, dim: int | None = None):
        self.provider = provider or settings.EMBED_PROVIDER
        self.dim = dim or settings.EMBED_DIM
        self._probe_ok: bool | None = None

    # ------------------------------------------------------------
    # 健康探测（结果缓存，避免每次检索都探测）
    # ------------------------------------------------------------
    def healthy(self) -> bool:
        if self._probe_ok is not None:
            return self._probe_ok
        try:
            self.embed(["ping"])
            self._probe_ok = True
        except Exception:
            self._probe_ok = False
        return self._probe_ok

    def reset_probe(self) -> None:
        self._probe_ok = None

    # ------------------------------------------------------------
    # 批量向量化
    # ------------------------------------------------------------
    def embed(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        if self.provider == "openai":
            return self._embed_openai(texts)
        if self.provider == "hash":
            return [self._embed_hash(t) for t in texts]
        raise ValueError(f"未知 EMBED_PROVIDER: {self.provider}")

    def embed_query(self, text: str) -> List[float]:
        return self.embed([text])[0]

    # ------------------------------------------------------------
    # openai 兼容（vLLM / FastChat 等）
    # ------------------------------------------------------------
    def _embed_openai(self, texts: List[str]) -> List[List[float]]:
        out: List[List[float]] = []
        batch = settings.EMBED_BATCH_SIZE
        for i in range(0, len(texts), batch):
            resp = requests.post(
                f"{settings.LLM_BASE_URL.rstrip('/')}/embeddings",
                json={"model": settings.EMBED_MODEL, "input": texts[i:i + batch]},
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()["data"]
            # 按 index 还原顺序
            ordered = sorted(data, key=lambda x: x.get("index", 0))
            out.extend(item["embedding"] for item in ordered)
        return out

    # ------------------------------------------------------------
    # hash 确定性向量（开发专用）
    # ------------------------------------------------------------
    def _embed_hash(self, text: str) -> List[float]:
        vec = [0.0] * self.dim
        t = (text or "").lower().strip()
        if not t:
            return vec
        grams = [t[i:i + _HASH_NGRAM] for i in range(max(1, len(t) - _HASH_NGRAM + 1))]
        for g in grams:
            idx = int(hashlib.md5(g.encode("utf-8")).hexdigest(), 16) % self.dim
            vec[idx] += 1.0
        # L2 归一化
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]
