"""B 方案：期望岗位对应判定的纯逻辑契约（不依赖 DB / HTTP）。"""
from app.services.match_service import expectation_matches


def test_exact_and_demo_prefix():
    assert expectation_matches("后端技术专家", "后端技术专家") is True
    assert expectation_matches("demo_前端开发工程师", "前端开发工程师") is True
    assert expectation_matches("测试工程师-验证用", "测试工程师") is True


def test_core_word_match():
    # 去通用职级后缀后核心词包含
    assert expectation_matches("后端技术专家", "后端工程师") is True
    assert expectation_matches("销售总监", "大客户销售经理") is True


def test_reject_wrong_direction():
    # 反例：不同职能方向不能误判为对口
    assert expectation_matches("市场总监", "销售总监") is False
    assert expectation_matches("AI开发应用", "后端技术专家") is False
    assert expectation_matches("AI开发应用", "市场总监") is False


def test_empty_is_not_match():
    assert expectation_matches("后端技术专家", None) is False
    assert expectation_matches(None, "后端工程师") is False
    assert expectation_matches("  ", "后端工程师") is False


def test_ai_application_is_not_same_as_backend():
    # 截图排查结论：AI开发应用岗位下 7 人无一期望对口
    for exp in ["后端技术专家", "市场总监", "销售总监", "数据工程师",
                "高级数据分析师", "后端工程师", "测试工程师"]:
        assert expectation_matches("AI开发应用", exp) is False
