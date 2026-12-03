"""
大模型对话客户端 - 仅用于知识问答命中后的受约束答案重组。

设计约束：
    - OpenAI 兼容协议（Ollama / vLLM 均可），复用现有 requests 依赖。
    - 任何异常都不向上抛：调用方拿 None 即回退规则答案。
    - JSON 模式优先；本地模型不支持 response_format 时自动去掉该字段重试一次。
"""
import logging
import time
from typing import List, Optional

import requests

from app.core.config import settings

logger = logging.getLogger("kb_llm")


class ChatClient:
    def __init__(
        self,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        timeout: Optional[float] = None,
    ):
        self.base_url = (base_url or settings.LLM_BASE_URL).rstrip("/")
        self.model = model or settings.KB_ANSWER_MODEL
        self.timeout = float(timeout or settings.KB_LLM_TIMEOUT_SEC)
        self._probe_ok: Optional[bool] = None
        self.last_error: Optional[str] = None
        self.last_latency_ms: Optional[int] = None

    def healthy(self) -> bool:
        """缓存模型健康探测结果，避免每次问答都探测。"""
        if self._probe_ok is not None:
            return self._probe_ok
        result = self.chat(
            [{"role": "user", "content": "ping"}],
            max_tokens=5,
            temperature=0,
            json_mode=False,
        )
        self._probe_ok = result is not None
        return self._probe_ok

    def reset_probe(self) -> None:
        self._probe_ok = None

    def chat(
        self,
        messages: List[dict],
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        json_mode: bool = True,
    ) -> Optional[dict]:
        """返回 {"content", "latency_ms", "model"}；失败返回 None。"""
        self.last_error = None
        self.last_latency_ms = None
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": float(
                settings.KB_LLM_TEMPERATURE if temperature is None else temperature
            ),
            "max_tokens": int(max_tokens or settings.KB_LLM_MAX_TOKENS),
            "stream": False,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        started = time.time()
        try:
            data = self._post(payload)
        except Exception as first_error:
            # 某些本地 OpenAI 兼容实现不支持 response_format，去掉后重试一次。
            if json_mode and "response_format" in payload:
                payload.pop("response_format", None)
                try:
                    data = self._post(payload)
                except Exception as second_error:
                    self._record_error(second_error, started)
                    return None
            else:
                self._record_error(first_error, started)
                return None

        latency_ms = int((time.time() - started) * 1000)
        self.last_latency_ms = latency_ms
        try:
            content = data["choices"][0]["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise ValueError("empty completion content")
            return {
                "content": content.strip(),
                "latency_ms": latency_ms,
                "model": data.get("model", self.model),
            }
        except Exception as e:
            self._record_error(e, started)
            return None

    def _post(self, payload: dict) -> dict:
        resp = requests.post(
            f"{self.base_url}/chat/completions",
            json=payload,
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return resp.json()

    def _record_error(self, error: Exception, started: float) -> None:
        self.last_latency_ms = int((time.time() - started) * 1000)
        self.last_error = f"{type(error).__name__}: {error}"
        logger.warning(
            "[kb-llm] model=%s latency=%sms error=%s",
            self.model,
            self.last_latency_ms,
            self.last_error,
        )


# 进程级默认客户端（模型名/地址来自配置）
chat_client = ChatClient()
