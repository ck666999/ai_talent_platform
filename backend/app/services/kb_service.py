"""
知识库服务 - M3 RAG 知识库，接口契约 3.3（7 个接口）

设计约束（来自 M3 确认单）：
    1. **权限过滤在检索前执行**（硬要求 #2）：受限内容绝不能进入模型上下文。
       三档：public（全员）/ internal（所有登录用户）/ restricted（系统管理员+HR 负责人）。
    2. **引用必须来自实际召回切片**（硬要求 #1）：禁止模型自行编造条款号。
    3. **禁止用模型通用知识补充回答**（M3.4 红线）：无高置信匹配时回复“未找到相关规定”
       + 列出最接近 2~3 条相关条款 + 建议咨询 HR。
    4. **多文档冲突并列展示**（M3.3）：不同文档给出不同答案时，并列两条引用 + 提示咨询 HR。
    5. **版本管理**（M3.1）：新版上传后旧版自动下架，检索只命中当前有效版。

降级策略（环境未就绪时）：
    - Milvus 不可用：检索退化为 MySQL LIKE 关键词匹配，按章节路径和内容相关性排序。
    - LLM 不可用：问答退化为“直接返回检索到的切片内容 + 条款级引用”，不生成模型摘要。
    - 两者都不可用时，系统仍可正常回答“基于已入库文档”的问题，只是不做语义向量检索和模型润色。
"""
import json
import logging
import re
from datetime import datetime
from typing import Optional

from sqlalchemy import or_, func, desc
from sqlalchemy.orm import Session, joinedload

from app.core.config import settings
from app.core.embedding import EmbeddingClient
from app.core.permission_context import PermContext
from app.core.vector_store import vector_store
from app.exceptions import AppException
from app.models.kb_chunk import KbChunk
from app.models.kb_doc_version import KbDocVersion
from app.models.kb_document import KbDocument
from app.models.kb_qa_log import KbQALog
from app.models.kb_miss_question import KbMissQuestion
from app.models.sys_file import SysFile
from app.models.sys_operation_log import SysOperationLog
from app.services.kb_answer import GroundedAnswerGenerator
from app.services.storage_service import save_upload, read_object
from app.services.chunking import split_document, build_index_text
from app.services.hybrid_retrieval import HybridRetriever, RetrievalDiagnostics

logger = logging.getLogger("kb_service")

# 三档权限对应的可见档级
ACCESS_LEVELS_PUBLIC = ["public"]
ACCESS_LEVELS_INTERNAL = ["public", "internal"]
ACCESS_LEVELS_RESTRICTED = ["public", "internal", "restricted"]

# 语义阈值统一从 settings.VECTOR_MIN_SCORE_SEMANTIC 读取，避免两处配置漂移。
# 单次检索返回的切片数
TOP_N = 5
# 近似条款展示数
APPROX_N = 3


def _visible_levels(ctx: PermContext) -> list[str]:
    """根据用户角色返回可见的 access_level 列表（M3.2 三档权限）"""
    if ctx.is_admin or ctx.is_hr_lead:
        return ACCESS_LEVELS_RESTRICTED
    # 员工、HR 专员、业务负责人均属于“员工及以上”，可见 public + internal
    return ACCESS_LEVELS_INTERNAL


class KbService:
    def __init__(self, db: Session):
        self.db = db
        self._embedder = EmbeddingClient()

    # ============================================================
    # 文档上传（30 POST /kb/docs）
    # ============================================================
    def upload_doc(
        self,
        ctx: PermContext,
        filename: str,
        file_bytes: bytes,
        category: str,
        access_level: str = "internal",
    ) -> dict:
        """上传知识库文档。HR 负责人 + 系统管理员可上传。"""
        if not (ctx.is_admin or ctx.is_hr_lead):
            raise AppException(status_code=403, detail="仅 HR 负责人与系统管理员可上传文档", code="40300")

        if access_level not in ("public", "internal", "restricted"):
            raise AppException(status_code=400, detail="档位非法：public|internal|restricted", code="40000")

        # 保存文件到对象存储
        sf = save_upload(self.db, file_bytes, filename, biz_type="kb_doc", uploaded_by=ctx.user_id)
        self.db.flush()

        # 计算下一个版本号
        existing = (
            self.db.query(func.max(KbDocVersion.version_no))
            .filter(KbDocVersion.doc_id == 0)  # 占位，下面重算
        )
        # 先创建文档记录，拿到 doc_id
        doc = KbDocument(
            tenant_id=1,
            title=filename.rsplit(".", 1)[0] if "." in filename else filename,
            category=category,
            access_level=access_level,
            status="active",
            created_by=ctx.user_id,
        )
        self.db.add(doc)
        self.db.flush()

        # 创建版本 v1，状态 processing（等待切片完成）
        version = KbDocVersion(
            doc_id=doc.id,
            version_no=1,
            file_id=sf.id,
            status="processing",
            chunk_count=0,
        )
        self.db.add(version)
        self.db.flush()

        doc.current_version_id = version.id
        self.db.commit()

        # 同步执行切片（降级模式：纯文本切片，不向量化）
        self._process_chunks(doc.id, version.id, file_bytes, filename)

        return {
            "docId": str(doc.id),
            "title": doc.title,
            "category": doc.category,
            "accessLevel": doc.access_level,
            "version": 1,
            "status": doc.status,
        }

    def _process_chunks(self, doc_id: int, version_id: int, file_bytes: bytes, filename: str) -> None:
        """文档切片（2026-12-05 升级：结构感知分层切片）。

        旧实现按空行分段、攒够 600 字切一块、重叠 50 字，章节信息全丢、粒度太粗。
        现在改为 app/services/chunking.py 的 split_document()：
            先认「第X章 / 第X节 / 第X条 / Markdown 标题」拆语义单元，
            超 300 字按句递归切、短于 120 字与同章邻居合并，相邻片重叠 60 字，
            并把章节路径、条款号、chunk_type、估算 token_count 全部写回 kb_chunk。
        文件解析（PDF/DOCX）仍由上传链路负责，本函数只处理纯文本。
        """
        try:
            text = file_bytes.decode("utf-8", errors="ignore")
        except Exception:
            text = ""

        doc = self.db.query(KbDocument).get(doc_id)
        title = doc.title if doc else filename
        chunks = split_document(
            text, title,
            chunk_size=settings.KB_CHUNK_SIZE,
            overlap=settings.KB_CHUNK_OVERLAP,
            min_chunk_size=settings.KB_CHUNK_MIN_SIZE,
        )

        chunk_objs = []
        for c in chunks:
            chunk_objs.append(
                KbChunk(
                    version_id=version_id,
                    seq=c.seq,
                    chapter_path=(c.chapter_path or title)[:512],
                    chunk_type=(c.chunk_type or "paragraph")[:16],
                    content=c.content,
                    token_count=c.token_count,
                    page_no=None,
                )
            )

        if chunk_objs:
            self.db.add_all(chunk_objs)
            self.db.flush()
            version = self.db.query(KbDocVersion).get(version_id)
            version.chunk_count = len(chunk_objs)
            version.status = "active"
            version.processed_at = datetime.now()

            # 向量化写入 Milvus（失败不阻塞入库，保持 LIKE 降级模式可用）
            self._vectorize_chunks(doc_id, version_id, doc.access_level if doc else "internal", chunk_objs)
        else:
            version = self.db.query(KbDocVersion).get(version_id)
            version.status = "failed"

        self.db.commit()

    def _vectorize_chunks(self, doc_id: int, version_id: int, access_level: str, chunk_objs) -> None:
        """切片向量化并写入 Milvus。任何失败均静默降级（vector_id 留空）。

        向量化输入 = 章节路径 + 原文（build_index_text），不是纯 content：
        这样「第几章第几条」这类标题词也进入向量与 BM25 索引，用户按章名提问也能命中。
        """
        if not settings.KB_VECTOR_SEARCH:
            return
        texts = [build_index_text(c.chapter_path, c.content) for c in chunk_objs]
        try:
            vectors = self._embedder.embed(texts)
        except Exception as e:
            print(f"[kb] embedding 失败，跳过向量化: {e}")
            return
        if len(vectors) != len(chunk_objs):
            return
        if vector_store.upsert_chunks(version_id, doc_id, access_level, vectors, texts):
            for seq, c in enumerate(chunk_objs):
                c.vector_id = f"kb-{version_id}-{seq}"

    # ============================================================
    # 文档列表（31 GET /kb/docs）
    # ============================================================
    def list_docs(
        self,
        ctx: PermContext,
        page: int = 1,
        page_size: int = 20,
        category: Optional[str] = None,
        keyword: Optional[str] = None,
    ) -> dict:
        """文档列表，三档权限过滤在 SQL 层执行。"""
        levels = _visible_levels(ctx)
        q = self.db.query(KbDocument).filter(
            KbDocument.deleted_at.is_(None),
            KbDocument.status == "active",
            KbDocument.access_level.in_(levels),
        )
        if category:
            q = q.filter(KbDocument.category == category)
        if keyword:
            like = f"%{keyword}%"
            q = q.filter(or_(KbDocument.title.like(like), KbDocument.category.like(like)))

        total = q.count()
        rows = (
            q.order_by(desc(KbDocument.updated_at))
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )

        # 关联当前版本的 chunk 数
        version_ids = [r.current_version_id for r in rows if r.current_version_id]
        chunk_map = {}
        if version_ids:
            rows_ver = (
                self.db.query(KbDocVersion.doc_id, func.sum(KbDocVersion.chunk_count))
                .filter(KbDocVersion.doc_id.in_([r.id for r in rows]))
                .group_by(KbDocVersion.doc_id)
                .all()
            )
            chunk_map = {doc_id: cnt or 0 for doc_id, cnt in rows_ver}

        return {
            "list": [
                {
                    "id": str(r.id),
                    "title": r.title,
                    "category": r.category,
                    "accessLevel": r.access_level,
                    "status": r.status,
                    "chunkCount": chunk_map.get(r.id, 0),
                    "createdAt": r.created_at.isoformat() + "+08:00" if r.created_at else None,
                    "updatedAt": r.updated_at.isoformat() + "+08:00" if r.updated_at else None,
                }
                for r in rows
            ],
            "total": total,
            "page": page,
            "pageSize": page_size,
        }

    # ============================================================
    # 调整档位（32 PUT /kb/docs/{id}/level）
    # ============================================================
    def set_level(self, ctx: PermContext, doc_id: int, access_level: str) -> dict:
        if access_level not in ("public", "internal", "restricted"):
            raise AppException(status_code=400, detail="档位非法", code="40000")
        if not (ctx.is_admin or ctx.is_hr_lead):
            raise AppException(status_code=403, detail="仅 HR 负责人与系统管理员可调整档位", code="40300")

        doc = self.db.query(KbDocument).filter(
            KbDocument.id == doc_id, KbDocument.deleted_at.is_(None)
        ).first()
        if not doc:
            raise AppException(status_code=404, detail="文档不存在", code="40401")

        doc.access_level = access_level
        self.db.commit()
        return {"id": str(doc.id), "accessLevel": doc.access_level}

    # ============================================================
    # 下架文档（33 DELETE /kb/docs/{id}）
    # ============================================================
    def archive_doc(self, ctx: PermContext, doc_id: int) -> dict:
        if not (ctx.is_admin or ctx.is_hr_lead):
            raise AppException(status_code=403, detail="仅 HR 负责人与系统管理员可下架文档", code="40300")

        doc = self.db.query(KbDocument).filter(
            KbDocument.id == doc_id, KbDocument.deleted_at.is_(None)
        ).first()
        if not doc:
            raise AppException(status_code=404, detail="文档不存在", code="40401")

        doc.status = "archived"
        doc.deleted_at = datetime.now()
        # 关联版本也下架
        self.db.query(KbDocVersion).filter(KbDocVersion.doc_id == doc_id).update(
            {KbDocVersion.status: "archived"}, synchronize_session=False
        )
        # 同步清理 Milvus 向量（best-effort，失败不影响下架）
        if settings.KB_VECTOR_SEARCH:
            vector_store.delete_by_doc(doc_id)
        self.db.commit()
        return {"id": str(doc.id), "status": "archived"}

    # ============================================================
    # 版本历史（34 GET /kb/docs/{id}/versions）
    # ============================================================
    def list_versions(self, ctx: PermContext, doc_id: int) -> dict:
        if not (ctx.is_admin or ctx.is_hr_lead):
            raise AppException(status_code=403, detail="仅 HR 负责人与系统管理员可查看版本历史", code="40300")

        rows = (
            self.db.query(KbDocVersion)
            .filter(KbDocVersion.doc_id == doc_id)
            .order_by(desc(KbDocVersion.version_no))
            .all()
        )
        if not rows:
            raise AppException(status_code=404, detail="文档不存在", code="40401")

        return {
            "docId": str(doc_id),
            "versions": [
                {
                    "versionNo": r.version_no,
                    "status": r.status,
                    "chunkCount": r.chunk_count,
                    "processedAt": r.processed_at.isoformat() + "+08:00" if r.processed_at else None,
                    "createdAt": r.created_at.isoformat() + "+08:00" if r.created_at else None,
                }
                for r in rows
            ],
        }

    # ============================================================
    # 知识问答（35 POST /kb/ask）
    # ============================================================
    def ask(
        self,
        ctx: PermContext,
        question: str,
    ) -> dict:
        """知识问答（M3.3 链路）。

        流程：意图识别 → 权限过滤 → 检索 → 置信度判定 → 冲突检测 → 生成答案 + 引用 → 记录日志。
        降级模式下：检索用 LIKE，答案直接返回切片内容，不依赖 LLM。
        """
        q = (question or "").strip()
        if not q:
            raise AppException(status_code=400, detail="问题不能为空", code="40000")

        # ---------- 意图识别：个人数据类问题引导到业务模块（M3.6-附） ----------
        if self._looks_like_personal_query(q):
            self._write_qa_log(ctx, q, None, hit=False, confidence=0.0)
            return {
                "answer": "您的问题涉及个人档案数据，请前往“人才档案”模块查询或申请导出。",
                "hit": False,
                "citations": [],
                "conflict": False,
                "guideToTalent": True,
            }

        # ---------- 权限过滤 + 混合检索（在 SQL 层完成，不靠生成后过滤） ----------
        levels = _visible_levels(ctx)
        scored, retrieval_mode, low_scored, retrieval_diag = self._retrieve(ctx, q, levels)

        top = scored[:TOP_N]

        # ---------- 置信度判定（低于阈值 → 未命中，不生成答案） ----------
        if not top:
            self._write_qa_log(ctx, q, None, hit=False, confidence=0.0)
            self._record_miss(q)
            approx = self._approx_clauses(q, levels, low_scored, limit=APPROX_N)
            return {
                "answer": "未找到相关规定。",
                "hit": False,
                "citations": [],
                "conflict": False,
                "guideToTalent": False,
                "approximateClauses": approx,
                "suggestion": "建议咨询 HR 或补充相关制度文档。",
                "answerMode": "rule-miss",
                "retrieval": retrieval_mode,
                "retrievalDetail": retrieval_diag.as_dict(),
            }

        # ---------- 多文档冲突检测（M3.3）：同一问题不同文档给不同答案 ----------
        citations = []
        doc_titles = set()
        for score, c in top:
            ver = self.db.query(KbDocVersion).filter(KbDocVersion.id == c.version_id).first()
            d = self.db.query(KbDocument).filter(KbDocument.id == ver.doc_id).first() if ver else None
            doc_titles.add(d.title if d else "未知文档")
            citations.append({
                "chunkId": str(c.id),
                "docTitle": d.title if d else "未知文档",
                "chapterPath": c.chapter_path,
                "content": c.content[:300] + ("…" if len(c.content) > 300 else ""),
                "score": score,
            })

        conflict = len(doc_titles) > 1 and len(top) >= 2

        if retrieval_mode in ("vector", "hybrid-rerank"):
            # 向量余弦 / Qwen3 精排 yes 概率，本身就在 0~1 且已过阈值，可直接当置信度
            confidence = min(0.99, top[0][0])
        else:
            confidence = min(0.95, 0.5 + 0.1 * len(top))

        # ---------- 生成答案 ----------
        best = top[0][1]
        best_ver = self.db.query(KbDocVersion).filter(KbDocVersion.id == best.version_id).first()
        best_doc = self.db.query(KbDocument).filter(KbDocument.id == best_ver.doc_id).first() if best_ver else None
        answer = self._rule_answer(best, best_doc)
        answer_mode = "rule"
        model_version = "rule-based-v1"
        prompt_version = "v1"
        llm_status = None
        llm_error = None
        llm_latency_ms = None

        # 只有命中且不是纯 LIKE 兜底时才尝试大模型重组；未命中绝不调用模型。
        if settings.KB_ANSWER_MODE == "llm" and retrieval_mode != "keyword":
            try:
                gen_result = GroundedAnswerGenerator().generate(q, top, citations)
                llm_status = gen_result.status
                llm_error = gen_result.error
                llm_latency_ms = gen_result.latency_ms
                if gen_result.status == "llm" and gen_result.answer:
                    answer = gen_result.answer
                    answer_mode = "llm"
                    model_version = "llm-grounded-v1"
                    prompt_version = settings.KB_LLM_PROMPT_VERSION
                else:
                    answer_mode = "rule-fallback"
                    logger.info(
                        "[kb] LLM 答案未采用 status=%s error=%s",
                        gen_result.status, gen_result.error,
                    )
            except Exception as e:
                llm_status = "exception"
                answer_mode = "rule-fallback"
                logger.warning("[kb] LLM 重组异常，回退规则答案: %s", e)

        if conflict:
            answer += "\n\n注意：不同文档对此条款的表述存在不一致，建议咨询 HR 确认最终执行标准。"

        # ---------- 写入 QA 日志 ----------
        # 数据库列 kb_qa_log.cited_chunk_ids 是 JSON（schema.sql:499）；
        # 早期写成 "6,7" 逗号串会被 MySQL 拒绝（3140 Invalid JSON text），
        # 这里改为合法 JSON 数组字符串，既保留 ID 列表语义也能落库。
        cited_ids = json.dumps([int(c.id) for _, c in top])
        self._write_qa_log(
            ctx, q, answer, hit=True, confidence=confidence,
            cited_chunk_ids=cited_ids, conflict=conflict,
            model_version=model_version, prompt_version=prompt_version,
            latency_ms=llm_latency_ms,
        )

        result = {
            "answer": answer,
            "hit": True,
            "citations": citations,
            "conflict": conflict,
            "guideToTalent": False,
            "confidence": float(confidence),
            "retrieval": retrieval_mode,
            "retrievalDetail": retrieval_diag.as_dict(),
            "scoreType": (
                "rerank-probability" if retrieval_mode == "hybrid-rerank"
                else "cosine" if retrieval_mode == "vector"
                else "keyword-count"
            ),
            "answerMode": answer_mode,
            "modelVersion": model_version,
        }
        if llm_status:
            result["llmStatus"] = llm_status
        if llm_error:
            result["llmError"] = llm_error
        return result

    # ---------- 检索实现（混合检索：双路召回 → RRF 粗排 → Qwen3 精排） ----------

    def _retrieve(self, ctx: PermContext, q: str, levels: list) -> tuple[list, str, list, RetrievalDiagnostics]:
        """返回 (已过线 scored, 检索模式, 未过线 low, 链路诊断)。

        2026-12-05 升级：默认走 HybridRetriever ——
        向量路 + BM25 关键词路同时召回 → RRF 倒数排名融合（粗排）
        → Qwen3-Reranker-0.6B 逐对打分（精排）→ 过阈值才进 Top-k。
        只有「两路都没候选」「Milvus/Embedding 不可用」「混合链路异常」时
        才回退到原 MySQL LIKE 实现，保证业务永不断。
        """
        diag = RetrievalDiagnostics()
        if not (settings.KB_VECTOR_SEARCH and self._embedder.healthy()
                and vector_store.available()):
            diag.notes.append("Milvus / Embedding 不可用，回退 MySQL LIKE")
            scored, mode, low = self._retrieve_like_fallback(q, levels)
            return scored, mode, low, diag
        try:
            retriever = HybridRetriever(self.db, self._embedder, levels)
            scored, mode, low, diag = retriever.retrieve(q)
            if mode != "empty":
                return scored, mode, low, diag
            diag.notes.append("混合检索两路均无候选，回退 MySQL LIKE")
        except Exception as e:
            diag.notes.append(f"混合检索异常，回退 LIKE：{type(e).__name__}: {e}")
        scored, mode, low = self._retrieve_like_fallback(q, levels)
        return scored, mode, low, diag

    def _retrieve_like_fallback(self, q: str, levels: list) -> tuple[list, str, list]:
        """原 MySQL LIKE 关键词实现，仅作为最后兜底保留（行为与升级前一致）。"""
        chunk_q = (
            self.db.query(KbChunk)
            .join(KbDocVersion, KbDocVersion.id == KbChunk.version_id)
            .join(KbDocument, KbDocument.id == KbDocVersion.doc_id)
            .filter(
                KbDocVersion.status == "active",
                KbDocument.status == "active",
                KbDocument.deleted_at.is_(None),
                KbDocument.access_level.in_(levels),
                or_(
                    KbChunk.content.like(f"%{q}%"),
                    KbChunk.chapter_path.like(f"%{q}%"),
                ),
            )
        )
        rows = chunk_q.order_by(desc(KbChunk.seq)).limit(TOP_N * 3).all()
        q_lower = q.lower()
        scored = []
        for c in rows:
            content_lower = (c.content or "").lower()
            path_lower = (c.chapter_path or "").lower()
            score = content_lower.count(q_lower) * 2 + path_lower.count(q_lower)
            if score > 0:
                scored.append((score, c))
        scored.sort(key=lambda x: -x[0])
        return scored, "keyword", []

    # ---------- 私有辅助 ----------

    def _looks_like_personal_query(self, q: str) -> bool:
        """识别个人数据类问题：姓名、工资、手机号、身份证、我的档案等（M3.6-附）。"""
        personal_markers = [
            "我的工资", "我的手机", "我的身份证", "我的档案", "我的入职",
            "工资多少", "手机号是多少", "身份证号", "我的个人信息",
            "查一下我", "我的薪资",
        ]
        ql = q.lower()
        return any(m in ql for m in personal_markers)

    def _rule_answer(self, best: KbChunk, best_doc: Optional[KbDocument]) -> str:
        """现有规则基线答案：直接引用最高相关切片，不依赖大模型。"""
        title = best_doc.title if best_doc else "未知文档"
        return f"根据《{title}》{best.chapter_path}：{best.content}"

    def _approx_clauses(
        self,
        q: str,
        levels: list[str],
        low_scored: Optional[list] = None,
        limit: int = 3,
    ) -> list[dict]:
        """未命中时返回最接近的条款（M3.4）。

        优先使用向量检索中未过阈值的低分切片——它们已经过权限与 active 复核；
        无向量结果时退回原来的前 4 字前缀 LIKE 匹配。
        """
        if settings.KB_APPROX_USE_VECTOR and low_scored:
            out = []
            for score, c in low_scored[:limit]:
                ver = self.db.query(KbDocVersion).filter(KbDocVersion.id == c.version_id).first()
                d = self.db.query(KbDocument).filter(KbDocument.id == ver.doc_id).first() if ver else None
                out.append({
                    "docTitle": d.title if d else "未知文档",
                    "chapterPath": c.chapter_path,
                    "content": c.content[:200] + ("…" if len(c.content) > 200 else ""),
                    "score": float(score),
                })
            return out
        return self._approx_clauses_by_prefix(q, levels, limit)

    def _approx_clauses_by_prefix(self, q: str, levels: list[str], limit: int = 3) -> list[dict]:
        """原兜底实现：用问题前 4 个字做 LIKE 模糊匹配。"""
        kw = f"%{q[:4]}%"
        rows = (
            self.db.query(KbChunk)
            .join(KbDocVersion, KbDocVersion.id == KbChunk.version_id)
            .join(KbDocument, KbDocument.id == KbDocVersion.doc_id)
            .filter(
                KbDocVersion.status == "active",
                KbDocument.status == "active",
                KbDocument.deleted_at.is_(None),
                KbDocument.access_level.in_(levels),
                KbChunk.content.like(kw),
            )
            .limit(limit)
            .all()
        )
        out = []
        for c in rows:
            ver = self.db.query(KbDocVersion).filter(KbDocVersion.id == c.version_id).first()
            d = self.db.query(KbDocument).filter(KbDocument.id == ver.doc_id).first() if ver else None
            out.append({
                "docTitle": d.title if d else "未知文档",
                "chapterPath": c.chapter_path,
                "content": c.content[:200] + ("…" if len(c.content) > 200 else ""),
            })
        return out

    @staticmethod
    def _normalize_question(question: str) -> str:
        """归一化未命中问题：去标点与空格，保留字母数字和中文，作为去重键。"""
        return re.sub(r"[^\w\u4e00-\u9fff]+", "", question or "")[:64]

    def _record_miss(self, question: str) -> None:
        """记录未命中问题（M3.4-附：按月聚类输出知识库缺口清单）。

        2026-12-07 修复：原实现把已存在记录无条件置回 open，导致补充入库后的
        resolved 记录被用户再问一次就"复活"进清单。现在按状态机处理：
            open/todo_doc  → 累加命中，保持/回到 open
            resolved       → 说明补充后仍答不出，reopen_count+1 并重新 open（补充失效反馈）
            ignored        → 仅累加命中，保持 ignored（人工已判定无需补充）
        """
        norm = self._normalize_question(question)
        existing = self.db.query(KbMissQuestion).filter(KbMissQuestion.normalized == norm).first()
        now = datetime.now()
        if existing:
            existing.hit_count += 1
            existing.last_at = now
            if existing.status in ("open", "todo_doc"):
                existing.status = "open"
            elif existing.status == "resolved":
                existing.reopen_count = (existing.reopen_count or 0) + 1
                existing.status = "open"
                # 保留 resolved_* 追溯字段，便于回看补充到了哪份文档
        else:
            self.db.add(KbMissQuestion(
                question=question,
                normalized=norm,
                hit_count=1,
                status="open",
            ))
        self.db.commit()

    def _write_qa_log(
        self,
        ctx: PermContext,
        question: str,
        answer: Optional[str],
        hit: bool,
        confidence: Optional[float],
        cited_chunk_ids: Optional[str] = None,
        conflict: bool = False,
        model_version: str = "rule-based-v1",
        prompt_version: str = "v1",
        latency_ms: Optional[int] = None,
    ) -> None:
        self.db.add(KbQALog(
            tenant_id=1,
            user_id=ctx.user_id,
            question=question,
            answer=answer,
            hit=hit,
            confidence=confidence,
            cited_chunk_ids=cited_chunk_ids,
            conflict=conflict,
            model_version=model_version,
            prompt_version=prompt_version,
            latency_ms=latency_ms,
        ))
        self.db.commit()

    # ============================================================
    # 未命中清单（36 GET /kb/miss-questions）
    # ============================================================
    def list_miss_questions(self, ctx: PermContext) -> dict:
        if not (ctx.is_admin or ctx.is_hr_lead):
            raise AppException(status_code=403, detail="仅 HR 负责人与系统管理员可查看未命中清单", code="40300")

        rows = (
            self.db.query(KbMissQuestion)
            .filter(KbMissQuestion.status == "open")
            .order_by(KbMissQuestion.hit_count.desc(), KbMissQuestion.last_at.desc())
            .all()
        )
        return {
            "list": [
                {
                    "id": str(r.id),
                    "question": r.question,
                    "hitCount": r.hit_count,
                    "firstAt": r.first_at.isoformat() + "+08:00" if r.first_at else None,
                    "lastAt": r.last_at.isoformat() + "+08:00" if r.last_at else None,
                    "status": r.status,
                    "reopenCount": r.reopen_count or 0,
                    "resolvedDocId": str(r.resolved_doc_id) if r.resolved_doc_id else None,
                    "resolvedVersionId": str(r.resolved_version_id) if r.resolved_version_id else None,
                    "resolvedAt": r.resolved_at.isoformat() + "+08:00" if r.resolved_at else None,
                }
                for r in rows
            ],
            "total": len(rows),
        }

    # ============================================================
    # 36b 补充入库（POST /kb/miss-questions/{id}/fill）
    # ============================================================
    def fill_miss(
        self,
        ctx: PermContext,
        miss_id: int,
        content: str,
        category: str,
        access_level: str,
        title: Optional[str] = None,
    ) -> dict:
        """把一条未命中问题补充为知识库文档，写入 MySQL 与 Milvus。

        闭环：
            1) 校验权限/状态/字段；
            2) MySQL 单事务：sys_file + kb_document + kb_doc_version + kb_chunk
               + kb_miss_question(resolved) + sys_operation_log；
            3) 事务提交后再写 Milvus（库外阶段，失败降级 LIKE，不回滚 MySQL）；
            4) 向量写成功回填 vector_id / version.active，写失败保留 LIKE 兜底。

        方式 A：正文由 HR 直接粘贴，系统落 .txt 到对象存储并走结构感知切片。
        """
        # ---------- 权限与枚举校验 ----------
        if not (ctx.is_admin or ctx.is_hr_lead):
            raise AppException(status_code=403, detail="仅 HR 负责人与系统管理员可补充未命中问题", code="40300")
        if category not in ("hr_policy", "process", "regulation", "manual"):
            raise AppException(status_code=400, detail="分类非法：hr_policy|process|regulation|manual", code="40000")
        if access_level not in ("public", "internal", "restricted"):
            raise AppException(status_code=400, detail="档位非法：public|internal|restricted", code="40000")

        body = (content or "").strip()
        if len(body) < 20:
            raise AppException(status_code=400, detail="补充正文至少 20 字", code="40000")
        if "未找到相关规定" in body or "建议咨询 HR" in body:
            raise AppException(status_code=400, detail="补充正文不能是未命中兜底文案", code="40000")

        # ---------- 记录状态校验 ----------
        miss = self.db.get(KbMissQuestion, miss_id)
        if not miss:
            raise AppException(status_code=404, detail="未命中记录不存在", code="40401")
        if miss.status == "resolved":
            raise AppException(
                status_code=409,
                detail=f"该问题已补充（文档 {miss.resolved_doc_id}），请勿重复提交",
                code="40900",
            )
        # 2026-12-07 修复：reopen 的记录若已补充过文档（resolved_doc_id 非空），
        # 再次补充应走"更新已有文档"而非新建，避免 reopen 后重复入库产生双份切片/向量。
        if miss.status == "open" and miss.resolved_doc_id:
            raise AppException(
                status_code=409,
                detail=(
                    f"该问题曾补充过（文档 {miss.resolved_doc_id}），"
                    "再次未命中说明补充内容需修订，请到知识库文档管理中更新该文档，"
                    "不要重复新增"
                ),
                code="40900",
            )
        if miss.status != "open":
            raise AppException(status_code=409, detail="该问题当前状态不允许补充", code="40900")

        # ---------- 幂等：同 normalized 已存在 resolved 文档则拒绝 ----------
        norm = self._normalize_question(miss.question)
        dup = (
            self.db.query(KbMissQuestion)
            .filter(
                KbMissQuestion.normalized == norm,
                KbMissQuestion.status == "resolved",
                KbMissQuestion.id != miss_id,
            )
            .first()
        )
        if dup:
            raise AppException(
                status_code=409,
                detail=f"同一问题已补充过（记录 {dup.id} → 文档 {dup.resolved_doc_id}）",
                code="40900",
            )

        # ---------- 正文保存为 .txt（供 sys_file 溯源） ----------
        doc_title = (title or "").strip() or miss.question[:30]
        file_name = f"未命中补充-{miss_id}.txt"
        try:
            sf = save_upload(
                self.db, body.encode("utf-8"), file_name,
                biz_type="kb_doc", uploaded_by=ctx.user_id,
            )
        except Exception as e:
            logger.exception("补充入库：保存正文文件失败 miss_id=%s", miss_id)
            raise AppException(status_code=500, detail=f"正文保存失败：{e}", code="50000")

        # ---------- MySQL 单事务：文档/版本/切片/清单状态/日志 ----------
        try:
            doc = KbDocument(
                tenant_id=1,
                title=doc_title[:256],
                category=category,
                access_level=access_level,
                status="active",
                created_by=ctx.user_id,
            )
            self.db.add(doc)
            self.db.flush()

            version = KbDocVersion(
                doc_id=doc.id,
                version_no=1,
                file_id=sf.id,
                status="processing",
                chunk_count=0,
            )
            self.db.add(version)
            self.db.flush()
            doc.current_version_id = version.id

            chunks = split_document(
                body, doc_title,
                chunk_size=settings.KB_CHUNK_SIZE,
                overlap=settings.KB_CHUNK_OVERLAP,
                min_chunk_size=settings.KB_CHUNK_MIN_SIZE,
            )
            if not chunks:
                raise AppException(status_code=400, detail="正文无法解析出有效切片", code="40000")

            chunk_objs = [
                KbChunk(
                    version_id=version.id,
                    seq=c.seq,
                    chapter_path=(c.chapter_path or doc_title)[:512],
                    chunk_type=(c.chunk_type or "paragraph")[:16],
                    content=c.content,
                    token_count=c.token_count,
                    page_no=None,
                )
                for c in chunks
            ]
            self.db.add_all(chunk_objs)
            self.db.flush()

            version.chunk_count = len(chunk_objs)
            version.status = "active"
            version.processed_at = datetime.now()

            # 清单状态回写（软闭环：resolved 不再出现在 open 列表）
            miss.status = "resolved"
            miss.resolved_doc_id = doc.id
            miss.resolved_version_id = version.id
            miss.resolved_at = datetime.now()
            miss.resolved_by = ctx.user_id

            self.db.add(SysOperationLog(
                tenant_id=1,
                user_id=ctx.user_id,
                action="create",
                module="m3",
                target_type="kb_miss_fill",
                target_id=miss.id,
                before_val={"status": "open", "question": miss.question},
                after_val={"status": "resolved", "docId": doc.id, "versionId": version.id, "chunkCount": len(chunk_objs)},
                result="success",
            ))

            self.db.commit()
        except AppException:
            self.db.rollback()
            raise
        except Exception as e:
            self.db.rollback()
            logger.exception("补充入库：MySQL 事务失败 miss_id=%s", miss_id)
            raise AppException(status_code=500, detail=f"入库失败：{e}", code="50000")

        # ---------- 库外阶段：向量写入 Milvus（失败降级，不回滚 MySQL） ----------
        vector_sync = "skipped"
        if settings.KB_VECTOR_SEARCH:
            try:
                texts = [build_index_text(c.chapter_path, c.content) for c in chunk_objs]
                vectors = self._embedder.embed(texts)
                if len(vectors) == len(chunk_objs):
                    if vector_store.upsert_chunks(version.id, doc.id, access_level, vectors, texts):
                        for seq, c in enumerate(chunk_objs):
                            c.vector_id = f"kb-{version.id}-{seq}"
                        self.db.commit()
                        vector_sync = "synced"
                    else:
                        vector_sync = "pending"
                else:
                    vector_sync = "pending"
            except Exception as e:
                # embedding 慢/失败不阻塞：MySQL 内容已入库，LIKE 兜底仍可命中
                logger.warning("补充入库：向量化失败 miss_id=%s error=%s，保持 LIKE 模式", miss_id, e)
                vector_sync = "pending"

        return {
            "missId": str(miss.id),
            "docId": str(doc.id),
            "versionId": str(version.id),
            "docTitle": doc.title,
            "category": doc.category,
            "accessLevel": doc.access_level,
            "chunkCount": len(chunk_objs),
            "missStatus": "resolved",
            "vectorSync": vector_sync,
        }
