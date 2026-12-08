"""在临时 PostgreSQL 16 数据库上执行 Alembic 迁移并复跑全套用例。

连接串只从环境变量读取，不写入仓库、日志或截图：

    export PG16_ADMIN_URL="postgresql://<user>:<password>@<host>:<port>/<database>"
    python scripts/pg16_run.py

脚本新建一个随机命名的临时库，跑完 alembic upgrade head 与 pytest 后删除该库；
口令只用于建立连接，不会被打印。默认的 pytest 不需要本脚本，只依赖 SQLite。
"""

from __future__ import annotations

import os
import secrets
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

import psycopg

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def describe(url: str) -> str:
    # 只说明连接串来自环境变量，不把主机、库名与口令写进日志。
    return "(endpoint and credentials loaded from PG16_ADMIN_URL)"


def main() -> int:
    admin_url = os.environ.get("PG16_ADMIN_URL", "").strip()
    if not admin_url:
        print("缺少环境变量 PG16_ADMIN_URL，例如 postgresql://user:password@host:port/db")
        return 2

    parts = urlsplit(admin_url)
    if not parts.hostname or not parts.username:
        print("PG16_ADMIN_URL 必须包含用户名、口令与主机")
        return 2

    password = unquote(parts.password or "")
    admin_db = parts.path.lstrip("/") or "postgres"
    temp_db = "ch2407_" + secrets.token_hex(4)
    port = parts.port or 5432
    admin_kwargs = {
        "host": parts.hostname,
        "port": port,
        "user": parts.username,
        "password": password,
        "dbname": admin_db,
        "connect_timeout": 10,
    }

    with psycopg.connect(**admin_kwargs, autocommit=True) as connection:
        with connection.cursor() as cursor:
            cursor.execute("select version()")
            version = str(cursor.fetchone()[0])
            print("admin target:", describe(admin_url))
            print("server:", version.split(" on ")[0])
            if not version.startswith("PostgreSQL 16"):
                print("服务端不是 PostgreSQL 16，终止")
                return 1
            cursor.execute(f'create database "{temp_db}"')
            print("created database:", temp_db)

    target_url = (
        "postgresql+psycopg://"
        f"{quote(parts.username, safe='')}:{quote(password, safe='')}"
        f"@{parts.hostname}:{port}/{temp_db}"
    )
    env = dict(
        os.environ,
        DATABASE_URL=target_url,
        TEST_DATABASE_URL=target_url,
        PYTHONIOENCODING="utf-8",
        PYTHONUTF8="1",
    )

    exit_code = 0
    try:
        steps = [
            ("alembic upgrade head", ["-m", "alembic", "-c", str(PROJECT_ROOT / "alembic.ini"), "upgrade", "head"]),
            # 不在命令行再传 -q：pyproject 的 addopts 已含 -q，叠加会变成 -qq 而吞掉汇总行。
            ("pytest", ["-m", "pytest", "--no-header", "-p", "no:cacheprovider", "tests"]),
        ]
        for label, args in steps:
            print(f"$ {label}")
            # 捕获后原样回显：保证 alembic 与 pytest 的输出按顺序落进日志，
            # 不因父子进程缓冲顺序错乱而丢掉 pytest 的 "N passed" 汇总行。
            completed = subprocess.run(
                [sys.executable, *args],
                cwd=PROJECT_ROOT,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            sys.stdout.write(completed.stdout)
            sys.stderr.write(completed.stderr)
            print(f"EXIT = {completed.returncode}")
            if completed.returncode != 0:
                exit_code = completed.returncode
                break
    finally:
        with psycopg.connect(**admin_kwargs, autocommit=True) as connection:
            with connection.cursor() as cursor:
                cursor.execute(f'drop database if exists "{temp_db}" with (force)')
        print("dropped database:", temp_db)

    return exit_code


if __name__ == "__main__":
    sys.exit(main())