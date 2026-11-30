"""
简历解析适配层（M2 D2.1 / D2.3 / D2.4）

【重要说明】
本文件是**规则解析器**，用于在 ai-parse 服务（PaddleOCR + LLM 字段抽取）就绪前
打通「上传 → 解析 → 入库 → 画像」的完整链路，并让准确率分桶统计可先跑起来。
接入 ai-parse 时只需替换 `parse_file()` 内部实现，返回结构不变。

失败原因码固定 7 类（M2 D2.4）：
    format_unsupported / file_corrupted / file_encrypted / no_text
    / ocr_failed / fields_missing / duplicate
"""
import io
import re
import zipfile
from dataclasses import dataclass, field
from typing import Optional

TEXT_EXTS = {".pdf", ".docx", ".doc", ".txt", ".md"}
SCAN_EXTS = {".jpg", ".jpeg", ".png"}

CITY_WORDS = [
    "北京", "上海", "深圳", "广州", "杭州", "成都", "武汉", "南京", "西安",
    "苏州", "天津", "重庆", "长沙", "郑州", "青岛", "合肥", "宁波", "东莞", "佛山",
]
EDU_WORDS = ["博士", "硕士", "本科", "大专", "专科", "高中", "中专"]
TITLE_WORDS = [
    "架构师", "工程师", "经理", "总监", "主管", "专员", "开发", "测试",
    "产品", "运营", "设计师", "分析师", "顾问", "助理",
]


@dataclass
class ParseResult:
    success: bool
    source_type: str = "text"                  # text|scan（准确率分桶依据）
    confidence: float = 0.0
    fields: dict = field(default_factory=dict)
    field_confidence: dict = field(default_factory=dict)
    reason_code: Optional[str] = None
    error_msg: Optional[str] = None


# ---------- 文本抽取 ----------
def _extract_docx(data: bytes) -> str:
    """docx 是 zip，正文在 word/document.xml，用标准库即可提取"""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if "word/document.xml" not in z.namelist():
            raise ValueError("no document.xml")
        xml = z.read("word/document.xml").decode("utf-8", errors="ignore")
    # 段落分隔：</w:p> -> 换行；取 <w:t> 文本
    xml = xml.replace("</w:p>", "\n")
    parts = re.findall(r"<w:t[^>]*>(.*?)</w:t>", xml, flags=re.S)
    return "\n".join(parts)


def _extract_pdf(data: bytes) -> str:
    """
    先试 pypdf；失败则退化到未压缩文本流提取。
    加密 PDF 会在打开时抛异常，由调用方标记 file_encrypted。
    注意：Skia（浏览器打印导出）等生成器会把部分汉字映射为兼容形
    （Kangxi 部首 ⼯/⽂/⼤ …），用 NFKC 归一化回标准汉字，否则字段正则失配。
    """
    import unicodedata

    try:
        from pypdf import PdfReader  # 可选依赖（requirements.txt 已声明）
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise PermissionError("encrypted")
        pages = [(p.extract_text() or "") for p in reader.pages]
        return "\n".join(unicodedata.normalize("NFKC", t) for t in pages)
    except PermissionError:
        raise
    except ImportError:
        pass
    except Exception:
        pass

    # 兜底：提取 (...)Tj 与 BT/ET 之间的可见串（仅对未压缩内容有效）
    text = data.decode("latin-1", errors="ignore")
    chunks = re.findall(r"\(([^()\\]{2,200})\)\s*Tj", text)
    return "\n".join(unicodedata.normalize("NFKC", c) for c in chunks)


# ---------- 字段抽取 ----------
def _normalize_text(text: str) -> str:
    """
    去掉 PDF/DOCX 常插在汉字之间的空白，避免「中 建 三 局」「大 模 型」这类
    连续汉字正则失配。只处理汉字与汉字/数字之间的空白，保留数字之间、
    英文单词之间的空格，否则手机号「138... 256@...」会被粘成一个串。
    """
    text = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", text)
    text = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=\d)", "", text)
    text = re.sub(r"(?<=\d)\s+(?=[\u4e00-\u9fff])", "", text)
    return text


def _to_month(raw: str) -> Optional[str]:
    """2023.05 / 2023-5 / 2023/05 → 2023-05"""
    m = re.match(r"(19|20)(\d{2})[.\-/](\d{1,2})", raw.strip())
    if not m:
        return None
    return f"{m.group(1)}{m.group(2)}-{int(m.group(3)):02d}"


# PDF 抽取后常见「段落标题/个人信息标签」被正则一起吃进实体，做一次前缀清洗
_NOISE_PREFIX = (
    "工作经历", "项目经历", "教育背景", "教育经历", "自我评价", "专业技能",
    "个人职责", "工作年限", "年经验", "工作经验", "项目介绍", "技术亮点",
)


def _trim_entity(name: str) -> str:
    changed = True
    while changed:
        changed = False
        for p in _NOISE_PREFIX:
            if name.startswith(p) and len(name) > len(p):
                name = name[len(p):]
                changed = True
    return name.strip()


def _first(patterns: list[str], text: str) -> Optional[str]:
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            return m.group(1).strip()
    return None


def _guess_name(text: str, filename: str) -> Optional[str]:
    # 1) 文件名优先：「张三-简历.pdf」「张三的简历.docx」
    stem = re.sub(r"\.[^.]+$", "", filename)
    m = re.match(r"^([\u4e00-\u9fa5]{2,4})[-_— 的]", stem)
    if m:
        return m.group(1)
    m = re.match(r"^([\u4e00-\u9fa5]{2,4})$", stem)
    if m:
        return m.group(1)
    # 2) 正文前三行的独立中文名
    for line in [l.strip() for l in text.splitlines()[:6] if l.strip()]:
        if re.fullmatch(r"[\u4e00-\u9fa5]{2,4}", line):
            return line
        m = re.match(r"^(?:姓名|名字)[:：]\s*([\u4e00-\u9fa5]{2,4})", line)
        if m:
            return m.group(1)
    return None


def _extract_fields(text: str, filename: str) -> tuple[dict, dict]:
    """返回 (fields, field_confidence)"""
    fields: dict = {}
    conf: dict = {}
    text = _normalize_text(text)

    name = _guess_name(text, filename)
    if name:
        fields["name"] = name
        conf["name"] = 0.85

    phone = _first([r"(?<!\d)(1[3-9]\d{9})(?!\d)"], text)
    if phone:
        fields["phone"] = phone
        conf["phone"] = 0.95

    email = _first([r"([\w.\-+]+@[\w.\-]+\.\w{2,})"], text)
    if email:
        fields["email"] = email
        conf["email"] = 0.95

    edu = _first([r"(博士|硕士|本科|大专|专科|高中|中专)"], text)
    if edu:
        fields["highest_edu"] = "大专" if edu == "专科" else edu
        conf["highest_edu"] = 0.9

    years = _first([
        r"(\d{1,2}(?:\.\d)?)\s*年(?:以上)?(?:工作)?经验",
        r"工作年限[:：]?\s*(\d{1,2}(?:\.\d)?)",
    ], text)
    if years:
        fields["work_years"] = years
        conf["work_years"] = 0.85

    # 出生年月：只在明确写出「出生/生日/birth」时才取；
    # 不能拿工作经历里的 2023.05 当出生年月（宁可留空，不可错填）。
    birth = re.search(
        r"(?:出生(?:年月|日期)?|生日|birth)\s*[:：]?\s*(19|20)(\d{2})[年\-./](\d{1,2})",
        text, flags=re.IGNORECASE,
    )
    if birth:
        fields["birth_month"] = f"{birth.group(1)}{birth.group(2)}-{int(birth.group(3)):02d}"
        conf["birth_month"] = 0.8

    # 性别：紧挨「岁 / 年龄 / 经验」的独立「男/女」才算，避免正文里的「男女」误判
    gender = re.search(r"(?:岁|年龄)[^\n]{0,12}?(男|女)|(男|女)[^\n]{0,6}?(?:岁|经验)", text)
    if gender:
        fields["gender"] = gender.group(1) or gender.group(2)
        conf["gender"] = 0.8

    city = next((c for c in CITY_WORDS if c in text), None)
    if city:
        fields["city"] = city
        conf["city"] = 0.8

    # 公司：优先取「XX有限公司 / XX集团」这样的完整公司名，而不是整行
    # （整行常把职位、日期也带进来，导致字段又长又脏）
    raw_company = _first([
        r"([\u4e00-\u9fa5A-Za-z0-9]{2,20}(?:有限责任公司|有限公司|股份有限公司|集团|研究院|事务所))",
        r"([\u4e00-\u9fa5A-Za-z0-9]{2,20}(?:科技|网络|信息|数据|智能))",
    ], text)
    company = _trim_entity(raw_company) if raw_company else None
    if company:
        fields["latest_company"] = company
        conf["latest_company"] = 0.7

    # 职位：紧跟公司名后面的那一段才算「最近职位」；没有公司锚点时再退回关键词搜索。
    # 旧规则只往前抓 0~8 个字，会把「大模型应用开发工程师」截成「用开发」。
    position = None
    if company:
        tail = text.split(raw_company, 1)[1][:60] if raw_company and raw_company in text else ""
        seg = re.split(r"(?:19|20)\d{2}[.\-年/]|\n", tail)[0]
        seg = re.sub(r"^[^\u4e00-\u9fa5A-Za-z]+", "", seg.strip())
        if 2 <= len(seg) <= 20 and any(w in seg for w in TITLE_WORDS):
            position = seg
    if not position:
        for word in TITLE_WORDS:
            m = re.search(rf"([\u4e00-\u9fa5A-Za-z]{{2,12}}{word})", text)
            if m:
                position = m.group(1)
                break
    if position:
        fields["latest_position"] = position
        conf["latest_position"] = 0.75 if company else 0.6

    # 期望薪资：20k / 20K / 20000元
    sal = _first([r"(\d{2,3})\s*[kK]", r"(\d{4,6})\s*元"], text)
    if sal:
        v = int(sal)
        if v < 1000:
            v *= 1000
        fields["expect_salary_min"] = str(v)
        conf["expect_salary_min"] = 0.55

    # ---- 结构化经历：供导入服务写入 talent_work_exp / talent_edu 子表 ----
    # 只收「公司名 + 职位 + 起止月份」齐整的行，宁缺勿滥；不带置信度（非扁平字段）。
    works: list[dict] = []
    for line in text.splitlines():
        line = line.strip()
        m = re.match(
            r"^([\u4e00-\u9fa5A-Za-z0-9]{2,20}(?:有限责任公司|有限公司|股份有限公司|集团|研究院|事务所))"
            r"([\u4e00-\u9fa5A-Za-z]{2,20})"
            r"((?:19|20)\d{2}[.\-/]\d{1,2})\s*[-~至]\s*((?:19|20)\d{2}[.\-/]\d{1,2}|至今)",
            line,
        )
        if not m:
            continue
        works.append({
            "company": _trim_entity(m.group(1)),
            "position": m.group(2),
            "start_month": _to_month(m.group(3)),
            "end_month": None if m.group(4) == "至今" else _to_month(m.group(4)),
        })
    if works:
        fields["work_experiences"] = works[:10]

    # 学校：只收明确的「XX大学 / XX学院」，并去掉「年经验」「25岁男」等个人信息前缀
    schools = re.findall(r"([\u4e00-\u9fa5]{2,12}(?:大学|学院))", text)
    cleaned_schools = (s for s in (_trim_entity(x) for x in schools) if 2 <= len(s) <= 12)
    if cleaned_schools:
        fields["educations"] = [{"school": s} for s in dict.fromkeys(cleaned_schools)][:10]

    return fields, conf


def _calc_confidence(fields: dict, field_conf: dict) -> float:
    """整份置信度：关键字段加权平均（L1 权重最高）"""
    weights = {
        "name": 0.30, "phone": 0.25, "email": 0.15, "highest_edu": 0.15,
        "work_years": 0.10, "latest_company": 0.05,
    }
    total = 0.0
    for f, w in weights.items():
        if f in fields:
            total += w * field_conf.get(f, 0.5)
    return round(total, 3)


# ---------- 对外入口 ----------
def parse_file(data: bytes, filename: str) -> ParseResult:
    """
    解析单个简历文件。不抛异常，所有失败都转成 reason_code。
    """
    import os
    ext = os.path.splitext(filename)[1].lower()

    if ext not in TEXT_EXTS | SCAN_EXTS:
        return ParseResult(False, reason_code="format_unsupported",
                           error_msg=f"不支持的格式：{ext or '无扩展名'}")

    # 加密文件：docx/zip 会有加密标记
    if ext in SCAN_EXTS:
        # 本期未接入 OCR（M2 D2.1 允许扫描件，但 ai-parse 未就绪）
        return ParseResult(False, source_type="scan", reason_code="ocr_failed",
                           error_msg="OCR 服务未接入，扫描件暂无法解析")

    try:
        if ext == ".docx":
            text = _extract_docx(data)
        elif ext == ".pdf":
            text = _extract_pdf(data)
        elif ext == ".doc":
            return ParseResult(False, reason_code="format_unsupported",
                               error_msg=".doc 需转换后解析（本期仅支持 docx）")
        else:  # txt / md
            text = data.decode("utf-8", errors="ignore")
    except PermissionError:
        return ParseResult(False, reason_code="file_encrypted",
                           error_msg="文件已加密，请解密后重传")
    except zipfile.BadZipFile:
        return ParseResult(False, reason_code="file_corrupted", error_msg="文件损坏或非标准 docx")
    except Exception as e:
        return ParseResult(False, reason_code="file_corrupted", error_msg=str(e)[:200])

    text = (text or "").strip()
    if len(text) < 20:
        return ParseResult(False, reason_code="no_text",
                           error_msg="未提取到有效文本内容")

    fields, field_conf = _extract_fields(text, filename)
    if not fields:
        return ParseResult(False, reason_code="fields_missing",
                           error_msg="未识别到任何字段")

    # L1 校验：姓名 + 联系方式
    if "name" not in fields or ("phone" not in fields and "email" not in fields):
        return ParseResult(False, reason_code="fields_missing",
                           error_msg="缺少 L1 必填字段（姓名/联系方式）",
                           fields=fields, field_confidence=field_conf,
                           confidence=_calc_confidence(fields, field_conf))

    return ParseResult(
        True,
        source_type="text",
        confidence=_calc_confidence(fields, field_conf),
        fields=fields,
        field_confidence=field_conf,
    )
