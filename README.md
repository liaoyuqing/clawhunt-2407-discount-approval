# 折扣三档权限判定与审批路由服务

会员空间平台的销售报价审批后端：把「让利多少、报价是否低于底价」换算成**档位**与**审批链**，并保证档位配置本身不允许越界。全部业务数据为虚构演示数据。

## 能力范围

| 能力 | 入口 |
| --- | --- |
| 换取会话 token（演示登录） | `POST /api/session` |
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

迁移文件：`migrations/versions/0001_sales_discount_tiers.py`（建表 + 唯一约束 + 4 个 CHECK 约束）、
`migrations/versions/0002_sdt_version.py`（新增乐观锁列 `version`，存量行回填 1）。

## 启动服务

```bash
uvicorn app.main:app --port 8000
# 交互式接口文档: /docs
```

## 会话与身份

身份**只**来自服务端签发的会话 token，客户端无法自报身份：

```bash
BASE=http://<服务地址>:8000   # 本地默认端口 8000，按部署环境替换

# 1) 用虚构账号换取 token（演示实现，见 app/session.py 文件头；生产接统一登录 / S2-IAM）
curl -s -X POST "$BASE/api/session" -H "Content-Type: application/json" -d '{"user_id":"u-sm-01"}'

# 2) 后续请求带 X-Session-Token
curl -s "$BASE/api/sales/discount-tiers?site_id=site-hz-01" -H "X-Session-Token: <token>"
```

- 缺失 token → 401 `ACTOR_REQUIRED`；伪造/失效 token → 401 `ACTOR_UNKNOWN`；
- `X-Actor-Id` 不再作为身份来源，只在它与已认证会话身份不一致时返回 403 `ACTOR_MISMATCH`；
- `app/demo_iam.py` 提供 6 个虚构账号（顾问/主管/会所负责人各 2 个）用于本地联调。

## 审批人请假与代理

审批人请假时按「有代理人用代理人，无代理人上升一级」处理，逻辑集中在 `app/domain.py` 的 `resolve_approver()`：

| 情形 | 结果 | route_reasons 示例 |
| --- | --- | --- |
| 在岗 | 该审批人本人 | `第1级审批人：招商主管（主管甲）` |
| 请假 + 已设代理人 | 代理人（`acting_for` 指向原审批人） | `招商主管（主管甲）请假，由代理人（顾问乙）代审` |
| 请假 + 无代理人 | 上升一级 | `招商主管（主管甲）请假，无代理人，上升一级` |
| 请假 + 代理人也请假 | 继续上升一级 | `招商主管（主管甲）请假，代理人也请假，上升一级` |

请假与代理字段在 `app/iam.py` 的 `IamUser`（`on_leave`、`proxy_user_id`），接入真实 IAM 时由身份模块提供。用例见 `tests/test_leave_proxy.py`。

## 配置并发（乐观锁）

`PUT /api/sales/discount-tiers` 接受可选字段 `expected_version`：

- 新建行时传 `0`（或省略），响应 `version=1`；
- 更新时传当前 `version`，成功后 `version+1`；
- 版本不匹配 → 409 `TIER_CONFIG_STALE`，不会覆盖别人的写入。

## 测试

```bash
python -m pytest               # 全套用例，SQLite 临时库，离线
python scripts/ac_probe.py     # 逐条打印四条 AC、会话与并发的实测值
python scripts/verify_all.py   # 一条命令复现全部证据：pytest -> ac_probe -> 关键文件 sha256
```

三个脚本都不访问网络、不依赖外部服务：数据库是临时 SQLite 文件，身份是内存 IAM。
`docs/checks/*.log` 就是这些命令的输出快照，fresh clone 跑同一条命令可复现。

在真实 PostgreSQL 16 上复核（会新建并删除一个临时库）：

```bash
# 设置 PG16_ADMIN_URL=postgresql://user:password@host:5432/dbname
python scripts/pg16_run.py
```

已归档的实测输出：`docs/checks/pytest.log`（57 passed, 5 skipped）、`docs/checks/pytest-pg16.log`（PostgreSQL 16.16，62 passed）、`docs/checks/ac-probe.log`、`docs/checks/verify_all.log`、`docs/checks/ac-evidence.log`。

## 目录结构

```text
app/
  domain.py      档位判定与审批链路由（纯函数，无 IO）
  session.py     会话层：签发与校验随机不透明 token（演示实现）
  iam.py         身份与上下级关系端口（内存实现便于测试）
  service.py     用例编排：读配置、判定、写配置
  repository.py  档位配置的持久化读写
  api.py         HTTP 层与错误码映射
  models.py      sales_discount_tiers 表模型
migrations/      Alembic 迁移
docs/            档位规则说明与实测证据
tests/           pytest 用例（AC1-AC4、会话、并发、请假代理、迁移、PG16 对照）
scripts/         实测脚本（AC 探针、一条命令复现、PG16 复核）
```

## 数据与隐私

仓库内所有人员、会所、报价均为虚构样例（`u-rep-01`、`site-hz-01` 等），不含任何真实客户名称、真实个人信息或生产凭据。
