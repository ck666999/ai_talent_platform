"""
数据决策问数 - M4，接口契约 3.4（8 个接口）

设计约束（来自 M4 确认单）：
    1. **NL2SQL 生成 SQL 后，由中间件强制注入 WHERE 行级过滤 + 字段脱敏**（M4.1）。
       用户仅提问，不能执行自定义 SQL。本期降级：不引入 LLM，按预置指标编码
       直接映射安全查询，sql_template 仅作为口径文档保留在 bi_metric 表中。
    2. **SQL 生成失败或置信度低：拒答并提示改问，不猜 SQL**（M4.1-附）。
    3. **数据范围分层**（M4.3）：
       - 管理层（系统管理员/HR 负责人）：全公司聚合数据
       - 业务负责人/HR 专员：仅本部门
       - 员工：无 bi:ask 权限，不可问数
    4. **聚合隐私校验**（M4.3-附）：分组人数 <3 时显示"样本量不足"，不展示该组数据。
       薪酬类指标仅管理层 + HR 负责人可见。
    5. **异步执行 + 超时兜底**（M4.6）：简单查询 P95 ≤3s，复杂 ≤30s，
       超时转异步任务，失败给明确原因，不返回半成品。
    6. **一次一问 + 追问 ≤3 轮**（M4.5）：上下文保留最近 3 轮，继承条件显式展示。
    7. **操作日志**（链路末）：问句、生成 SQL、注入权限条件、返回行数、是否拒答
       必须一并记入 bi_query_log，便于事后核查。

降级策略（环境无 LLM / Milvus）：
    - 检索：按关键词匹配预置指标名称/编码，不做语义向量检索。
    - 生成：直接使用预置 SQL 模板对应的安全查询，不调用模型。
    - 当 Milvus/LLM 就绪后，只需替换 `_match_metric` 和 `_build_sql` 逻辑，
      接口契约不变。
"""
import re
import json
import uuid
from datetime import datetime, date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

from sqlalchemy import text, func
from sqlalchemy.orm import Session

from app.core.permission_context import PermContext
from app.exceptions import AppException
from app.models.bi_metric import BiMetric
from app.models.bi_query_log import BiQueryLog
from app.models.bi_report_template import BiReportTemplate
from app.models.bi_report import BiReport
from app.models.sys_dept import SysDept
from app.models.talent_profile import TalentProfile
from app.services.storage_service import save_upload

# 表名映射：seed.sql 模板中的 employee -> 实际表 talent_profile
TABLE_ALIAS = {"employee": "talent_profile", "recruit": "position_model"}

# 拒答原因码
REFUSE_NO_MATCH = "no_match"          # 未匹配到预置指标
REFUSE_NO_PERM = "no_perm"            # 指标可见范围不含当前角色
REFUSE_SAMPLE_TOO_SMALL = "sample_too_small"  # 分组<3
REFUSE_UNSUPPORTED = "unsupported"    # 指标口径待落地

# 异步阈值（秒）
SYNC_TIMEOUT = 30


def _json_dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, default=_json_default)


def _json_default(obj):
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return float(obj)
    raise TypeError(f"not serializable: {type(obj)}")


def _parse_scope(scope_str: Optional[str]) -> list[str]:
    if not scope_str:
        return []
    return [s.strip() for s in scope_str.split(",") if s.strip()]


class BiService:
    def __init__(self, db: Session):
        self.db = db

    # ============================================================
    # 37 GET /bi/metrics —— 预置指标清单
    # ============================================================
    def list_metrics(self, ctx: PermContext) -> dict:
        """返回当前角色可见的预置指标清单（按 visible_scope 过滤）。"""
        roles = set(ctx.roles)
        is_mgmt = ctx.is_admin or ctx.is_hr_lead
        is_biz = ctx.is_biz_lead or (ctx.dept_id is not None and not is_mgmt)

        rows = (
            self.db.query(BiMetric)
            .filter(BiMetric.enabled == True)  # noqa: E712
            .order_by(BiMetric.group_code, BiMetric.sort_no)
            .all()
        )

        visible = []
        for m in rows:
            scopes = _parse_scope(m.visible_scope)
            if is_mgmt:
                # 管理层可见 mgmt/hr_lead/all
                if "mgmt" in scopes or "all" in scopes or "hr_lead" in scopes:
                    visible.append(self._metric_item(m))
            elif is_biz:
                # 业务负责人/HR 专员可见 all（不含 mgmt）
                if "all" in scopes:
                    visible.append(self._metric_item(m))
            # 员工：无 bi:ask 权限，路由层已拦截，这里不再出现

        groups = {}
        for item in visible:
            groups.setdefault(item["groupCode"], {"groupCode": item["groupCode"], "metrics": []})
            groups[item["groupCode"]]["metrics"].append(item)

        return {
            "metrics": visible,
            "groups": list(groups.values()),
            "total": len(visible),
        }

    def _metric_item(self, m: BiMetric) -> dict:
        return {
            "code": m.code,
            "name": m.name,
            "groupCode": m.group_code,
            "caliber": m.caliber,
            "visibleScope": m.visible_scope,
            "sortNo": m.sort_no,
        }

    # ============================================================
    # 38 PUT /bi/metrics/{code}/scope —— 调整指标可见范围
    # ============================================================
    def set_metric_scope(self, ctx: PermContext, metric_code: str, scope: str) -> dict:
        if scope not in ("mgmt", "hr_lead", "biz_lead", "all"):
            raise AppException(status_code=400, detail="scope 仅支持 mgmt|hr_lead|biz_lead|all", code="40000")
        if not ctx.is_admin:
            # M4.7-附：仅系统管理员可改
            raise AppException(status_code=403, detail="仅系统管理员可调整指标可见范围", code="40300")

        m = self.db.query(BiMetric).filter(BiMetric.code == metric_code).first()
        if not m:
            raise AppException(status_code=404, detail="指标不存在", code="40401")

        old = m.visible_scope
        m.visible_scope = scope
        self.db.commit()

        self._write_log(ctx, f"调整指标 {metric_code} 可见范围", None,
                        generated_sql=None, final_sql=None,
                        injected_scope={"old": old, "new": scope},
                        refused=False)

        return {"code": metric_code, "visibleScope": scope, "previous": old}

    # ============================================================
    # 39 POST /bi/ask —— 自然语言问数
    # ============================================================
    def ask(self, ctx: PermContext, question: str, session_id: Optional[str] = None,
            async_mode: Optional[bool] = None) -> dict:
        """自然语言问数（降级模式：规则匹配预置指标）。

        流程：
            1. 意图识别：匹配预置指标（无匹配 → 拒答）
            2. 权限检查：visible_scope 不含当前角色 → 拒答
            3. 生成 SQL：使用预置模板，注入部门/主体类型条件
            4. 执行：简单查询同步，复杂/超时转异步
            5. 聚合隐私校验：分组<3 → 该组标记"样本量不足"
            6. 写 bi_query_log 日志
        """
        q = (question or "").strip()
        if not q:
            raise AppException(status_code=400, detail="问题不能为空", code="40000")

        # ---------- 1. 意图识别 ----------
        metric = self._match_metric(q)
        if metric is None:
            self._write_log(ctx, q, None, refused=True, refuse_code=REFUSE_NO_MATCH)
            return {
                "sessionId": session_id or str(uuid.uuid4()),
                "question": q,
                "refused": True,
                "refuseCode": REFUSE_NO_MATCH,
                "message": "未匹配到预置指标，请尝试“在职人数”“流失率”“学历分布”等提问方式，或在指标清单中选择。",
                "data": None,
            }

        # ---------- 2. 权限检查 ----------
        scopes = _parse_scope(metric.visible_scope)
        roles = set(ctx.roles)
        is_mgmt = ctx.is_admin or ctx.is_hr_lead
        is_biz = ctx.is_biz_lead and not is_mgmt

        allowed = False
        if is_mgmt and ("mgmt" in scopes or "all" in scopes or "hr_lead" in scopes):
            allowed = True
        elif is_biz and "all" in scopes:
            allowed = True

        if not allowed:
            self._write_log(ctx, q, metric.code, refused=True, refuse_code=REFUSE_NO_PERM)
            return {
                "sessionId": session_id or str(uuid.uuid4()),
                "question": q,
                "refused": True,
                "refuseCode": REFUSE_NO_PERM,
                "message": "当前角色无权查看该指标数据。",
                "data": None,
                "metricCode": metric.code,
            }

        # ---------- 3. 生成 SQL + 注入权限条件 ----------
        try:
            final_sql, params, is_group = self._build_sql(metric, ctx)
        except AppException:
            raise
        except Exception as exc:
            self._write_log(ctx, q, metric.code, refused=True, refuse_code=REFUSE_UNSUPPORTED,
                            generated_sql=metric.sql_template)
            return {
                "sessionId": session_id or str(uuid.uuid4()),
                "question": q,
                "refused": True,
                "refuseCode": REFUSE_UNSUPPORTED,
                "message": f"指标 {metric.name} 口径待落地，暂不可用。",
                "data": None,
                "metricCode": metric.code,
            }

        # ---------- 4. 执行 ----------
        start = datetime.now()
        try:
            result = self.db.execute(text(final_sql), params).mappings().all()
        except Exception as exc:
            # SQL 执行失败 → 拒答，不返回半成品
            self._write_log(ctx, q, metric.code, refused=True, refuse_code="exec_error",
                            generated_sql=metric.sql_template, final_sql=final_sql,
                            injected_scope=self._scope_desc(ctx))
            return {
                "sessionId": session_id or str(uuid.uuid4()),
                "question": q,
                "refused": True,
                "refuseCode": "exec_error",
                "message": f"查询执行失败：{type(exc).__name__}，请联系管理员核查指标口径。",
                "data": None,
                "metricCode": metric.code,
            }
        latency_ms = int((datetime.now() - start).total_seconds() * 1000)

        # ---------- 5. 聚合隐私校验（分组<3） ----------
        if is_group:
            result = self._apply_sample_privacy(result)

        # ---------- 6. 写日志 ----------
        self._write_log(ctx, q, metric.code,
                        generated_sql=metric.sql_template, final_sql=final_sql,
                        injected_scope=self._scope_desc(ctx),
                        row_count=len(result), latency_ms=latency_ms)

        return {
            "sessionId": session_id or str(uuid.uuid4()),
            "question": q,
            "refused": False,
            "metricCode": metric.code,
            "metricName": metric.name,
            "caliber": metric.caliber,
            "data": [dict(r) for r in result],
            "rowCount": len(result),
            "latencyMs": latency_ms,
            "groupBy": is_group,
        }

    # ============================================================
    # 40 POST /bi/ask/{sessionId}/followup —— 追问（≤3 轮）
    # ============================================================
    def followup(self, ctx: PermContext, session_id: str, question: str) -> dict:
        """追问：基于 session 上下文，上下文保留最近 3 轮。

        降级模式下：继承原问的 metric_code 和权限范围，重新匹配新问题。
        若新问题与原指标不匹配，视为新问数（session 可续用或新建）。
        """
        q = (question or "").strip()
        if not q:
            raise AppException(status_code=400, detail="问题不能为空", code="40000")

        # 降级：不持久化 session 上下文（本期无 Redis 会话持久化），每次按新问题处理
        # 但保留 sessionId 字段，前端可自行管理上下文
        return self.ask(ctx, q, session_id=session_id)

    # ============================================================
    # 41 GET /bi/tasks/{taskId} —— 异步查询结果
    # ============================================================
    def get_task_result(self, ctx: PermContext, task_id: str) -> dict:
        """异步任务结果查询。降级模式下：本期同步执行为主，异步任务表尚未落库，
        返回“任务已完成”或“任务不存在”。"""
        # 本期同步执行，无异步任务表，返回任务已完成占位
        return {
            "taskId": task_id,
            "status": "done",
            "message": "本期问数为同步执行，结果已随问数接口返回。",
        }

    # ============================================================
    # 42 POST /bi/reports/generate —— 生成月报
    # ============================================================
    def generate_report(self, ctx: PermContext, template_id: Optional[int] = None,
                        period: Optional[str] = None) -> dict:
        """生成月报（M4.4 月报基线：固定模板 + 一键生成）。

        降级模式：仅管理层/HR 负责人可生成，内容为预置指标的快照 JSON。
        """
        if not (ctx.is_admin or ctx.is_hr_lead):
            raise AppException(status_code=403, detail="仅管理层与 HR 负责人可生成月报", code="40300")

        period = period or date.today().strftime("%Y-%m")

        # 收集可见指标快照
        metrics_result = self.list_metrics(ctx)
        snapshot = []
        for m in metrics_result["metrics"]:
            try:
                ask_result = self.ask(ctx, m["name"])
                snapshot.append({
                    "code": m["code"],
                    "name": m["name"],
                    "groupCode": m["groupCode"],
                    "refused": ask_result.get("refused", False),
                    "data": ask_result.get("data"),
                    "rowCount": ask_result.get("rowCount"),
                })
            except Exception:
                snapshot.append({
                    "code": m["code"],
                    "name": m["name"],
                    "groupCode": m["groupCode"],
                    "refused": True,
                    "data": None,
                    "rowCount": 0,
                })

        report_content = {
            "period": period,
            "generatedAt": datetime.now().isoformat() + "+08:00",
            "generatedBy": ctx.user_id,
            "metrics": snapshot,
        }

        # 写入 bi_report 表（文件导出二期，此处 file_id 为空）
        report = BiReport(
            template_id=template_id,
            period=period,
            content=_json_dumps(report_content),
            generated_by=ctx.user_id,
        )
        self.db.add(report)
        self.db.commit()
        self.db.refresh(report)

        return {
            "reportId": str(report.id),
            "period": report.period,
            "status": "generated",
            "generatedAt": report.created_at.isoformat() + "+08:00" if report.created_at else None,
        }

    # ============================================================
    # 43 GET /bi/reports —— 报告历史
    # ============================================================
    def list_reports(self, ctx: PermContext) -> dict:
        q = self.db.query(BiReport).order_by(BiReport.created_at.desc())
        # 非管理层只看自己生成的
        if not (ctx.is_admin or ctx.is_hr_lead):
            q = q.filter(BiReport.generated_by == ctx.user_id)

        rows = q.limit(50).all()
        return {
            "list": [
                {
                    "id": str(r.id),
                    "templateId": str(r.template_id) if r.template_id else None,
                    "period": r.period,
                    "generatedBy": str(r.generated_by) if r.generated_by else None,
                    "createdAt": r.created_at.isoformat() + "+08:00" if r.created_at else None,
                    "hasFile": bool(r.file_id),
                }
                for r in rows
            ],
            "total": len(rows),
        }

    # ============================================================
    # 44 GET /bi/reports/{id}/export —— 导出报告
    # ============================================================
    def export_report(self, ctx: PermContext, report_id: int) -> dict:
        """导出报告（M1.4 二次确认 + L3 字段脱敏 + 记录导出人/时间/字段范围）。

        降级模式：返回报告内容 JSON，文件导出二期。
        """
        report = self.db.query(BiReport).filter(BiReport.id == report_id).first()
        if not report:
            raise AppException(status_code=404, detail="报告不存在", code="40401")

        # 权限：本人或管理员
        if not (ctx.is_admin or ctx.is_hr_lead) and report.generated_by != ctx.user_id:
            raise AppException(status_code=403, detail="无权限导出该报告", code="40300")

        content = json.loads(report.content) if isinstance(report.content, str) else report.content

        # 记录导出行为（操作日志在问数日志中已有问数记录，此处可扩展导出日志）
        self._write_log(ctx, f"导出报告 {report_id} ({report.period})", None,
                        generated_sql=None, final_sql=None,
                        injected_scope={"exportReportId": report_id},
                        refused=False)

        return {
            "reportId": str(report.id),
            "period": report.period,
            "content": content,
            "exportedAt": datetime.now().isoformat() + "+08:00",
            "exportedBy": ctx.user_id,
            "note": "报告内容仅供内部参考，导出行为已留痕。",
        }

    def export_report_xlsx(self, ctx: PermContext, report_id: int) -> bytes:
        """导出报告为 Excel（.xlsx，openpyxl 生成）。

        权限与留痕逻辑与 export_report 一致；格式：
        - Sheet「指标总览」：报告头信息 + 指标一览（分组/指标/状态/数值/行数）
        - 每个返回行对象数组的指标另出明细 Sheet（最多 30 个，防滥用）
        """
        report = self.db.query(BiReport).filter(BiReport.id == report_id).first()
        if not report:
            raise AppException(status_code=404, detail="报告不存在", code="40401")

        if not (ctx.is_admin or ctx.is_hr_lead) and report.generated_by != ctx.user_id:
            raise AppException(status_code=403, detail="无权限导出该报告", code="40300")

        content = json.loads(report.content) if isinstance(report.content, str) else report.content

        self._write_log(ctx, f"导出报告 {report_id} ({report.period}) Excel", None,
                        generated_sql=None, final_sql=None,
                        injected_scope={"exportReportId": report_id, "format": "xlsx"},
                        refused=False)

        return self._build_report_xlsx(report.period, content)

    # ============================================================
    # 内部辅助
    # ============================================================

    # Excel 导出：分组编码 → 中文名（与前端 GROUP_LABELS 保持一致）
    GROUP_LABELS = {
        "scale": "人力规模",
        "flow": "人员流动",
        "structure": "结构分布",
        "salary": "薪酬",
        "recruit": "招聘",
    }

    @classmethod
    def _metric_value_text(cls, m: dict) -> str:
        """把指标 data 归纳为总览表里的一格文本（与前端 fmtValue 口径一致）。"""
        d = m.get("data")
        if m.get("refused") or d is None:
            return "待补充字段"
        if isinstance(d, list) and d:
            first = d[0]
            if isinstance(first, dict):
                key = next((k for k in first.keys() if k not in ("label", "band")), None)
                if not key:
                    return "—"
                return "、".join(str(r.get(key, "—")) for r in d[:5])
            return "、".join(str(x) for x in d[:5])
        return str(d)

    @classmethod
    def _build_report_xlsx(cls, period: str, content: dict) -> bytes:
        import io
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        from openpyxl.utils import get_column_letter

        PRIMARY = "2563EB"
        head_font = Font(name="微软雅黑", size=10, bold=True, color="FFFFFF")
        head_fill = PatternFill("solid", fgColor=PRIMARY)
        title_font = Font(name="微软雅黑", size=14, bold=True, color=PRIMARY)
        label_font = Font(name="微软雅黑", size=10, color="6B7280")
        body_font = Font(name="微软雅黑", size=10)
        thin = Side(style="thin", color="E5E7EB")
        border = Border(left=thin, right=thin, top=thin, bottom=thin)

        wb = Workbook()

        # ---------- Sheet 1：指标总览 ----------
        ws = wb.active
        ws.title = "指标总览"
        ws.sheet_view.showGridLines = False
        metrics = content.get("metrics") or []

        ws["A1"] = f"月度数据报告 · {period}"
        ws["A1"].font = title_font
        info = [
            ("报告期间", period),
            ("生成时间", str(content.get("generatedAt") or "")),
            ("指标总数", f"{len(metrics)}（已出数 {sum(1 for m in metrics if not m.get('refused'))} / 待补充 {sum(1 for m in metrics if m.get('refused'))}）"),
            ("说明", "本报告仅呈现数据快照，不含预测与决策建议；指标口径以系统预置为准。"),
        ]
        row = 3
        for k, v in info:
            ws.cell(row=row, column=1, value=k).font = label_font
            c = ws.cell(row=row, column=2, value=v)
            c.font = body_font
            c.alignment = Alignment(horizontal="left", vertical="center")
            row += 1

        row += 1
        headers = ["分组", "指标", "状态", "数值", "数据行数"]
        for ci, h in enumerate(headers, start=1):
            c = ws.cell(row=row, column=ci, value=h)
            c.font = head_font
            c.fill = head_fill
            c.border = border
            c.alignment = Alignment(horizontal="center", vertical="center")
        head_row = row
        row += 1
        for m in metrics:
            vals = [
                cls.GROUP_LABELS.get(m.get("groupCode") or "", m.get("groupCode") or "其他"),
                m.get("name") or m.get("code"),
                "已出数" if not m.get("refused") else "待补充字段",
                cls._metric_value_text(m),
                m.get("rowCount") if not m.get("refused") else "—",
            ]
            for ci, v in enumerate(vals, start=1):
                c = ws.cell(row=row, column=ci, value=v)
                c.font = body_font
                c.border = border
                if ci in (4, 5):
                    c.alignment = Alignment(horizontal="right", vertical="center")
            row += 1

        widths = [12, 22, 12, 44, 10]
        for ci, w in enumerate(widths, start=1):
            ws.column_dimensions[get_column_letter(ci)].width = w
        ws.freeze_panes = f"A{head_row + 1}"

        # ---------- 明细 Sheet：data 为行对象数组的指标 ----------
        detail_count = 0
        for m in metrics:
            if m.get("refused") or detail_count >= 30:
                break
            d = m.get("data")
            if not isinstance(d, list) or not d or not isinstance(d[0], dict):
                continue
            detail_count += 1
            name = str(m.get("name") or m.get("code") or f"指标{detail_count}")
            # Sheet 名非法字符处理 + 31 字符上限
            safe = re.sub(r"[\\/:*?\\[\\]]", " ", name).strip()[:28] or f"明细{detail_count}"
            sheet = wb.create_sheet(f"{safe}_{detail_count}")
            sheet.sheet_view.showGridLines = False

            keys: list = []
            for r in d:
                for k in r.keys():
                    if k not in keys:
                        keys.append(k)
            for ci, k in enumerate(keys, start=1):
                c = sheet.cell(row=1, column=ci, value=k)
                c.font = head_font
                c.fill = head_fill
                c.border = border
                c.alignment = Alignment(horizontal="center", vertical="center")
            for ri, r in enumerate(d, start=2):
                for ci, k in enumerate(keys, start=1):
                    c = sheet.cell(row=ri, column=ci, value=r.get(k))
                    c.font = body_font
                    c.border = border
            for ci in range(1, len(keys) + 1):
                sheet.column_dimensions[get_column_letter(ci)].width = 16
            sheet.freeze_panes = "A2"
            sheet.cell(row=len(d) + 3, column=1,
                       value=f"指标：{name} ｜ 口径以系统预置为准 ｜ 共 {len(d)} 行").font = label_font

        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    def _match_metric(self, q: str) -> Optional[BiMetric]:
        """按关键词匹配预置指标（降级 NL2SQL）。

        匹配规则：指标名称包含关键词，或关键词包含指标名称。
        取第一个匹配（按 sort_no 排序）。
        """
        q_lower = q.lower()
        rows = (
            self.db.query(BiMetric)
            .filter(BiMetric.enabled == True)  # noqa: E712
            .order_by(BiMetric.group_code, BiMetric.sort_no)
            .all()
        )
        # 两轮匹配：先按指标名精确/包含匹配，再退到口语别名。
        # 一轮混着做会被宽泛别名抢占：salary_avg 的别名「薪资」会先命中
        # 「薪资 P50」，导致 P50/P75 永远问不出来、跑的是 avg。
        for m in rows:
            if m.name.lower() in q_lower or q_lower in m.name.lower():
                return m

        for m in rows:
            for alias in self._metric_aliases(m.code):
                if alias in q_lower:
                    return m
        return None
    def _metric_aliases(self, code: str) -> list[str]:
        alias_map = {
            "headcount_active": ["在职", "在职人数", "当前人数"],
            "headcount_begin": ["期初", "期初人数"],
            "headcount_end": ["期末", "期末人数"],
            "headcount_net": ["净增", "净增长"],
            "join_count": ["入职", "新入职"],
            "leave_count": ["离职", "离职人数"],
            "turnover_rate": ["流失率", "流失"],
            "edu_dist": ["学历", "学历分布"],
            "age_dist": ["年龄", "年龄分布"],
            "tenure_dist": ["司龄", "工龄"],
            "salary_avg": ["平均薪资", "薪资"],
            "recruit_days": ["招聘周期"],
            "position_open": ["在招岗位", "招聘岗位"],
            "offer_accept_rate": ["到岗率", "入职率"],
        }
        return alias_map.get(code, [])

    @staticmethod
    def _period_bounds() -> tuple[str, str]:
        """统计期间：默认当前自然月。

        返回 (月初, 月末) 的 ISO 日期串。M4.2 口径：按自然月快照；
        暂不支持自定义期间（需求基线未要求，避免口径分歧）。
        """
        today = date.today()
        start = today.replace(day=1)
        next_month = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
        end = next_month - timedelta(days=1)
        return start.isoformat(), end.isoformat()

    def _build_sql(self, metric: BiMetric, ctx: PermContext) -> tuple[str, dict, bool]:
        """根据指标编码生成安全查询 SQL + 参数。

        返回：(final_sql, params, is_group_by)
        不直接执行 seed.sql 中的 sql_template（因大量引用不存在列），
        而是按 code 分发到安全构造函数。sql_template 仅作口径文档。
        """
        code = metric.code
        dept_condition, params = self._dept_condition(ctx)
        p_start, p_end = self._period_bounds()
        params["p_start"] = p_start
        params["p_end"] = p_end

        # 在职判定：未删除，且（无离职日期 或 离职日期在今天之后）
        ON_DUTY = "(leave_date IS NULL OR leave_date > CURDATE())"

        if code == "headcount_active":
            sql = f"SELECT count(*) AS value FROM talent_profile WHERE status='active' {dept_condition}"
            return sql, params, False

        if code == "headcount_begin":
            # 期初在职：期间首日前已入职，且首日时尚未离职
            sql = (
                f"SELECT count(*) AS value FROM talent_profile "
                f"WHERE hire_date < :p_start "
                f"AND (leave_date IS NULL OR leave_date >= :p_start) "
                f"AND deleted_at IS NULL {dept_condition}"
            )
            return sql, params, False

        if code == "headcount_end":
            # 期末在职：期间末日前已入职，且末日时尚未离职
            sql = (
                f"SELECT count(*) AS value FROM talent_profile "
                f"WHERE hire_date <= :p_end "
                f"AND (leave_date IS NULL OR leave_date > :p_end) "
                f"AND deleted_at IS NULL {dept_condition}"
            )
            return sql, params, False

        if code == "headcount_net":
            # 净增 = 期末 - 期初
            sql = (
                f"SELECT "
                f"(SELECT count(*) FROM talent_profile WHERE hire_date <= :p_end "
                f" AND (leave_date IS NULL OR leave_date > :p_end) AND deleted_at IS NULL {dept_condition}) "
                f"- "
                f"(SELECT count(*) FROM talent_profile WHERE hire_date < :p_start "
                f" AND (leave_date IS NULL OR leave_date >= :p_start) AND deleted_at IS NULL {dept_condition}) "
                f"AS value"
            )
            return sql, params, False

        if code == "headcount_quota":
            raise AppException(status_code=400, detail="指标口径待落地（依赖编制数据）", code="40001")

        if code == "join_count":
            sql = (
                f"SELECT count(*) AS value FROM talent_profile "
                f"WHERE hire_date BETWEEN :p_start AND :p_end "
                f"AND deleted_at IS NULL {dept_condition}"
            )
            return sql, params, False

        if code == "leave_count":
            sql = (
                f"SELECT count(*) AS value FROM talent_profile "
                f"WHERE leave_date BETWEEN :p_start AND :p_end "
                f"AND deleted_at IS NULL {dept_condition}"
            )
            return sql, params, False

        if code == "turnover_rate":
            # 流失率 = 期间离职 ÷ 期初在职（M4.2 口径，不含实习）
            sql = (
                f"SELECT round("
                f"(SELECT count(*) FROM talent_profile WHERE leave_date BETWEEN :p_start AND :p_end "
                f" AND deleted_at IS NULL {dept_condition}) "
                f"/ NULLIF((SELECT count(*) FROM talent_profile WHERE hire_date < :p_start "
                f" AND (leave_date IS NULL OR leave_date >= :p_start) AND deleted_at IS NULL {dept_condition}), 0)"
                f", 4) AS value"
            )
            return sql, params, False

        if code == "leave_ratio":
            # 主动/被动离职比需要「离职类型」字段，talent_profile 无此列，不硬造
            raise AppException(status_code=400, detail="指标口径待落地（依赖离职类型字段）", code="40001")

        if code == "edu_dist":
            sql = (f"SELECT highest_edu AS dim, count(*) AS value FROM talent_profile "
                   f"WHERE highest_edu IS NOT NULL {dept_condition} "
                   f"GROUP BY highest_edu")
            return sql, params, True

        if code == "age_dist":
            # birth_month 为 char(7) 'YYYY-MM'，补 -01 转日期再算周岁
            sql = (
                f"SELECT CASE "
                f"WHEN TIMESTAMPDIFF(YEAR, STR_TO_DATE(CONCAT(birth_month,'-01'),'%Y-%m-%d'), CURDATE()) < 25 THEN '25岁以下' "
                f"WHEN TIMESTAMPDIFF(YEAR, STR_TO_DATE(CONCAT(birth_month,'-01'),'%Y-%m-%d'), CURDATE()) < 30 THEN '25-30岁' "
                f"WHEN TIMESTAMPDIFF(YEAR, STR_TO_DATE(CONCAT(birth_month,'-01'),'%Y-%m-%d'), CURDATE()) < 35 THEN '30-35岁' "
                f"WHEN TIMESTAMPDIFF(YEAR, STR_TO_DATE(CONCAT(birth_month,'-01'),'%Y-%m-%d'), CURDATE()) < 40 THEN '35-40岁' "
                f"ELSE '40岁以上' END AS dim, count(*) AS value "
                f"FROM talent_profile WHERE birth_month IS NOT NULL AND birth_month <> '' "
                f"AND deleted_at IS NULL {dept_condition} "
                f"GROUP BY dim ORDER BY dim"
            )
            return sql, params, True

        if code == "tenure_dist":
            # 司龄 = 入职至今月数分档
            sql = (
                f"SELECT CASE "
                f"WHEN TIMESTAMPDIFF(MONTH, hire_date, CURDATE()) < 12 THEN '1年以内' "
                f"WHEN TIMESTAMPDIFF(MONTH, hire_date, CURDATE()) < 36 THEN '1-3年' "
                f"WHEN TIMESTAMPDIFF(MONTH, hire_date, CURDATE()) < 60 THEN '3-5年' "
                f"ELSE '5年以上' END AS dim, count(*) AS value "
                f"FROM talent_profile WHERE hire_date IS NOT NULL AND deleted_at IS NULL {dept_condition} "
                f"GROUP BY dim ORDER BY dim"
            )
            return sql, params, True

        if code == "salary_avg":
            # 薪酬类：仅管理层，current_salary 字段按 L3 脱敏（聚合不返回明文）
            sql = (f"SELECT round(avg(current_salary), 2) AS value FROM talent_profile "
                   f"WHERE current_salary IS NOT NULL {dept_condition}")
            return sql, params, False

        if code == "salary_p50":
            # MySQL 无 percentile_cont / PERCENTILE_CONT（那是 PG/Oracle 窗口函数）。
            # 用「按行号取中位数」等价实现：第 ceil(n/2) 个值。
            sql = (
                f"SELECT round(avg(current_salary), 2) AS value FROM ("
                f"  SELECT current_salary, "
                f"         ROW_NUMBER() OVER (ORDER BY current_salary) AS rn, "
                f"         COUNT(*) OVER () AS cnt "
                f"  FROM talent_profile WHERE current_salary IS NOT NULL {dept_condition}"
                f") t WHERE t.rn IN (FLOOR((t.cnt + 1) / 2), CEIL((t.cnt + 1) / 2))"
            )
            return sql, params, False

        if code == "salary_p75":
            # 75 分位：取第 ceil(n*0.75) 个值（最近秩法，与第 75 百分位定义一致）
            sql = (
                f"SELECT round(avg(current_salary), 2) AS value FROM ("
                f"  SELECT current_salary, "
                f"         ROW_NUMBER() OVER (ORDER BY current_salary) AS rn, "
                f"         COUNT(*) OVER () AS cnt "
                f"  FROM talent_profile WHERE current_salary IS NOT NULL {dept_condition}"
                f") t WHERE t.rn = CEIL(t.cnt * 0.75)"
            )
            return sql, params, False

        if code == "recruit_days":
            # 需要 offer 接受日期，talent_profile 无此列
            raise AppException(status_code=400, detail="指标口径待落地（缺 offer 接受日期）", code="40001")

        if code == "position_open":
            sql = (f"SELECT count(*) AS value FROM position_model WHERE status='published' {dept_condition}")
            return sql, params, False

        if code == "offer_accept_rate":
            raise AppException(status_code=400, detail="指标口径待落地（依赖 offer 数据）", code="40001")

        raise AppException(status_code=400, detail=f"未知指标 {code}", code="40001")

    def _dept_condition(self, ctx: PermContext) -> tuple[str, dict]:
        """构建部门权限条件（M4.3 行级权限）。

        返回：(condition_sql, params)
        - 管理层：空条件（全公司）
        - 业务负责人/HR 专员：WHERE dept_id = :dept_id
        """
        params = {}
        if ctx.is_admin or ctx.is_hr_lead:
            return "", params
        if ctx.dept_id is not None:
            params["dept_id"] = ctx.dept_id
            return "AND dept_id = :dept_id ", params
        # 无部门且非管理层：无数据
        params["dept_id"] = -1
        return "AND dept_id = :dept_id ", params

    def _scope_desc(self, ctx: PermContext) -> str:
        """权限范围描述，写入日志。"""
        if ctx.is_admin or ctx.is_hr_lead:
            return "all"
        if ctx.dept_id is not None:
            return f"dept:{ctx.dept_id}"
        return "none"

    def _apply_sample_privacy(self, rows) -> list:
        """聚合隐私校验：分组人数 <3 时标记"样本量不足"。

        rows 是 SQLAlchemy mappings 列表，每行包含 dim 和 value。
        若 value < 3，将 value 替换为 None 并附标记。
        """
        out = []
        for r in rows:
            d = dict(r)
            val = d.get("value")
            if val is not None and int(val) < 3:
                d["value"] = None
                d["_privacy"] = "样本量不足"
            out.append(d)
        return out

    def _write_log(self, ctx: PermContext, question: str, metric_code: Optional[str],
                   generated_sql: Optional[str] = None, final_sql: Optional[str] = None,
                   injected_scope: Optional[dict] = None, row_count: Optional[int] = None,
                   refused: bool = False, refuse_code: Optional[str] = None,
                   latency_ms: Optional[int] = None) -> None:
        """写入 bi_query_log 日志（一条硬要求：SQL 与权限条件一并记录）。"""
        self.db.add(BiQueryLog(
            user_id=ctx.user_id,
            question=question,
            metric_codes=metric_code,
            generated_sql=generated_sql or "",
            final_sql=final_sql or "",
            injected_scope=_json_dumps(injected_scope) if injected_scope else None,
            row_count=row_count,
            refused=refused,
            refuse_code=refuse_code,
            latency_ms=latency_ms,
        ))
        self.db.commit()
