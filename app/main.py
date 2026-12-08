"""ASGI 入口：uvicorn app.main:app --port 8000。

数据库连接串从环境变量 DATABASE_URL 读取，未设置时回退到本地 SQLite 文件。
"""

from __future__ import annotations

from .api import create_app

app = create_app()
