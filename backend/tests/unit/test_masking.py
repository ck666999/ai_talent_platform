"""脱敏工具单元测试：字段裁剪是 R-003 的验收重点，回归面大。"""
import pytest

from app.core.permission_context import PermContext
from app.utils.masking import build_list_item, mask_email, mask_id_card, mask_phone


def ctx_hr_all():
    return PermContext(
        user_id=1, username="hrlead", real_name="赵敏",
        roles=["hr_lead"], perms={"talent:read", "talent:field_l2"},
        scope_type="all",
    )


class TestMaskers:
    def test_phone(self):
        # 13812345678 -> 138****5678（前 3 后 4）
        assert mask_phone("13812345678") == "138****5678"
        assert mask_phone(None) is None
        assert mask_phone("") is None          # 空值返回 None，不返回空串
        assert mask_phone("123") == "***"      # 长度不足整体打码

    def test_email(self):
        # lisi@example.com -> l***@example.com（保留首字符）
        assert mask_email("lisi@example.com") == "l***@example.com"
        assert mask_email(None) is None
        assert mask_email("not-an-email") == "***"

    def test_id_card(self):
        # 440301199506123456 -> 4403**********3456（前 4 后 4）
        assert mask_id_card("440301199506123456") == "4403**********3456"


class TestListItem:
    """列表项不含明文手机号，只有 phoneMasked（员工本人也一样）。"""

    def _profile(self):
        class P:  # 只用 build_list_item 读到的属性
            id = 9
            name = "孙八"
            phone = "13912341234"
            email = "sunba@test.com"
            subject_type = "employee"
            status = "active"
            highest_edu = "本科"
            work_years = 5
            latest_company = "某公司"
            latest_position = "工程师"
            city = "深圳"
            data_completeness = 0.9
            updated_at = __import__("datetime").datetime(2026, 1, 1, 0, 0, 0)
            major = "计算机"
            expect_salary_min = None
        return P()

    def test_list_item_never_has_plain_phone(self):
        for ctx in (self._self_ctx(), self._hr_ctx()):
            item = build_list_item(self._profile(), ctx)
            assert "phone" not in item
            assert item["phoneMasked"] == "139****1234"

    def test_list_item_no_l3_fields(self):
        item = build_list_item(self._profile(), self._hr_ctx())
        assert "expectSalaryMin" not in item
        assert "email" not in item

    # ---- helpers ----
    def _self_ctx(self):
        return PermContext(
            user_id=9, username="chenchen", real_name="陈晨",
            roles=["employee"], perms={"talent:read", "talent:field_self"},
            scope_type="self", profile_id=9,
        )

    def _hr_ctx(self):
        return PermContext(
            user_id=1, username="hrlead", real_name="赵敏",
            roles=["hr_lead"], perms={"talent:read", "talent:field_l2"},
            scope_type="all",
        )
