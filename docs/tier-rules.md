# 档位判定与审批路由规则

本文说明 `resolve_approval_route`（`app/domain.py`）如何把一笔报价换算成审批档位与审批链，以及档位配置表 `sales_discount_tiers` 的约束。所有示例使用虚构演示身份。

## 1. 配置：每个会所一行

| 字段 | 含义 | 默认值 | 取值范围 |
| --- | --- | --- | --- |
| `rep_max_bps` | 招商顾问可自主决定的让利上限 | 500 | 0 - 5000 |
| `supervisor_max_bps` | 招商主管可批的让利上限 | 1000 | 0 - 5000 |
| `site_manager_max_bps` | 会所负责人可批的让利上限 | 1500 | 0 - 5000 |

1% 等于 100 个基点（bp），因此 500 bps 就是 5.00% 让利。配置不变式：`0 <= rep_max_bps < supervisor_max_bps < site_manager_max_bps <= 5000`，由三层同时兜底——请求校验（Pydantic）、业务校验（`TierConfig.validate`）、数据库 CHECK 约束。

未配置过的会所读取时返回默认值（响应中 `source: "default"`、`version: 0`），首次写入后落地为一行（`source: "table"`、`version: 1`），同一 (org_id, site_id) 只会有一行有效记录。

写入走乐观锁：`PUT` 可带 `expected_version`（新建行传 `0`），与库中 `version` 不一致时返回 409 `TIER_CONFIG_STALE`，匹配则写入并让 `version + 1`。这样两个会所负责人同时改同一份配置时，后到的请求不会静默覆盖先到的结果。

## 2. 身份与会话

接口不信任任何客户端自报身份头。身份唯一来源是服务端签发的会话 token：

1. `POST /api/session`（演示登录，生产接统一登录 / S2-IAM）用 `user_id` 换取 `secrets.token_urlsafe(24)` 生成的随机 token，存服务端内存表；
2. 后续请求用 `X-Session-Token` 携带 token，服务端反查得到 `user_id`；
3. 缺失 token → 401 `ACTOR_REQUIRED`；未知/伪造 token → 401 `ACTOR_UNKNOWN`；
4. `X-Actor-Id` 只作对照：与 token 身份不一致时 403 `ACTOR_MISMATCH`，因此拿着顾问 token 无法冒充会所负责人。

## 3. 判定顺序

判定按固定顺序执行，前一步命中即不再看后面的分支：

1. **硬上限门禁**：`concession_bps > site_manager_max_bps` 直接拒绝，返回 `QUOTE_DISCOUNT_EXCEEDS_MAX`。让利超过会所负责人权限时任何人都不能提交，低于底价标记也不能把它放行。
2. **低于底价上升**：`below_floor = true` 时，无论 bps 落在哪一档，一律路由到会所负责人（两段链：招商主管 → 会所负责人）。
3. **三档判定**：`bps <= rep_max_bps` 记 `rep` 档并自动通过；`<= supervisor_max_bps` 记 `supervisor` 档；`<= site_manager_max_bps` 记 `site_manager` 档。

### 边界语义（左闭右开）

| 让利 bps | 档位 | 审批链 |
| --- | --- | --- |
| 500 | rep（自动通过） | 空 |
| 501 | supervisor | 招商主管 |
| 1000 | supervisor | 招商主管 |
| 1001 | site_manager | 招商主管 → 会所负责人 |
| 1500 | site_manager | 招商主管 → 会所负责人 |
| 1501 | 拒绝：`QUOTE_DISCOUNT_EXCEEDS_MAX` | — |

即每一档的上限值本身留在本档，超出 1 个基点才进入上一档。

## 4. 审批人从哪里来

- **招商主管**：线索负责人（`lead_owner_id`）的直属主管，由身份模块 `direct_supervisor_of` 给出。
- **会所负责人**：该会所（`site_id`）的负责人，由身份模块 `site_manager_of` 给出。

审批链上每个人都带 `user_id`、`role`、`role_label`（中文角色名）与 `display_name`；`role` 取身份模块里的真实角色，因此当某人的真实角色高于所在层级时（例如线索负责人本人就是主管，其直属主管是会所负责人），链上体现的是真实角色而不是空洞的层级名。

## 5. 跳过、上升与代理

| 情形 | 处理 | `route_reasons` 示例 |
| --- | --- | --- |
| 审批人就是提交人 | 跳过该级，链上不留自己审自己 | 「提交人即招商主管（主管甲），跳过该级（不能自己审批自己）」 |
| 跳过后后面还有一级 | 顺延到下一级继续判定 | 「第1级审批人：会所负责人（会所负责人甲）」 |
| 跳过后后面没有同级去处 | 上升一级（`_escalate`） | 「上升一级至会所负责人」 |
| 审批人请假且有代理人 | 代理人代为审批，记 `acting_for` | 「招商主管（主管甲）请假，由代理人（顾问乙）代审」 |
| 审批人请假且无代理人 | 上升一级 | 「招商主管（主管甲）请假，无代理人，上升一级」+「上升一级至会所负责人」 |
| 审批人请假、代理人本人也请假 | 继续上升一级（不会来回循环） | 「招商主管（主管甲）请假，代理人也请假，上升一级」 |
| 代理人恰好是提交人 | 不能自审，按无代理上升一级 | 「招商主管（主管甲）请假，代理人是提交人，上升一级」 |
| 身份模块查不到该人 | 跳过并上升 | 「身份模块未返回招商主管，跳过该级」+「上升一级至会所负责人」 |
| 链上出现重复的人 | 只保留最先出现的一次 | 「会所负责人（会所负责人甲）已在审批链中，去重」 |

若整条链最终为空（例如会所负责人缺位且主管本人就是提交人），抛出 `NoApproverAvailable`，HTTP 返回 422，不允许静默放行。

## 6. 两个返回字段的区别

- `tier`：**让利档位**，只由 bps 与 `below_floor` 决定，回答「这笔让利按规则属于哪一档」。
- `effective_tier`：**实际最高审批层级**，跳过与请假上升之后链上最后一位的角色。

两者在没有跳过时相同。二者的差异正是 AC3 要验证的行为：主管为自己名下线索提交、让利 8% 时，`tier` 仍是 `supervisor`（让利本身落在主管档），但 `effective_tier` 是 `site_manager`，链上只有会所负责人一人。

## 7. 错误码

| HTTP | code | 触发条件 |
| --- | --- | --- |
| 401 | `ACTOR_REQUIRED` / `ACTOR_UNKNOWN` | 缺 `X-Session-Token`；或 token 伪造/失效、对应身份不存在 |
| 403 | `FORBIDDEN_ROLE` / `ACTOR_MISMATCH` | 非会所负责人改配置；`X-Actor-Id` 或 `requester_id` 与已认证会话身份不一致 |
| 409 | `TIER_CONFIG_STALE` | PUT 的 `expected_version` 与库中 `version` 不一致（并发写入） |
| 404 | `NOT_FOUND` | 目标对象不存在 |
| 422 | `TIER_CONFIG_INVALID_BOUNDS` | 三档上限不满足严格递增或超出 0-5000 |
| 422 | `REQUEST_VALIDATION_ERROR` | 字段类型或单字段范围不合法 |
| 422 | `QUOTE_DISCOUNT_EXCEEDS_MAX` | 让利超过会所负责人权限 |
| 422 | `NO_APPROVER_AVAILABLE` | 跳过与上升后审批链为空 |
| 422 | `QUOTE_CONCESSION_INVALID` | 让利 bps 不是 0-10000 的整数 |

## 8. 一个完整示例

顾问甲（`u-rep-01`）为会所 `site-hz-01` 的线索报出 8.00% 让利，未低于底价：

```json
{
  "tier": "supervisor",
  "effective_tier": "supervisor",
  "auto_approved": false,
  "approver_chain": [{"user_id": "u-sup-01", "role": "supervisor", "role_label": "招商主管", "display_name": "主管甲"}],
  "route_reasons": ["让利 8.00%，超出顾问权限 5.00%", "未超出主管权限 10.00%", "第1级审批人：招商主管（主管甲）"]
}
```

同一笔让利若 `below_floor` 为真，`tier` 变为 `site_manager`，链变为两段；若让利是 1501 bps，则直接 422 `QUOTE_DISCOUNT_EXCEEDS_MAX`。
