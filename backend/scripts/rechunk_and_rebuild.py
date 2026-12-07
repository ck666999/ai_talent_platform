"""
重新对知识库文档切片 + 用千问向量模型重建 Milvus 集合（2026-12-05）。

和旧的 rebuild_kb_vectors.py 的区别：
    旧脚本只把「已经切好的 kb_chunk」重新向量化，不改变切片数量和内容；
    本脚本先用新的分层切片器（app/services/chunking.py）把文档**重新切一遍**，
    再用 Qwen3-Embedding-0.6B 重新向量化，最后重建 milvus_db.kb_chunks。

原文来源（按优先级）：
    1) sys_file.object_key 对应的原始文件（3 份正式制度文档有，含「第X章/第X条」结构）
    2) 没有原文件时，把现有 kb_chunk 按 seq 拼接还原正文（8 份 demo 文档属于这种）
    两种情况都会如实打印，不假装读到了原文件。

安全边界：
    - 执行前把现有 kb_chunk 全量导出到 data/backup/ 做备份；
    - 只动本系统的 milvus_db.kb_chunks 集合，其它 9 个集合不碰；
    - 重新切片会重新分配 chunk.id，历史 kb_qa_log.cited_chunk_ids 只是日志、不修改；
    - 可重复执行（每次都按同样规则重切，结果稳定）。

运行：在 backend/ 下  D:/anaconda/python.exe scripts/rechunk_and_rebuild.py
"""
import json
import os
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.embedding import EmbeddingClient
from app.core.vector_store import vector_store
from app.models.kb_chunk import KbChunk
from app.models.kb_doc_version import KbDocVersion
from app.services.chunking import build_index_text, split_document
from app.services.storage_service import read_object

BACKUP_DIR = Path(__file__).resolve().parent.parent / "data" / "backup"
URI = settings.MILVUS_ENDPOINT or f"http://{settings.MILVUS_HOST}:{settings.MILVUS_PORT}"


def backup_existing_chunks(session: Session) -> Path:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    rows = session.execute(text(
        "SELECT id,version_id,seq,chapter_path,chunk_type,content,token_count,page_no,vector_id "
        "FROM kb_chunk ORDER BY id"
    )).fetchall()
    payload = [
        {"id": r.id, "version_id": r.version_id, "seq": r.seq,
         "chapter_path": r.chapter_path, "chunk_type": r.chunk_type,
         "content": r.content, "token_count": r.token_count,
         "page_no": r.page_no, "vector_id": r.vector_id}
        for r in rows
    ]
    path = BACKUP_DIR / f"kb_chunk_before_rechunk_{datetime.now():%Y%m%d_%H%M%S}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[备份] 旧切片 {len(payload)} 条 -> {path}")
    return path


def load_versions(session: Session):
    sql = text(
        "SELECT v.id AS version_id, d.id AS doc_id, d.title, d.access_level, f.object_key "
        "FROM kb_doc_version v "
        "JOIN kb_document d ON d.id=v.doc_id "
        "LEFT JOIN sys_file f ON f.id=v.file_id "
        "WHERE v.status='active' AND d.status='active' AND d.deleted_at IS NULL "
        "ORDER BY v.id"
    )
    return session.execute(sql).fetchall()


def source_text(session: Session, version_id: int, object_key) -> tuple[str, str]:
    if object_key:
        raw = read_object(object_key)
        if raw:
            return raw.decode("utf-8", errors="ignore"), "原始文件(sys_file)"
    rows = (session.query(KbChunk)
            .filter(KbChunk.version_id == version_id)
            .order_by(KbChunk.seq).all())
    return "\n\n".join(r.content or "" for r in rows), "现有切片拼接还原"


def rechunk_all(session: Session) -> dict:
    stats = {"versions": 0, "old_chunks": 0, "new_chunks": 0, "source_file": 0, "source_join": 0}
    for row in load_versions(session):
        vid, doc_id, title, level, object_key = row
        old = session.query(KbChunk).filter(KbChunk.version_id == vid).count()
        text_src, src_kind = source_text(session, vid, object_key)
        if src_kind.startswith("原始文件"):
            stats["source_file"] += 1
        else:
            stats["source_join"] += 1

        chunks = split_document(
            text_src, title,
            chunk_size=settings.KB_CHUNK_SIZE,
            overlap=settings.KB_CHUNK_OVERLAP,
            min_chunk_size=settings.KB_CHUNK_MIN_SIZE,
        )
        session.query(KbChunk).filter(KbChunk.version_id == vid).delete(synchronize_session=False)
        session.flush()
        for c in chunks:
            session.add(KbChunk(
                version_id=vid,
                seq=c.seq,
                chapter_path=(c.chapter_path or title)[:512],
                chunk_type=(c.chunk_type or "paragraph")[:16],
                content=c.content,
                token_count=c.token_count,
                page_no=None,
            ))
        ver = session.query(KbDocVersion).get(vid)
        ver.chunk_count = len(chunks)
        ver.processed_at = datetime.now()
        session.flush()
        stats["versions"] += 1
        stats["old_chunks"] += old
        stats["new_chunks"] += len(chunks)
        print(f"  version {vid:>3} | {title[:18]:<18} | {src_kind:<18} | "
              f"{old} 片 -> {len(chunks)} 片 | 文本 {len(text_src)} 字")
    session.commit()
    return stats


def rebuild_vectors(session: Session) -> int:
    from pymilvus import MilvusClient

    print("\n[向量化] provider =", settings.EMBED_PROVIDER, "| model =", settings.EMBED_MODEL)
    embedder = EmbeddingClient()
    if not embedder.healthy():
        print("ERROR: Embedding 不可用（qwen3 模型/依赖没就绪？）")
        sys.exit(2)
    print("[向量化] 健康探测 = True")

    cli_args = {"uri": URI}
    if URI.startswith(("http://", "https://")) and settings.MILVUS_DB_NAME:
        cli_args["db_name"] = settings.MILVUS_DB_NAME
    cli = MilvusClient(**cli_args)
    if cli.has_collection(settings.MILVUS_COLLECTION):
        cli.drop_collection(settings.MILVUS_COLLECTION)
        print("已删除旧集合:", settings.MILVUS_COLLECTION)
    vector_store._client = cli
    vector_store._tried = False
    vector_store._ready = False
    vector_store._create_collection()
    print(f"已按当前 schema 重建（index={settings.MILVUS_INDEX_TYPE} / COSINE / dim={settings.EMBED_DIM}）")

    sql = text(
        "SELECT ch.id, ch.version_id, ch.seq, ch.content, ch.chapter_path, "
        "d.id AS doc_id, d.access_level "
        "FROM kb_chunk ch JOIN kb_doc_version v ON v.id=ch.version_id "
        "JOIN kb_document d ON d.id=v.doc_id "
        "WHERE d.status='active' AND d.deleted_at IS NULL AND v.status='active' "
        "ORDER BY d.id, v.id, ch.seq"
    )
    rows = session.execute(sql).fetchall()
    groups = {}
    for r in rows:
        groups.setdefault(r.version_id, {"doc_id": r.doc_id, "level": r.access_level, "chunks": []})
        groups[r.version_id]["chunks"].append(r)

    total = 0
    for vid, g in sorted(groups.items()):
        texts = [build_index_text(c.chapter_path, c.content) for c in g["chunks"]]
        vectors = embedder.embed(texts)
        if len(vectors) != len(texts):
            print(f"WARN version {vid}: 向量数不匹配，跳过")
            continue
        ok = vector_store.upsert_chunks(vid, g["doc_id"], g["level"], vectors, texts)
        print(f"  version {vid:>3}: doc={g['doc_id']} level={g['level']} "
              f"chunks={len(texts)} write={'OK' if ok else 'FAIL'}")
        total += len(texts) if ok else 0

    cli.load_collection(settings.MILVUS_COLLECTION)
    if URI.startswith(("http://", "https://")):
        try:
            cli.flush(settings.MILVUS_COLLECTION)
        except Exception as e:
            print(f"WARN: flush 失败（{e}），row_count 可能延迟")
    row_count = cli.get_collection_stats(settings.MILVUS_COLLECTION)["row_count"]
    cli.close()
    print(f"[向量化] 写入 {total} 条 | 集合 row_count={row_count}")

    with create_engine(settings.DATABASE_URL).begin() as c:
        for r in rows:
            c.execute(text("UPDATE kb_chunk SET vector_id=:vid WHERE id=:id"),
                      {"vid": f"kb-{r.version_id}-{r.seq}", "id": r.id})
    print(f"[向量化] kb_chunk.vector_id 同步 {len(rows)} 条")
    if row_count != len(rows):
        print(f"WARN: 集合行数 {row_count} 与 active 切片数 {len(rows)} 不一致")
    return row_count


def main():
    print("URI =", URI, "| DB =", settings.MILVUS_DB_NAME)
    print("切片参数: chunk_size =", settings.KB_CHUNK_SIZE,
          "| overlap =", settings.KB_CHUNK_OVERLAP,
          "| min_chunk_size =", settings.KB_CHUNK_MIN_SIZE)
    engine = create_engine(settings.DATABASE_URL)
    with Session(engine) as session:
        backup_existing_chunks(session)
        print("\n[重新切片]")
        stats = rechunk_all(session)
        print(f"\n[重新切片] 共 {stats['versions']} 个版本 | "
              f"{stats['old_chunks']} 片 -> {stats['new_chunks']} 片 "
              f"| 原始文件 {stats['source_file']} 份 / 拼接还原 {stats['source_join']} 份")
        row_count = rebuild_vectors(session)
    print(f"\n完成：milvus_db.kb_chunks row_count = {row_count}")


if __name__ == "__main__":
    main()
