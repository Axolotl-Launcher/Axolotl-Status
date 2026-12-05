# Linux 生产部署（systemd + OpenResty + PostgreSQL 18）

> 目标环境：`/www/server/Axolotl-Status`，OpenResty 1.31，PostgreSQL 18，systemd
> 本文假设域名为 `status.axlmc.org`，前端为同源部署（API 走 `/api`）
> 相关模板：`deploy/systemd/`、`deploy/nginx-status.axlmc.org.conf`、`deploy/axolotl-status.env.example`

## 0. 拓扑

```
浏览器
  │ 443
  ▼
OpenResty
  ├── /                    → 前端静态文件 frontend/dist（或 SSR 3001）
  ├── /api/public/v1/pages → /var/lib/axolotl-status/snapshots/<slug>.json（文件缺失时回源 API）
  ├── /api/                → gunicorn 127.0.0.1:8000
  └── /admin/              → gunicorn（Django 应急后台）
                                 │
systemd                          ├── axolotl-web         (gunicorn)
                                 ├── axolotl-worker      (probe_worker)
                                 ├── axolotl-housekeeping(rollup/清理/快照/通知)
                                 └── PostgreSQL 18 (127.0.0.1:5432)
```

三个进程缺一不可：`web` 提供 API；`worker` 执行探测与 push 看门狗；`housekeeping` 生成 rollup、公开页快照、清理与通知派发。

## 1. 前置检查

```bash
# DNS：status.axlmc.org 已解析到本机
dig +short status.axlmc.org

# 端口：80/443 对外，8000/3001 仅本机
ss -lntp | grep -E ':80|:443|:8000|:3001'

# PostgreSQL 服务名（可能是 postgresql / postgresql-18）
systemctl list-units --type=service | grep -i postgres

# OpenResty 运行用户（后面快照目录要给读权限）
ps -eo user,comm | grep -i nginx | head

# sites-enabled 是否被主配置 include（现有配置已生效即可确认）
nginx -t
```

如果服务器启用了防火墙：

```bash
# firewalld
firewall-cmd --permanent --add-service=http --add-service=https && firewall-cmd --reload
# 或 ufw
ufw allow 'Nginx Full'
```

## 2. 系统用户、目录与代码

```bash
sudo useradd --system --create-home --home-dir /var/lib/axolotl-status \
     --shell /usr/sbin/nologin axolotl

sudo install -d -o axolotl-status -g axolotl-status -m 755 /var/lib/axolotl-status
sudo install -d -o axolotl-status -g axolotl-status -m 755 /var/lib/axolotl-status/snapshots

# 代码已在目标目录时跳过 clone
sudo mkdir -p /www/server
sudo git clone <REPO_URL> /www/server/Axolotl-Status
sudo chown -R axolotl-status:axolotl-status /www/server/Axolotl-Status
```

后续 `git pull`、`pip install`、`manage.py` 都以 `axolotl-status` 身份执行：

```bash
sudo -u axolotl-status git -C /www/server/Axolotl-Status pull --ff-only
```

## 3. 安装 Python 3.13 与 venv（不使用 uv）

服务器已自带 Python 3.13.5，直接用它创建 venv：

```bash
python3.13 --version    # 实际路径可能是 /usr/bin/python3.13

cd /www/server/Axolotl-Status/backend
sudo -u axolotl-status python3.13 -m venv .venv
sudo -u axolotl-status .venv/bin/python -m pip install --upgrade pip
sudo -u axolotl-status .venv/bin/pip install -r requirements.txt
```

要点：

- `requirements.txt` 是锁定的生产依赖；开发环境使用 `requirements-dev.txt`（多出 pytest / ruff）。
- 若提示 `ensurepip is not available`，先安装 `python3.13-venv`（Debian/Ubuntu）再重试。
- 若 `python3.13` 不在 PATH，使用实际路径（如 `/usr/bin/python3.13`）。
- 项目支持 Python 3.12–3.13；生产以 3.13 为准。
- 不使用 uv；systemd 直接调用 `backend/.venv/bin/python` 与 `backend/.venv/bin/gunicorn`。

## 4. PostgreSQL 18

```bash
sudo -u postgres psql -c "select version();"

# 生成十六进制密码，避免转义问题
DB_PASS=$(openssl rand -hex 24)
echo "DB_PASS=$DB_PASS"   # 记录到密码管理器

sudo -u postgres psql -v ON_ERROR_STOP=1 <<SQL
CREATE ROLE "axolotl-status" LOGIN PASSWORD '$DB_PASS';
CREATE DATABASE "axolotl-status" OWNER "axolotl-status" ENCODING 'UTF8' TEMPLATE template0;
SQL
```

确认 TCP 认证（多数安装默认已是 `scram-sha-256`）：

```bash
sudo -u postgres psql -tAc "show hba_file;"
sudo grep -E '^(host|local)' "$(sudo -u postgres psql -tAc 'show hba_file;')" | head
```

`pg_hba.conf` 中应有类似：

```
host    "axolotl-status"    "axolotl-status"    127.0.0.1/32    scram-sha-256
```

修改后 `sudo systemctl reload postgresql`（服务名以实际为准），并验证：

```bash
PGPASSWORD="$DB_PASS" psql -h 127.0.0.1 -U axolotl-status -d axolotl-status -c 'select 1;'
```

可选调优（小内存机器不必照搬）：

```bash
sudo -u postgres psql -c "ALTER SYSTEM SET shared_buffers='256MB';"
sudo -u postgres psql -c "ALTER SYSTEM SET work_mem='16MB';"
sudo systemctl restart postgresql
```

## 5. 生成密钥与仓库根目录 .env

```bash
DJANGO_KEY=$(openssl rand -base64 64 | tr -d '\n')
FERNET_KEY=$(sudo -u axolotl-status /www/server/Axolotl-Status/backend/.venv/bin/python -c \
  'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')

sudo install -m 600 -o axolotl-status -g axolotl-status /dev/null /www/server/Axolotl-Status/.env
sudo -u axolotl-status tee /www/server/Axolotl-Status/.env >/dev/null <<EOF
DJANGO_SETTINGS_MODULE=config.settings.prod
DJANGO_SECRET_KEY=$DJANGO_KEY
DJANGO_ALLOWED_HOSTS=status.axlmc.org
CSRF_TRUSTED_ORIGINS=https://status.axlmc.org

DATABASE_URL=postgres://axolotl-status:$DB_PASS@127.0.0.1:5432/axolotl-status

AXOLOTL_SECRET_KEY=$FERNET_KEY
AXOLOTL_DATA_DIR=/var/lib/axolotl-status

PUBLIC_BASE_URL=https://status.axlmc.org
DEFAULT_FROM_EMAIL=status@axlmc.org

PROBE_MAX_CONCURRENCY=20
PROBE_MAX_CONCURRENCY_PYTHON=4
PROBE_QUEUE_WAIT_SECONDS=30
LOG_LEVEL=INFO

# 可选 SMTP；不填则 Django 走 localhost:25（需要本机 MTA）
EMAIL_HOST=
EMAIL_PORT=587
EMAIL_HOST_USER=
EMAIL_HOST_PASSWORD=
EMAIL_USE_TLS=true
EMAIL_USE_SSL=false
EOF
```

要点：

- `DJANGO_SECRET_KEY` ≥ 50 字符；`AXOLOTL_SECRET_KEY` 必须是合法 Fernet key 且与前者不同，丢失后探测密钥无法解密。
- 文件权限 `600 axolotl-status:axolotl-status`：systemd 以 root 读取，服务用户可读，其他用户不可读。
- `.env` 在 `.gitignore` 中；`git pull` 不会覆盖未跟踪文件，但 **不要对该目录执行 `git clean -fdx`**，并单独备份该文件。
- 生产配置会拒绝启动：缺 `DJANGO_ALLOWED_HOSTS`、`CSRF_TRUSTED_ORIGINS`、`AXOLOTL_SECRET_KEY` 时直接报错。

## 6. 迁移与静态文件

```bash
sudo -u axolotl-status bash -c '
  set -a; . /www/server/Axolotl-Status/.env; set +a
  cd /www/server/Axolotl-Status/backend
  .venv/bin/python manage.py migrate
  .venv/bin/python manage.py collectstatic --noinput
'
```

迁移会自动创建未来 7 天的每日心跳分区。首次部署日志里应看到 `Created heartbeat partitions: ...`。

`manage.py` 启动时会自动读取仓库根目录的 `/www/server/Axolotl-Status/.env`（其次是 `backend/.env`），所以在 `backend/` 目录下直接执行 `.venv/bin/python manage.py <命令>` 也能拿到正确配置。已经存在的环境变量优先，不会被文件覆盖；上面的 `set -a` 写法同样有效。仍建议以 `axolotl-status` 身份执行，避免生成 root 所有的文件。

## 7. 创建超级管理员

交互式：

```bash
sudo -u axolotl-status bash -c '
  set -a; . /www/server/Axolotl-Status/.env; set +a
  cd /www/server/Axolotl-Status/backend
  .venv/bin/python manage.py createsuperuser
'
```

或非交互：

```bash
sudo -u axolotl-status bash -c '
  set -a; . /www/server/Axolotl-Status/.env; set +a
  cd /www/server/Axolotl-Status/backend
  DJANGO_SUPERUSER_PASSWORD="<强密码>" \
  .venv/bin/python manage.py createsuperuser --noinput \
    --username admin --email admin@axlmc.org
'
```

超级用户会自动获得 `admin` 角色。普通用户可在管理区创建，或先用 `/admin/` 应急入口。

## 8. systemd

```bash
sudo cp /www/server/Axolotl-Status/deploy/systemd/axolotl-web.service \
        /www/server/Axolotl-Status/deploy/systemd/axolotl-worker.service \
        /www/server/Axolotl-Status/deploy/systemd/axolotl-housekeeping.service \
        /www/server/Axolotl-Status/deploy/systemd/axolotl-status.target \
        /etc/systemd/system/

sudo systemctl daemon-reload
sudo systemctl enable --now axolotl-status.target

sudo systemctl status axolotl-web axolotl-worker axolotl-housekeeping --no-pager
sudo journalctl -u axolotl-web -n 50 --no-pager
```

单元说明：

| 单元 | 作用 | 监听/写入 |
|---|---|---|
| `axolotl-web` | gunicorn + Django API | `127.0.0.1:8000` |
| `axolotl-worker` | 主动探测、push 看门狗、测试运行 | 写 `/var/lib/axolotl-status`、数据库 |
| `axolotl-housekeeping` | rollup、清理、快照、通知、RDAP | 写 `/var/lib/axolotl-status`、数据库 |

加固项：`ProtectSystem=strict`、`ReadWritePaths=/var/lib/axolotl-status`、`NoNewPrivileges`、独立用户 `axolotl-status`。

### ping 权限

Linux 上 IP 探测调用系统 `ping`。先验证：

```bash
sudo -u axolotl-status ping -c 1 127.0.0.1
```

若提示权限不足：

```bash
sudo setcap cap_net_raw+ep "$(command -v ping)"
```

仍不可用时，IP 探测会以 `error_class=config` 失败（UI 可见），不影响 HTTP/DNS/TCP 探测。

## 9. 前端部署

前端与后端同源，API base 使用 `/api`（`/api/v1/...`）。如果构建时写死了 `localhost:8000`，需要用 `VITE_API_BASE=/api` 或等价配置重新构建。

### 9.1 静态 SPA（当前前端：React + Vite）

前端源码就在仓库的 `frontend/`，`dist/` 与 `node_modules/` 被 git 忽略，因此需要在服务器上构建。

要求 Node.js **22 LTS**（Vite 8 要求 Node ≥ 20.19 或 ≥ 22.12）。安装方式按发行版选择，例如：

```bash
# Debian/Ubuntu
curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -
sudo apt-get install -y nodejs

# RHEL/CentOS 系
curl -fsSL https://rpm.nodesource.com/setup_22.x | sudo -E bash -
sudo dnf install -y nodejs
```

构建（首次部署与每次更新都执行）。当前服务器的 Node/npm 在 root 的 nvm 下
（`/root/.nvm`），`axolotl-status` 用户无法访问，因此用 root 构建后把产物属主改为服务用户：

```bash
cd /www/server/Axolotl-Status/frontend
npm ci
VITE_DEFAULT_STATUS_SLUG=public npm run build
sudo chown -R axolotl-status:axolotl-status node_modules dist
sudo chmod -R a+rX dist
```

如果你用 NodeSource 把 Node 安装到了系统级（`/usr/bin/npm`），也可以继续用
`sudo -u axolotl-status` 构建，二者等价。

- 产物在 `/www/server/Axolotl-Status/frontend/dist`，nginx `root` 已指向该目录。
- `npm ci` 使用 `package-lock.json`，不要用 `npm install`。
- 前端默认公开页 slug 是 `public`（构建变量 `VITE_DEFAULT_STATUS_SLUG`）。如果要用别的 slug，在构建前设置：
  `VITE_DEFAULT_STATUS_SLUG=my-status npm run build`。
  或者直接在后台创建一个 slug 为 `public` 的公开状态页。
- API base 默认是相对路径 `/api`（`VITE_API_BASE` 不设置），与后端同源，Cookie/CSRF 无需额外配置。
- 静态 SPA **不需要 systemd 单元**：nginx 直接读取 `dist`。只有 SSR 前端才需要下面的单元。
- 确保 nginx 用户可读：`sudo chmod -R a+rX /www/server/Axolotl-Status/frontend/dist`。

### 9.2 SSR / Node 服务

```bash
# 安装 Node 20+ 后，在 frontend 目录构建，例如 Nuxt：
cd /www/server/Axolotl-Status/frontend
npm ci && npm run build && sudo chown -R axolotl-status:axolotl-status .output node_modules

sudo cp /www/server/Axolotl-Status/deploy/systemd/axolotl-frontend.service.example \
        /etc/systemd/system/axolotl-frontend.service
# 编辑 ExecStart 指向真实产物，例如 .output/server/index.mjs

sudo systemctl daemon-reload
sudo systemctl enable --now axolotl-frontend
```

然后在 nginx 配置中取消 `axolotl_frontend` upstream 与 SSR `location /` 的注释，删除静态 SPA 的 `location /`。

## 10. Nginx + 证书

### 10.1 复用现有证书

```bash
sudo openssl x509 -in /etc/letsencrypt/live/axlmc.org/fullchain.pem -noout -text \
  | grep -A1 'Subject Alternative Name'
```

如果含 `*.axlmc.org` 或 `status.axlmc.org`，把配置里的证书路径改成 `axlmc.org` 即可。

### 10.2 申请新证书（webroot）

先放一个仅 HTTP 的临时配置，保证 ACME 可访问：

```bash
sudo tee /www/server/openresty/nginx/conf/sites-enabled/status.axlmc.org.conf <<'EOF'
server {
    listen 80;
    server_name status.axlmc.org;
    location ^~ /.well-known/acme-challenge/ {
        root /www/server/openresty/nginx/html;
    }
    location / {
        return 301 https://$host$request_uri;
    }
}
EOF

sudo nginx -t && sudo nginx -s reload

sudo certbot certonly --webroot -w /www/server/openresty/nginx/html \
  -d status.axlmc.org --email admin@axlmc.org --agree-tos --non-interactive
```

### 10.3 安装正式配置

```bash
sudo cp /www/server/Axolotl-Status/deploy/nginx-status.axlmc.org.conf \
        /www/server/openresty/nginx/conf/sites-enabled/status.axlmc.org.conf

sudo nginx -t && sudo nginx -s reload
# 若 OpenResty 由 systemd 管理：sudo systemctl reload openresty
```

确认 nginx 用户能读快照目录：

```bash
sudo chmod 755 /var/lib/axolotl-status /var/lib/axolotl-status/snapshots
ps -eo user,comm | grep -i nginx | head -1
```

注意：

- `/admin/` 已代理给 Django；如果前端路由也使用 `/admin`，二者冲突，需改名其一。
- 公开状态页由 nginx 直接读 `snapshots/<slug>.json`，文件缺失时回源 API（DB 快照，标记 stale）。
- 证书续期后重载 nginx：`/etc/letsencrypt/renewal-hooks/deploy/reload-nginx.sh` 写入 `nginx -s reload`。

## 11. 验证

```bash
sudo systemctl status axolotl-web axolotl-worker axolotl-housekeeping --no-pager

curl -s https://status.axlmc.org/api/v1/auth/csrf
curl -I https://status.axlmc.org/
```

浏览器验证：

1. 登录超级管理员（`/auth/me` 返回 `role=admin`）
2. 创建 HTTP 探测，保存后点"测试运行"，应看到延迟与诊断
3. 等待 1–2 个周期，探测列表出现心跳与可用率
4. 创建状态页与组件，关联探测；等约 30 秒
5. 检查快照文件与公开页：

```bash
sudo ls -l /var/lib/axolotl-status/snapshots/
curl -s https://status.axlmc.org/api/public/v1/pages/<slug> | head -c 500
```

6. 状态条右上角应显示 `node.status=healthy`（worker 心跳 15 秒一次）。

## 12. 更新流程

```bash
sudo -u axolotl-status git -C /www/server/Axolotl-Status pull --ff-only
sudo -u axolotl-status bash -c '
  cd /www/server/Axolotl-Status/backend
  .venv/bin/pip install -r requirements.txt
  set -a; . /www/server/Axolotl-Status/.env; set +a
  .venv/bin/python manage.py migrate
  .venv/bin/python manage.py collectstatic --noinput
'

cd /www/server/Axolotl-Status/frontend
npm ci
VITE_DEFAULT_STATUS_SLUG=public npm run build
sudo chown -R axolotl-status:axolotl-status node_modules dist

# Unit files are copies; refresh them so changes in deploy/systemd/ take effect.
sudo cp /www/server/Axolotl-Status/deploy/systemd/axolotl-web.service \
        /www/server/Axolotl-Status/deploy/systemd/axolotl-worker.service \
        /www/server/Axolotl-Status/deploy/systemd/axolotl-housekeeping.service \
        /www/server/Axolotl-Status/deploy/systemd/axolotl-status.target \
        /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl restart axolotl-web axolotl-worker axolotl-housekeeping
sudo systemctl status axolotl-status.target --no-pager
```

前端更新：替换 `frontend/dist`（静态）或重新构建并 `systemctl restart axolotl-frontend`（SSR）。

回滚：代码 `git checkout <tag>` 后重跑同步与迁移；数据库迁移是向前的，回滚需恢复备份。

## 13. 备份

```bash
sudo install -d -m 700 -o axolotl-status -g axolotl-status /var/backups/axolotl-status

# 每天 03:30 全量备份（root cron）
sudo tee /etc/cron.d/axolotl-backup >/dev/null <<'EOF'
30 3 * * * postgres pg_dump -Fc axolotl-status > /var/backups/axolotl-status/axolotl-status-$(date +\%F).dump
EOF
```

同时备份 `/var/lib/axolotl-status/artifacts` 与 `/var/lib/axolotl-status/snapshots`（`restic` 或主机快照），以及 `/www/server/Axolotl-Status/.env` 中的密钥（离线保管）。

## 14. 故障排查

| 现象 | 检查 |
|---|---|
| 502 Bad Gateway | `systemctl status axolotl-web`；`journalctl -u axolotl-web`；gunicorn 是否监听 8000；venv 路径 |
| 静态资源 404 | `collectstatic` 是否执行；nginx `/static/` alias 路径；前端是否占用了 `/static` |
| 403 CSRF | `CSRF_TRUSTED_ORIGINS` 是否正确；nginx 是否传 `X-Forwarded-Proto https`；Cookie 是否 Secure |
| 登录后立刻掉线 | 域名与 ALLOWED_HOSTS/CSRF 域名不一致；中间代理改写 Host |
| 公开页 503 | `housekeeping` 未运行或尚未生成快照；查看 `journalctl -u axolotl-housekeeping` |
| 公开页 stale | 快照生成失败；`/api/v1/admin/cleanup/logs` 与 housekeeping 日志 |
| 没有探测数据 | `probe_worker` 未运行；状态条 node 为 down；`journalctl -u axolotl-worker` |
| ping 全部 config 失败 | `sudo -u axolotl-status ping -c 1 127.0.0.1`；`setcap cap_net_raw+ep $(command -v ping)` |
| 数据库认证失败 | `pg_hba.conf`、密码、`DATABASE_URL` 编码（密码用 hex） |
| 报 `password authentication failed for user "axolotl"` | 没有读到 `.env`，退回了开发默认值：确认 `/www/server/Axolotl-Status/.env` 存在且当前用户可读；早于 `.env` 自动加载的版本需先 `set -a; . .env; set +a` |
| Python 探测安装依赖失败 | 服务器出网、pip 源、`ScriptVersion.install_error`、worker 日志 |
| 迁移报错 | 备份后重试；确认数据库用户是 owner |
| 探测因配置错误留下了错误的故障记录 | 修正配置后执行 `sudo -u axolotl-status backend/.venv/bin/python backend/manage.py reset_probe <探测ID>` 预览，再加 `--yes` 执行：清空该探测的心跳、汇总与 episode，监测从此刻重新开始，此前时间显示为无数据 |
| 权限拒绝写 `/var/lib/axolotl-status` | `chown -R axolotl-status:axolotl-status /var/lib/axolotl-status` |
| 证书申请失败 | 80 端口 ACME location、DNS、防火墙；`certbot` 日志 |

## 15. 安全清单

- [ ] `/www/server/Axolotl-Status/.env` 权限 600，未入库
- [ ] `DJANGO_SECRET_KEY` 与 `AXOLOTL_SECRET_KEY` 不同，已离线备份
- [ ] 仅 80/443 对外，8000/3001 绑定 127.0.0.1
- [ ] 正式证书 + HSTS；HTTP 全量跳转 HTTPS
- [ ] `/admin/` 仅内部可达或加 IP 白名单（可选）
- [ ] PostgreSQL 仅监听 127.0.0.1，`pg_hba` 使用 scram
- [ ] 备份可恢复演练：`pg_restore` 到临时库验证
- [ ] 前端构建产物不包含源码映射或测试配置
- [ ] 定期检查 `journalctl -u axolotl-worker` 与 `/api/v1/admin/worker`
