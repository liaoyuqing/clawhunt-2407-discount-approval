# 折扣三档权限判定与审批路由服务

会员空间平台的销售报价审批后端：把「让利多少、报价是否低于底价」换算成**档位**与**审批链**，并保证档位配置本身不允许越界。全部业务数据为虚构演示数据。

## 能力范围

| 能力 | 入口 |
| --- | --- |
| 判定单笔报价的审批档位与审批链 | `POST /api/sales/approval-routes` |
| 读取某会所的三档让利上限 | `GET /api/sales/discount-tiers?site_id=...` |
| 会所负责人调整三档上限 | `PUT /api/sales/discount-tiers` |
| 存活检查 | `GET /healthz` |

业务规则（档位边界、低于底价上升、提交人自审跳过、请假代理）见 [docs/tier-rules.md](docs/tier-rules.md)。

## 运行环境

- Python 3.11 及以上（开发与验收使用 3.11.9）
- 默认数据库为 SQLite（文件随进程创建），无需外部服务；生产可换 PostgreSQL 16，连接串从 `DATABASE_URL` 读取
- 依赖见 `requirements.txt`：FastAPI、SQLAlchemy 2、Alembic、Pydantic 2、pytest、httpx

## 安装

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
```

## 建库（迁移）

```bash
# SQLite（默认，落到 ./sales_discount.db）
alembic upgrade head

# PostgreSQL 16
# 先设置 DATABASE_URL=postgresql+psycopg://user:password@host:5432/dbname
alembic upgrade head
```

迁移文件：`migrations/versions/0001_sales_discount_tiers.py`（建表 + 唯一约束 + 4 个 CHECK 约束）。

## 启动服务

```bash
uvicorn app.main:app --port 8000
# 交互式接口文档: /docs
```

身份由网关注入的 `X-Actor-Id` 请求头承载；仓库内 `app/demo_iam.py` 提供 6 个虚构账号用于本地联调。

## 测试

```bash
python -m pytest            # 全套用例，SQLite 临时库
python scripts/ac_probe.py  # 逐条打印四条 AC 的实测值
```

在真实 PostgreSQL 16 上复核（会新建并删除一个临时库）：

```bash
# 设置 PG16_ADMIN_URL=postgresql://user:password@host:5432/dbname
python scripts/pg16_run.py
```

已归档的实测输出：`docs/checks/pytest.log`、`docs/checks/pytest-pg16.log`、`docs/checks/ac-probe.log`、`docs/checks/ac-evidence.log`。

## 目录结构

```text
app/
  domain.py      档位判定与审批链路由（纯函数，无 IO）
  iam.py         身份与上下级关系端口（内存实现便于测试）
  service.py     用例编排：读配置、判定、写配置
  repository.py  档位配置的持久化读写
  api.py         HTTP 层与错误码映射
  models.py      sales_discount_tiers 表模型
migrations/      Alembic 迁移
docs/            档位规则说明与实测证据
tests/           pytest 用例（AC1-AC4、请假代理、迁移、PG16 对照）
scripts/         实测脚本（AC 探针、PG16 复核）
```

## 数据与隐私

仓库内所有人员、会所、报价均为虚构样例（`u-rep-01`、`site-hz-01` 等），不含任何真实客户名称、真实个人信息或生产凭据。
