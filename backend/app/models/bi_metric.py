"""
BI 指标定义 - 对应 schema.sql bi_metric

预置 18 个指标（M4.7），口径与 SQL 模板由 seed.sql 铺底，运行期只读不写。
sql_template 中的 :xxx 为命名参数，服务层在执行前替换为实际值。
"""
from sqlalchemy import Column, BigInteger, String, Text, Integer, Boolean, DateTime, func
from app.db.base import Base


class BiMetric(Base):
    __tablename__ = "bi_metric"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    code = Column(String(64), nullable=False, unique=True, comment="指标编码，如 headcount_active")
    name = Column(String(128), nullable=False, comment="指标名称")
    group_code = Column(String(32), nullable=False, comment="scale|flow|structure|salary|recruit")
    caliber = Column(Text, nullable=False, comment="口径说明（必填，用于前端展示与校验）")
    sql_template = Column(Text, nullable=False, comment="SQL 模板，含 :xxx 命名参数")
    visible_scope = Column(String(64), nullable=False, default="mgmt",
                           comment="mgmt|hr_lead|biz_lead|all")
    enabled = Column(Boolean, nullable=False, default=True)
    sort_no = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)
