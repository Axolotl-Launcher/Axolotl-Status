# 前端交接说明

> 对象：前端设计 / 实现团队
> 后端状态：功能已按设计文档落地，108 个测试通过，OpenAPI 契约随代码生成
> 视觉方向：**直接参考 incident.io 的产品界面**，不另起设计语言
> 契约唯一来源：[`docs/api/openapi.yaml`](api/openapi.yaml)（87 个端点，随仓库提交）

---

## 1. 一句话说清楚

后端已提供完整的监测、状态页、事故、账号与通知 API；前端负责两件事：

1. **内部 SPA**：登录、状态条、探测、episode、事故、状态页编辑、维护窗口、管理区
2. **公开状态页渲染**：读取 `/api/public/v1/pages/<slug>` 的 JSON 快照并展示

后端不提供任何业务 HTML（Django Admin 仅作应急入口）。视觉与布局照 incident.io 做，品牌名用 Axolotl Status，不复制对方 logo 与素材。

---

## 2. 本地启动

后端需要三个进程（缺 worker 就没有探测数据，缺 housekeeping 就没有 rollup 与快照）：

```bash
cd backend
python3.13 -m venv .venv
. .venv/bin/activate             # Windows: .venv\Scriptsctivate
pip install -r requirements-dev.txt
cp .env.example .env             # 本机默认连 127.0.0.1:5432，库/用户 axolotl
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver        # API :8000
python manage.py probe_worker     # 探测执行 + push 看门狗 + 测试运行
python manage.py housekeeping     # rollup + 清理 + 快照 + 通知派发 + RDAP
```

前端开发建议用 Vite 代理把 `/api` 与 `/api/public` 都转到 `http://127.0.0.1:8000`，做成同源，Cookie 与 CSRF 零配置。若要独立域名，后端已支持 `CORS_ALLOWED_ORIGINS` + `CORS_ALLOW_CREDENTIALS`，前端请求需 `credentials: "include"`。

本机 PostgreSQL 位于 `E:\PSQL-Temp`（`127.0.0.1:5432`，用户/密码/库名均为 `axolotl`），未启动时用：

```bash
E:/PSQL-Temp/pgsql/bin/pg_ctl.exe -D "E:/PSQL-Temp/data" -l "E:/PSQL-Temp/postgres.log" \
  -o "-p 5432 -c listen_addresses=127.0.0.1" -w start > pgctl.out 2>&1
```

---

## 3. 契约与协作流程

| 项 | 说明 |
|---|---|
| 契约文件 | `docs/api/openapi.yaml`（OpenAPI 3.1） |
| 在线 Schema | `/api/schema/`（需登录）、`/api/docs/`（Swagger UI，需登录） |
| 重新生成 | `cd backend && .venv/bin/python manage.py spectacular --file ../docs/api/openapi.yaml --validate` |
| Mock | 用 schema 生成 TS 类型；`prism mock` 或 `msw` 均可 |
| 变更规则 | 只增字段视为兼容；删字段 / 改语义 / 改必填必须评审，走 `/api/v2` 或 ≥ 2 周双写 |

**所有路径都没有尾斜杠**（`/api/v1/probes`，不是 `/api/v1/probes/`）。

---

## 4. 认证与权限

### 4.1 登录流程（Session + CSRF）

```
1. GET  /api/v1/auth/csrf          → {csrf_token}，同时 Set-Cookie: csrftoken
2. POST /api/v1/auth/login         → {user...}，Set-Cookie: sessionid
        请求头必须带 X-CSRFToken: <csrf_token>
        登录成功会轮换 CSRF token，前端需重新读取 csrftoken Cookie
3. GET  /api/v1/auth/me            → {id, username, email, is_active, role, permissions}
4. 所有 POST / PATCH / PUT / DELETE 都要带 X-CSRFToken
5. POST /api/v1/auth/logout        → 204
```

- 401 → 跳登录并重试一次；403 且 `error.code = "csrf_failed"` → 重新取 CSRF 后重试。
- 登录限流 10 次/分钟。

### 4.2 API Token（脚本 / CLI）

`Authorization: Token <key>`。创建时明文只返回一次：
`POST /api/v1/auth/tokens` → `{id, name, scopes, ..., "key": "..."}`。写操作需要 `write` scope，且用户角色仍要满足权限。

### 4.3 角色

| 角色 | 典型能力 |
|---|---|
| `admin` | 全部，含 Python 脚本、保留期、清理、用户、通知渠道 |
| `editor` | 探测/维护窗口增删改、密钥、episode 确认与升级、事故与状态页编辑 |
| `viewer` | 只读 |

`/auth/me` 返回 `permissions`（如 `probe:write`、`script:write`、`retention:write`）。前端按它隐藏入口，但后端仍会逐端点校验。

---

## 5. HTTP 通用约定

| 项 | 约定 |
|---|---|
| Base | `/api/v1`（登录后）、`/api/public/v1`（匿名）、`/api/push/<token>`（上报） |
| 时间 | ISO 8601 UTC，带 `Z` 或 `+00:00`；展示时按页面 `timezone` 转换 |
| 列表分页 | `?page=1&page_size=20` → `{results, page, page_size, total}`（`page_size` 上限 200） |
| 心跳分页 | keyset 游标：`?cursor=<opaque>&limit=100` → `{results, next_cursor, has_more}`；不要自行构造 cursor |
| 错误体 | `{"error":{"code","message","details","request_id"}}` |
| 请求追踪 | 每个响应带 `X-Request-Id`，错误体里同值 |
| 限流 | 登录 10/min、公开订阅 10/min、push 20/s；429 带 `Retry-After` |

错误码：`validation_error`、`invalid_state`（409）、`not_authenticated`、`permission_denied`、`csrf_failed`、`not_found`、`conflict`、`throttled`、`internal_error`、`snapshot_unavailable`（503，公开页专用）。

关键业务码：

- `409 invalid_state`：例如确认已关闭的 episode
- `409 conflict`：重复订阅、清理已在运行
- `422 unprocessable`：语义错误（如阈值不合法）

---

## 6. 状态语义（前端硬性要求）

| 语义 | 来源 | 展示规则 |
|---|---|---|
| `up` / `down` / `pending` / `maintenance` | 探测状态 | `pending` 显示"确认中"，**不得显示为正常** |
| `unconfirmed` | 组件存在未确认 episode | 仅内部可见，用琥珀色描边/问号，**与已确认事故的红色区分** |
| `unknown` | 盲区 / 节点失联 / 无数据 | 显示"未知"，灰色虚线，**绝不显示为 operational** |
| `flapping` | episode 抖动标记 | 显示"抖动"徽标，不触发告警 |
| `stale` + `generated_at` | 公开页快照过期 | 显示"数据更新于 …"，不得隐藏 |
| `overall_status` | 组件最差值 | `unknown` 排位高于 operational，低于真实故障 |
| 可用率 | `{value, display}` | **直接用 `display`**（如 `99.987%`），不要自行四舍五入 |
| 空数据 | `value: null` | 显示 `—`，不要显示 0% 或 100% |

| `external` | 探测是第三方依赖 | 故障时探测显示故障并带“外部”标记；**不影响**组件状态、`overall_status` 与组件可用率；episode 不计入“未确认”，不能升级或关联事故（API 返回 409 `invalid_state`）；公开页 `external_dependencies[]` 中显示为“非我方故障” |

探测状态颜色建议：UP 绿、PENDING 琥珀、DOWN 红、MAINTENANCE 蓝灰。
组件状态：operational 绿、degraded 琥珀、partial 橙、major 红、under_maintenance 蓝、unknown 灰、unconfirmed 琥珀描边。

---

## 7. 页面 ↔ 接口映射

### 7.1 登录页

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/v1/auth/csrf` | 获取 CSRF |
| POST | `/api/v1/auth/login` | `{username, password}` |
| GET | `/api/v1/auth/me` | 当前用户、角色、permissions |
| POST | `/api/v1/auth/password` | 修改密码 |
| GET/POST/DELETE | `/api/v1/auth/tokens[/{id}]` | 个人 Token 管理 |

### 7.2 应用框架 / 全局状态条

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/v1/status-bar` | 20s 轮询；见下方示例 |
| GET | `/api/v1/health` | DB + worker 健康，60s |

```json
{
  "generated_at": "2026-12-05T09:15:35Z",
  "stale": false,
  "failing_probes": 3,
  "pending_probes": 1,
  "unconfirmed_episodes": 2,
  "open_incidents": 1,
  "flapping_episodes": 1,
  "blind_probes": 0,
  "maintenance_probes": 4,
  "node": { "status": "healthy", "last_seen_at": "...", "running_count": 6,
            "queue_depth": 0, "python_running": 1, "skipped_total": 12, "clock_skew_ms": 3 },
  "top_failures": [
    { "probe_id": 42, "name": "订单 API", "status": "down", "error_class": "http_status",
      "since": "...", "episode_id": 1087, "unconfirmed": true, "flapping": false }
  ]
}
```

`node.status = "down"` 时全局横幅必须提示"探测节点不可用，状态可能不是最新"。

### 7.3 探测列表

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/v1/probes` | 过滤：`status`、`type`、`tag`、`q`、`paused`、`include_archived`、`ordering` |
| POST | `/api/v1/probes` | 创建（editor） |
| GET/PATCH/DELETE | `/api/v1/probes/{id}` | DELETE = **归档**，不是物理删除 |
| POST | `/api/v1/probes/{id}/pause` / `resume` | |
| POST | `/api/v1/probes/bulk` | `{action: pause\|resume\|archive, ids: []}` |
| GET | `/api/v1/tags` | 标签（只读角色也可读） |

探测列表项要点：`status`（字符串）、`status_code`（0/1/2/3）、`availability`（24h，含 `display`）、`open_episode`（含 `unconfirmed`、`flapping`）、`domain_expiry_days`、`runtime.skipped_runs_total`。

### 7.4 探测详情

| Tab | 接口 |
|---|---|
| 心跳流 | `GET /api/v1/probes/{id}/heartbeats?cursor=&status=&important=&from=&to=` |
| 可用率 | `GET /api/v1/probes/{id}/availability?window=24h\|7d\|30d\|90d\|1y` |
| 延迟曲线 | `GET /api/v1/probes/{id}/latency?granularity=minute\|hour\|day&from=&to=` |
| Episodes | `GET /api/v1/episodes?probe_id={id}` |
| 证书/域名 | `GET /api/v1/probes/{id}/certificates` |
| 产物 | `GET /api/v1/probes/{id}/artifacts`；下载 `GET /api/v1/artifacts/{id}/download`（二进制，需鉴权） |
| 密钥 | `GET /api/v1/probes/{id}/secrets`；写入 `PUT .../secrets/{key}` body `{value}`；`DELETE` 删除 |
| 脚本（仅 admin） | `GET/POST /api/v1/probes/{id}/script-versions`；详情；`GET .../script-versions/diff?from=&to=`；`POST .../{version}/rollback` |
| 测试运行 | `POST /api/v1/probes/{id}/test-run` → 202 `{request_id}`；`GET .../test-run/{request_id}` 轮询 |
| 手动探测 | `POST /api/v1/probes/{id}/manual-status` `{status: up\|down\|pending, note}` |
| Push token | 创建 push 探测时响应里 `push_token` 明文只出现一次；`POST .../push-token/rotate` 重新生成 |

可用率响应：

```json
{
  "window": "24h",
  "episode_duration": { "value": 0.99871, "display": "99.871%", "window_seconds": 86400,
                        "down_seconds": 111, "blind_seconds": 0 },
  "heartbeat_count": { "value": 0.999, "display": "99.900%", "up": 1438, "down": 1, "pending": 0, "maintenance": 0 }
}
```

延迟响应 `buckets: [{bucket, min, avg, max, p95, total}]`。

### 7.5 Episode 收件箱

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/v1/episodes` | 过滤 `state`、`probe_id`、`unconfirmed=true`、`flapping`、`from/to` |
| POST | `/api/v1/episodes/{id}/confirm` | 人工确认 |
| POST | `/api/v1/episodes/{id}/escalate` | `{incident_id}` 或 `{title, severity, summary, component_ids, component_status}` |

Episode 字段要点：`started_at`（首次失败）、`state_changed_at`（转为 DOWN）、`ended_at`、`unconfirmed`、`human_confirmed_at/by`、`flapping`、`duration_seconds`。

### 7.6 事故

| 方法 | 路径 |
|---|---|
| GET/POST | `/api/v1/incidents` |
| GET/PATCH | `/api/v1/incidents/{id}` |
| GET/POST | `/api/v1/incidents/{id}/updates` |
| PUT | `/api/v1/incidents/{id}/components` body `{components:[{component_id,status}]}` |
| POST/DELETE | `/api/v1/incidents/{id}/episodes` |
| GET/POST/DELETE | `/api/v1/incidents/{id}/roles[/{role_id}]` |
| GET/POST/PATCH/DELETE | `/api/v1/incidents/{id}/tasks[/{task_id}]` |
| POST | `/api/v1/incidents/{id}/publish` / `resolve` |
| PATCH | `/api/v1/incidents/{id}/postmortem` |

事故只有 `publish` 后（`is_public=true`）才影响公开页；`resolve` 后组件状态释放。`updates` 写入时传 `notify_subscribers` 会向该事故组件的订阅者发邮件。

### 7.7 维护窗口

| 方法 | 路径 |
|---|---|
| GET/POST | `/api/v1/maintenances` |
| GET/PATCH/DELETE | `/api/v1/maintenances/{id}` |
| GET | `/api/v1/maintenances/active` |

表单字段：`strategy`（manual/single/cron/recurring-interval/recurring-weekday/recurring-day-of-month）、`timezone`、`duration_seconds`、`start_at/end_at`、`cron_expr`、`interval_days`、`weekdays`（0=周一）、`day_of_month`、`auto_end_after_successes`、`probes[]`。

### 7.8 状态页编辑

| 方法 | 路径 |
|---|---|
| GET/POST | `/api/v1/status-pages` |
| GET/PATCH/DELETE | `/api/v1/status-pages/{id}` |
| GET/PUT | `/api/v1/status-pages/{id}/acl` `{user_ids}` |
| GET | `/api/v1/status-pages/{id}/subscribers` |
| POST | `/api/v1/status-pages/{id}/subscribers/add` `{email}` |
| DELETE | `/api/v1/status-pages/{id}/subscribers/{subscriber_id}` |
| GET | `/api/v1/status-pages/{id}/snapshot`（内部预览） |
| GET/POST | `/api/v1/components`（列表过滤 `?page={page_id}`） |
| GET/PATCH/DELETE | `/api/v1/components/{id}` |
| PUT | `/api/v1/components/{id}/probes` `{probe_ids}` |
| POST/DELETE | `/api/v1/components/{id}/status` / `clear-status` |
| GET | `/api/v1/components/{id}/history` |
| GET | `/api/v1/components/{id}/uptime?days=90` |

组件 `status` 是派生只读字段；`manual_override/manual_status/manual_status_until` 可写。

### 7.9 公开状态页

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/public/v1/pages/{slug}` | 匿名；文件快照优先 |
| POST | `/api/public/v1/pages/{slug}/subscribers` | `{email}` → 204，双重确认邮件 |
| GET | `/api/public/v1/subscriptions/confirm/{token}` | 确认订阅 |
| GET | `/api/public/v1/subscriptions/unsubscribe/{token}` | 退订 |

公开页要点：

- `stale=true` 时必须展示 `generated_at`
- 文件不存在且 DB 无快照 → `503 {"error":{"code":"snapshot_unavailable"}}`，展示"状态页暂不可用"，**不得展示"一切正常"**
- 未确认异常默认不展示，但组件带 `pending_anomaly=true`，可用于中性文案
- `incidents` 只含已发布且未解决或 14 天内解决的
- `maintenances` 为相关探测的近期维护
- `external_dependencies[]`：`{kind, id, name, status, not_our_fault, since, components}`。`kind=component` 是只由第三方探测组成的组件（它不再出现在 `components[]` 里，避免重复）；`kind=probe` 是混合组件里的单个第三方探测。`components` 只列出它可能影响的**其他**组件。`kind=component` 且组件开启了可用率时，条目带 `show_uptime/uptime_90d/daily_bars`，按它自己的第三方探测计算（我方组件的可用率始终只统计我方探测）。第三方探测 DOWN 时直接为 `major_outage`，不受 `show_unconfirmed` 遮罩；组件上的 `external_issue=true` 表示其关联的第三方依赖故障
- 可用率只统计探测创建之后的时间；创建之前的日子 `value: null`

### 7.10 管理区（admin）

| 方法 | 路径 |
|---|---|
| GET/PATCH | `/api/v1/admin/settings` |
| POST | `/api/v1/admin/cleanup/run`；GET `/api/v1/admin/cleanup/logs` |
| GET | `/api/v1/admin/worker` |
| GET/POST/PATCH | `/api/v1/admin/users[/{id}]` |
| GET | `/api/v1/admin/audit-logs` |
| CRUD | `/api/v1/admin/notification-channels` |
| GET/POST/DELETE | `/api/v1/admin/notification-channels/{id}/probes[/subscribe]` |
| GET | `/api/v1/admin/outbox` |
| CRUD | `/api/v1/auto-escalation-rules` |

---

## 8. 视觉规范：直接照 incident.io

参考 incident.io 的产品界面（官网/文档中的产品截图），**不复制 logo、插画与品牌素材**，只复用布局与组件语言：

### 8.1 布局

- 左侧固定侧边栏 **240px**：工作区名 + 导航（总览 / 探测 / Episodes / 事故 / 状态页 / 维护 / 设置），底部用户菜单
- 顶部栏 **64px**：页面标题、全局搜索、右侧主操作按钮（如"创建探测"、"声明事故"）
- 内容区最大宽度约 **1200px**，左右 24–32px 留白；表格与卡片铺满
- 事故详情采用 **2/3 主内容 + 1/3 侧栏**：主列时间线，侧栏放严重级别、状态、负责人、关联组件、任务

### 8.2 视觉 token（近似值，落地时以真实截图微调）

| 项 | 建议 |
|---|---|
| 字体 | Inter / `-apple-system`, 14px 正文，13px 表格，12px 大写标签 |
| 背景 | 画布 `#F8F9FB`，卡片 `#FFFFFF` |
| 边框 | `#E6E8EC`，1px |
| 文字 | 主 `#101828`，次 `#667085`，弱 `#98A2B3` |
| 主色 | 靛蓝/紫 `#5B5BD6`（按钮、选中态、链接） |
| 成功/警告/危险 | `#16A34A` / `#D97706` / `#DC2626` |
| 信息/维护 | `#2563EB` |
| 圆角 | 卡片 10px，按钮 8px，徽标 999px |
| 阴影 | `0 1px 2px rgba(16,24,40,.06)`，弹层可加深 |
| 动效 | 150–200ms ease-out；只做淡入/位移，不做装饰性动画 |

### 8.3 组件清单（建议）

`AppShell`、`StatusPill`、`SeverityBadge`、`ProbeStatusDot`、`AvailabilityText`（直接渲染 display）、`StatCard`、`DataTable`（粘性表头、44px 行高、hover 浅灰）、`HeartbeatRow`、`LatencyChart`、`UptimeBars`、`Timeline`（竖线 + 状态色圆点）、`IncidentSidebar`、`ComponentStatusRow`、`StaleBanner`、`UnknownState`、`EmptyState`、`ConfirmDialog`、`SecretInput`（只写）、`CopyOnceField`（push token / API token）、`JsonDiff`（脚本版本）、`CursorPager`。

### 8.4 页面草图

```
┌────────────┬──────────────────────────────────────────────┐
│ Axolotl    │ 总览                      [创建探测] [声明事故] │
│ 总览        │ ┌ 状态条：3 失败 · 1 待确认 · 1 事故 ───────┐ │
│ 探测        │ │ 节点 healthy · 更新于 09:15:35            │ │
│ Episodes   │ └──────────────────────────────────────────┘ │
│ 事故        │ ┌ 指标卡 ┐┌ 指标卡 ┐┌ 指标卡 ┐┌ 指标卡 ┐      │
│ 状态页      │ │24h 可用││失败探测││进行事故││未确认  │      │
│ 维护        │ └────────┘└────────┘└────────┘└────────┘      │
│ 设置        │ 最近失败 ───────────────────────────────────  │
│            │ ● 订单 API   DOWN  HTTP 503  2 分钟前  未确认   │
│            │ ● 支付 API   PENDING 确认中  30 秒前           │
└────────────┴──────────────────────────────────────────────┘
```

```
探测详情 / 订单 API
[UP/DOWN Pill] [可用率 99.871%] [延迟 p95 240ms] [暂停] [编辑]
─────────────────────────────────────────────────────────────
[心跳流] [延迟] [可用率] [Episodes] [证书] [产物] [脚本]
时间轴表格：时间 | 状态 | 延迟 | HTTP | 错误类 | 摘要
筛选：全部 / 仅失败 / 重要
```

```
事故详情
┌──────────────────────────────────┬──────────────────────────┐
│ 订单服务部分不可用   [已发布]      │ 严重级别  High            │
│ 时间线                            │ 状态      monitoring      │
│ ● investigating 09:13  "排查中"   │ 负责人    @alice          │
│ │                                 │ 关联组件  订单服务         │
│ ● identified   09:20  "上游超时"  │ 关联 Episodes 2           │
│ │                                 │ 任务      3 项            │
│ [写更新…] [阶段选择] [通知订阅者]  │ [发布] [结案]             │
└──────────────────────────────────┴──────────────────────────┘
```

---

## 9. 轮询建议

| 数据 | 间隔 | 端点 |
|---|---|---|
| 状态条 | 20s | `/status-bar` |
| 探测列表 | 30s | `/probes` |
| 心跳流 | 10s（cursor 增量） | `/probes/{id}/heartbeats` |
| 延迟曲线 | 60s | `/latency` |
| Episodes | 30s | `/episodes` |
| 事故详情 | 15s | `/incidents/{id}` |
| 公开页 | 60s | `/api/public/v1/pages/{slug}` |
| 健康检查 | 60s | `/health` |

页面不可见时暂停轮询（`document.visibilitychange`）。没有 WebSocket/SSE。

---

## 10. 表单要点（没有动态 schema 端点，按此实现）

| 类型 | 必填 options | 常用可选 |
|---|---|---|
| `http` / `keyword` / `json_query` | `url`（keyword 另需 `keyword`；json_query 需 `json_path`） | `method`、`headers`、`body`、`accepted_statuscodes`、`max_redirects`、`ignore_tls`、`auth_method`、`save_response`、`response_max_length` |
| `port` | `hostname`、`port` | `expected_banner` |
| `ping` | `hostname` | `ping_count`（3）、`packet_size`（56）、`ping_per_request_timeout`（2） |
| `dns` | `hostname` | `dns_resolve_type`（A）、`dns_resolver`、`expected_value` |
| `tls` | `hostname` | `port`（443）、`min_cert_expiry_days`、`ignore_tls` |
| `postgres`/`mysql`/`redis` | `hostname`、`port` | `database`、`username`、`query`；密码走 secrets 的 `db_password` |
| `python` | 先创建脚本版本 | `timeout_seconds`、`cpu_limit`、`memory_limit_mb` |
| `manual` | 无 | 用 `manual-status` 设置状态 |
| `group` | 无 | 子探测通过 `parent` 指向该 group |
| `push` | 无 | 创建后展示一次 `push_token` |

通用字段：`interval`（默认 60，≥1）、`timeout`（≤ interval，默认 interval×0.8）、`max_retries`、`retry_interval`、`confirmation_k/t`、`recovery_m/t`、`flap_window_seconds`、`flap_threshold`、`dedupe_window_seconds`、`upside_down`、`assertions[]`、`tag_ids[]`、`parent`。

断言结构：`{source, operator, expected, severity}`，`severity` 为 `fatal`（影响状态）或 `observe`（仅记录）。`options` 中禁止出现 `password/secret/token`，凭据必须走 secrets。

---

## 11. 空态 / 错误态 / 边界

- 新部署没有数据：所有列表空态；公开页在 housekeeping 首次生成快照前返回 503，属正常
- 探测 `unknown`、组件 `unknown`、公开页 `stale`、`snapshot_unavailable` 全部要有独立视觉
- 探测归档后默认不在列表；提供 `include_archived=true` 的"已归档"筛选
- 秘密只写不读；列表只显示 key 与 `rotated_at`
- push token / API token 只在创建或轮换响应中出现一次，用"仅显示一次"组件
- 二进制产物下载需要鉴权：用 `fetch` + `blob`，不要直接 `<a href>`（除非已确认同源 Cookie 生效）
- 脚本 diff 用等宽字体并保留行号

---

## 12. 验收清单

- [ ] 登录 → CSRF 轮换 → 所有写请求带 `X-CSRFToken`
- [ ] 401 跳登录；403 区分权限与 `csrf_failed`
- [ ] `unknown` / `unconfirmed` / `pending` / `flapping` / `stale` 五种语义视觉独立
- [ ] 可用率一律使用后端 `display`
- [ ] 心跳流用游标，不使用页码
- [ ] 状态条与节点失联横幅
- [ ] 公开页在快照缺失时显示 503 状态，不显示"正常"
- [ ] 页面隐藏时暂停轮询
- [ ] 表格、表单在 1280px 宽度下无横向溢出
- [ ] push token / API token 只显示一次并支持复制
- [ ] 事故发布/结案后公开页与组件状态联动正确（轮询可见）

---

## 13. 已知限制（避免前端按错误预期设计）

- 没有 WebSocket/SSE，只有轮询
- 没有动态表单 schema 端点，探测表单按第 10 节静态实现
- 公开页订阅是整页级；组件级订阅未实现
- 自定义域名、订阅者分组、事故指标图表、富文本 postmortem 未实现
- 事故列表暂无服务端筛选参数
- 乐观锁未做：并发编辑以最后写入为准
- 通知渠道目前只有邮件与 Webhook；outbox 仅供管理排查
- Django Admin 只作应急，不进入产品导航

---

## 14. 参考

- 契约：[`docs/api/openapi.yaml`](api/openapi.yaml)
- 产品与设计决策：由后端维护者提供
- 视觉参考：incident.io 的产品界面（布局、密度、配色、组件形态）
