"""
SQLAlchemy 声明式基类
所有 ORM 模型继承此基类
"""
from sqlalchemy.orm import declarative_base

Base = declarative_base()