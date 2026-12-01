"""规则解析器单元测试（纯文本处理，不连库、不起服务）。"""
from app.services.parser_service import _extract_fields, _guess_name, parse_file


RESUME = (
    "姓名：王小明\n手机 13900002222\n邮箱 wangxm@test.com\n"
    "学历：本科 计算机\n最近公司 测试科技有限公司\n最近职位 后端工程师\n工作年限：5年"
)


class TestExtractFields:
    def test_extracts_core_fields(self):
        fields, conf = _extract_fields(RESUME, "简历.txt")
        assert fields["phone"] == "13900002222"
        assert fields["email"] == "wangxm@test.com"
        assert fields["highest_edu"] == "本科"
        assert fields["work_years"] == "5"
        assert conf["phone"] >= 0.9

    def test_name_from_explicit_field(self):
        # 文件名也含中文名时优先级：文件名 stem 命中规则 1 直接采用
        fields, _ = _extract_fields(RESUME, "王小明-简历.txt")
        assert fields["name"] == "王小明"

    def test_name_from_filename(self):
        assert _guess_name(RESUME, "李四-简历.pdf") == "李四"

    def test_name_fails_without_signal(self):
        fields, _ = _extract_fields("手机 13900002222", "r.txt")
        assert "name" not in fields

    def test_salary_20k_converted(self):
        fields, _ = _extract_fields("期望薪资 20k " + RESUME, "r.txt")
        assert fields.get("expect_salary_min") == "20000"


class TestParseFile:
    def test_unsupported_ext(self):
        r = parse_file(b"MZ", "virus.exe")
        assert not r.success and r.reason_code == "format_unsupported"

    def test_scan_needs_ocr(self):
        r = parse_file(b"\xff\xd8jpeg", "scan.jpg")
        assert not r.success and r.reason_code == "ocr_failed"

    def test_short_text_no_content(self):
        r = parse_file("hi".encode(), "r.txt")
        assert not r.success and r.reason_code == "no_text"

    def test_missing_l1_fails(self):
        # 只有邮箱没有姓名 → L1 校验失败
        r = parse_file("邮箱 someone@test.com，热爱技术，代码与远方。".encode(), "r.txt")
        assert not r.success and r.reason_code == "fields_missing"

    def test_valid_resume_succeeds(self):
        r = parse_file(RESUME.encode(), "王小明-简历.txt")
        assert r.success and r.fields["name"] == "王小明"
