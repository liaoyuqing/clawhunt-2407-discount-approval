"""数据库引擎与会话装配；URL 一律由调用方（环境变量）注入。"""

from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

_engine: Engine | None = None
_session_factory: sessionmaker[Session] = sessionmaker(autoflush=False, expire_on_commit=False)


def configure_engine(url: str) -> Engine:
    """按 URL 重建全局引擎；SQLite 需要关闭同线程检查以适配 ASGI 测试客户端。"""
    global _engine
    if _engine is not None:
        _engine.dispose()
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    _engine = create_engine(url, future=True, pool_pre_ping=True, connect_args=connect_args)
    _session_factory.configure(bind=_engine)
    return _engine


def current_engine() -> Engine:
    if _engine is None:
        raise RuntimeError("数据库引擎尚未配置：先调用 configure_engine(url)")
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    return _session_factory


def get_session() -> Iterator[Session]:
    session = _session_factory()
    try:
        yield session
    finally:
        session.close()
