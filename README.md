# Causelume · AI 辅助故障诊断与事件协作平台

结算接口返回 503 时，值班人员可以在一张工单里核对告警、查看故障当时的指标和日志，并记录恢复到 200 的依据。Causelume 面向个人开发者和小型技术团队。Agent 只读分析冻结的证据，负责人决定如何恢复、何时关单。

[![Verify](https://github.com/WangJinyangX/Causelume/actions/workflows/verify.yml/badge.svg)](https://github.com/WangJinyangX/Causelume/actions/workflows/verify.yml)

**[v1.6.0](https://github.com/WangJinyangX/Causelume/releases/tag/v1.6.0)** · [App](https://github.com/users/WangJinyangX/packages/container/package/causelume-app) · [Agent](https://github.com/users/WangJinyangX/packages/container/package/causelume-agent) · [Holmes](https://github.com/users/WangJinyangX/packages/container/package/causelume-holmes)

[快速开始](#快速开始) · [一次 503 故障调查](#完成一条故障流程) · [系统架构](#系统架构) · [文档导航](docs/README.md) · [Linux 部署](docs/production-setup.md)

## 控制台实景

![值班工作台显示待办、严重告警和最新 Agent 调查](docs/images/overview.png)

**结算接口报错，先查什么？** 值班人员接手工单，选定观测数据源与时间窗口。调查报告保留了当时看到的指标和日志，方便下一班同事核对判断依据。

![调查报告区分冻结证据、诊断推断和人工反馈](docs/images/investigation.png)

图中是浏览器内的合成样例。18 次请求里有 6 次返回 5xx，日志出现连接池耗尽。这些是冻结的证据。连接占用过高还是容量不足，需要继续核查。值班人员可以反馈诊断是否有用，关闭工单前还要单独记录恢复依据。

想验证恢复过程，可运行[独立的 checkout 演练](#完成一条故障流程)，对照故障时的 HTTP 503 和解除后的 HTTP 200。

### 对照两次调查

在工单的「关联调查」里选择故障和处置后的两次成功调查，点击「对照冻结证据」。受邀协作者只能选取负责人明确分享的任务。建议取两个已结束、等长且不重叠的窗口，确认服务、环境和观测源一致。结果显示后窗减前窗的变化，缺少可比依据时保留原记录和原因。近期 checkout 快照只能并排查看。

![同一工单两次调查的查询窗口、错误增量与采样记录](docs/images/comparison.png)

图中使用合成数据。两个窗口各有 12 次请求，5xx 从 4 次降至 0 次。值班人员还需复核真实业务请求，将调查编号和恢复依据写入工单，再人工验证和复盘。详见[对照接口](backend/API.md#调查与服务证据)。

已有隔离的 SkyWalking OTLP 查询服务时，可按[调用链配置](agent/README.md#可选调用链)一并冻结同服务、同环境和同窗的调用样本。默认关闭。调用、日志与指标按范围对照，不能据此认定属于同一请求。查看[诊断质量对照](docs/agent-evaluation.md#15-案回放对照)。

<details>
<summary>查看工单时间线与移动端布局</summary>

![工单进度、处理时间线及关联调查](docs/images/ticket-timeline.png)

![手机上的调查报告](docs/images/investigation-mobile.png)

</details>

## 核心能力

| 场景 | Causelume 提供的能力 |
| --- | --- |
| 发现故障 | Alertmanager 事件接入、去重、服务归属及告警恢复记录；维护静默、站内通知和可核对的邮件投递状态。 |
| 协作处理 | 工单分派、转派、团队权限、指定调查的跨团队分享；工作台按当前团队展示待处理事项。 |
| Agent 调查 | 只读采集指标、脱敏日志和可选调用链摘要，冻结来源及窗口；离线规则或 HolmesGPT 基于同一快照分析，显示缺失、截断、工具调用和模型用量。 |
| 恢复与复盘 | 人工记录恢复证据，通过后关闭工单；失败或未知则继续处理，记录结构化复盘与带责任人的改进事项。 |
| 运维治理 | 会话撤销、生产 MFA、模型额度预留与费用对账、观测接入隔离、数据库迁移和恢复检查。 |

## 快速开始

先确认 [v1.6.0](https://github.com/WangJinyangX/Causelume/releases/tag/v1.6.0) 已正式发布，且附件包含 `images.json` 和 `SHA256SUMS`，再执行下方命令。预发布期间请使用[最近正式版](https://github.com/WangJinyangX/Causelume/releases/latest)及其配套文档。

需要 Git、Python 3.13、Docker Engine 或 [Docker Desktop](https://docs.docker.com/compose/install/) 与 Compose；目标镜像平台为 Linux/amd64。无需安装 Java、Maven、Node.js，也无需模型密钥。首次运行需要联网匿名获取公开镜像。本示例使用独立 Compose 项目名 `causelume-demo` 和新业务卷；确认名称未被使用、默认端口未占用。已存在同名环境或旧数据时选择另一个未使用的项目名，不要覆盖日常环境。

从合适的新检出位置使用 POSIX shell 或 Windows Git Bash 执行。PowerShell 请跳过 `set -e` 并逐条执行后续命令，前一条失败时先停止排查。

~~~sh
set -e
git clone --branch v1.6.0 --depth 1 https://github.com/WangJinyangX/Causelume.git
cd Causelume
python scripts/init_env.py
docker compose -p causelume-demo pull app agent checkout
docker compose -p causelume-demo up -d --no-build --wait --wait-timeout 180 app agent checkout
docker compose -p causelume-demo ps
~~~

三个服务应为 healthy。初始化只在全新检出中执行，生成带随机本地凭据的 `.env`，不会覆盖已有配置。已有环境先看[升级说明](docs/local-guide.md#已有部署与本机配置)。

| 入口 | 登录方式 |
| --- | --- |
| [业务控制台](http://127.0.0.1:18760) | `admin` 或 `operator`，密码分别取自本机 `.env` 的 `APP_ADMIN_PASSWORD`、`APP_OPERATOR_PASSWORD` |
| [界面演示](http://127.0.0.1:18760/?demo=1) | `admin` 或 `operator`，密码 `demo`；仅浏览器样例，刷新即恢复 |
| [健康检查](http://127.0.0.1:18760/api/health) | 正常返回 `{"status":"UP"}` |
| [Checkout 示例](http://127.0.0.1:18761/checkout) | 本地合成观测服务 |

业务控制台连接 H2 持久化数据库。停止时执行 `docker compose -p causelume-demo stop`，下次按上面的 `up` 命令恢复业务服务，命名卷保留。更多[本地使用、模型配置与排错](docs/local-guide.md)。

## 完成一条故障流程

在**全新演示或隔离验收实例**运行以下命令，不在已有实际业务环境执行。默认使用离线规则，不产生付费模型调用。

~~~sh
python scripts/e2e.py --env-file .env --expect-mode offline
~~~

1. checkout 实际返回 HTTP 503，脚本生成指标与日志、录入告警并建立工单。
2. 管理员分派工单，operator 开始处理。调查采集并冻结本次证据，分析其可能原因及限制。
3. 脚本代行负责人操作，解除示例故障，再次请求实测 HTTP 200，写入恢复依据并关闭工单、补充复盘。

终端输出 `Passed: ... offline investigation; HTTP 503 -> 200` 时，可在「事件与工单」和「Agent 调查」查看此次结果。此流程验证真实本地 HTTP 和应用业务，而非浏览器模拟样例。想逐步操作或试用普通请求，请看[手动体验](docs/local-guide.md#手动体验)。

## 系统架构

~~~mermaid
flowchart LR
    Browser[值班控制台] --> App[Java 业务 API]
    AM[可选 Alertmanager] --> App
    App --> DB[(H2 本地 / PostgreSQL 部署)]
    App --> Worker[调查 Worker]
    App --> Outbox[通知 Outbox]
    Worker --> Agent[Python 只读取证]
    Agent --> Source[Checkout 或 Prometheus / Loki]
    Agent -. 可选只读网关 .-> Trace[SkyWalking OTLP]
    Agent --> Snapshot[冻结证据]
    Snapshot --> Rules[离线规则]
    Snapshot -. 已授权 .-> Holmes[HolmesGPT]
    Holmes -. 可选 .-> Model[外部模型 API]
    Rules --> Review[证据与人工核对]
    Holmes --> Review
    Review --> App
~~~

- **Java 21 / Spring Boot / Spring JDBC**：权限、事务、工单状态、调查任务、双任务证据对照、模型预算和通知；原生 ES 模块前端由 App 同源提供。
- **Python 3.13 调查服务**：一次调查冻结指标、脱敏日志和可选的调用链摘要。来源、实际窗口、冻结标识和完整性限定了证据范围。已授权的 HolmesGPT 通过两个冻结工具读取指标和日志，调用链摘要随提示提供，不能直接执行恢复、改写业务或自动关单。模型执行及费用未知时保留状态交人工核对。[Agent 设计与契约](agent/README.md)
- **数据与部署**：本地 H2 减少首次体验的基础设施，并保留业务卷；Linux 单机方案使用独立 PostgreSQL 18、迁移账号、HTTPS、强制 TOTP 和只读查询网关。两类环境有明确的迁移与恢复路径，无需为演示部署整套生产依赖。

当前架构采用单实例、单 Worker，适用于同一组织内的团队协作，不宣称独立组织多租户、横向高可用或已进行真实生产上线验收。生产观测、SMTP、异地备份、外部模型均需明确配置与单独验收。[单机运维手册](docs/operations.md) · [接入手册](docs/production-setup.md)

## 发布与验收

v1.6.0 支持同工单的恢复前后证据对照，并可选接入 SkyWalking。启用前先备份原来源配置和观测数据，核对查询隔离与模型外发范围。

[v1.6.0 变更与升级](docs/release-1.6.0.md) · [评测方法](docs/agent-evaluation.md) · [Release 与源码校验](https://github.com/WangJinyangX/Causelume/releases/tag/v1.6.0)

| Compose 服务 | 公开镜像及版本 |
| --- | --- |
| `app` | [causelume-app](https://github.com/users/WangJinyangX/packages/container/package/causelume-app) · `v1.6.0` |
| `agent`、`checkout` | [causelume-agent](https://github.com/users/WangJinyangX/packages/container/package/causelume-agent) · `v1.6.0` |
| `holmes`（可选） | [causelume-holmes](https://github.com/users/WangJinyangX/packages/container/package/causelume-holmes) · `v1.6.0` |

镜像均位于 `ghcr.io/wangjinyangx/`，版本对应的完整源码提交和不可变摘要见该 Release 的 `images.json`。

## 源码阅读入口

| 模块 | 入口与职责 |
| --- | --- |
| [frontend/](frontend/) | 原生 ES 模块控制台、合成演示及浏览器测试，[前端说明](frontend/README.md) |
| [backend/](backend/) | Java 业务、持久化与权限，工单 [Tickets](backend/src/main/java/io/causelume/Tickets.java)、调查 [Investigations](backend/src/main/java/io/causelume/Investigations.java) 与 [Worker](backend/src/main/java/io/causelume/InvestigationWorker.java) |
| [agent/](agent/) | [调查编排](agent/investigator.py)、[示例证据与离线规则](agent/checkout_evidence.py)、[观测采集](agent/observability.py)、[可选调用链](agent/skywalking.py)、Holmes 冻结工具与回放评测 |
| [deploy/](deploy/) | 场景 Compose、数据库、只读观测、HTTPS、备份及定时任务 |
| [scripts/](scripts/) · [.github/](.github/) | 初始化、独立验收、安全构建、CI 与发布入口 |

## 源码开发与测试

快速开始运行正式发布镜像。修改源码请显式使用 [源码 Docker 构建或宿主机开发](docs/development.md)，沿用对应版本的配置和测试入口。接口契约、告警接入、数据迁移、权限、协作和历史版本均可从 [文档导航](docs/README.md) 查阅。

[贡献指南](CONTRIBUTING.md) · [问题反馈](https://github.com/WangJinyangX/Causelume/issues) · [私密安全报告](SECURITY.md)

项目自有代码和素材采用 [MIT 许可证](LICENSE)，保留原版权署名。独立外部组件及第三方依赖使用各自许可证，见 [第三方说明](THIRD_PARTY_NOTICES.md) 和正式 Release 的对应第三方源码包及 `SHA256SUMS`。
