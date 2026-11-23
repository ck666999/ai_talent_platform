"""
数据库会话 - SQLAlchemy 同步引擎
连接 MySQL 8.0

注意：echo 不跟 APP_DEBUG 走。开发时把 SQL 全打出来会把日志淹没（单次登录 7 条 SQL），
需要看 SQL 时用环境变量 SQL_ECHO=true 单独打开。
"""
import os

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base
from app.core.config import settings

engine = create_engine(
    settings.DATABASE_URL,
    pool_pre_ping=True,
    pool_recycle=3600,
    pool_size=10,
    max_overflow=20,
    echo=os.getenv("SQL_ECHO", "").lower() == "true",
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
