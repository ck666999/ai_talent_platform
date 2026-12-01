"""审计中间件纯逻辑单元测试（不发请求、不连库）。"""
import pytest

from app.core.audit import _action_of, _module_of, _result_of, _target_of


class TestActionOf:
    def test_post_is_create(self):
        assert _action_of("POST", "/api/v1/talent") == "create"

    def test_put_is_update(self):
        assert _action_of("PUT", "/api/v1/talent/1") == "update"

    def test_delete_is_delete(self):
        assert _action_of("DELETE", "/api/v1/tags/3") == "delete"

    def test_export_takes_priority(self):
        assert _action_of("POST", "/api/v1/export/prepare") == "export"
        assert _action_of("POST", "/api/v1/talent/import") == "create"

    def test_login_by_rule(self):
        # /auth/login 由路由显式记录并加入 SKIP，中间件不会再记；此处仅验证规则映射
        assert _action_of("POST", "/api/v1/auth/logout") == "login"

    def test_get_detail_is_read(self):
        assert _action_of("GET", "/api/v1/talent/12") == "read"
        assert _action_of("GET", "/api/v1/talent/12/history") == "read"

    def test_get_list_is_query(self):
        assert _action_of("GET", "/api/v1/talent") == "query"
        assert _action_of("GET", "/api/v1/logs") == "query"


class TestModuleOf:
    def test_talent_is_m2(self):
        assert _module_of("/api/v1/talent/1") == "m2"

    def test_exam_is_m5(self):
        assert _module_of("/api/v1/exam/papers") == "m5"

    def test_orchestrate_is_m7(self):
        assert _module_of("/api/v1/orchestrate/tasks") == "m7"

    def test_unknown_defaults_m1(self):
        assert _module_of("/api/v1/whatever") == "m1"


class TestResultOf:
    def test_2xx_success(self):
        assert _result_of(200) == "success"
        assert _result_of(201) == "success"

    def test_401_403_denied(self):
        assert _result_of(401) == "denied"
        assert _result_of(403) == "denied"

    def test_others_error(self):
        assert _result_of(400) == "error"
        assert _result_of(500) == "error"


class TestTargetOf:
    def test_extracts_id(self):
        assert _target_of("/api/v1/talent/12/invite") == ("talent", 12)

    def test_no_id(self):
        assert _target_of("/api/v1/talent") == ("talent", None)

    def test_non_numeric_segment(self):
        assert _target_of("/api/v1/talent/search") == ("talent", None)
