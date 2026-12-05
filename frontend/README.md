# Axolotl Status — Frontend

内部 SPA 与公开状态页，消费 `/api/v1` 与 `/api/public/v1`。契约见
[`docs/api/openapi.yaml`](../docs/api/openapi.yaml)，交接说明见
[`docs/frontend-handoff.md`](../docs/frontend-handoff.md)。

## 技术栈

- React 19 + TypeScript + Vite
- React Router（`createBrowserRouter`）
- TanStack Query：请求缓存与轮询。页面隐藏时轮询自动暂停，回到页面时立即刷新
- lucide-react 图标；样式使用纯 CSS + 设计 token（`src/styles/tokens.css`）

## 本地开发

先按根目录 README 启动后端三个进程（`runserver`、`probe_worker`、`housekeeping`）。

```bash
cd frontend
npm install
npm run dev          # http://localhost:5173，/api 代理到 http://127.0.0.1:8000
```

后端不在默认地址时：`AXOLOTL_API=http://host:port npm run dev`。

开发服务器与 API 同源，Session Cookie 和 CSRF 不需要额外配置。如果前端部署在独立域名，
构建时设置 `VITE_API_BASE=https://api.example.com`，后端需要配置
`CORS_ALLOWED_ORIGINS`、`CORS_ALLOW_CREDENTIALS` 和 `CSRF_TRUSTED_ORIGINS`。

## 常用命令

```bash
npm run build        # 类型检查 + 生产构建，输出到 dist/
npm run typecheck    # 只做类型检查
npm run lint         # oxlint
npm run gen:api      # 从 docs/api/openapi.yaml 重新生成 src/api/schema.d.ts
```

## 目录

```
src/
├── api/          client（fetch、CSRF、错误体）、types、queries（query key 与请求函数）、hooks（轮询间隔、useAction）
├── auth/         登录态与权限（/auth/me 的 permissions）
├── components/   共享组件：AppShell、StatusPill、Dialog、CopyOnceField、UptimeBars…
├── lib/          格式化与状态语义映射（status.ts 是 §6 规则的唯一实现）
├── pages/        按业务分目录的页面
└── styles/       token、基础样式、共享组件样式、各业务页面样式
```

## 路由

站点根路径是公开状态页，内部应用在 `/app` 下。旧的内部地址（如 `/probes/2`）会自动跳转到 `/app/probes/2`。

| 路径 | 说明 |
|---|---|
| `/` | 默认公开状态页（slug 由构建变量 `VITE_DEFAULT_STATUS_SLUG` 指定，默认 `public`） |
| `/status/:slug` | 任意公开状态页（匿名） |
| `/status/subscriptions/confirm/:token`、`/status/subscriptions/unsubscribe/:token` | 订阅确认与退订 |
| `/login` | 登录 |
| `/app` | 总览 |
| `/app/probes`、`/app/probes/new`、`/app/probes/:id`、`/app/probes/:id/edit` | 探测 |
| `/app/episodes` | Episode 收件箱 |
| `/app/incidents`、`/app/incidents/:id` | 事故 |
| `/app/status-pages`、`/app/status-pages/:id` | 状态页编辑 |
| `/app/maintenances` | 维护窗口 |
| `/app/settings/*` | 账号、API Token、管理区 |

## 约定

- 状态的文字、颜色和图标统一通过 `src/lib/status.ts` 获取，不在页面里自己写映射。
  `pending` 显示为“确认中”，`unknown` 使用灰色虚线，`unconfirmed` 使用琥珀色描边。
- 可用率直接显示后端返回的 `display`；`value: null` 显示 `—`。
- 列表分页的实际格式是 `{results, page, page_size, total}`。OpenAPI 生成的
  `Paginated*` 类型（`count/next`）与实现不一致，请使用 `src/api/types.ts` 里的 `Paginated<T>`。
- nginx 直接返回快照文件时 `stale` 永远是 `false`，所以公开页由前端根据
  `generated_at + stale_after_seconds` 判断是否过期。
- push token 和 API token 用 `CopyOnceField` 展示，只显示一次。
- 产物下载要带登录凭证，统一用 `downloadBlob`（fetch + blob）。
- 外部依赖（探测的 `external` 字段）：故障时探测本身显示故障，并带“外部”标记；它不影响组件状态、
  总体状态和组件可用率，不需要人工确认，也不能升级或关联为事故。公开页在“外部依赖”卡片里显示为“非我方故障”。
- 公开页的颜色只在 `src/styles/public.css` 内定义，状态类名使用 `pt-` 前缀，避免和内部应用的 `tone-*` 冲突。
  状态色分两套：图形用的基础色和文字用的 `*-text` 深色，文字对比度都不低于 4.5:1。
