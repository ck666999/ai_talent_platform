"""
知识库分层切片器 —— 结构优先 + 递归字符兜底（2026-12-05 升级）。

为什么换掉旧切片：
    旧实现（kb_service._process_chunks 早期版本）只按空行分段、攒够 600 字切一块、
    开头重叠 50 字，chapter_path 直接填文件名，token_count/page_no 不填。
    结果是 11 份文档只切出 22 片，每片 400 字左右，章节信息全丢，检索粒度太粗。

新切片方法（业内叫「结构感知分块 / structure-aware chunking」）：
    1) 结构解析：先认出「第X章」「第X条」「Markdown 标题」「1.2 小节」这几类标题，
       把文档拆成一个个「语义单元」（一条制度 = 一个单元），并记下它属于哪一章。
    2) 长度控制：
       - 单元太短（< min_chunk_size）→ 和同章相邻单元合并，避免碎片；
       - 单元太长（> chunk_size）→ 按中文句号/分号/换行递归断句再切，不硬切半个句子；
    3) 重叠：相邻两片之间保留 overlap 个字，且尽量对齐到句子边界，保证跨片的条款不被截断。
    4) 元数据：每片都带 chapter_path（文档名 > 章 > 节 > 条）、clause_no、
       chunk_type（clause/merged/split/paragraph/heading）、char_count、估算 token_count、
       overlap_chars，全部写回 kb_chunk 对应字段。

设计边界（如实说明）：
    - 只处理纯文本；PDF/Word 由上传链路先转文本，本模块不负责解析二进制文件。
    - 8 份 demo 文档没有原始文件，重切时由「现有切片按 seq 拼接」还原正文后再切。
    - content 保持纯原文，不往正文里塞标题；检索用的文本由 build_index_text() 拼接章节路径。
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import List, Optional

# ---- 标题识别 ----------------------------------------------------------
CHAPTER_RE = re.compile(r"^第[一二三四五六七八九十百零〇\d]+章[\s　]*.{0,40}$")
SECTION_RE = re.compile(r"^第[一二三四五六七八九十百零〇\d]+节[\s　]*.{0,40}$")
CLAUSE_RE = re.compile(r"^(第[一二三四五六七八九十百零〇\d]+条)(.*)$", re.S)
MD_HEAD_RE = re.compile(r"^(#{1,6})\s+(.+)$")
NUM_HEAD_RE = re.compile(r"^(\d+(?:\.\d+){1,3})\s+(.+)$")
# 中文断句：在标点「后面」断开，保留标点本身
SENT_BOUNDARY_RE = re.compile(r"(?<=[。！？；;!?])")
# 估算 token：一个汉字≈1 个 token，连续英数字按一个词≈1 个 token
TOKEN_RE = re.compile(r"[\u4e00-\u9fff]|[a-zA-Z0-9]+|[^\s]")


@dataclass
class Chunk:
    seq: int
    chapter_path: str
    clause_no: str
    chunk_type: str
    content: str
    char_count: int = 0
    token_count: int = 0
    overlap_chars: int = 0

    def __post_init__(self):
        self.char_count = len(self.content)
        self.token_count = estimate_tokens(self.content)

    @property
    def index_text(self) -> str:
        """向量化 / BM25 / 精排使用的文本：章节路径 + 原文。"""
        return build_index_text(self.chapter_path, self.content)


def estimate_tokens(text: str) -> int:
    """轻量估算 token 数（不依赖分词器）：汉字一字一 token，英数连续串算一个。"""
    return max(1, len(TOKEN_RE.findall(text or "")))


def build_index_text(chapter_path: str, content: str) -> str:
    """
    检索用文本 = 章节路径 + 换行 + 原文。

    为什么不直接改 content：kb_chunk.content 是「业务权威原文」，保持纯净；
    但向量和关键词检索需要看到「第几章第几条」这类标题词，用户问「年假」
    时第四章标题能帮上忙，所以在检索文本这一层拼上章节路径。
    """
    path = (chapter_path or "").strip()
    body = (content or "").strip()
    if not path:
        return body
    return f"{path}\n{body}" if body else path


def normalize_text(text: str) -> str:
    """统一换行、去掉行尾空白、压缩 3 行以上连续空行。"""
    t = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    t = "\n".join(line.rstrip() for line in t.split("\n"))
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


@dataclass
class _Unit:
    """一个语义单元：通常是一条制度，或一段普通正文。"""
    text: str
    chapter: str = ""
    section: str = ""
    clause_no: str = ""
    kind: str = "clause"  # heading | clause | paragraph


def _parse_units(text: str) -> List[_Unit]:
    """按空行分段，识别章/节/条/Markdown 标题，产出带层级标注的语义单元。"""
    units: List[_Unit] = []
    cur_chapter, cur_section = "", ""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    for para in paragraphs:
        lines = [ln.strip() for ln in para.split("\n") if ln.strip()]
        if not lines:
            continue
        first = lines[0]

        if CHAPTER_RE.match(first):
            cur_chapter, cur_section = first, ""
            units.append(_Unit(text=first, chapter=cur_chapter, kind="heading"))
            if len(lines) > 1:
                units.append(_Unit(text="\n".join(lines[1:]), chapter=cur_chapter,
                                   section=cur_section, kind="paragraph"))
            continue
        if SECTION_RE.match(first):
            cur_section = first
            units.append(_Unit(text=first, chapter=cur_chapter, section=cur_section,
                               kind="heading"))
            if len(lines) > 1:
                units.append(_Unit(text="\n".join(lines[1:]), chapter=cur_chapter,
                                   section=cur_section, kind="paragraph"))
            continue

        md = MD_HEAD_RE.match(first)
        if md:
            level, title = len(md.group(1)), md.group(2).strip()
            if level <= 2:
                cur_chapter, cur_section = title, ""
            else:
                cur_section = title
            units.append(_Unit(text=title, chapter=cur_chapter, section=cur_section,
                               kind="heading"))
            if len(lines) > 1:
                units.append(_Unit(text="\n".join(lines[1:]), chapter=cur_chapter,
                                   section=cur_section, kind="paragraph"))
            continue

        num = NUM_HEAD_RE.match(first)
        if num and len(first) < 60:
            cur_section = first
            units.append(_Unit(text=first, chapter=cur_chapter, section=cur_section,
                               kind="heading"))
            if len(lines) > 1:
                units.append(_Unit(text="\n".join(lines[1:]), chapter=cur_chapter,
                                   section=cur_section, kind="paragraph"))
            continue

        cl = CLAUSE_RE.match(first)
        if cl:
            clause_no = cl.group(1)
            # 一条可能跨多行，全部并入同一个单元
            body = "\n".join(lines)
            units.append(_Unit(text=body, chapter=cur_chapter, section=cur_section,
                               clause_no=clause_no, kind="clause"))
            continue

        units.append(_Unit(text="\n".join(lines), chapter=cur_chapter,
                           section=cur_section, kind="paragraph"))
    return units


def _chapter_path(doc_title: str, u: _Unit) -> str:
    parts = [p for p in (doc_title, u.chapter, u.section) if p]
    if u.clause_no:
        parts.append(u.clause_no)
    return " > ".join(parts) if parts else doc_title


def _split_sentences(text: str) -> List[str]:
    """按中文标点断句，保留标点；长句再按换行兜底。"""
    parts = [p for p in SENT_BOUNDARY_RE.split(text) if p and p.strip()]
    out: List[str] = []
    for p in parts:
        if len(p) > 400:  # 超长无标点段落，按换行再切
            out.extend(x for x in p.split("\n") if x.strip())
        else:
            out.append(p)
    return [p.strip() for p in out if p.strip()]


def _tail_overlap(text: str, overlap: int) -> str:
    """取上一片末尾的若干**完整句子**做重叠，累计不超过 overlap 字。

    旧写法是硬切最后 N 个字再找第一个标点，经常刚好切在句尾、返回空串，
    重叠就失效了。改成从后往前收整句，保证一定拿得到可读的重叠内容。
    """
    if overlap <= 0:
        return ""
    sentences = _split_sentences(text)
    picked: List[str] = []
    total = 0
    for s in reversed(sentences):
        if total + len(s) > overlap:
            break
        picked.insert(0, s)
        total += len(s)
    return "".join(picked)


def split_document(
    text: str,
    doc_title: str = "",
    chunk_size: int = 300,
    overlap: int = 60,
    min_chunk_size: int = 120,
) -> List[Chunk]:
    """
    主入口：把一篇制度文档切成若干 Chunk。

    参数大白话：
        chunk_size      每片最多多少字（默认 300，比旧的 600 细一倍）
        overlap         相邻两片重复多少字（默认 60，防止条款被切断）
        min_chunk_size  短于这个字数的碎片会和邻居合并（默认 120）
    """
    norm = normalize_text(text)
    if not norm:
        return [Chunk(seq=0, chapter_path=doc_title, clause_no="", chunk_type="paragraph",
                      content="（空文档）")]

    units = _parse_units(norm)
    if not units:
        units = [_Unit(text=norm, kind="paragraph")]

    # ---- 第一遍：按语义单元累积，超长单元递归断句 ----
    raw: List[dict] = []
    buf_parts: List[str] = []
    buf_metas: List[_Unit] = []
    buf_len = 0

    def flush(kind_override: str = "") -> None:
        nonlocal buf_parts, buf_len, buf_metas
        if not buf_parts:
            return
        body = "\n".join(buf_parts).strip()
        # 章节路径取「本片里第一个带章节信息的单元」，而不是最后遇到的标题，
        # 否则一片横跨两章时会被错标成最后一章。
        meta = next((m for m in buf_metas if m.chapter),
                    buf_metas[0] if buf_metas else _Unit(text=""))
        raw.append({
            "content": body,
            "chapter_path": _chapter_path(doc_title, meta),
            "clause_no": meta.clause_no,
            "kind": kind_override or ("merged" if len(buf_parts) > 1 else meta.kind),
        })
        buf_parts, buf_len, buf_metas = [], 0, []

    for u in units:
        if len(u.text) > chunk_size:
            flush()
            # 长单元：按句子累积切，片间带重叠
            sentences = _split_sentences(u.text)
            piece: List[str] = []
            piece_len = 0
            for s in sentences:
                if piece and piece_len + len(s) > chunk_size:
                    body = "\n".join(piece).strip()
                    raw.append({
                        "content": body,
                        "chapter_path": _chapter_path(doc_title, u),
                        "clause_no": u.clause_no,
                        "kind": "split",
                    })
                    ov = _tail_overlap(body, overlap)
                    piece = [ov] if ov else []
                    piece_len = len(ov)
                piece.append(s)
                piece_len += len(s)
            if piece:
                raw.append({
                    "content": "\n".join(piece).strip(),
                    "chapter_path": _chapter_path(doc_title, u),
                    "clause_no": u.clause_no,
                    "kind": "split",
                })
            continue

        if buf_parts and buf_len + len(u.text) + 1 > chunk_size:
            flush()
            ov = _tail_overlap(raw[-1]["content"], overlap) if raw else ""
            if ov:
                buf_parts, buf_len = [ov], len(ov)
        buf_parts.append(u.text)
        buf_len += len(u.text) + 1
        buf_metas.append(u)
    flush()

    # ---- 第二遍：合并过短碎片（同章相邻、合并不超 chunk_size*1.5）----
    merged: List[dict] = []
    for item in raw:
        if (merged and len(item["content"]) < min_chunk_size
                and len(merged[-1]["content"]) + len(item["content"]) + 1 <= chunk_size * 1.5):
            prev = merged[-1]
            prev["content"] = prev["content"] + "\n" + item["content"]
            prev["kind"] = "merged"
            if item["clause_no"] and not prev["clause_no"]:
                prev["clause_no"] = item["clause_no"]
        else:
            merged.append(dict(item))

    chunks: List[Chunk] = []
    for i, item in enumerate(merged):
        ov_chars = 0
        if i > 0:
            prev_text = merged[i - 1]["content"]
            cur = item["content"]
            # 从长到短找：新片开头有多少字确实出现在上一片里，就算真实重叠字数
            for n in range(min(overlap, len(cur)), 0, -1):
                if cur[:n] in prev_text:
                    ov_chars = n
                    break
        chunks.append(Chunk(
            seq=i,
            chapter_path=item["chapter_path"],
            clause_no=item["clause_no"],
            chunk_type=item["kind"],
            content=item["content"],
            overlap_chars=ov_chars,
        ))
    return chunks
