"""
Milvus 向量库封装 - M3 知识库切片向量存储与检索

连接形态（MILVUS_ENDPOINT）：
    http://host:port   服务器模式（生产，pymilvus）
    本地文件路径        嵌入式模式（milvus-lite，本地开发/测试，Python>=3.10）

设计约束：
    - 懒导入 pymilvus：依赖缺失或连接失败时 available()=False，kb 自动降级 LIKE
    - 权限过滤在 Milvus 标量过滤层执行（access_level），召回后再经 MySQL 复核一次
      （防御纵深：受限内容绝不进入模型上下文，见 M3 硬要求 #2）
"""
import logging
from typing import Dict, List, Optional

from app.core.config import settings

logger = logging.getLogger("vector_store")

# 集合 schema 常量
_DIM = settings.EMBED_DIM
# 切片原文存入 Milvus VarChar（按 UTF-8 字节计长），超长按字节安全截断，避免写入失败
_MAX_CONTENT_BYTES = 8192


def _clip_content(text: str) -> str:
    raw = (text or "").encode("utf-8")
    if len(raw) <= _MAX_CONTENT_BYTES:
        return text or ""
    return raw[:_MAX_CONTENT_BYTES].decode("utf-8", errors="ignore")


class VectorStore:
    """Milvus 客户端薄封装。所有方法失败均返回 False/空且记录日志，不向上抛。"""

    def __init__(self):
        self._client = None
        self._ready = False
        self._tried = False

    # ------------------------------------------------------------
    # 连接与集合
    # ------------------------------------------------------------
    def _ensure(self) -> bool:
        if self._tried:
            return self._ready
        self._tried = True
        try:
            from pymilvus import MilvusClient  # 懒导入：缺失依赖不影响其它模块
        except ImportError:
            logger.warning("pymilvus 未安装，向量检索不可用（降级 LIKE）")
            return False

        uri = settings.MILVUS_ENDPOINT or f"http://{settings.MILVUS_HOST}:{settings.MILVUS_PORT}"
        # 服务器模式可指定数据库；嵌入式 milvus-lite 不支持 db_name，且要求父目录已存在
        conn = {"uri": uri}
        if not uri.startswith(("http://", "https://")):
            import os
            parent = os.path.dirname(os.path.abspath(uri))
            os.makedirs(parent, exist_ok=True)
        elif settings.MILVUS_DB_NAME:
            conn["db_name"] = settings.MILVUS_DB_NAME
        try:
            self._client = MilvusClient(**conn)
            if not self._client.has_collection(settings.MILVUS_COLLECTION):
                self._create_collection()
            self._client.load_collection(settings.MILVUS_COLLECTION)
            self._ready = True
        except Exception as e:
            logger.warning("Milvus 不可用（%s），知识库降级为关键词检索", e)
            self._client = None
            self._ready = False
        return self._ready

    def _create_collection(self) -> None:
        from pymilvus import CollectionSchema, DataType, FieldSchema

        fields = [
            FieldSchema("id", DataType.VARCHAR, max_length=64, is_primary=True),
            FieldSchema("vector", DataType.FLOAT_VECTOR, dim=_DIM),
            FieldSchema("doc_id", DataType.INT64),
            FieldSchema("version_id", DataType.INT64),
            FieldSchema("seq", DataType.INT64),
            FieldSchema("access_level", DataType.VARCHAR, max_length=16),
            # 切片原文：便于在 Attu / 向量库直接查看每条向量对应的文本，
            # 同时保留 MySQL kb_chunk.content 作为业务权威来源（检索仍回查 MySQL）。
            FieldSchema("content", DataType.VARCHAR, max_length=_MAX_CONTENT_BYTES),
        ]
        schema = CollectionSchema(fields, description="kb chunks with source text")
        index_params = self._client.prepare_index_params()
        index_type = (settings.MILVUS_INDEX_TYPE or "HNSW").upper()
        # FLAT 无需索引文件，规避 milvus-lite 在 Windows 中文路径下 HNSW .idx 落盘失败；
        # 服务器模式默认 HNSW，大规模数据仍用近似最近邻。
        if index_type == "FLAT":
            index_params.add_index(field_name="vector", index_type="FLAT", metric_type="COSINE")
        else:
            index_params.add_index(
                field_name="vector", index_type="HNSW",
                metric_type="COSINE", params={"M": 16, "efConstruction": 200},
            )
        self._client.create_collection(
            settings.MILVUS_COLLECTION, schema=schema, index_params=index_params
        )

    def reset(self) -> None:
        """重置连接状态（供配置热更/测试用）。"""
        self._client = None
        self._ready = False
        self._tried = False

    def available(self) -> bool:
        return self._ensure()

    # ------------------------------------------------------------
    # 写入 / 删除
    # ------------------------------------------------------------
    def upsert_chunks(
        self, version_id: int, doc_id: int, access_level: str,
        vectors: List[List[float]], texts: Optional[List[str]] = None
    ) -> bool:
        """按 seq 顺序写入切片向量，vector_id 规则 kb-{version_id}-{seq}。

        texts 与 vectors 一一对应；不传时 content 写空串（兼容旧调用点）。
        """
        if not self._ensure() or not vectors:
            return False
        try:
            rows = [
                {
                    "id": f"kb-{version_id}-{seq}",
                    "vector": vec,
                    "doc_id": int(doc_id),
                    "version_id": int(version_id),
                    "seq": seq,
                    "access_level": access_level,
                    "content": _clip_content(texts[seq]) if texts and seq < len(texts) else "",
                }
                for seq, vec in enumerate(vectors)
            ]
            self._client.upsert(settings.MILVUS_COLLECTION, rows)
            return True
        except Exception as e:
            logger.warning("切片向量写入失败（%s），本次保持 LIKE 模式", e)
            return False

    def delete_by_doc(self, doc_id: int) -> bool:
        if not self._ensure():
            return False
        try:
            self._client.delete(settings.MILVUS_COLLECTION, filter=f"doc_id == {int(doc_id)}")
            return True
        except Exception as e:
            logger.warning("Milvus 按 doc 删除失败（%s）", e)
            return False

    # ------------------------------------------------------------
    # 检索
    # ------------------------------------------------------------
    def search(
        self, query_vector: List[float], levels: List[str], top_n: int
    ) -> List[Dict]:
        """向量检索：权限过滤在 Milvus 标量层执行。返回 [{id, score, version_id, seq}]。"""
        if not self._ensure():
            return []
        levels_expr = ", ".join(f'"{lv}"' for lv in levels)
        try:
            res = self._client.search(
                collection_name=settings.MILVUS_COLLECTION,
                data=[query_vector],
                filter=f"access_level in [{levels_expr}]",
                limit=top_n,
                output_fields=["version_id", "seq", "access_level"],
                search_params={"metric_type": "COSINE"},
            )
        except Exception as e:
            logger.warning("Milvus 检索失败（%s），降级 LIKE", e)
            return []
        hits = res[0] if res else []
        return [
            {
                "id": h["id"],
                "score": float(h["distance"]),
                "version_id": int(h["entity"]["version_id"]),
                "seq": int(h["entity"]["seq"]),
            }
            for h in hits
        ]

    def count(self) -> Optional[int]:
        """集合内向量总数（诊断/验证用）。"""
        if not self._ensure():
            return None
        try:
            return int(self._client.get_collection_stats(settings.MILVUS_COLLECTION)["row_count"])
        except Exception:
            return None


# 进程级单例
vector_store = VectorStore()
