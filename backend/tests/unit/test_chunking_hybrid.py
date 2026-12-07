"""分层切片器 + 混合检索（BM25 / RRF）的纯逻辑契约测试，不需要模型文件或数据库。"""
from types import SimpleNamespace

from app.services.chunking import (
    build_index_text, estimate_tokens, split_document,
)
from app.services.hybrid_retrieval import (
    HybridRetriever, RetrievalDiagnostics, bm25_scores, tokenize,
)

DOC = """员工考勤管理办法

第一章 总则

第一条 为规范公司考勤管理，维护正常工作秩序，依据《劳动法》及公司实际情况，制定本办法。本办法适用于全体正式员工及试用期员工。

第二条 考勤周期为自然月，每月 1 日至月末最后一日为一个考勤周期。人力资源部负责考勤统计与异常核查。

第二章 工作时间

第三条 公司实行标准工时制：工作日为周一至周五，每日工作 8 小时。上午 09:00-12:00，下午 13:30-18:30。午休时间 12:00-13:30 不计入工作时间。

第四条 弹性打卡区间为 08:45-09:15，在弹性区间内到岗视为正常出勤，超过 09:15 到岗记为迟到。

第三章 休假管理

第五条 员工连续工作满一年可享受带薪年假。年假天数按工龄计算，满一年不满十年为五天，满十年不满二十年为十天，满二十年为十五天。

第六条 年假原则上应在当年休完。因工作安排未能休完的，经部门负责人批准可跨年度安排，但不得折现为工资。

第七条 员工请事假应提前一个工作日提交申请，事假期间不计发工资。
"""


def _long_doc() -> str:
    """把样本扩成约 1400 字，模拟真实制度文档（旧规则只会切 2~3 片）。"""
    shift = {"第一条": "第十一条", "第二条": "第十二条", "第三条": "第十三条",
             "第四条": "第十四条", "第五条": "第十五条", "第六条": "第十六条",
             "第七条": "第十七条"}
    part2 = DOC
    part3 = DOC
    for old, new in shift.items():
        part2 = part2.replace(old, new)
    for old, new in {k: v.replace("十", "二十") for k, v in shift.items()}.items():
        part3 = part3.replace(old, new)
    return DOC + "\n\n" + part2 + "\n\n" + part3


def test_structure_aware_chunking_keeps_chapter_and_clause():
    chunks = split_document(DOC, "员工考勤管理办法", chunk_size=300, overlap=60, min_chunk_size=120)
    # 这份样本只有 455 字，按 300 字目标切 2 片是正确结果
    assert len(chunks) >= 2
    joined = " ".join(c.chapter_path for c in chunks)
    assert "第一章" in joined and "第三章" in joined
    assert any(c.clause_no for c in chunks), "条款号应被识别并写入 chapter_path"
    assert all(c.token_count > 0 for c in chunks)
    assert all(c.chunk_type in ("clause", "merged", "split", "paragraph", "heading")
               for c in chunks)
    assert [c.seq for c in chunks] == list(range(len(chunks)))


def test_chunk_count_is_finer_than_legacy_600_char_rule():
    # 1400 字长文档：旧规则按 600 字累积只会切 2~3 片，新规则按结构切应明显更多
    chunks = split_document(_long_doc(), "员工考勤管理办法",
                            chunk_size=300, overlap=60, min_chunk_size=120)
    assert len(chunks) > 2, "新切片应比旧的 600 字粗切更细"
    assert max(c.char_count for c in chunks) <= 300 * 1.8


def test_overlap_between_adjacent_chunks():
    chunks = split_document(DOC, "员工考勤管理办法", chunk_size=200, overlap=60, min_chunk_size=80)
    assert len(chunks) >= 3
    assert any(c.overlap_chars > 0 for c in chunks[1:]), "相邻切片应保留完整句子重叠"


def test_long_clause_is_split_by_sentence():
    long_clause = "第八条 " + "。".join(
        f"本条规定的第{i}项执行要求为各部门应当严格遵守并留存书面记录" for i in range(1, 30)
    ) + "。"
    chunks = split_document(long_clause, "测试制度", chunk_size=300, overlap=60, min_chunk_size=120)
    assert len(chunks) >= 2
    assert any(c.chunk_type == "split" for c in chunks)
    assert max(c.char_count for c in chunks) <= 300 * 1.8


def test_build_index_text_adds_chapter_without_changing_content():
    text = "第五条 年假不得折现。"
    indexed = build_index_text("考勤办法 > 第三章 休假管理 > 第五条", text)
    assert indexed.startswith("考勤办法 > 第三章")
    assert indexed.endswith(text)
    assert estimate_tokens(text) >= 1


def test_bm25_prefers_relevant_document():
    docs = [
        tokenize("年假没休完可以跨年度安排，但不得折现为工资"),
        tokenize("迟到超过 09:15 记为迟到，弹性打卡区间 08:45-09:15"),
        tokenize("信息安全管理办法要求定期修改密码"),
    ]
    scores = bm25_scores("年假没休完能折现吗", docs, k1=1.5, b=0.75)
    assert scores[0] > scores[1] and scores[0] > scores[2]
    assert scores[2] == 0.0


def test_rrf_fusion_rewards_document_hit_by_both_routes():
    a = SimpleNamespace(id=1, chapter_path="", content="A")
    b = SimpleNamespace(id=2, chapter_path="", content="B")
    c = SimpleNamespace(id=3, chapter_path="", content="C")
    r = object.__new__(HybridRetriever)
    r.chunks = [a, b, c]
    diag = RetrievalDiagnostics()
    # a 在两路都排第 1；b 只在向量路排第 2；c 只在关键词路排第 2
    fused = r._rrf_fuse([(0.9, a), (0.8, b)], [(9.0, a), (8.0, c)], diag)
    assert fused[0][1].id == 1
    assert diag.rrf_candidates == 3
    assert fused[0][0] > fused[1][0] >= fused[2][0]
