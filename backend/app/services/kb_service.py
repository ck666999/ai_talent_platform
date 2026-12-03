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
from app.services.kb_answer import GroundedAnswerGenerator
from app.services.storage_service import save_upload, read_object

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
        """文档切片（降级模式：按段落/标题切分，不依赖 Milvus 向量化）。

        M3.5：支持 PDF/Word/TXT/Markdown；按章节标题层级切分，单块 300~600 字，重叠 50 字。
        这里先做文本切片；文件解析（PDF/DOCX）待依赖就绪后补全，当前按纯文本处理。
        """
        try:
            text = file_bytes.decode("utf-8", errors="ignore")
        except Exception:
            text = ""

        # 简单按段落切分（空行分隔），每段视为一个切片
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
        if not paragraphs:
            paragraphs = [text[:600]] if text else ["（空文档）"]

        chunks = []
        buf = ""
        chapter_path = filename
        seq = 0
        for para in paragraphs:
            if len(buf) + len(para) > 600 and buf:
                chunks.append((chapter_path, buf, seq))
                buf = para[:50]  # 重叠 50 字
                seq += 1
            else:
                buf = (buf + "\n" + para).strip() if buf else para
        if buf:
            chunks.append((chapter_path, buf, seq))

        chunk_objs = []
        for chapter, content, s in chunks:
            chunk_objs.append(
                KbChunk(
                    version_id=version_id,
                    seq=s,
                    chapter_path=chapter,
                    chunk_type="clause",
                    content=content,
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
            doc = self.db.query(KbDocument).get(doc_id)
            self._vectorize_chunks(doc_id, version_id, doc.access_level if doc else "internal", chunk_objs)
        else:
            version = self.db.query(KbDocVersion).get(version_id)
            version.status = "failed"

        self.db.commit()

    def _vectorize_chunks(self, doc_id: int, version_id: int, access_level: str, chunk_objs) -> None:
        """切片向量化并写入 Milvus。任何失败均静默降级（vector_id 留空）。"""
        if not settings.KB_VECTOR_SEARCH:
            return
        try:
            vectors = self._embedder.embed([c.content for c in chunk_objs])
        except Exception as e:
            print(f"[kb] embedding 失败，跳过向量化: {e}")
            return
        if len(vectors) != len(chunk_objs):
            return
        if vector_store.upsert_chunks(version_id, doc_id, access_level, vectors):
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

        # ---------- 权限过滤 + 检索（在 SQL 层完成，不靠生成后过滤） ----------
        levels = _visible_levels(ctx)
        kw_like = f"%{q}%"

        # 向量检索优先（KB_VECTOR_SEARCH=true 且 Milvus/embedding 就绪），失败降级 LIKE
        scored, retrieval_mode, low_scored = self._retrieve(ctx, q, levels)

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

        if retrieval_mode == "vector":
            # 向量模式：置信度 = top1 余弦相似度（0~1，已过阈值）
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

        # 只有命中且为向量检索时才尝试大模型重组；未命中绝不调用模型。
        if settings.KB_ANSWER_MODE == "llm" and retrieval_mode == "vector":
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
            "answerMode": answer_mode,
            "modelVersion": model_version,
        }
        if llm_status:
            result["llmStatus"] = llm_status
        if llm_error:
            result["llmError"] = llm_error
        return result

    # ---------- 检索实现（向量优先，LIKE 降级） ----------

    def _retrieve(self, ctx: PermContext, q: str, levels: list) -> tuple[list, str, list]:
        """返回 [(score, chunk), ...]、检索模式、未过阈值的低分切片（供兜底展示）。

        向量模式：embedding → Milvus 标量过滤（access_level）→ MySQL 按状态复核。
        任一环节失败或 KB_VECTOR_SEARCH=false → 关键词模式（原 LIKE 实现）。
        低分切片已经过同样的权限与状态复核，只用于未命中时的近似条款展示。
        """
        low_scored: list = []
        if settings.KB_VECTOR_SEARCH and self._embedder.healthy() and vector_store.available():
            min_score = (
                settings.VECTOR_MIN_SCORE_HASH
                if self._embedder.provider == "hash"
                else settings.VECTOR_MIN_SCORE_SEMANTIC
            )
            try:
                qvec = self._embedder.embed_query(q)
                hits = vector_store.search(qvec, levels, TOP_N * 3)
                if hits:
                    vec_ids = [h["id"] for h in hits]
                    chunks = (
                        self.db.query(KbChunk)
                        .join(KbDocVersion, KbDocVersion.id == KbChunk.version_id)
                        .join(KbDocument, KbDocument.id == KbDocVersion.doc_id)
                        .filter(
                            KbChunk.vector_id.in_(vec_ids),
                            KbDocVersion.status == "active",
                            KbDocument.status == "active",
                            KbDocument.deleted_at.is_(None),
                            KbDocument.access_level.in_(levels),
                        )
                        .all()
                    )
                    by_vid = {c.vector_id: c for c in chunks}
                    vector_scored = []
                    vector_low = []
                    # cosine 相似度天然 0~1，按相似度降序
                    for h in hits:
                        if h["id"] not in by_vid:
                            continue
                        score = h["score"]
                        if score >= min_score:
                            vector_scored.append((score, by_vid[h["id"]]))
                        elif score > 0:
                            vector_low.append((score, by_vid[h["id"]]))
                    vector_scored.sort(key=lambda x: -x[0])
                    vector_low.sort(key=lambda x: -x[0])
                    low_scored = vector_low
                    if vector_scored:
                        return vector_scored, "vector", low_scored
            except Exception as e:
                print(f"[kb] 向量检索失败，降级关键词: {e}")

        # 关键词模式（原实现）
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
        return scored, "keyword", low_scored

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

    def _record_miss(self, question: str) -> None:
        """记录未命中问题（M3.4-附：按月聚类输出知识库缺口清单）。"""
        # 归一化：去掉标点与空格，保留字母数字和中文，作为去重键
        norm = re.sub(r"[^\w\u4e00-\u9fff]+", "", question)[:64]
        existing = self.db.query(KbMissQuestion).filter(KbMissQuestion.normalized == norm).first()
        if existing:
            existing.hit_count += 1
            existing.last_at = datetime.now()
            existing.status = "open"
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
                }
                for r in rows
            ],
            "total": len(rows),
        }
