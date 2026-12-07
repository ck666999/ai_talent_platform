"""
RAG v2 精排打分异常 —— prompt 格式对照实验（诊断用，不改动任何功能代码）。

背景：
    tests/rag_v2_trace.py 采集到「年假没休完能折现吗？」的精排结果明显不合理：
        chunkId=124（迟到/早退/旷工条款）得 0.9421，排第一；
        chunkId=126（请假管理·第九条，真正含年假条款）只得 0.1389。
    怀疑是 Qwen3-Reranker 的对话模板（suffix）与官方模型卡不一致，导致
    取 logits 的位置错位，yes/no 概率失去意义。

官方模型卡（models/Qwen3-Reranker-0.6B/README.md 第 147 行）：
    suffix = "<|im_end|>\\n<|im_start|>assistant\\n<think>\\n\\n</think>\\n\\n"
当前实现（app/core/qwen_local.py Qwen3Reranker._SUFFIX）：
    _SUFFIX = "<|im_end|>\\n<|im_start|>assistant\\n<think:6124c78e>\\n\\n<|im_end|>\\n"
差异：官方用 </think> 收尾，让模型停在「思考结束、正要输出 yes/no」的位置；
      当前用 <|im_end|> 收尾，等于告诉模型这一轮已经结束。

本脚本只加载一次模型，对同一批 (query, doc) 分别用三种配置打分，实证差异。
用法：D:/anaconda/python.exe tests/rerank_suffix_probe.py
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
os.chdir(BACKEND)

import torch  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.qwen_local import get_reranker  # noqa: E402

CUR_SUFFIX = "<|im_end|>\n<|im_start|>assistant\n<think:6124c78e>\n\n<|im_end|>\n"
OFFICIAL_SUFFIX = "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
INSTRUCTION_CN = settings.QWEN3_RERANK_INSTRUCTION
INSTRUCTION_EN = "Given a web search query, retrieve relevant passages that answer the query"

CONFIGS = [
    ("A_current_suffix_cn", CUR_SUFFIX, INSTRUCTION_CN),
    ("B_official_suffix_cn", OFFICIAL_SUFFIX, INSTRUCTION_CN),
    ("C_official_suffix_en", OFFICIAL_SUFFIX, INSTRUCTION_EN),
]

SAMPLES = [
    {
        "name": "英文判别例（官方 README 用例）",
        "query": "What is the capital of China?",
        "docs": [
            "The capital of China is Beijing.",
            "Gravity is a force that attracts two bodies towards each other. It gives weight to physical objects.",
        ],
        "expect": "doc0 应接近 1.0，doc1 应接近 0.0",
    },
    {
        "name": "中文项目场景（年假折现）",
        "query": "年假没休完能折现吗？",
        "docs": [
            "年休假当年未休完的可跨 1 个年度安排，不得折现为工资。",
            "月度迟到或早退累计 3 次以内（含）且每次不超过 30 分钟的，不作处理；超过 3 次的，自第 4 次起每次扣减绩效分 2 分。",
            "休息日加班按 1:1 计调休或支付 200% 加班费，法定节假日加班支付 300% 加班费。",
        ],
        "expect": "doc0（年假条款）应最高，doc1（迟到条款）应最低",
    },
]


def score_with(reranker, suffix: str, instruction: str, query: str, docs):
    # 按官方 process_inputs 的做法：先单独 tokenize body 再拼 prefix/suffix，
    # 保证 suffix 永不被 truncation 截掉（本项目切片短，正常不会触发，但更严谨）。
    prefix_ids = reranker.tokenizer.encode(reranker._PREFIX, add_special_tokens=False)
    suffix_ids = reranker.tokenizer.encode(suffix, add_special_tokens=False)
    max_body = settings.QWEN3_MAX_LENGTH - len(prefix_ids) - len(suffix_ids)
    bodies = [f"<Instruct>: {instruction}\n<Query>: {query}\n<Document>: {d}" for d in docs]
    encoded = reranker.tokenizer(
        bodies, padding=False, truncation="longest_first",
        return_attention_mask=False, max_length=max(16, max_body),
    )
    ids = [prefix_ids + e + suffix_ids for e in encoded["input_ids"]]
    padded = reranker.tokenizer.pad(
        {"input_ids": ids}, padding=True, return_tensors="pt",
        max_length=settings.QWEN3_MAX_LENGTH,
    )
    with torch.no_grad():
        logits = reranker.model(**padded).logits[:, -1, :]
    probs = torch.softmax(logits[:, [reranker._no_id, reranker._yes_id]], dim=-1)[:, 1]
    return [round(float(x), 4) for x in probs], max(len(e) for e in ids)


def main():
    print("加载 Qwen3-Reranker（首次约 1~2 分钟）...")
    r = get_reranker()
    print(f"yes_id={r._yes_id} no_id={r._no_id} max_length={settings.QWEN3_MAX_LENGTH}\n")
    result = {"configs": [c[0] for c in CONFIGS], "samples": []}
    for s in SAMPLES:
        print(f"== {s['name']} ==")
        print(f"   query: {s['query']}")
        for i, d in enumerate(s["docs"]):
            print(f"   doc{i}: {d[:60]}")
        print(f"   期望: {s['expect']}")
        row = {"name": s["name"], "query": s["query"], "expect": s["expect"], "scores": {}}
        for name, suffix, instruction in CONFIGS:
            scores, tok_len = score_with(r, suffix, instruction, s["query"], s["docs"])
            row["scores"][name] = {"values": scores, "maxTokenLen": tok_len}
            print(f"   {name:26s} -> {scores}  (最长 {tok_len} token)")
        result["samples"].append(row)
        print()
    out = os.path.join(HERE, "rerank_suffix_probe_result.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print("结果已写入:", out)


if __name__ == "__main__":
    main()
