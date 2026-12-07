"""向量切片文本字段（content）写入契约测试。

背景：milvus_db.kb_chunks 原先只存 id/vector/doc_id/version_id/seq/access_level，
Attu 里看不到切片原文。本测试确保新增/重建文档时原文会随向量一并写入，
且旧调用点不传 texts 时仍能正常写入（兼容降级）。
"""
from app.core.vector_store import VectorStore


class _FakeClient:
    def __init__(self):
        self.rows = None

    def upsert(self, collection, rows):
        self.rows = rows


def _ready_store():
    store = VectorStore()
    store._client = _FakeClient()
    store._ready = True
    store._tried = True
    return store


def test_upsert_chunks_writes_source_text():
    store = _ready_store()
    vec = [0.01] * 1024
    ok = store.upsert_chunks(999, 1, "internal", [vec, vec],
                            ["第一段制度文本", "第二段制度文本"])
    assert ok is True
    rows = store._client.rows
    assert len(rows) == 2
    assert rows[0]["content"] == "第一段制度文本"
    assert rows[1]["content"] == "第二段制度文本"
    assert rows[0]["id"] == "kb-999-0" and rows[1]["id"] == "kb-999-1"
    assert rows[0]["access_level"] == "internal"


def test_upsert_chunks_without_texts_is_backward_compatible():
    store = _ready_store()
    ok = store.upsert_chunks(999, 1, "internal", [[0.01] * 1024])
    assert ok is True
    assert store._client.rows[0]["content"] == ""


def test_long_text_is_clipped_by_utf8_bytes():
    from app.core.vector_store import _MAX_CONTENT_BYTES, _clip_content
    text = "中" * (_MAX_CONTENT_BYTES + 100)
    clipped = _clip_content(text)
    assert len(clipped.encode("utf-8")) <= _MAX_CONTENT_BYTES
    assert clipped.startswith("中")
