"""
简历解析回归（针对「党喆的简历.pdf」这类汉字间插空格的排版）：
1) 文本清洗后手机号/邮箱不被粘连
2) 工作经历日期不再被误抽成出生年月
3) 公司/职位/工作年限/性别正确抽取，职位不被截断
4) 工作/教育经历结构化产出，供 import_service 落子表
"""
import os
import sys

os.environ["NO_PROXY"] = "*"
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.services.parser_service import _extract_fields, _normalize_text  # noqa: E402

PDF = r"C:\Users\Windows\Desktop\课件\党喆的简历.pdf"
OK, FAIL = [], []


def check(name, cond, detail=""):
    (OK if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name + (("  | " + str(detail)) if detail else ""))


def main():
    from pypdf import PdfReader
    text = "\n".join((p.extract_text() or "") for p in PdfReader(PDF).pages)
    fields, conf = _extract_fields(text, "党喆的简历.pdf")

    check("姓名从文件名兜底", fields.get("name") == "党喆", fields.get("name"))
    check("手机号未被空格粘连", fields.get("phone") == "17520296038", fields.get("phone"))
    check("邮箱未被空格粘连", fields.get("email") == "2579543775@qq.com", fields.get("email"))
    check("出生年月不再误抽工作经历日期", not fields.get("birth_month"), fields.get("birth_month"))
    check("工作年限抽取", fields.get("work_years") == "3", fields.get("work_years"))
    check("性别抽取", fields.get("gender") == "男", fields.get("gender"))
    check("公司名完整", fields.get("latest_company") == "中建三局集团有限公司", fields.get("latest_company"))
    check("职位不被截断", fields.get("latest_position") == "大模型应用开发工程师", fields.get("latest_position"))
    works = fields.get("work_experiences") or []
    check("结构化工作经历 1 条", len(works) == 1, works)
    if works:
        w = works[0]
        check("经历公司正确", w.get("company") == "中建三局集团有限公司", w)
        check("经历起止月份正确",
              w.get("start_month") == "2023-05" and w.get("end_month") == "2026-03", w)
    edus = fields.get("educations") or []
    check("结构化教育经历 1 条", len(edus) == 1 and edus[0].get("school") == "中北大学", edus)

    # 清洗函数本身：数字与数字之间的空格必须保留，否则手机号/邮箱被粘坏
    sample = "17520296038 2579543775@qq.com 中 建 三 局 25 岁"
    cleaned = _normalize_text(sample)
    check("数字间空格保留", "17520296038 2579543775@qq.com" in cleaned, cleaned)
    check("汉字间空格清除", "中建三局" in cleaned and "25岁" in cleaned, cleaned)

    print(f"\n通过 {len(OK)} 项，失败 {len(FAIL)} 项")
    if FAIL:
        print("失败清单：")
        for f in FAIL:
            print(" -", f)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
