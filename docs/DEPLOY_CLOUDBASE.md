# 部署指南（国际物流CRM）

本系统是 **Python 标准库 HTTP 服务 + SQLite 单文件数据库**的单进程应用。
这一个事实决定了部署方式：**必须跑一个常驻进程，并且让 `crm.db` 落在持久磁盘上**。

> ⚠️ 先说清楚走不通的路，避免重复踩坑（本机实测结论）
>
> | 方案 | 结论 |
> | --- | --- |
> | CloudBase 云托管（容器） | ❌ 2022-08-08 起云开发内置云托管**不再对新增用户开放**；调用会返回「云托管资源未开通」 |
> | CloudBase 云托管独立控制台 | ❌ 仍在内测白名单，打开提示「当前业务在内测阶段，尚未对外开放」 |
> | CloudBase 静态网站托管 | ❌ 只能放静态文件，跑不了 Python，也没有 `/api` 后端 |
> | CloudBase 云函数 | ⚠️ 无常驻文件系统，SQLite 会被反复重建，数据留不住；改造量等同于重写数据层 |
>
> 体验版（包年包月）环境里，静态托管和云函数可用，云托管不可用。

---

## 一、三个必须守住的约束

| 约束 | 原因 | 怎么保证 |
| --- | --- | --- |
| **只能单实例** | SQLite 单写，多进程/多副本会写坏库或互相看不见数据 | 部署时不要开多副本、不要用会做请求并发的负载均衡 |
| **`crm.db` 必须在持久磁盘** | 容器/临时实例的本地磁盘会随重启清空 | 数据目录用卷挂载（Docker volume、云盘），不要放在镜像层里 |
| **HTTPS 下必须 `CRM_SECURE_COOKIE=1`** | 否则登录 Cookie 带 Secure 标记后走 HTTP 回不去 | 有证书的域名才设 1；纯内网 HTTP 试运行设 0 |

## 二、环境变量

| 变量 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- |
| `CRM_SEED_DEMO` | 是 | `1` | **生产必须 `0`**：只建一个管理员，不生成演示客户 |
| `CRM_ADMIN_USERNAME` | 否 | `admin` | 首个管理员的账号名 |
| `CRM_ADMIN_PASSWORD` | **强烈建议** | 见下 | 首个管理员的初始口令 |
| `CRM_ADMIN_NAME` | 否 | `系统管理员` | 管理员显示名 |
| `CRM_DEMO_STAFF_PASSWORD` | 否 | 内置演示口令 | 仅演示库生效，业务账户共用 |
| `CRM_DATA_DIR` | 是 | `./data` | 数据目录（持久卷挂载点） |
| `CRM_DB_PATH` | 否 | `$CRM_DATA_DIR/crm.db` | 库文件完整路径 |
| `CRM_HOST` | 否 | 有 `PORT` 时为 `0.0.0.0`，否则 `127.0.0.1` | 反向代理后面必须是 `0.0.0.0` |
| `CRM_PORT` / `PORT` | 否 | `8000` | `CRM_PORT` 优先，平台注入的 `PORT` 兜底 |
| `CRM_SECURE_COOKIE` | 否 | `0` | 走 HTTPS 时设为 `1` |
| `CRM_SESSION_DAYS` | 否 | `7` | 登录有效期（天） |
| `CRM_MAX_BODY` | 否 | 18874368 | 请求体上限（约 18 MB，Excel 导入用） |

### 关于管理员口令

仓库里**不写任何默认口令**。首次启动时：

- `CRM_SEED_DEMO=1`（演示库）：使用内置演示口令，登录页会直接给出可点击的账号；
- `CRM_SEED_DEMO=0`（生产库）：**随机生成一次性口令，只在启动日志里打印一次**。

所以生产部署有两种做法，任选其一：

1. **推荐**：显式设置 `CRM_ADMIN_PASSWORD='<你的强密码>'`，日志不打印口令；
2. 不设该变量，启动后在日志里找这一段并抄下来，登录后立刻改密码：

```
========================================================
首次启动，已为管理员生成一次性口令（只显示这一次）：
  admin / xxxxxxxxxxxxxxxx
登录后请立刻修改密码；下次启动请用 CRM_ADMIN_PASSWORD 指定。
========================================================
```

> 口令只在**首次初始化数据库**时生效。之后改口令请走「系统设置 → 修改密码」，
> 再改环境变量不会覆盖已有账号的密码。

## 三、方式 A：任意 Linux 服务器 + Docker（推荐，最稳）

适用于腾讯云轻量应用服务器 / CVM / 阿里云 ECS / 公司内网机器，2 核 2G 足够。

```bash
# 1. 上机（把代码目录传上去，或用 git clone）
git clone <你的仓库地址> crm && cd crm

# 2. 构建镜像
docker build -t intl-logistics-crm:latest .

# 3. 建持久卷（关键：数据库不能留在容器里）
docker volume create crm-data

# 4. 启动
docker run -d --name crm --restart unless-stopped \
  -p 8080:8080 \
  -v crm-data:/data \
  -e CRM_SEED_DEMO=0 \
  -e CRM_ADMIN_PASSWORD='换成你的强密码' \
  -e CRM_SECURE_COOKIE=0 \
  intl-logistics-crm:latest

# 5. 看日志拿首启信息
docker logs -f crm
```

浏览器访问 `http://<服务器IP>:8080`。

### 配 HTTPS（有备案域名时）

用 Nginx 反代并挂证书，然后把 `CRM_SECURE_COOKIE` 改成 `1` 并重启容器：

```nginx
server {
    listen 443 ssl;
    server_name crm.example.com;

    ssl_certificate     /etc/nginx/cert/crm.pem;
    ssl_certificate_key /etc/nginx/cert/crm.key;

    client_max_body_size 20m;   # 要大于 CRM_MAX_BODY，否则 Excel 导入会被 Nginx 先拦掉

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

> 记得在服务器安全组/防火墙放行 80、443（或测试用的 8080）。

## 四、方式 B：本机裸跑（试跑 / 单机自用）

不装 Docker，直接用 Python 跑：

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt        # 唯一依赖：openpyxl

CRM_SEED_DEMO=0 CRM_ADMIN_PASSWORD='<强密码>' \
  python3 app.py --host 127.0.0.1 --port 8000
```

访问 `http://127.0.0.1:8000`。数据落在 `./data/crm.db`。

想开机自启、崩溃重拉，用 systemd：

```ini
# /etc/systemd/system/crm.service
[Unit]
Description=International Logistics CRM
After=network.target

[Service]
WorkingDirectory=/opt/crm
Environment=CRM_SEED_DEMO=0
Environment=CRM_ADMIN_PASSWORD=请改成强密码
Environment=CRM_HOST=127.0.0.1
Environment=CRM_PORT=8000
ExecStart=/opt/crm/.venv/bin/python3 app.py
Restart=always

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload && sudo systemctl enable --now crm
```

## 五、方式 C：CloudBase 体验版（仅限静态托管 + 云函数，需改造）

如果你的环境是 CloudBase 体验版、且**必须**留在 CloudBase 里，唯一可行的形态是：

1. **前端**上静态托管 —— 注意必须发到**子目录**（例如 `/crm/`），因为静态托管的发布是覆盖式的，
   发到根路径会删掉同环境里另一个应用的文件。前端所有 `/static/...`、`/api/...` 绝对路径要改成子路径前缀。
2. **后端**改成云函数（HTTP 访问服务）—— 但云函数没有常驻磁盘，SQLite 不可用，必须把数据层整体改写成云数据库。

这一步的工作量等同于**重做数据层**：`server/database.py`（约 1600 行 SQL）、
15 个 API 模块的业务规则、自建登录换 Auth、Excel 导入导出换实现，现有 23 条后端测试全部失效。

> 结论：除非有明确理由必须上 CloudBase，否则用方式 A 或 B。这条路留作记录，不建议作为首个部署方案。

## 六、首次启动后

1. 用管理员账号登录，**立刻改密码**（系统设置 → 修改密码）。
2. 「账号管理」里创建业务账户，逐项勾选权限。
3. 「系统设置 → 数据字典」确认 10 项客户来源符合你的业务习惯。
4. 开始录客户；需要批量导入时用「客户 → 导入」，先下载模板。

生产库首启是**空库**：1 个管理员 + 10 项来源字典，客户/记录/任务/报价/出货全部为 0。

## 七、备份与迁移

- 整库就是一个文件：`$CRM_DATA_DIR/crm.db`，连同 `crm.db-wal`、`crm.db-shm` 一起才是完整快照。
- **热备**（不停服务）：
  ```bash
  sqlite3 /data/crm.db ".backup '/backup/crm-$(date +%F).db'"
  ```
  直接用 `cp` 复制正在写入的库可能拿到不一致的快照，`.backup` 才是安全的。
- **Docker 卷导出**：
  ```bash
  docker run --rm -v crm-data:/data -v "$PWD/backup":/backup alpine \
    sh -c "cp /data/crm.db /backup/crm-$(date +%F).db"
  ```
- **迁移到新机器**：把 `crm.db` 放进新机器的数据目录，用同样的镜像/命令启动即可，无需再跑迁移脚本。
- 建议加一条每日定时备份（crontab / systemd timer），并定期把备份下载到本机。

## 八、已知限制

| 限制 | 说明 |
| --- | --- |
| 只能单实例 | 要水平扩容必须把 SQLite 换成 MySQL/PostgreSQL 并改写数据层，当前未实现 |
| 无内置定时任务 | 备份、清理需外部 cron 驱动 |
| Excel 走内存 | 超过 `CRM_MAX_BODY`（默认 18 MB）的导入会被拒 |
| 不处理 TLS | 证书由 Nginx/网关负责；`CRM_SECURE_COOKIE` 与协议必须匹配 |
| 审计日志仅追加 | 不提供日志导出接口，需要时直接查库的 `audit_logs` 表 |
