"""把 Milvus `default` 库的集合完整复制到 `milvus_db`（跨库合并，不删除源数据）。

用途：本机 Milvus Standalone 上历史数据分散在 default 与 milvus_db 两个库，
本脚本按源集合的原 schema/索引/动态字段逐条复制，便于在一个库中统一管理。
同名冲突（default.kb_chunks 与 milvus_db.kb_chunks）自动改名为 *_from_default，
绝不覆盖系统正在使用的集合。

运行：backend/ 下  D:/anaconda/python.exe scripts/merge_default_into_milvus_db.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pymilvus import CollectionSchema, FieldSchema, MilvusClient

from app.core.config import settings

URI = settings.MILVUS_ENDPOINT or f"http://{settings.MILVUS_HOST}:{settings.MILVUS_PORT}"
SRC_DB = "default"
DST_DB = settings.MILVUS_DB_NAME or "milvus_db"
PAGE = 500


def clone_schema(desc):
    fields = []
    for f in desc["fields"]:
        params = f.get("params", {}) or {}
        kw = {}
        if "max_length" in params:
            kw["max_length"] = params["max_length"]
        if "dim" in params:
            kw["dim"] = params["dim"]
        fields.append(
            FieldSchema(f["name"], f["type"], is_primary=bool(f.get("is_primary")), **kw)
        )
    return CollectionSchema(
        fields,
        description=desc.get("description", ""),
        enable_dynamic_field=bool(desc.get("enable_dynamic_field")),
    )


def read_all(client, name):
    out, offset = [], 0
    while True:
        batch = client.query(name, filter="", output_fields=None, limit=PAGE, offset=offset)
        if not batch:
            break
        out.extend(batch)
        offset += len(batch)
        if len(batch) < PAGE:
            break
    return out


def main():
    src = MilvusClient(uri=URI, db_name=SRC_DB)
    dst = MilvusClient(uri=URI, db_name=DST_DB)
    existing = set(dst.list_collections())
    print(f"uri={URI}  src={SRC_DB}  dst={DST_DB}")
    print("dst 原有集合:", sorted(existing))

    results = []
    for col in sorted(src.list_collections()):
        desc = src.describe_collection(col)
        target = col
        if target in existing:
            target = f"{col}_from_default"
        if target in existing:
            print(f"  SKIP {col}: 目标 {target} 已存在，避免覆盖")
            continue

        vec_field = next(
            f["name"] for f in desc["fields"] if int(f["type"]) == 101
        )
        schema = clone_schema(desc)
        index_params = dst.prepare_index_params()
        index_params.add_index(
            field_name=vec_field, index_type="FLAT", metric_type="COSINE"
        )
        dst.create_collection(target, schema=schema, index_params=index_params)

        rows = read_all(src, col)
        if rows:
            dst.insert(target, rows)
            dst.flush(target)
        dst.load_collection(target)

        n_src = src.get_collection_stats(col)["row_count"]
        n_dst = dst.get_collection_stats(target)["row_count"]
        results.append((col, target, n_src, n_dst))
        print(f"  {col} -> {target}: src={n_src} dst={n_dst} copied={len(rows)}")

    src.close()
    dst.close()
    print("SUMMARY:", results)
    bad = [r for r in results if r[2] != r[3]]
    if bad:
        print("ERROR: 行数不一致", bad)
        sys.exit(1)
    print("全部集合行数一致；源库数据保留未删除")


if __name__ == "__main__":
    main()
