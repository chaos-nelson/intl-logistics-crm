# 部署到腾讯云 CloudBase（云托管）

本系统是 **Python 标准库 + SQLite** 的单进程应用，落到 CloudBase 只有一条正确路径：
**云托管（CloudRun / 容器）单实例 + 挂载持久存储**。静态托管跑不了 Python，云函数也没有常驻文件系统。

---

## 一、部署前必须满足的三个条件

| 条件 | 原因 | 设置方式 |
| --- | --- | --- |
| **实例数固定 1（min=1, max=1）** | SQLite 单写，多实例会写坏库或互相看不见数据 | 云托管「服务配置 → 实例数量」 |
| **`/data` 挂载持久存储（CFS / 文件存储）** | 容器文件系统是临时的，不挂卷每次发布都会丢数据 | 「存储挂载」→ CFS 挂到 `/data` |
| **环境变量 `CRM_DATA_DIR=/data`** | 库文件必须落在持久卷上 | 镜像已内置默认值，控制台可覆盖 |

> 只想先试跑、不挂卷也可以：数据会随实例重启丢失，仅适合看界面。

## 二、环境变量

| 变量 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- |
| `CRM_SEED_DEMO` | 是 | `1` | **生产必须 `0`**：只建一个管理员，不生成演示客户 |
| `CRM_ADMIN_USERNAME` | 否 | `admin` | 首个管理员账号 |
| `CRM_ADMIN_PASSWORD` | 是 | `Admin@123` | **上线前改成强密码**，只在首次初始化时生效 |
| `CRM_ADMIN_NAME` | 否 | `系统管理员` | 管理员显示名 |
| `CRM_DATA_DIR` | 是 | `/data` | 数据目录（挂载点） |
| `CRM_DB_PATH` | 否 | `$CRM_DATA_DIR/crm.db` | 库文件路径 |
| `CRM_SECURE_COOKIE` | 是 | `1` | 走 HTTPS 时必须为 1，否则登录 Cookie 不生效 |
| `CRM_SESSION_DAYS` | 否 | `7` | 登录有效期（天） |
| `PORT` | — | `8080` | 平台自动注入，镜像已适配 |

## 三、方式 A：控制台部署（无需本机 Docker，推荐）

1. 打开 [CloudBase 控制台](https://tcb.cloud.tencent.com/) → 选择或新建环境（记下 **环境 ID**，形如 `crm-prod-8gxxxxxx`）。
2. 左侧「云托管」→ **新建服务**，服务名填 `crm`，访问方式选「公网访问」。
3. 部署方式选 **上传代码包**：上传本仓库打出的 zip（`bash scripts/make_deploy_bundle.sh` 生成 `dist/crm-cloudbase.zip`），
   构建方式为 **Dockerfile**，端口填 **8080**。
4. 「服务配置」里：
   - 实例数量：最小 **1** / 最大 **1**（必须）；
   - CPU 0.5 核 / 内存 1 GB 起步；
   - 健康检查路径 `/api/health`；
   - 「存储挂载」新增 CFS，挂载路径 `/data`。
5. 「环境变量」按上表填：`CRM_SEED_DEMO=0`、`CRM_ADMIN_PASSWORD=<强密码>`、`CRM_SECURE_COOKIE=1`。
6. 发布，等状态变为「运行中」，用分配的公网域名访问。

## 四、方式 B：命令行部署（需本机 Docker）

```bash
npm i -g @cloudbase/cli
tcb login                        # 浏览器授权，或 tcb login --apiKeyId <SecretId> --apiKeySecret <SecretKey>

tcb run deploy \
  --envId <环境ID> \
  --name crm \
  --path . \
  --port 8080 \
  --minNum 1 --maxNum 1 \
  --cpu 0.5 --mem 1 \
  --env CRM_SEED_DEMO=0 \
  --env CRM_ADMIN_PASSWORD='<强密码>' \
  --env CRM_SECURE_COOKIE=1
```

挂载 CFS 需在控制台补（CLI 参数随版本变化，不建议脚本硬编码）。
`tcb run deploy` 依赖本机 Docker 构建镜像；本机没有 Docker 时请走方式 A。

## 五、首次启动后

- 数据库是**空的**：1 个管理员 + 10 个内置客户来源字典，客户 / 记录 / 任务 / 报价 / 出货全部为 0。
- 用 `CRM_ADMIN_USERNAME` / `CRM_ADMIN_PASSWORD` 登录，立刻到「系统设置 → 修改密码」改掉初始密码。
- 之后在「账号管理」里创建业务账户、在「团队」里建组织，再开始录客户。

## 六、备份与搬迁

- 整库就是一个文件：`/data/crm.db`（连同 `-wal`、`-shm`）。停实例或低峰期从 CFS 下载即可备份。
- 迁到新环境：把 `crm.db` 放到新环境 CFS 的 `/data`，用同样镜像重建实例，数据原样保留（无需再跑迁移）。
- 恢复演示数据：本机 `data/crm.db.bak-*` 是历次备份，换成 `data/crm.db` 即可。

## 七、已知限制（选型时请知悉）

- **只能单实例**：要水平扩容必须把存储换成云数据库（MySQL/PostgreSQL）并改写数据层，当前未实现。
- **冷启动**：云托管缩容到 0 会导致首次访问变慢，因此上面要求 `minNum=1`（有常驻费用）。
- **文件上传/导出**：Excel 导入导出走内存，不经磁盘；大于 18 MB 的请求会被拒（`CRM_MAX_BODY`）。
- **反向代理**：平台自带 HTTPS 与域名，应用不处理 TLS；`CRM_SECURE_COOKIE=1` 时通过 HTTP 直连会登录不上，属预期。
