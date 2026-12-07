"""重建知识库向量索引（milvus-lite 嵌入式 / Milvus 服务器通用）。

用途：历史上 KB_VECTOR_SEARCH 虽为 true，但 Milvus 不可用，_vectorize_chunks
静默跳过，导致 kb_chunk 有内容却无向量。本脚本按当前 active 文档/版本/切片，
用配置的 EmbeddingClient（.env: EMBED_PROVIDER=openai + bge-m3）重新向量化并
重建集合，写入格式与 app/core/vector_store.py 完全一致（id=kb-{version_id}-{seq}）。

重要：仅 milvus-lite 嵌入式模式是进程独占的（需先停后端）；连接 Milvus 服务器时
无需停后端，且会按 MILVUS_DB_NAME 写入指定数据库（如 milvus_db）。
运行：在 backend/ 下  D:/anaconda/python.exe scripts/rebuild_kb_vectors.py
"""
import os
import sys

# 允许从 backend/ 下直接运行本脚本（否则 scripts/ 在 sys.path，找不到 app 包）
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import create_engine, text

from app.core.config import settings
from app.core.embedding import EmbeddingClient
from app.core.vector_store import vector_store

# 与 vector_store 一致：优先读 MILVUS_ENDPOINT，缺省回退 host:port
URI = settings.MILVUS_ENDPOINT or f"http://{settings.MILVUS_HOST}:{settings.MILVUS_PORT}"


def load_active_chunks():
    """读当前 active 文档→active 版本的切片，按 version 聚合。"""
    eng = create_engine(settings.DATABASE_URL)
    sql = text(
        "SELECT ch.id, ch.version_id, ch.seq, ch.content, d.id AS doc_id, d.access_level "
        "FROM kb_chunk ch "
        "JOIN kb_doc_version v ON v.id = ch.version_id "
        "JOIN kb_document d ON d.id = v.doc_id "
        "WHERE d.status='active' AND d.deleted_at IS NULL AND v.status='active' "
        "ORDER BY d.id, v.id, ch.seq"
    )
    with eng.connect() as c:
        rows = c.execute(sql).fetchall()
    groups = {}
    for r in rows:
        groups.setdefault(r.version_id, {"doc_id": r.doc_id, "level": r.access_level, "chunks": []})
        groups[r.version_id]["chunks"].append({"id": r.id, "seq": r.seq, "content": r.content})
    return rows, groups


def main():
    print("URI =", URI)
    print("MILVUS_DB_NAME =", settings.MILVUS_DB_NAME if URI.startswith(("http://", "https://")) else "(嵌入式忽略)")
    print("EMBED_PROVIDER =", settings.EMBED_PROVIDER, "| EMBED_MODEL =", settings.EMBED_MODEL)

    rows, groups = load_active_chunks()
    print(f"active 文档版本数 = {len(groups)} | active 切片数 = {len(rows)}")
    if not rows:
        print("无 active 切片，退出"); return

    embedder = EmbeddingClient()
    if not embedder.healthy():
        print("ERROR: Embedding 服务不可用，请先启动 Ollama (11434) 并确认 bge-m3 已加载"); sys.exit(2)
    print("Embedding 健康探测 = True")

    from pymilvus import MilvusClient
    cli_args = {"uri": URI}
    if URI.startswith(("http://", "https://")) and settings.MILVUS_DB_NAME:
        cli_args["db_name"] = settings.MILVUS_DB_NAME
    cli = MilvusClient(**cli_args)
    if cli.has_collection(settings.MILVUS_COLLECTION):
        cli.drop_collection(settings.MILVUS_COLLECTION)
        print("已删除旧集合:", settings.MILVUS_COLLECTION)

    # 复用 vector_store 的建集合逻辑，保证 schema/index 与运行时一致
    vector_store._client = cli
    vector_store._tried = False
    vector_store._ready = False
    vector_store._create_collection()
    print("已按 vector_store schema 重建集合（%s / COSINE / dim=%d）"
          % (settings.MILVUS_INDEX_TYPE, settings.EMBED_DIM))

    total = 0
    for version_id, g in sorted(groups.items()):
        texts = [c["content"] for c in g["chunks"]]
        vectors = embedder.embed(texts)
        if len(vectors) != len(texts):
            print(f"WARN version {version_id}: 向量数不匹配，跳过"); continue
        ok = vector_store.upsert_chunks(version_id, g["doc_id"], g["level"], vectors, texts)
        print(f"  version {version_id}: doc={g['doc_id']} level={g['level']} "
              f"chunks={len(texts)} write={'OK' if ok else 'FAIL'}")
        total += len(texts) if ok else 0

    # 关键：写入后必须再 load_collection 一次，让 faiss 构建并持久化索引文件。
    # 否则进程退出后重开，milvus-lite 找不到 .idx 文件会报 "No such file or directory"。
    cli.load_collection(settings.MILVUS_COLLECTION)
    # Milvus 服务器模式下 upsert 后数据可能仍在 growing segment，需 flush 才能读到准确 row_count
    if URI.startswith(("http://", "https://")):
        try:
            cli.flush(settings.MILVUS_COLLECTION)
        except Exception as e:
            print(f"WARN: flush 失败（{e}），row_count 统计可能延迟")
    row_count = cli.get_collection_stats(settings.MILVUS_COLLECTION)["row_count"]
    cli.close()
    print(f"\n回填完成：写入 {total} 条 | 集合 row_count={row_count} | 索引已落盘")

    # 同步 kb_chunk.vector_id（向量检索召回后按此字段回查 MySQL）
    eng = create_engine(settings.DATABASE_URL)
    updated = 0
    with eng.begin() as c:
        for r in rows:
            vid = f"kb-{r.version_id}-{r.seq}"
            c.execute(text("UPDATE kb_chunk SET vector_id=:vid WHERE id=:id"), {"vid": vid, "id": r.id})
            updated += 1
    print(f"kb_chunk.vector_id 同步 {updated} 条")
    if row_count != len(rows):
        print("WARN: 集合行数与 active chunk 数不一致，请排查")


if __name__ == "__main__":
    main()
