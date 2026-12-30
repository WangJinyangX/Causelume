# 本地使用与部署配置

请先确认 v1.6.0 已正式发布并附有 `images.json` 和 `SHA256SUMS`，再按[快速开始](../README.md#快速开始)安装。预发布期间请使用[最近正式版](https://github.com/WangJinyangX/Causelume/releases/latest)及其配套文档。

本地安装需要 Git、Python 3.13、Docker 与 Compose，目标平台为 Linux/amd64。Windows Docker Desktop 使用 Linux 容器，Linux x86-64 使用 Docker Engine；ARM64 和 macOS 不是本次实际宿主验收范围。本地离线示例无需域名、SMTP 或模型密钥。

首次启动前可用 `git --version`、`python --version`、`docker version`、`docker compose version` 确认工具可用。

## 手动体验

与一次自动 503→200 验收不同，这条流程让你亲自从正常请求体验角色协作，仍只使用演示或独立测试实例。

1. 浏览器打开 [Checkout 示例请求](http://127.0.0.1:18761/checkout)，确认返回 200，生成一条供调查采样的请求。
2. 用 `admin` 登录业务控制台，创建 checkout 工单，填写「核对 checkout 服务状态」，在详情点击「分派」，选择 `operator` 并填写处理说明。
3. 用 `operator` 登录，从「我的待处理」打开工单，开始处理并发起调查。核对预览中的服务、离线模式与近期快照。接入 Prometheus/Loki 的服务可确认或修改取证窗口。完成后查看来源、冻结证据、可能原因和限制。
4. 再次请求 checkout，确认返回 200。点击「验证恢复」，按真实结果填写依据；验证通过后「关闭并复盘」，填写影响、起止、原因和不确定性。自己的改进项在工作台继续跟进。

服务配置运行手册后可从工单详情直接打开。需要交班时，授权管理员可转派处理中或已验证的工单。工单协作、恢复和复盘的更多规则见 [工单 API](../backend/INCIDENTS.md)。

真实接入后的告警由 Alertmanager 去重，按服务归属自动或人工派工；恢复监控信号不会自动关闭工单。平台以人工验证和证据作为闭环条件，跨队共享指定调查而非开放整队数据。更多见[观测接入](../deploy/observability/README.md)与[告警及通知](../backend/ALERTING.md)。

## 已有部署与本机配置

已有 `.env` 时跳过初始化；脚本不会覆盖现有配置。升级前备份数据库并在副本上验证迁移。使用与原部署相同的 Compose 项目名、实际业务卷与必要覆盖文件。更新经验证的镜像后重新创建容器。业务数据库中原有账户仍然有效。

默认 `compose.yaml` 引用 v1.6.0 镜像。可在本机 `.env` 设置 `APP_IMAGE`、`AGENT_IMAGE`、`HOLMES_IMAGE` 为对应 Release 的不可变摘要，仓库前缀使用 `ghcr.io/wangjinyangx/`，保留镜像名和 `@sha256:` 后的完整摘要。需与同一版的源代码、工具 YAML 和 Compose 文件一起使用。

本机配置可写入 Git 忽略的 `compose.override.yaml`；默认 Compose 自动合并，使用 `-f` 时显式列出所有需要的覆盖文件。已有部署的每条命令沿用完整原 `-p` 项目名或已明确配置的默认名；本地文档的示例均使用独立 `causelume-demo`，不得与原日常环境共用。停止后不删除业务卷。仅在恢复原已创建完整组、并确认对应配置仍有效时，使用相同参数的 `docker compose start`。若首次安装、配置或镜像变化则使用 [快速开始](../README.md#快速开始) 或适用升级命令。不同部署的项目名、卷、配置保持一致，避免将新建空数据库误当作恢复。

[账号与数据迁移](../backend/STORAGE.md) · [运维手册](operations.md) · [正式版本验收与限制](release-1.6.0.md)

## 可选真实模型

默认 `AGENT_MODE=offline`。希望使用 HolmesGPT 时，在本机 `.env` 设置 `OPENAI_API_KEY`、`AGENT_MODE=holmes`、`COMPOSE_PROFILES=holmes`，并同步检查本机覆盖文件中的模式。默认模型为 `openai/gpt-6.1-sol`；修改前核对 [本版模型清单](../agent/holmes-models.yaml)。若本机通过代理访问供应商，使用容器可达的 `HOLMES_HTTPS_PROXY`。

从同版部署根目录运行：

~~~sh
docker compose -p causelume-demo up -d --no-build --wait --wait-timeout 240 app agent checkout holmes
~~~

账号、模型密钥只在本机私有配置或正式部署的受限 secret 文件中使用，不提交日志或凭据。配置每日预算和单次预留同时填写 `MODEL_DAILY_BUDGET_USD` 和 `MODEL_RESERVATION_USD`，二者留空不设置平台每日限额。

Holmes 仅使用冻结指标和日志工具，只有 Java 授权且存在可用证据时才联系外部模型；无证据、请求失败、中断、用量未知分别记录。实际费用可能发生，平台管理员在「模型预算」按 UTC 日查看用量、估算及已对账金额。实际费用以供应商账单核对。详细边界见 [Agent 设计](../agent/README.md#模型与费用) 和[模型评测](agent-evaluation.md)。

## 常见问题

| 情况 | 处理 |
| --- | --- |
| 没有 `python` 命令 | Windows 可用 `py -3.13`；其他已安装环境可用 `python3`。 |
| 初始化提示已有文件 | 跳过初始化，保留原 `.env`。 |
| 端口占用 | 按需调整 `.env` 的 `APP_PORT` 或 `CHECKOUT_PORT`；验收脚本用 `--app`、`--checkout` 对应新访问地址。 |
| 服务没有 healthy | 用 `docker compose -p causelume-demo logs --tail 100 app agent checkout` 查看脱敏启动日志，核对实际配置及镜像获取连接，不直接删除旧业务卷。 |
| 启用真实邮件或模型 | 按对应接入配置、明确外部成本和测试边界；离线本地示例不要求这些服务。 |

正式 Linux 单机部署需要独立 PostgreSQL、HTTPS、必要的 secret 文件、SMTP 等实际配置。观测接入、外部团队标签、模型预算、异地备份、防火墙及机外探测详见 [接入手册](production-setup.md)，并在实际部署逐项完成[部署检查](operations.md#部署检查)，不要混用本地演示和生产命令。
