# 🐺 Wolfi Image Builder —— 镜像构建平台

一个开箱即用的 **Docker 镜像自助构建平台**：在网页上从 Wolfi（Chainguard 的容器级 Linux 发行版）的
**16,000+ 官方软件源**中挑选系统组件，自动生成 Dockerfile 并执行 `docker build`，
构建完成的镜像直接推送到平台内置的 **私有 Registry**。

平台自带完整的**账号体系**（管理员 / 普通用户），管理员可以在页面里持续创建新用户，
并可在 **平台设置** 页面配置对外域名与 **Registry 对象存储后端**（S3/OSS/COS/MinIO，支持中转/直连两种模式）。

```
                        你自己的域名 / 反向代理（1Panel·openresty·Nginx·HTTPS，可选）
                                  │  http(s)://build.example.com
                                  ▼
┌─────────────────────────────────────────────────────────┐
│  nginx 聚合入口（唯一对外端口 FRONT_PORT，默认 8080）        │
│   /      → web 平台        (登录·构建·用户管理·设置)       │
│   /v2/   → registry v2 API (docker push/pull)           │
│   /ui/   → registry-ui     (joxit 仓库浏览器)             │
└────────┬───────────────────────┬────────────────────────┘
         │                       │
┌────────▼────────┐      ┌───────▼───────────────────────┐
│ web (FastAPI)    │      │ registry（存储后端二选一）        │
│ ·用户/账号管理    │      │ ·filesystem  本地磁盘           │
│ ·生成 Dockerfile │      │ ·s3          对象存储           │
│ ·docker build    │──────│   ↕ relay 中转 / direct 直连     │
│  (挂载 sock)     │ push │   AWS S3 · 阿里云 OSS · COS    │
└─────────────────┘      │   · MinIO / 自建 S3 兼容存储     │
                         └───────────────────────────────┘
```

**核心机制**（与 Chainguard 官方文档一致的 Wolfi 用法）：

```dockerfile
FROM cgr.dev/chainguard/wolfi-base          # 内置 apk 包管理器 + Wolfi 源
RUN apk add --no-cache curl git tzdata      # 从 packages.wolfi.dev 安装系统组件
```

---

## 一、快速开始

### 环境要求

- Docker Engine 20.10+ 与 Docker Compose v2（`docker compose` 子命令）

### 启动

```bash
cd image-build
docker compose up -d --build
```

启动完成后（默认入口端口 `8080`，可在 `.env` 中改 `FRONT_PORT`）：

| 入口 | 地址 | 说明 |
| --- | --- | --- |
| **构建平台** | `http://<主机>:8080/` | 登录、构建、历史、仓库浏览、用户管理、平台设置 |
| **Registry** | `http://<主机>:8080/v2/` | docker push/pull 目标：`docker push <主机>:8080/myapp:tag` |
| **Registry UI** | `http://<主机>:8080/ui/` | joxit 图形化仓库浏览器 |

> 8000 / 5000 / 5001 三个内部端口**不再对外暴露**，全部聚合到 `FRONT_PORT` 一个端口。

### 默认账号（首次部署后请立即修改密码）

| 账号 | 密码 | 角色 |
| --- | --- | --- |
| `admin` | `admin123` | **管理员**：全部权限 + 用户管理 + 平台设置 |
| `user` | `user123` | **普通用户**：构建镜像、看自己的构建、浏览仓库 |

- 种子账号只在**用户表为空时**创建；密码可在页面右上角「改密码」修改。
- **后续增加任意新用户**：管理员登录 → 「用户管理」→ 填写用户名/初始密码/角色 → 创建。

---

## 二、构建一个镜像（操作流程）

平台提供**三种**构建方式：

| 方式 | 入口 | 说明 |
| --- | --- | --- |
| 🧱 表单生成 | 「镜像构建」 | 选组件 + 填运行配置，自动生成 Dockerfile |
| 📝 自定义 Dockerfile | 「镜像构建」→ 顶部页签 | 直接写 Dockerfile（多阶段、COPY、复杂 RUN） |
| 🔁 镜像转换 | 「镜像转换」 | 分析任意现有镜像，生成 Wolfi 等价 Dockerfile |

1. 登录后进入「镜像构建」：
   - 填写**镜像仓库**（如 `myapp`）与 **Tag**（如 `latest`）；
   - 选择**基础镜像**：默认 `cgr.dev/chainguard/wolfi-base:latest`（官方源），
     国内拉取不稳时可切换为 Docker Hub 源 `chainguard/wolfi-base:latest`，也支持自定义镜像
     （包括第三方私有仓库，见「第三方镜像仓库」）；
   - 在「常用组件推荐」里点击选择系统组件（bash / curl / git / tini / openssl / python-3.12…），
     也可以在搜索框里检索 Wolfi 全部 **16,000+ 软件包**，或直接手输包名（如 `nodejs-20`）。
2. 可选展开「运行配置」：入口命令 ENTRYPOINT、启动参数 CMD、暴露端口、环境变量、
   工作目录、运行用户（默认继承 / `65532:65532` 非 root / 自定义）。
3. 点击「🚀 开始构建」→ 跳转到构建详情页，实时查看 docker build 日志。
4. 构建成功后自动推送到内置 Registry，详情页给出拉取命令：

```bash
docker pull <主机>:8080/myapp:latest
```

5. 每次构建都会**保留生成的 Dockerfile**（详情页可预览 / 下载），也可以「重新构建」。

### 2.1 自定义 Dockerfile

「镜像构建」页顶部切到 **📝 自定义 Dockerfile**，粘贴/编写完整 Dockerfile 即可构建：

- **仓库名 / Tag / 是否推送在两种模式共用**（页面顶部「构建目标」，不用来回切页签）；
- 第一条指令必须是 `FROM`（注释与空行忽略）；上限 64 KB；
- **历史记录**：每次自定义 Dockerfile 构建后自动存入你的历史（相同内容自动去重，
  每人保留最近 30 条），下次点「🕘 我的历史 Dockerfile」一键载入；也可手动「存入历史」；
- 产物仍按「仓库名 + Tag」推送，日志与详情页同样保留 Dockerfile；
- 适合多阶段构建、`COPY` 业务文件、复杂 `RUN` 等场景。

> 安全提醒：Dockerfile 会在构建机以 root 执行 —— 与平台本来的可信前提一致
> （用户本就能选任意基础镜像和组件），请只给可信用户开账号。

### 2.2 镜像转换（模仿现有镜像 → Wolfi）

「🔁 镜像转换」页：输入任意镜像（`nginx:1.27-alpine`、`redis:7.2-alpine`、`ghcr.io/org/app:v1`…），
点「分析镜像」后平台会：

1. 自动 `docker pull`（私有仓库先用已配置凭据登录）；
2. `docker image inspect` + `docker history` 提取 **ENTRYPOINT / CMD / ENV / EXPOSE /
   WORKDIR / USER / Labels**，并探测源镜像发行版（alpine / debian / rhel / wolfi）；
3. 按镜像名、入口命令、环境变量**推荐 Wolfi 组件**（nginx → `nginx-mainline`、
   redis → `valkey-9.1`、python → `python-3.12`…），全部经真实包目录校验；
4. 生成两种策略的 Dockerfile（预览框可继续编辑）：
   - **包映射（推荐）**：`FROM wolfi-base` + `apk add` 等价组件 + 复制原镜像运行配置；
   - **二进制拷贝**：`FROM <源镜像> AS src` + `COPY --from=src <路径>` 到 wolfi-base，
     适合静态/自包含程序；
5. 一键以「自定义 Dockerfile」方式提交构建。

> 说明：镜像转换是**等价的 Wolfi 重建**，不是逐字节复刻 —— 原镜像里的业务文件、
   自定义配置需要你补充 `COPY`/`RUN`（可在生成的 Dockerfile 里直接编辑）。

### 2.3 第三方 container image 仓库

「平台设置 → 🔐 第三方镜像仓库凭据」可配置任意 registry（Docker Hub、ghcr.io、quay.io、
Harbor、阿里云 ACR……）：

- 填 **仓库地址**（不带 `https://`，如 `ghcr.io` 或 `harbor.example.com:443`）+ 用户名 + 密码/Token；
- 支持「测试登录」验证凭据；保存后**构建与镜像转换拉取外部镜像前会自动 `docker login`**；
- 之后即可把**私有第三方镜像**当基础镜像/转换源镜像使用。

> Docker Hub 官方镜像无需凭据；宿主机已有的 registry-mirrors 依然生效。


---

## 三、域名与反向代理（把你的域名配到前面）

平台的**所有对外地址都可以在网页里配置**（管理员 → 「⚙️ 平台设置」→ 对外地址），保存后立即生效，
用于所有 push/pull 命令展示、实际推送目标和界面链接：

| 设置项 | 作用 | 示例 |
| --- | --- | --- |
| Registry 对外地址 | docker push/pull 命令与实际推送目标 | `reg.example.com` 或 `192.168.10.200:8080` |
| 平台对外地址 | 生成 `/ui/` 等链接 | `https://build.example.com` |
| Registry UI 地址 | 覆盖自动推断的 UI 地址 | `https://reg.example.com/ui/` |

**典型接入方式**（推荐，域名 + HTTPS 全部在你的代理层完成）：

1. 你的代理（1Panel / openresty / nginx / Caddy…）监听公网 80/443，申请好域名证书；
2. 新建一个网站/反代规则：`build.example.com` → `http://127.0.0.1:8080`（本平台的 FRONT_PORT）；
3. 登录平台 → 「平台设置」→ Registry 对外地址填 `build.example.com`（同域名同端口时无需加端口）→ 保存；
4. 之后界面上所有命令都是 `docker pull build.example.com/myapp:tag`，HTTPS 由你的代理层终结。

> ⚠️ **如果域名走 Cloudflare（橙云 CDN 代理）：`docker push` 必挂**——CF 免费版对请求体有
> ~100MB 上限、且对 docker 分块上传流会直接 reset（实测 `connection reset by peer`）。
> 网页访问走 CF 没问题，但 **registry 的推拉必须绕过 CDN**。两种做法：
>
> - **方案 A（推荐）**：Cloudflare DNS 里把 `imagebuild.你的域名` 的代理状态改为
>   **「仅 DNS」（灰云）**，让 docker 直连你的服务器；然后在 1Panel 给该站点申请
>   **Let's Encrypt 证书**并开启 443（灰云后 CF 的 Flexible 模式不再适用，源站要有真证书）。
> - **方案 B**：网页用橙云域名照常访问，另加一条**灰云**解析（如 `reg.example.com`）
>   指向服务器，专门给 docker push/pull 用；「平台设置」里 Registry 对外地址填灰云域名。
>
> 在域名链路修好之前，服务器本机可随时用 `localhost:8080` 推拉（平台构建管道默认走它，零配置）。

> 若把 Registry 单独挂到另一个域名（如 `reg.example.com` → 同一后端），在设置页把
> Registry 对外地址填成 `reg.example.com` 即可。`FRONT_DOMAIN` 环境变量（.env）可让内置
> nginx 校验 Host，一般留空（`_` 响应任意 Host）即可。

---

## 四、Registry 存储后端：本地磁盘 / 对象存储

管理员 → 「⚙️ 平台设置」→ **存储后端**，两种选择：

| 后端 | 说明 |
| --- | --- |
| 🗄 本地磁盘 | 镜像存于宿主机 `./data/registry`（默认，零配置） |
| ☁️ S3 兼容对象存储 | AWS S3 / 阿里云 OSS / 腾讯云 COS / MinIO / 任何 S3 兼容存储 |

选择对象存储时可再选**传输模式**：

| 模式 | 行为 | 适用 |
| --- | --- | --- |
| ↔️ **Registry 中转** | push/pull 全部流量经 registry 容器转存到对象存储 | 默认推荐；对象存储可只在内网/仅 registry 可达 |
| ⚡ **对象存储直连** | **拉取(pull)** 由 registry 返回 307 重定向，docker 直接从对象存储**签名 URL 下载**，不占 registry 带宽 | 对象存储端可被拉取方直接访问；注意 docker v2 协议**上传仍经 registry 转存**（协议限制） |

在页面填好 Endpoint / Region / Bucket / AccessKey / SecretKey 后点
「应用并重启 Registry」：平台会生成 `./data/registry-config.env` 并自动 `docker restart`，
入口脚本按配置重新生成 `config.yml`（S3 后端 + 可选 redirect 中间件）。
**配置错误时页面会直接展示容器日志尾部**，便于排查；切回「本地磁盘」即可恢复。

> **Cloudflare R2 用户必读**（内置 registry 已用 Distribution 3 基座，就是为了它）：
> 1. **Endpoint 填账号级地址**：`https://<account_id>.r2.cloudflarestorage.com`
>    （**不要**带 `/<bucket>` 路径，Cloudflare 控制台复制的 per-bucket 地址含 bucket 名，直接用会 503）；
> 2. 勾选 **「兼容 MinIO / OSS / COS（force-path-style）」**；
> 3. 大镜像推送曾报 `InvalidPart: All non-trailing parts must have the same length`
>    ——这是 R2 对 multipart 的严格要求，distribution 2.8 的 S3 驱动不满足、官方只修了 v3
>    （[distribution#3873](https://github.com/distribution/distribution/issues/3873)，
>    [PR #4424](https://github.com/distribution/distribution/pull/4424)）。
>    本项目的 registry 基座因此使用 **registry:3.1.2**。

手工方式（等效）：编辑 `./data/registry-config.env`（`BACKEND=s3`、`TRANSFER=direct|relay`、
`S3_*` 各项，见 `.env.example` 末尾示例）后执行 `docker restart wolfi-builder-registry`。

> S3 直连模式下 `forcepathstyle` 需勾选（MinIO/OSS/COS）；内网 MinIO 用 HTTP 时去掉 HTTPS 勾选。

---

## 五、拉取鉴权与公开仓库（默认私有）

Registry **默认要求登录才能拉取**，账号就是平台账号（无需另建 registry 账号）：

```bash
docker login localhost:8080 -u <平台用户名> -p <平台密码>   # 或交互式输入
docker pull localhost:8080/myapp:latest
```

管理员可以在「镜像仓库」页把**某个仓库设为公开**（匿名可拉取）：

- 🔒 **私有**（默认）：拉动必须登录；
- 🔓 **公开**：`docker pull` 无需登录，但**推送永远需要登录**（公开只放宽读权限）；
- 平台用户登录后即可拉取全部仓库；`/v2/_catalog` 等目录接口匿名访问返回 401。

实现方式：nginx 用 `auth_request` 把 `/v2/`、`/ui/` 的每个请求交给平台
`/api/docker-auth` 校验（Basic 认证 + 公开仓库判定），registry 容器本身不暴露端口。
平台自身的构建推送由内置服务账号（`__builder__`，不可网页登录、不出现在用户列表）自动完成。

> 匿名拉取公开仓库示例：`docker pull <主机>:8080/公开仓库:tag`（无 `docker login` 也可）。

## 六、品牌定制（Logo / 背景 / 联系邮箱）

管理员 →「⚙️ 平台设置」→ **品牌设置**，保存后立即生效（无需重启）：

| 设置项 | 说明 |
| --- | --- |
| 品牌名称 | 登录页标题、侧栏名称 |
| Logo 图片地址 | 支持 http(s) 图片或 `data:image/...;base64`；留空用默认 🐺 |
| 登录页背景图 | 留空用默认渐变；填图片地址即作为登录页背景 |
| 联系邮箱 | 显示在登录页底部与侧栏，点击可发邮件 |

## 七、Registry UI 是可选组件（默认不启动）

平台自带的「镜像仓库」页面已覆盖浏览/复制/删除，**joxit Registry UI 默认不启动**：

```bash
# 启用（可选）
docker compose --profile ui up -d registry-ui
# 关闭
docker compose --profile ui stop registry-ui && docker rm wolfi-builder-registry-ui
```

- 启用后侧栏出现「🪟 Registry UI」入口（`/ui/`，同样需要平台账号登录）；
- 未启用时访问 `/ui/` 会显示引导页，侧栏标注「未启用」，不影响平台正常使用。

## 八、账号与权限

| 能力 | 普通用户 | 管理员 |
| --- | --- | --- |
| 构建镜像 / 查看实时日志 | ✅ | ✅ |
| 查看构建历史 | 仅自己的 | **全部用户的** |
| 浏览私有 Registry / 复制拉取命令 | ✅ | ✅ |
| 删除 Registry 中的镜像标签 | ❌ | ✅ |
| 用户管理（创建/禁用/重置密码/删除/改角色） | ❌ | ✅ |
| 平台设置（域名/对象存储/品牌） | ❌ | ✅ |
| 设置仓库公开（匿名可拉） | ❌ | ✅ |
| 删除构建记录 | 自己的 | 任意 |

安全兜底（服务端强制）：

- 系统始终**至少保留一名启用的管理员**，无法把自己删除/降级成最后一个空缺；
- 不能在页面里禁用/删除自己；
- 口令使用 PBKDF2-SHA256（26 万轮迭代 + 随机盐）存储；
- 会话使用 JWT（HS256，默认 24 小时），密钥首次启动自动生成并保存在 `data/.jwt_secret`。

---

## 九、配置说明

所有配置通过环境变量注入（见 `.env.example`，未配置时用默认值）：

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `FRONT_PORT` | `8080` | **唯一对外端口**（80 被占用时改这里） |
| `FRONT_DOMAIN` | `_` | 内置 nginx 的 server_name（一般留空） |
| `ADMIN_USER` / `ADMIN_PASSWORD` | `admin` / `admin123` | 种子管理员 |
| `NORMAL_USER` / `NORMAL_PASSWORD` | `user` / `user123` | 种子普通用户 |
| `JWT_SECRET` | 自动生成 | JWT 密钥；多实例共享时手动指定 |
| `REGISTRY_PUSH_ADDR` | `localhost` | docker push 目标（FRONT_PORT=80 时留 localhost；非 80 设 `localhost:<端口>`；用域名时在「平台设置」页配置） |
| `REGISTRY_UI_URL` | 空 | Registry UI 展示地址（空 = 当前地址 + /ui/） |
| `BUILD_TIMEOUT` | `1800` | 单次构建超时（秒） |
| `MAX_WORKERS` | `2` | 并行构建数 |
| `PIP_INDEX_URL` | 清华镜像 | 构建 Web 镜像时的 PyPI 源 |

**远程部署提示**：若平台跑在服务器 A、你从机器 B 拉取 `docker pull A:8080/myapp:tag`，
B 的 Docker 需要（plain HTTP registry）：

```json
// /etc/docker/daemon.json
{ "insecure-registries": ["服务器A的IP:8080"] }
```

`localhost` 无需此配置（Docker 默认放行 localhost 的 HTTP registry）；经你的 HTTPS 域名代理访问时也无需配置。

---

## 十、常用运维命令

```bash
docker compose logs -f web          # 看平台日志
docker compose logs -f registry     # 看 registry 日志（含 S3 报错）
docker compose restart web          # 重启平台（中断中的构建会标记为失败）
docker compose down                 # 停止（数据保留在 ./data）

# Registry 磁盘回收：删除标签后执行垃圾回收才真正释放空间
docker exec wolfi-builder-registry registry garbage-collect /etc/docker/registry/config.yml

# 清理构建机本地构建缓存
docker builder prune -f
```

数据都在宿主机 `./data/` 目录：`app.db`（用户+构建+设置）、`.jwt_secret`、
`builds/<id>/Dockerfile`（构建上下文）、`registry/`（本地磁盘后端的镜像存储）、
`registry-config.env`（对象存储配置）。

---

## 十一、国内网络与常见问题

- **拉取 `cgr.dev` 基础镜像慢/失败**：构建页面把基础镜像切换为
  `chainguard/wolfi-base:latest`（Docker Hub 源），或给 Docker 配置代理。
- **`apk add` 拉取组件慢**：组件来自 `packages.wolfi.dev`，同样建议给 Docker 引擎配置代理；
  已选择的包名全部经过官方源索引校验，不会出现拼错包名的情况。
- **Windows Docker Desktop**：`/var/run/docker.sock` 挂载开箱即用。
- **端口冲突**：`FRONT_PORT` 被占用时改 `.env`（注意同步 `REGISTRY_PUSH_ADDR=localhost:<端口>`）。
- **对象存储报错**：看「平台设置 → 存储后端」页面的容器日志，或 `docker compose logs registry`。

---

## 十二、安全须知

本平台面向**内网/开发环境**设计，请勿直接暴露到公网：

1. web 容器挂载了 `docker.sock`，等同于把宿主机 root 权限交给了平台用户——只给你信任的人开账号；
2. Registry 未启用认证（与本地 `registry:2` 的常规用法一致），请用防火墙/安全组限制访问，
   公网使用请置于你自己的带认证/HTTPS 的代理之后；
3. 首次部署后立即修改 `admin` / `user` 的默认密码。

---

## 十三、目录结构

```
image-build/
├── docker-compose.yaml     # 编排：nginx 聚合入口 + web + registry + registry-ui
├── Dockerfile              # 平台 Web 应用镜像
├── nginx/
│   └── default.conf.template   # 单端口聚合反代（/, /v2/, /ui/）
├── registry/
│   ├── Dockerfile          # 定制 registry（按配置文件动态生成存储后端）
│   └── entrypoint.sh       # filesystem / s3(+redirect) 配置生成
├── requirements.txt        # Python 依赖（fastapi / uvicorn / PyJWT）
├── .env.example            # 环境变量示例
├── app/
│   ├── main.py             # FastAPI 入口
│   ├── config.py           # 环境变量配置
│   ├── db.py               # SQLite（用户 + 构建 + 设置）
│   ├── auth.py             # PBKDF2 口令 + JWT + 权限依赖
│   ├── schemas.py          # 请求体模型
│   ├── packages.py         # Wolfi 包目录检索（16,406 个包）
│   ├── packages_data.json  # 官方源 APKINDEX 快照（自动生成）
│   ├── curated.json        # 常用推荐组件（中文标注，63 个）
│   ├── builder.py          # Dockerfile 生成 + docker build/push 执行器
│   ├── registry_api.py     # Registry v2 客户端
│   ├── ops.py              # 存储配置下发 + 容器重启/状态 + UI 探测
│   ├── routes_access.py    # docker 拉取鉴权 / 仓库公开 / 品牌设置
│   ├── routes_*.py         # 认证 / 用户 / 构建 / Registry / 设置 路由
│   └── static/             # 前端 SPA（原生 JS，无构建依赖）
└── data/                   # 运行时数据（自动创建）
```

技术栈：FastAPI + SQLite + 原生 JavaScript SPA；镜像构建复用宿主机 Docker 引擎；
聚合入口使用官方 nginx 镜像模板机制。

参考来源：[Chainguard wolfi-base 官方文档](https://raw.githubusercontent.com/chainguard-images/images/main/images/wolfi-base/README.md) ·
[Wolfi 官方软件源](https://packages.wolfi.dev) ·
[joxit/docker-registry-ui](https://github.com/Joxit/docker-registry-ui) ·
[distribution S3 storage driver](https://distribution.github.io/distribution/about/configuration/)
