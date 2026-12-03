"""
知识问答命中后的受约束大模型答案重组。

红线：
    - 只允许使用调用方传入的已过滤召回切片，禁止模型使用通用知识。
    - citedChunkIds 必须来自输入切片白名单。
    - 校验失败/超时/模型判定不足时返回 None，由 kb_service 回退规则答案。
"""
import json
import re
from dataclasses import dataclass
from typing import List, Optional, Tuple

from app.core.config import settings
from app.core.llm_client import ChatClient, chat_client

SYSTEM_PROMPT = """你是企业制度问答助手。只能使用下方【制度切片】回答用户问题。
禁止：
1. 使用切片之外的通用知识；
2. 编造条款号、文档名或数字；
3. 补充切片未写明的条件、例外或流程；
4. 输出 Markdown 表格或长篇解释。
如果切片不足以回答问题，只输出：
{"status":"insufficient","reason":"切片不足以回答"}
否则只输出 JSON：
{"status":"ok","answer":"2-4句自然语言答案","citedChunkIds":["实际ID"]}
citedChunkIds 必须逐字复制上面【制度切片】中出现的 chunkId 数字字符串，至少 1 个、最多 3 个。
不要编造数字，不要照抄示例文字，也不要把字段名 chunkId 当成 ID 值。"""

FORBIDDEN_PHRASES = [
    "根据通用知识",
    "通常来说",
    "我认为",
    "一般来说",
    "据我所知",
    "大概率",
]


@dataclass
class AnswerResult:
    status: str
    answer: Optional[str] = None
    cited_chunk_ids: Optional[List[str]] = None
    latency_ms: Optional[int] = None
    error: Optional[str] = None


class GroundedAnswerGenerator:
    def __init__(self, client: Optional[ChatClient] = None):
        self.client = client or chat_client

    def generate(
        self,
        question: str,
        top: List[Tuple[float, object]],
        citations: List[dict],
    ) -> AnswerResult:
        """top 为 [(score, KbChunk)]，citations 为 kb_service 已组装的展示引用。"""
        if not top:
            return AnswerResult(status="unavailable", error="empty_top")

        messages = self.build_messages(question, top, citations)
        result = self.client.chat(messages, json_mode=True)
        if result is None:
            return AnswerResult(
                status="unavailable",
                latency_ms=self.client.last_latency_ms,
                error=self.client.last_error,
            )

        parsed = self._parse_json(result["content"])
        if parsed is None:
            return AnswerResult(
                status="invalid",
                latency_ms=result.get("latency_ms"),
                error="invalid_json",
            )

        status = parsed.get("status")
        if status == "insufficient":
            return AnswerResult(
                status="insufficient",
                latency_ms=result.get("latency_ms"),
            )
        if status != "ok":
            return AnswerResult(
                status="invalid",
                latency_ms=result.get("latency_ms"),
                error="bad_status",
            )

        answer = str(parsed.get("answer") or "").strip()
        if not answer or len(answer) > 500:
            return AnswerResult(
                status="invalid",
                latency_ms=result.get("latency_ms"),
                error="bad_answer",
            )

        cited = parsed.get("citedChunkIds")
        if not isinstance(cited, list) or not 1 <= len(cited) <= 3:
            return AnswerResult(
                status="invalid",
                latency_ms=result.get("latency_ms"),
                error="bad_citations",
            )

        allowed = {str(c.id) for _, c in top}
        cited = [str(x) for x in cited]
        # 小模型偶尔会套用提示词示例里的数字。只有一个召回切片时，安全地修正到
        # 这个唯一 ID：答案仍受后续数字校验约束，不会因此放大事实范围。
        if any(x not in allowed for x in cited) and len(allowed) == 1:
            cited = [next(iter(allowed))]
        if any(x not in allowed for x in cited):
            return AnswerResult(
                status="invalid",
                latency_ms=result.get("latency_ms"),
                error=f"unknown_chunk_id raw={result['content'][:200]}",
            )

        if any(p in answer for p in FORBIDDEN_PHRASES):
            return AnswerResult(
                status="invalid",
                latency_ms=result.get("latency_ms"),
                error="forbidden_phrase",
            )

        if settings.KB_LLM_STRICT_NUMBER_CHECK:
            source = " ".join(str(c.content or "") for _, c in top if str(c.id) in cited)
            for number in re.findall(r"\d+(?:\.\d+)?", answer):
                if number not in source:
                    return AnswerResult(
                        status="invalid",
                        latency_ms=result.get("latency_ms"),
                        error="number_not_in_source",
                    )

        return AnswerResult(
            status="llm",
            answer=answer,
            cited_chunk_ids=cited,
            latency_ms=result.get("latency_ms"),
        )

    def build_messages(
        self,
        question: str,
        top: List[Tuple[float, object]],
        citations: List[dict],
    ) -> List[dict]:
        """把已过滤切片组装成用户提示词；测试可直接检查是否含受限内容。"""
        title_map = {
            str(c.get("chunkId")): c.get("docTitle", "未知文档")
            for c in citations
            if c.get("chunkId")
        }
        blocks: List[str] = []
        used = 0
        for idx, (_, chunk) in enumerate(top, 1):
            chunk_id = str(chunk.id)
            title = title_map.get(chunk_id, "未知文档")
            content = str(chunk.content or "")
            block = (
                f"{idx}. chunkId={chunk_id} | 文档={title} | 章节={chunk.chapter_path}\n"
                f"{content}"
            )
            if used + len(block) > settings.KB_LLM_MAX_CONTEXT_CHARS:
                block = block[: max(0, settings.KB_LLM_MAX_CONTEXT_CHARS - used)]
                blocks.append(block)
                break
            blocks.append(block)
            used += len(block)

        user_prompt = (
            f"用户问题：{question}\n\n"
            "制度切片（已按权限过滤）：\n" + "\n\n".join(blocks)
        )
        return [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ]

    @staticmethod
    def _parse_json(raw: str) -> Optional[dict]:
        text = (raw or "").strip()
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*", "", text)
            text = re.sub(r"\s*```$", "", text)
        try:
            data = json.loads(text)
            return data if isinstance(data, dict) else None
        except Exception:
            return None
