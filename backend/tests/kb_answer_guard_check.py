"""知识库大模型答案守卫测试（纯本地，不依赖服务/数据库）。

运行：D:/anaconda/python.exe tests/kb_answer_guard_check.py
覆盖：合法答案、未知引用、切片不足、模型不可用、数字越界、越界措辞、权限上下文。
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.kb_answer import GroundedAnswerGenerator  # noqa: E402


class FakeChunk:
    def __init__(self, chunk_id, content, chapter_path):
        self.id = chunk_id
        self.content = content
        self.chapter_path = chapter_path


class FakeClient:
    def __init__(self, payload=None, latency_ms=12):
        self.payload = payload
        self.last_error = None
        self.last_latency_ms = latency_ms
        self.messages = None

    def chat(self, messages, json_mode=True):
        self.messages = messages
        if self.payload is None:
            self.last_error = "timeout: fake"
            return None
        return {
            "content": json.dumps(self.payload, ensure_ascii=False),
            "latency_ms": self.last_latency_ms,
            "model": "fake-model",
        }


TOP = [(0.78, FakeChunk(7, "年休假当年未休完的，最多可折现5天。", "考勤/年假"))]
TOP_WITH_TWO = TOP + [(0.55, FakeChunk(8, "另一条无关说明。", "其他"))]
CITATIONS = [{
    "chunkId": "7",
    "docTitle": "考勤制度",
    "chapterPath": "考勤/年假",
    "content": "年休假当年未休完的，最多可折现5天。",
    "score": 0.78,
}]


def run(name, client, expected_status, top=TOP):
    result = GroundedAnswerGenerator(client=client).generate("年假能折现吗？", top, CITATIONS)
    ok = result.status == expected_status
    print(f"{'OK ' if ok else 'FAIL'} {name}: status={result.status} error={result.error}")
    return ok, result


def main():
    checks = []

    ok, result = run(
        "合法 JSON 答案",
        FakeClient({"status": "ok", "answer": "按制度，未休年假最多可折现5天。", "citedChunkIds": ["7"]}),
        "llm",
    )
    checks.append(ok and result.answer and result.cited_chunk_ids == ["7"])

    ok, _ = run(
        "未知 chunkId 拒绝（多切片场景）",
        FakeClient({"status": "ok", "answer": "最多折现5天。", "citedChunkIds": ["999"]}),
        "invalid",
        top=TOP_WITH_TWO,
    )
    checks.append(ok)

    ok, result = run(
        "单切片场景修正示例数字引用",
        FakeClient({"status": "ok", "answer": "最多折现5天。", "citedChunkIds": ["8"]}),
        "llm",
    )
    checks.append(ok and result.cited_chunk_ids == ["7"])

    ok, _ = run(
        "切片不足标记",
        FakeClient({"status": "insufficient", "reason": "切片不足以回答"}),
        "insufficient",
    )
    checks.append(ok)

    ok, _ = run("模型不可用回退", FakeClient(None), "unavailable")
    checks.append(ok)

    ok, result = run(
        "数字越界拒绝",
        FakeClient({"status": "ok", "answer": "最多折现3天。", "citedChunkIds": ["7"]}),
        "invalid",
    )
    checks.append(ok and result.error == "number_not_in_source")

    ok, result = run(
        "越界措辞拒绝",
        FakeClient({"status": "ok", "answer": "根据通用知识，最多折现5天。", "citedChunkIds": ["7"]}),
        "invalid",
    )
    checks.append(ok and result.error == "forbidden_phrase")

    # 权限上下文：未传入的 restricted 切片不应出现在提示词中。
    # kb_service 只会把已过滤的 TOP 传进来；这里模拟该调用方式。
    restricted = FakeChunk(99, "保密薪资带宽为A至B。", "薪酬/保密")
    messages = GroundedAnswerGenerator(client=FakeClient()).build_messages(
        "年假能折现吗？", TOP, CITATIONS
    )
    prompt = json.dumps(messages, ensure_ascii=False)
    perm_ok = (
        "chunkId=7" in prompt
        and "保密薪资带宽" not in prompt
        and restricted.content not in prompt
    )
    print(f"{'OK ' if perm_ok else 'FAIL'} 权限上下文隔离: 仅含已过滤切片")
    checks.append(perm_ok)

    passed = sum(1 for x in checks if x)
    print(f"\n== 守卫测试: {passed}/{len(checks)} ==")
    sys.exit(0 if passed == len(checks) else 1)


if __name__ == "__main__":
    main()
