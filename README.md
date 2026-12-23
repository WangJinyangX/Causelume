# Causelume · AI 辅助故障诊断与事件协作平台

面向个人开发者和小型技术团队。Causelume 把告警、工单、只读调查、恢复验证和复盘放在同一个工作台里。Agent 读取冻结的指标和脱敏日志，值班人员核对证据、处理故障并确认恢复。

[![Verify](https://github.com/WangJinyangX/Causelume/actions/workflows/verify.yml/badge.svg)](https://github.com/WangJinyangX/Causelume/actions/workflows/verify.yml)

[快速开始](#快速开始) · [第一次体验](#第一次体验) · [完整故障流程](#完成一条故障流程) · [源码阅读入口](#源码阅读入口) · [文档导航](docs/README.md) · [Linux 部署](docs/production-setup.md)

**[v1.4.0](https://github.com/WangJinyangX/Causelume/releases/tag/v1.4.0)** 是已发布稳定版。当前开发分支正在调整工程目录，下面源码开发命令适用于当前检出；稳定版部署请使用对应 Tag 的文件。[版本说明](docs/release-1.4.0.md) · [模型评测方法](docs/agent-evaluation.md) · [历史版本](https://github.com/WangJinyangX/Causelume/releases)

## 控制台实景

部署后打开 `/?demo=1`，以 `admin` 或 `operator` 登录，密码为 `demo`。以下截图使用浏览器内的合成数据，刷新后恢复样例。

![值班工作台显示待办、当前严重告警和最新 Agent 调查](docs/images/overview.png)

### 一次结算接口 503 的处理过程

1. **接手工单**　从工作台打开「结算接口持续返回 503」，核对负责人、优先级和处理进度。工单保留每次调查及其处理时间线。
2. **核对证据**　打开调查 #1。样例中最近 18 次请求有 6 次返回 5xx，日志出现 `pool_exhausted`。需要继续检查连接占用时间和池容量，现有证据无法确定深层原因。
3. **人工验证**　修复后由负责人重新请求并记录结果。选择失败或未知会继续处理，验证通过后才能关闭并复盘。后续改进项可指定负责人和到期日。

![调查报告区分现场证据、推断、不确定性与人工反馈](docs/images/investigation.png)

<details>
<summary>展开工单处理时间线与手机布局</summary>

![工单进度、处理时间线及关联调查](docs/images/ticket-timeline.png)

![手机上的调查报告](docs/images/investigation-mobile.png)

</details>

- **离线实测**　用[验收脚本](#完成一条故障流程)在隔离环境中触发真实 HTTP 503，按规则分析，恢复后实测 200。无需模型密钥。
- **可选模型**　HolmesGPT 通过两项只读工具核对本次冻结的证据。调查页显示实际工具调用和用量，模型调用可能产生费用。[配置与数据边界](agent/README.md)
- **评测**　[冻结证据评测](docs/agent-evaluation.md)覆盖来源失败、样本截断、未来窗口及同名服务等场景。[v1.3.0 模型对照](https://github.com/WangJinyangX/Causelume/blob/4cf78e2fc3f98bc56982f7fed47404a1cf695771/docs/release-1.3.0.md)保留当时的用例和评分口径。

## 适用范围与主要能力

项目采用单实例、单 Worker，支持同一组织内的团队值班。告警、工单和调查按服务归属隔离。工单负责人可邀请其他团队成员查看指定调查并留言，团队管理员可处理成员交接。支持 Docker Desktop 本地运行和 Linux 单机部署。

| 能力 | 已实现内容 |
|---|---|
| 账户与权限 | 会话、角色、密码管理、停用与会话撤销；生产 profile 强制 TOTP 和单次恢复码 |
| 告警与通知 | Alertmanager 发生/恢复、去重、服务和环境映射、维护静默、站内消息及邮件投递状态 |
| 值班与工单 | 我的待处理、未分派、待验证恢复。处理中转派并通知新负责人。保存恢复依据、结构化复盘和我的改进事项 |
| 服务与取证 | 检测 Prometheus/Loki 是否有匹配样本。发起调查前确认数据源、模式和查询窗口。每次调查保留独立证据和人工反馈 |
| 评测与费用 | 回放冻结证据，按统一标准人工评分。部署时通过环境变量设置每日预算和单次预留。平台管理员在「模型预算」查看 UTC 当日用量、估算费用和已对账金额，按供应商账单核对未知费用 |
| 数据与恢复 | H2→PostgreSQL 核对迁移、加密备份、隔离恢复演练。管理员可查看已配置部署的备份、恢复和心跳状态 |

### 一次调查如何得出结论

值班人员选定工单和调查范围后，平台检查权限与额度。Agent 采集一次指标和脱敏日志，冻结为带时间和来源的快照。离线规则直接分析快照，HolmesGPT 只能通过两项只读工具核对本次证据。值班人员据此判断原因、执行修复并记录恢复结果。模型调用中断且费用不明时，平台保留预留记录，等待人工对账，不自动重发。

v1.4.0 在隔离环境中验证了离线 503 故障到 200 恢复的流程。两张真实模型测试工单中，一次调用中断，另一张完成调查和关单。详见[本版验收范围](docs/release-1.4.0.md#验收范围与限制)和[调查流程](agent/README.md#一次调查的执行顺序)。

## 快速开始

| 使用方式 | 需要的本机工具 | 入口 |
|---|---|---|
| 直接使用已发布镜像 | Git、Python 3.13、Docker/Compose | 下方快速开始 |
| 修改源码后在 Docker 中构建 | 同上；构建工具在镜像内 | [源码 Docker 构建](#源码开发与测试) |
| 在宿主机开发和测试 | Java 21、Maven、Node.js 22、Python 3.13；集成测试还需 Docker | [源码开发与测试](#源码开发与测试) |

### 前置条件

本地体验需要 Git、Python 3.13 和已启动的 [Docker Desktop](https://docs.docker.com/compose/install/)（使用 Linux 容器）。Linux 也可使用 Docker Engine 与 Compose 插件。默认直接运行已发布的 app 和 agent 镜像，本机无需安装 Java、Maven 或 Node.js，也无需编译源码。

在终端检查：

~~~sh
git --version
python --version
docker version
docker compose version
~~~

首次启动需要联网从 GHCR 拉取公开镜像，无需登录 GitHub。默认采用离线调查模式，无需模型密钥、域名或 SMTP。

v1.4.0 发布镜像的平台为 `linux/amd64`。Windows Docker Desktop 使用 Linux 容器，Linux x86-64 使用 Docker Engine 与 Compose。ARM64 和 macOS 未做本版宿主验收。

### 获取版本并配置

~~~sh
git clone --branch v1.4.0 --depth 1 https://github.com/WangJinyangX/Causelume.git
cd Causelume
python scripts/init_env.py
~~~

初始化脚本在项目根目录生成带随机本地凭据的 `.env`。首次体验沿用默认 `AGENT_MODE=offline`。已有部署请先查看下方「已有部署与本机配置」。

v1.4.0 标签中的 Compose 仍指向迁移前的镜像仓库。首次启动前，将 `.env` 中的三个镜像变量设为以下值。

~~~dotenv
APP_IMAGE=ghcr.io/wangjinyangx/causelume-app:v1.4.0
AGENT_IMAGE=ghcr.io/wangjinyangx/causelume-agent:v1.4.0
HOLMES_IMAGE=ghcr.io/wangjinyangx/causelume-holmes:v1.4.0
~~~

### 启动发布镜像

~~~sh
docker compose pull app agent checkout
docker compose up -d --no-build --wait --wait-timeout 180 app agent checkout
~~~

执行 `docker compose ps`，确认 `app`、`agent`、`checkout` 三个服务均为 `healthy`。

以上命令使用 v1.4.0 Tag 的部署文件。`checkout` 使用与 `agent` 相同的镜像，通过独立命令启动示例服务。

| Compose 服务 | 公开镜像 |
|---|---|
| `app` | `ghcr.io/wangjinyangx/causelume-app:v1.4.0` |
| `agent`、`checkout` | `ghcr.io/wangjinyangx/causelume-agent:v1.4.0` |
| `holmes`（可选） | `ghcr.io/wangjinyangx/causelume-holmes:v1.4.0` |

App、Agent 和 Holmes 均提供版本标签与对应的完整源码提交号标签。[Release 镜像清单](https://github.com/WangJinyangX/Causelume/releases/download/v1.4.0/images.json)记录源码提交和不可变摘要。[app Package](https://github.com/users/WangJinyangX/packages/container/package/causelume-app) · [agent Package](https://github.com/users/WangJinyangX/packages/container/package/causelume-agent)

### 访问与登录

打开 [健康检查](http://127.0.0.1:18760/api/health)，应看到 `{"status":"UP"}`。用文本编辑器打开项目根目录的 `.env`，查找业务账号对应的初始密码。

| 入口 | 账号 | 密码 |
|---|---|---|
| [业务控制台](http://127.0.0.1:18760) | `admin` / `operator` | `.env` 中的 `APP_ADMIN_PASSWORD` / `APP_OPERATOR_PASSWORD` |
| [界面演示](http://127.0.0.1:18760/?demo=1) | `admin` / `operator` | `demo` |

业务控制台读写数据库；界面演示使用浏览器内的样例数据。先用 `admin` 登录业务控制台，可在值班工作台查看服务和工单，在「服务与资源」查看内置的 checkout 服务。

停止服务使用 `docker compose stop`；下次使用 `docker compose up -d --no-build --wait --wait-timeout 180 app agent checkout`。业务数据保存在 Docker 命名卷中，停止后保留。

<details>
<summary>已有部署与本机配置</summary>

已有 `.env` 时跳过初始化。升级前备份数据库并在副本上验证迁移。使用与原部署相同的 Compose 项目名和业务卷，更新镜像后重新创建容器。应用继续使用业务库中已保存的账户。 [数据迁移](backend/STORAGE.md) · [运维手册](docs/operations.md)

已有部署请检查 `.env` 中的镜像地址。按摘要锁定时，将目标 Release 清单中 `registryReference` 的仓库前缀改为 `ghcr.io/wangjinyangx/`，保留镜像名和 `@sha256:` 后的完整摘要，再执行拉取和启动命令。已有数据库继续使用原账号密码。

本机配置可放在不入库的 `compose.override.yaml`。Compose 默认自动合并它；使用 `-f` 时同时列出所需的覆盖文件。`AGENT_MODE=offline` 使用离线规则，`holmes` 使用真实模型。

</details>

## 第一次体验

默认离线模式下，可以先用一个正常请求体验管理员和运维人员的协作：

1. 在浏览器打开 [checkout 示例请求](http://127.0.0.1:18761/checkout)，确认返回 200，生成一条可供调查的请求样本。
2. 用 `admin` 登录业务控制台，点击「创建工单」，选择 checkout，填写「核对 checkout 服务状态」。进入工单详情，点击「分派」，选择 `operator` 并填写处理说明。
3. 用 `operator` 登录，从值班工作台的「我的待处理」进入工单。点击「开始处理」，再发起调查。确认预览中的服务、离线模式和 checkout 近期快照，完成后查看证据和离线建议。接入 Prometheus/Loki 的服务可在预览中确认或修改取证时间窗口。
4. 再次请求 checkout，确认返回 200。回到工单点击「验证恢复」，按实测结果选择「通过」并保存恢复依据。已验证工单继续显示在「我的待处理」，可从值班工作台重新进入，完成「关闭并复盘」。填写影响、起止时间、原因和不确定性。复盘中分配给自己的改进项可从「我的改进事项」继续跟进。

服务配置运行手册后，值班人员可从工单详情直接打开。需要交班时，管理员可以转派处理中或已验证的工单。

接下来可用下面的脚本体验一次实际 503 故障及恢复。

## 完成一条故障流程

在新建的本地体验实例或隔离测试实例中，从源码根目录执行：

~~~sh
python scripts/e2e.py --env-file .env --expect-mode offline
~~~

脚本会在当前本地实例创建一条验收工单，自动完成：

1. 让 checkout 实际返回 503，记录日志与指标。
2. 录入告警、创建工单，分派给 operator 并开始处理。
3. 发起离线调查，保存证据、分析和人工反馈。
4. 解除故障并实测 HTTP 200，记录恢复依据，填写复盘并关闭工单。

终端出现 `Passed: ... offline investigation; HTTP 503 -> 200` 即表示流程通过。回到控制台，在「事件与工单」查看生成的工单与时间线，在「Agent 调查」查看该次结果和证据。

## 常见问题

- **找不到 `python` 命令？** Windows 可使用 `py -3.13`，macOS/Linux 可使用已安装的 `python3`，替换文档中的 `python`。
- **已有 `.env`，初始化报 FileExistsError？** 跳过初始化，保留原配置；脚本不会覆盖已有凭据。
- **端口被占用？** 在 `.env` 修改 `APP_PORT` 或 `CHECKOUT_PORT` 后重新运行启动命令。相应调整访问地址；验收脚本可用 `--app`、`--checkout` 指定新地址。
- **服务未进入 healthy？** 用 `docker compose logs --tail 100 app agent checkout` 查看启动日志，再按报错检查配置或 GHCR 镜像的下载连接。
- **本地运行需要云主机、域名或 SMTP 吗？** 不需要，按快速开始使用 Docker Desktop 即可。配置 SMTP 后可将站内通知同时投递到邮箱。
- **如何切换模型或查看用量？** 本地在 `.env` 设置 `OPENAI_API_KEY`、`AGENT_MODE=holmes` 和 `COMPOSE_PROFILES=holmes`。`HOLMES_MODEL` 默认是 `openai/gpt-6.1-sol`，可以选用本版模型清单中的其他精确名称。同步更新覆盖文件中的模式设置，再运行 `docker compose up -d --no-build --wait --wait-timeout 240 app agent checkout holmes` 应用配置。平台管理员可在「模型预算」查看用量和核对费用。 [模型清单](agent/holmes-models.yaml) · [Linux 模型与预算配置](docs/production-setup.md#模型和预算)
- **如何反馈问题？** 提供提交号或镜像摘要、复现步骤和脱敏日志。配置排查见 [安全说明](backend/SECURITY.md) 和 [运维手册](docs/operations.md)。

更多配置、接口和操作说明见 [文档导航](docs/README.md)。参与开发见 [贡献指南](CONTRIBUTING.md)，安全问题通过 [私密报告流程](SECURITY.md) 反馈。

## 部署与外部服务接入

Linux 单机部署使用 PostgreSQL 18、Caddy HTTPS 和强制 TOTP。发布脚本会构建维护镜像，已有实例升级时会停应用并执行加密备份。请先准备恢复点和维护窗口。

- [首次主机准备](docs/production-setup.md#首次主机准备)涵盖域名、凭据、镜像摘要和发布命令。版本标签与正式镜像的对应关系见 [images.json](https://github.com/WangJinyangX/Causelume/releases/download/v1.4.0/images.json)。
- [观测接入](deploy/observability/README.md)说明如何采集项目指标和日志。多个团队共用后端时，先配置[团队标签与告警路由](docs/production-setup.md#同一组织内的多团队接入)。
- [生产接入手册](docs/production-setup.md)列出 SMTP、模型预算、异地备份、恢复演练和机外探测的配置。上线前按[部署检查表](docs/operations.md#部署检查)在实际环境逐项验证。

## 日常故障处理

1. 平台按接入 ID、fingerprint 和 startsAt 对 Alertmanager 事件去重。首次收到 `firing` 事件时自动建单。服务的默认负责人仍是本队启用成员时自动派工，否则工单进入待分派队列。监控恢复后仍需人工验证并关闭工单。
2. 通知中心显示站内消息和邮件状态；管理员可检查失败及结果未知的投递。维护静默会继续记录告警。
3. 工单负责人发起只读调查，核对证据、可能原因和建议，再执行处理操作。调查详情保留查询范围、来源、采集时间和完整性。
4. 写入通过、失败或未知的恢复依据；完成结构化复盘、改进事项、授权导出。必要时可重新打开工单。

服务支持编辑、停用、环境、负责人、运行手册和批准数据源绑定。账户支持密码管理、TOTP、单次恢复码和会话撤销。费用核对、清理预览、MFA 和账户管理只向相应权限开放。历史数据清理仅提供预览。

## 系统架构

Java 21/Spring Boot/Spring JDBC 负责业务、权限、持久化与任务；Python 与 HolmesGPT 负责采集和分析。Linux 部署采用 PostgreSQL，由独立迁移任务升级数据库，业务进程使用单独的运行账户。查询网关提供 Prometheus/Loki 的只读入口，观测组件通过内部网络连接。通知通过事务 Outbox 投递，调查 worker 在 Java 进程内运行。

默认本地路线中，app 同时提供控制台与 API，使用 H2 命名卷；agent 采集 checkout 的指标和日志并执行离线规则分析。只有显式启用 Holmes 模式时才连接外部模型：

```mermaid
flowchart LR
    Browser[浏览器] --> App[app 控制台与业务 API]
    App --> H2[(business 卷 / H2)]
    App --> Agent[agent 取证与分析]
    Agent --> Checkout[checkout 示例指标与日志]
    Agent -. 可选冻结证据工具 .-> Holmes[HolmesGPT]
    Holmes -. 显式启用 .-> Model[外部模型 API]
```

<details>
<summary>查看 Linux 部署架构图</summary>

```mermaid
flowchart LR
    User[浏览器] --> Caddy[HTTPS 入口]
    Caddy --> Java[Java 业务与权限]
    Java --> DB[(PostgreSQL)]
    AM[Alertmanager] -->|独立令牌| Java
    Prom[Prometheus] --> AM
    Alloy[Alloy 日志采集] --> Loki[Loki]
    Java -->|授权调查| Agent[Python 调查服务]
    Agent --> Gateway[只读查询网关]
    Gateway --> Prom
    Gateway --> Loki
    Agent -->|冻结证据| Holmes[可选 HolmesGPT]
    Holmes --> Model[外部模型]
    Java --> Outbox[事务通知 Outbox]
    Outbox --> SMTP[外部 SMTP]
    Backup[备份与恢复任务] --> DB
    Backup --> Restic[加密异地仓库]
```

</details>

每次调查冻结服务范围和时间窗口，并展示来源缺失、样本截断及模型执行状态。配置每日预算后，平台会在提交时检查额度。实际费用以供应商账单核对。备份策略、恢复目标和扩容条件见 [运维手册](docs/operations.md)。

## 源码阅读入口

~~~text
frontend/    原生 ES 模块控制台、样例数据与浏览器测试
backend/     Java 业务 API、权限、任务、数据库迁移与测试
agent/       Python 取证、冻结快照、Holmes 接口与 checkout 示例
deploy/      场景 Compose、观测、HTTPS、数据库、备份和定时任务配置
scripts/     配置初始化、流程验收、迁移验证与发布脚本
docs/        接入手册、接口说明、业务规则与验证记录
.github/     CI 检查与镜像发布工作流
~~~

追踪刚才的工单操作，可从 [控制台交互](frontend/public/app.js) 与 [路由数据加载](frontend/public/view-loader.js) 查看[工单与调查页面](frontend/public/incident-views.js)和 [API 请求封装](frontend/public/api.js)，再看 [工单接口与事务](backend/src/main/java/io/causelume/Tickets.java)。调查链路依次经过 [任务创建](backend/src/main/java/io/causelume/Investigations.java)、[后台执行](backend/src/main/java/io/causelume/InvestigationWorker.java) 和 [调查编排](agent/investigator.py)，其中 [演示证据与离线判断](agent/checkout_evidence.py) 及 [注册数据源采集](agent/observability.py) 保持各自职责。

接口字段见 [API 契约](backend/API.md)，证据与模型工具见 [调查服务](agent/README.md)，其他操作按 [文档导航](docs/README.md) 查阅。

## 源码开发与测试

源码 Docker 构建沿用快速开始的 Git、Python 和 Docker/Compose；Java/Maven/Python 依赖在构建阶段安装。宿主机开发与下面的测试命令使用 Java 21、Maven、Node.js 22 和 Python 3.13。

修改源码后，使用显式构建覆盖文件启动开发镜像（先完成 `.env` 初始化）：

~~~sh
docker compose -f compose.yaml -f deploy/compose/build.yaml up -d --build --wait --wait-timeout 180 app agent checkout
~~~

这会从当前源码构建本地 `causelume-app`、`causelume-agent` 和 `causelume-checkout` 镜像；构建需联网下载 Maven/PyPI 依赖。后续开发操作沿用这两个 `-f` 参数，有本机覆盖文件时再显式追加 `-f compose.override.yaml`。省略构建覆盖文件会恢复使用发布镜像。

宿主机开发先建立独立 Python 环境（Windows PowerShell 激活 `.\.venv\Scripts\Activate.ps1`，Linux/macOS 使用 `source .venv/bin/activate`），再安装依赖：

~~~sh
python -m venv .venv
~~~

激活环境后执行：

~~~sh
python -m pip install -r agent/requirements.txt
npm --prefix frontend ci
cd frontend
npx playwright install chromium
npm run test:unit
npm test
cd ..
mvn -f backend/pom.xml verify
python -m unittest discover -s agent -p "test*.py"
python scripts/verify_local.py
python scripts/verify_postgres.py
python scripts/verify_backup.py
python agent/verify_observability.py
python agent/verify_alertmanager.py
python scripts/verify_candidate.py
~~~

可用 `CAUSELUME_BROWSER` 环境变量指定本机 Edge/Chromium。`java`、`node` 和 `mvn` 需在 PATH；只有 `verify_postgres.py` 支持 `--maven` 指定 Maven 路径，`verify_local.py` 不支持该参数。先执行上面的 Maven 构建，再运行依赖本地 JAR 的验收。自动化验收使用独立测试数据、Mailpit 和离线调查。

`verify_local.py` 启动临时数据库与独立测试进程，结束后关闭。上述各项检查合计覆盖浏览器交互、业务 API、数据库迁移、告警通知、观测取证、模型工具协议及备份恢复。各版本的实际验证范围见 [GitHub Releases](https://github.com/WangJinyangX/Causelume/releases)。

## 许可证

本项目自有代码和素材采用 [MIT 许可证](LICENSE)，Copyright (c) 2026 W205614。第三方依赖和独立运行的外部组件保留各自许可证，详见 [第三方说明](THIRD_PARTY_NOTICES.md)。

v1.4.0 镜像的 [第三方对应源码包](https://github.com/WangJinyangX/Causelume/releases/download/v1.4.0/causelume-v1.4.0-third-party-sources.zip) 可用 [本版 SHA256SUMS](https://github.com/WangJinyangX/Causelume/releases/download/v1.4.0/SHA256SUMS) 校验。
