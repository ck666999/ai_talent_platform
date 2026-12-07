"""
本地 Qwen3 模型推理封装（Embedding + Reranker）。

背景：
    项目原先只有 Ollama 里的 bge-m3（不是千问）做向量、LLM 用 qwen2.5 做生成，
    没有精排模型。2026-12-05 按用户确认的「本地 Qwen3 系列」方案，改为：
        向量模型  Qwen/Qwen3-Embedding-0.6B   （1024 维，与现有 Milvus 集合一致）
        精排模型  Qwen/Qwen3-Reranker-0.6B    （给「问题-切片」打 0~1 相关分）
        生成模型  qwen2.5:3b-instruct（Ollama，本来就装好了）

为什么自己写而不用 Ollama：
    Ollama 官方模型库没有 Qwen 的 embedding / rerank 类型，也不支持 rerank 接口；
    这两个模型必须走 transformers + torch 本地加载。全部离线，不上传任何数据。

实现要点（都是官方模型卡的用法，照抄后适配 CPU）：
    - Embedding：取「最后一个 token 的隐藏状态」做 L2 归一化；query 要加 instruction
      前缀、文档不加（官方推荐，二者用不同前缀能提升检索效果）。
    - Reranker：构造 system/user/assistant 对话模板，取最后位置 logits 里
      "yes"/"no" 两个 token 的 softmax，yes 的概率就是相关性分数。
    - 进程级单例 + 懒加载：模型只在第一次用到时载入内存，之后常驻，避免每题重载。
    - 任何异常都向调用方暴露，由上层自动降级到「规则重排 / bge-m3 向量」。
"""
from __future__ import annotations

import os
import threading
from typing import List, Optional

from app.core.config import settings

_lock = threading.Lock()
_embedder: Optional["Qwen3Embedder"] = None
_reranker: Optional["Qwen3Reranker"] = None


def _abs_model_dir(path: str) -> str:
    """模型目录相对 backend/ 解析，避免受启动时工作目录影响。"""
    if os.path.isabs(path):
        return path
    backend_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(backend_root, path)


def _deps_ready() -> bool:
    try:
        import torch  # noqa: F401
        import transformers  # noqa: F401
        return True
    except ImportError:
        return False


def _prepare_model(model, torch):
    """限线程 + int8 动态量化，把 0.6B 模型压到约 0.7GB（本机内存只剩 3GB 左右）。"""
    torch.set_num_threads(max(1, min(settings.QWEN3_NUM_THREADS, os.cpu_count() or 4)))
    if settings.QWEN3_QUANTIZE:
        try:
            return torch.ao.quantization.quantize_dynamic(
                model, {torch.nn.Linear}, dtype=torch.qint8
            ).eval()
        except Exception:
            return model.eval()
    return model.eval()


class Qwen3Embedder:
    """Qwen3-Embedding-0.6B：文档/问题 → 1024 维归一化向量。"""

    def __init__(self, model_dir: str, instruction: str, max_length: int = 1024):
        import torch
        from transformers import AutoModel, AutoTokenizer

        self.torch = torch
        self.instruction = instruction
        self.max_length = max_length
        self.tokenizer = AutoTokenizer.from_pretrained(
            model_dir, padding_side="left", local_files_only=True
        )
        # CPU 上先按 float32 载入，再动态量化成 int8（约 0.7GB）
        self.model = _prepare_model(
            AutoModel.from_pretrained(
                model_dir, dtype=torch.float32, local_files_only=True
            ), torch
        )
        if self.tokenizer.pad_token_id is None:
            self.tokenizer.pad_token = self.tokenizer.eos_token

    @staticmethod
    def _last_token_pool(last_hidden, attention_mask, torch):
        """官方实现：左填充取最后一个位置；否则按每条真实长度取。"""
        left_padding = attention_mask[:, -1].sum() == attention_mask.shape[0]
        if left_padding:
            return last_hidden[:, -1]
        lengths = attention_mask.sum(dim=1) - 1
        batch_size = last_hidden.shape[0]
        return last_hidden[torch.arange(batch_size, device=last_hidden.device), lengths]

    def embed(self, texts: List[str], is_query: bool = False) -> List[List[float]]:
        import torch
        import torch.nn.functional as F

        if not texts:
            return []
        if is_query:
            inputs_text = [f"Instruct: {self.instruction}\nQuery:{t}" for t in texts]
        else:
            inputs_text = list(texts)
        batch = self.tokenizer(
            inputs_text, padding=True, truncation=True,
            max_length=self.max_length, return_tensors="pt",
        )
        with torch.no_grad():
            out = self.model(**batch)
        pooled = self._last_token_pool(out.last_hidden_state, batch["attention_mask"], torch)
        vecs = F.normalize(pooled, p=2, dim=1)
        return [[float(x) for x in row] for row in vecs]


class Qwen3Reranker:
    """Qwen3-Reranker-0.6B：给 (问题, 切片文本) 打 0~1 的相关性分数。"""

    _PREFIX = (
        "<|im_start|>system\n"
        "Judge whether the Document meets the requirements based on the Query "
        "and the Instruct provided. Note that the answer can only be \"yes\" or \"no\"."
        "<|im_end|>\n<|im_start|>user\n"
    )
    # 后缀必须照抄官方模型卡（models/Qwen3-Reranker-0.6B/README.md 第 147 行）：
    #   "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
    # 让模型停在「思考结束、正要输出 yes/no」的位置，取最后一个位置的 logits
    # 才有意义。2026-12-05 修复：原实现误用 <|im_end|> 收尾，等于告诉模型这一轮
    # 已经结束，yes/no 概率失真 —— 实测迟到条款被打 0.78、真正年假条款只排后面。
    _SUFFIX = "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"

    def __init__(self, model_dir: str, instruction: str,
                 max_length: int = 1024, batch_size: int = 4):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        self.torch = torch
        self.instruction = instruction
        self.max_length = max_length
        self.batch_size = max(1, batch_size)
        self.tokenizer = AutoTokenizer.from_pretrained(
            model_dir, padding_side="left", local_files_only=True
        )
        self.model = _prepare_model(
            AutoModelForCausalLM.from_pretrained(
                model_dir, dtype=torch.float32, local_files_only=True
            ), torch
        )
        if self.tokenizer.pad_token_id is None:
            self.tokenizer.pad_token = self.tokenizer.eos_token
        self._yes_id = self.tokenizer.encode("yes", add_special_tokens=False)[0]
        self._no_id = self.tokenizer.encode("no", add_special_tokens=False)[0]

    def _build_prompt(self, query: str, doc: str) -> str:
        body = (
            f"<Instruct>: {self.instruction}\n"
            f"<Query>: {query}\n"
            f"<Document>: {doc}"
        )
        return self._PREFIX + body + self._SUFFIX

    def score(self, query: str, docs: List[str]) -> List[float]:
        """
        按官方 process_inputs 写法：先单独 tokenize 正文并截断，再拼 prefix/suffix，
        最后左填充。这样无论切片多长，suffix 都不会被 truncation 截掉 ——
        若直接对整段 prompt 做右截断，会丢掉「正要输出 yes/no」的那个位置。
        """
        import torch

        if not docs:
            return []
        bodies = [
            f"<Instruct>: {self.instruction}\n<Query>: {query}\n<Document>: {d}"
            for d in docs
        ]
        prefix_ids = self.tokenizer.encode(self._PREFIX, add_special_tokens=False)
        suffix_ids = self.tokenizer.encode(self._SUFFIX, add_special_tokens=False)
        max_body = max(16, self.max_length - len(prefix_ids) - len(suffix_ids))
        encoded = self.tokenizer(
            bodies, padding=False, truncation="longest_first",
            return_attention_mask=False, max_length=max_body,
        )
        all_ids = [prefix_ids + e + suffix_ids for e in encoded["input_ids"]]
        scores: List[float] = []
        for i in range(0, len(all_ids), self.batch_size):
            batch = self.tokenizer.pad(
                {"input_ids": all_ids[i:i + self.batch_size]},
                padding=True, return_tensors="pt",
            )
            with torch.no_grad():
                logits = self.model(**batch).logits[:, -1, :]
            probs = torch.softmax(logits[:, [self._no_id, self._yes_id]], dim=-1)[:, 1]
            scores.extend(float(x) for x in probs)
        return scores


def get_embedder() -> Qwen3Embedder:
    global _embedder
    if _embedder is None:
        with _lock:
            if _embedder is None:
                if not _deps_ready():
                    raise RuntimeError("torch/transformers 未安装")
                _embedder = Qwen3Embedder(
                    _abs_model_dir(settings.QWEN3_EMBED_MODEL_DIR),
                    settings.QWEN3_QUERY_INSTRUCTION,
                    settings.QWEN3_MAX_LENGTH,
                )
    return _embedder


def get_reranker() -> Qwen3Reranker:
    global _reranker
    if _reranker is None:
        with _lock:
            if _reranker is None:
                if not _deps_ready():
                    raise RuntimeError("torch/transformers 未安装")
                _reranker = Qwen3Reranker(
                    _abs_model_dir(settings.QWEN3_RERANK_MODEL_DIR),
                    settings.QWEN3_RERANK_INSTRUCTION,
                    settings.QWEN3_MAX_LENGTH,
                    settings.RERANK_BATCH_SIZE,
                )
    return _reranker


def models_available() -> bool:
    """供配置自检/文档说明：两个模型目录与依赖是否齐备（不实际加载权重）。"""
    if not _deps_ready():
        return False
    for d in (settings.QWEN3_EMBED_MODEL_DIR, settings.QWEN3_RERANK_MODEL_DIR):
        p = _abs_model_dir(d)
        if not os.path.isfile(os.path.join(p, "config.json")):
            return False
    return True
