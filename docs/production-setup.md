# Linux 单实例小团队接入手册

首次部署请从[主机准备](#首次主机准备)开始。已有实例先看[发布与升级](#发布与升级)，确认备份和回退方案。多个团队共享观测后端时，在开放接入前完成下方配置。

## 同一组织内的多团队接入

升级后的现有服务和账号归入默认团队。平台管理员可以管理全局账号、团队、权限和数据源绑定。团队管理员负责本队成员、服务设置与派工。移除成员时可指定本队接手人。尚未交接的工单出现在待分派队列，改进项可在原工单内重派。

共享观测后端时，在平台管理的 Prometheus 采集配置与 Loki 写入端加上 `team`，其值使用团队固定标识。将对应源注册为 `"teamScoped": true`，然后由平台管理员为每队服务重新绑定。检测和取证都使用 `team`、`service`、`environment` 三个条件。共享后端的所有访问入口均需配置团队范围，包括默认团队使用的入口。采集端要保证标签来源可信，禁止队内被观测服务替其他团队设置该标签。默认团队仍可使用独立的旧数据源。Checkout 演示源仅在配置了 `DEMO_URL` 的环境中可用。

### 让同名服务的告警进入各自团队

仓库的[告警规则](../deploy/observability/service-alerts.yml)和[默认接收器](../deploy/observability/alertmanager.yml)面向默认团队。只在采集端增加 `team` 仍会让不同团队的同名服务在 5xx 规则中合并。下面以 `settlement` 和 `catalog` 两个团队为例，沿用原有 `primary` 接入处理默认团队告警。

**1. 保留聚合标签。** 在主机的 `deploy/observability/service-alerts.yml` 中将 `ServiceHttpErrors` 的 `expr` 替换为下式。其他面向多团队的聚合规则也要保留 `team`。平台自身的单团队指标按原有归属处理。

```promql
sum by (team, service, environment) (increase(http_server_requests_seconds_count{status=~"5..",service!=""}[5m])) >= 3
```

**2. 登记接入。** 在受限的 `secrets/` 目录准备 `alertmanager-registry.json`。将两个占位值分别替换为不同的 24–256 位可打印 ASCII 随机令牌（不含空格），且与默认令牌不同。另将每个令牌单独写入同目录下对应的 `settlement.token`、`catalog.token` 文件。保管和挂载方式沿用[首次主机准备](#首次主机准备)的权限约束，确保容器可读，禁止提交实际凭据。

```json
[
  {"id": "settlement", "team": "settlement", "token": "<替换为结算团队令牌>"},
  {"id": "catalog", "team": "catalog", "token": "<替换为目录团队令牌>"}
]
```

将下面的配置合并到 `deploy/observability/compose.site.yaml`，保留已有的服务、网络和挂载。所有生产命令显式指定 `--project-directory .`，因此文件路径相对于运行命令的仓库根目录。

```yaml
services:
  app:
    environment:
      ALERTMANAGER_REGISTRY_FILE: /run/secrets/alertmanager_registry
    secrets: [alertmanager_registry]
  alertmanager:
    secrets: [settlement_token, catalog_token]
secrets:
  alertmanager_registry: {file: ./secrets/alertmanager-registry.json}
  settlement_token: {file: ./secrets/settlement.token}
  catalog_token: {file: ./secrets/catalog.token}
```

**3. 按团队路由。** 在主机的 `deploy/observability/alertmanager.yml` 中保留默认接收器和原有等待时间，将 `team` 加入分组键，并按标签选择对应接入。完整示例如下。

```yaml
route:
  receiver: causelume
  group_by: [team, alertname, service, environment]
  group_wait: 10s
  group_interval: 30s
  repeat_interval: 4h
  routes:
    - receiver: settlement
      matchers: ['team="settlement"']
    - receiver: catalog
      matchers: ['team="catalog"']
receivers:
  - name: causelume
    webhook_configs:
      - url: http://app:8080/api/integrations/alertmanager/primary
        max_alerts: 100
        send_resolved: true
        http_config:
          authorization:
            type: Bearer
            credentials_file: /run/secrets/ALERTMANAGER_TOKEN
  - name: settlement
    webhook_configs:
      - url: http://app:8080/api/integrations/alertmanager/settlement
        max_alerts: 100
        send_resolved: true
        http_config:
          authorization:
            type: Bearer
            credentials_file: /run/secrets/settlement_token
  - name: catalog
    webhook_configs:
      - url: http://app:8080/api/integrations/alertmanager/catalog
        max_alerts: 100
        send_resolved: true
        http_config:
          authorization:
            type: Bearer
            credentials_file: /run/secrets/catalog_token
```

**4. 验证归属。** 用下方命令检查合并配置。按发布流程加载配置后，在隔离环境给两队各登记一个相同 `service`、`environment` 的服务。先仅让一个团队达到阈值，确认另一队没有工单。再让两队分别触发和恢复，核对工单、证据及恢复记录各自独立。

```sh
docker compose --project-directory . --env-file production.env -f deploy/compose/production.yaml -f deploy/compose/observability.yaml -f deploy/observability/compose.site.yaml config --quiet
```

新增接入要求 `labels.team` 等于所绑定的团队标识。缺失或不符时，该条告警被拒收为 403。默认接入允许省略 `team` 或填 `default`，因此应在发送前核对各团队告警的实际标签。批量拒收与排查见[告警与通知](../backend/ALERTING.md)。

### 部署目录变更与版本升级

从旧布局迁移时先保护生产配置和加密备份。新版本把原 `deployment/` 配置归入 `deploy/`，生产与观测 Compose 位于 `deploy/compose/`。如主机存在定制的 `deployment/observability/compose.site.yaml` 或采集配置，在新版本对应目录手工合并并核对，不覆盖旧值、数据卷或外部网络；重新检查 Compose 使用原项目名、配置路径和有效挂载。备份、恢复和心跳 systemd 服务也需使用新版本单元文件重新安装并 `daemon-reload`，之后核对执行目录及定时器状态。回退时使用旧版本对应的部署文件、单元文件与备份，不只切换镜像。

### 从 V9 升级与回退

先停止旧应用的写入并确认没有进行中的操作。H2 保存可校验的冷备、逻辑导出和旧镜像摘要。PostgreSQL 使用现有加密备份流程保存数据库和部署配置，在独立实例验证恢复。启动候选版后检查 V10、默认团队成员、原业务记录及一个旧工单的详情和调查读回。启用团队接入前，用两个同名服务验证各自的告警和证据。

如果验收失败且尚未恢复业务写入，停止新应用，从升级前备份恢复到独立数据卷或数据库，使用旧镜像启动并确认读回，再切换。V10 库需搭配 V10 应用。恢复写入后的回退需先保护升级后业务变更，再决定恢复时点。

## 首次主机准备

1. 安装维护中的 Linux、Python 3.13、Docker Engine 和 Compose v2，启用主机时间同步。工作目录设为 /opt/causelume。Python 用于配置初始化及发布脚本；运行 app/agent 镜像无需宿主 Java、Maven 或 Node。发布脚本还会从源码构建备份/恢复维护镜像，需保留完整源码及联网构建条件。
2. 防火墙只向外开放 SSH（限制来源）及 80/443。PostgreSQL、Agent、Holmes、Prometheus、Loki、Alertmanager 与管理指标端口通过内部网络访问。
3. 获取待部署镜像所对应的正式 Tag 完整源码。当前页为 v1.6.0 部署布局；仅在该版本正式发布后使用对应正式 Tag。旧版 `v1.4.0` 请使用 [该 Tag 的生产接入手册](https://github.com/WangJinyangX/Causelume/blob/v1.4.0/docs/production-setup.md) 及其根目录 Compose 文件，镜像地址按现有账号前缀调整。不得将不同版本的源码部署布局与镜像混用。将 `deploy/compose/production.env.example` 复制为仓库根目录的 `production.env`。以专用部署用户运行 `python scripts/init_production.py`。Linux 上 `secrets/` 权限为 0700，其他宿主用户无法遍历。内部凭据文件权限为 0444，Compose 按服务授权单独只读挂载，使容器中不同 UID 能读取所需文件。备份服务另有整个目录的归档权限。将该目录置于部署用户控制、未公开共享的路径下。
4. 从 [Releases](https://github.com/WangJinyangX/Causelume/releases) 下载对应正式版本的 `images.json`。v1.6.0 使用当前账号的镜像地址；旧版 [v1.4.0 的原始镜像清单](https://github.com/WangJinyangX/Causelume/releases/download/v1.4.0/images.json) 保留了迁移前的地址，使用 v1.4.0 时仅调整账号前缀为 `ghcr.io/wangjinyangx/`，保留组件名和摘要。将 `images.app.version.registryReference`、`images.agent.version.registryReference` 分别填入 `APP_IMAGE`、`AGENT_IMAGE`，将清单中的 `commit` 填入 `APP_RELEASE`。启用 Holmes 时，将 `images.holmes.version.registryReference` 填入 `HOLMES_IMAGE`。部署其他版本时使用该版本 Release 的镜像清单。
5. 编辑外部凭据及域名，先检查 Compose 配置，再运行发布脚本。已有 `deploy/observability/compose.site.yaml` 时，检查命令也需显式合并该文件，见[多团队示例](#让同名服务的告警进入各自团队)。部署依赖的角色、数据库和内部网络由配置创建。

~~~sh
docker compose --project-directory . --env-file production.env -f deploy/compose/production.yaml -f deploy/compose/observability.yaml config --quiet
sh scripts/release.sh
~~~

平台与被监控项目共用主机时，按实际采集量测量内存、CPU、IO及磁盘增长，再调整配置中的资源上限。示例服务提供可复现故障，接入实际项目后可按需停用。

<details>
<summary>维护者发布新版本：两阶段镜像工作流</summary>

镜像工作流仅支持手动触发；创建源码 Tag 或 Release 不会推送镜像。第一次将 `candidate_run_id` 留空，向 `evidence_certificate` 传入收件人的公开 RSA X.509 证书（PEM 文件整体编码为单行 Base64）。私钥留在受控离线环境。工作流使用 OpenSSL 3 预验收件证书，执行构建、全部严重级别扫描、离线闭环并采集对应源码，输出保留七天的 `release-candidate`。

同次运行保留固定基础镜像、安装及构建阶段、验收辅助服务和三份成品的 Trivy 报告与 CycloneDX 清单。成品原有的全等级检查独立执行。工作流校对直接继承的有序层和跨阶段复制内容，按白名单密封原件。单独下载的 `build-reports-<尝试编号>` 只用于复核，失败或部分完成的尝试不能晋级。

晋级前在受控目录核对附件摘要、`candidate-SHA256SUMS` 和 `build-index.json` 中的提交、运行、尝试编号、证书与密文摘要。用 `openssl cms -decrypt -binary -inform DER -in build-reports.cms -recip public.pem -inkey receiver.pem -out reports.tar.gz` 解密。核对每个成员的 SHA-256、`run.json` 的平台、镜像身份、复制记录、工具与数据库时间，以及三份原始报告与 `candidate-metadata.json` 的一致性。原件可能含敏感匹配，禁止上传明文或放进构建目录。逐项检查公告、许可和对应源码，采用可用修复并复验，保留不适用证据和暂时无法修复的风险。缺少必要报告、身份不符或已有门禁失败时停止晋级。

同一提交所需 CI、候选和对应源复核通过后，先以该提交和版本标签建立 GitHub 预发布。用版本说明准备正文，注明镜像尚未晋级。上传候选的 `causelume-v<版本>-third-party-sources.zip` 和 `source-manifest.json`，核对匿名下载的摘要。附件覆盖三份镜像所有分发层中的 Alpine 配方和补丁，包括后续升级替换的旧版本。核对 `alpineLayers`、`distributedPip` 和最终运行环境的区别。

再次触发并填写成功候选运行 ID 和 `evidence_certificate`。工作流在推送镜像前检查版本标签、公开预发布状态和两个对应源附件的匿名下载摘要。`stage_release` 控制是否在晋级验收通过后追加项目源代码 ZIP、`images.json` 和 `SHA256SUMS`。追加前复查发行 ID、标签提交与两个源附件，追加后核对五个附件的摘要。禁止覆盖已有附件或移动标签。

晋级运行机会单独构建备份工具和观测示例，并核实验收容器实际使用的镜像。按上述方式下载并解密本次 `promotion-reports-<尝试编号>`，核对两个辅助构建的基础镜像、安装阶段、Maven 输入、复制内容和验收服务。比较候选与晋级的差异，保留两次运行各自的原件。核对报告、全部附件和镜像后，将同一预发布转为正式发行并恢复版本说明。

晋级时加载原镜像，核对 config 摘要和有序解压层，推送完整提交号及 `v版本` 两个标签，不覆盖同标签的不同内容、不重新构建。随后实际拉取默认 Compose 镜像并运行离线闭环。

发布包为 `causelume-app`、`causelume-agent` 和 `causelume-holmes`，均位于 `ghcr.io/wangjinyangx`。维护者将对应源码及校验材料随版本 Release 发布，以 `images.json` 关联实际镜像，完成公开获取、真实接入及约定日常环境验收。普通使用者直接获取已发布版本，不需要执行这段流程。若另有经确认的私有目标，其访问权限与登录要求另行核对；不改变既定公开包的可见性。

</details>

## 域名和 HTTPS

APP_DOMAIN 填域名，不带 https://；非标准端口需显式设置相应入口。ACME_EMAIL 填证书维护邮箱。DNS A/AAAA 必须指向可达主机，80/443 应从外部到达 Caddy。APP_PUBLIC_ORIGIN 由编排生成，生产会话强制 Secure 与 MFA。

首次登录从部署主机的 `secrets/APP_ADMIN_PASSWORD` 和 `secrets/APP_OPERATOR_PASSWORD` 分别取得初始密码。进入账户安全绑定验证器、保存单次恢复码，再设置通知邮箱。已有数据库的密码通过账户维护操作修改。部署使用专用模型密钥，已公开或共享过的密钥先完成轮换。

在实际域名下检查证书链、HTTP跳转、MFA/恢复码、退出登录和停用会话，并从机外验证访问结果。

## SMTP 与通知

production.env 配置 SMTP_HOST、SMTP_PORT、SMTP_USERNAME、SMTP_FROM，secrets/SMTP_PASSWORD 填服务商授权凭据。填写外部凭据时可临时 `chmod u+w secrets/SMTP_PASSWORD`，写入后重新运行 `python scripts/init_production.py` 还原权限；脚本保留现有值。其他外部凭据采用相同步骤。默认使用587端口并要求 STARTTLS、校验证书主机名，connect/read/write 各5秒超时。服务商使用465隐式TLS时，在主机 compose.site.yaml 的 app.environment 中配置 SPRING_MAIL_PROPERTIES_MAIL_SMTP_SSL_ENABLE="true"、STARTTLS_ENABLE="false"、STARTTLS_REQUIRED="false"（三个完整属性均保留 MAIL_SMTP 前缀），SSL_CHECKSERVERIDENTITY 保持开启；按服务商文档选择协议。收件邮箱在账户安全页维护。SMTP_RECIPIENT_DOMAINS 留空时使用 SMTP_FROM 的域。使用专用邮件供应商域发件时，按部署审批填写逗号分隔的收件域。邮件中的工单详情需登录后查看。

投递过程有站内记录。临时拒绝按10秒、1分钟、5分钟最多重试三次；明确永久拒绝终止，发送结果不明不自动重发。管理员在通知中心的「邮件投递管理」查看失败与未知记录。人工重发可能产生重复，需填写依据。

Mailpit用于本地SMTP协议和业务记录测试。配置服务商后，验证实际收件、垃圾邮件归类和发送限额。

## 真实应用与观测

部署配置位于 deploy/observability。为应用增加 Prometheus/Micrometer 入口和日志采集路径，统一 service/environment 标签。Prom 抓取配置、Alloy 文件路径及标签可以用配置接入。注册数据源仅由服务端维护，服务目录只选择批准的 sourceId。不同 Compose 项目接入时使用 [专用网络和只读日志卷示例](../deploy/observability/README.md)，主机配置保存为 deploy/observability/compose.site.yaml，发布脚本会自动加载并随备份保存。

生产 Agent 通过查询网关访问数据源；该网络没有 Loki 写入端点直连。网关仅允许固定 GET 查询与健康路径，实际查询仍受标签、时段、记录数和响应上限约束。数据库及模型密钥不进入浏览器。

内置网关未开放调用链查询。生产 Agent 仅接入内部 backend 和 query 网络。使用站点专用 Compose 覆盖文件让只读网关在 query 网络可达，仅向 Agent 挂载独立的 trace_reader 凭据，不要为此开放通用出网。已有独立、按团队隔离的 SkyWalking 查询网关时，按[可选调用链](../agent/README.md#可选调用链)登记只读地址，重建 Agent 后先检测，再核对一份已结束窗口的脱敏样本。启用前评估额外存储、查询资源和保留周期。关闭时移除该字段、重建 Agent，确认检测只列出原有两源。已冻结的历史样本仍按原任务权限可见。

服务编辑绑定环境、sourceId、serviceLabel 与负责人，先做连接检测。随后触发一次受控实际故障，验证告警、邮件、调查和人工恢复。告警恢复不会自行关闭工单。没有样本或来源不可达时应保留失败/不完整证据。

## 模型和预算

默认 `AGENT_MODE=offline`。准备有效凭据后，将 `OPENAI_API_KEY` 写入专用 secret，设置 `AGENT_MODE=holmes` 和 `COMPOSE_PROFILES=holmes`。重建相应容器后，从工单人工发起。先由数据所有者批准服务和来源标识、时间窗口、指标与脱敏事件的外发，核对供应商留存和费用限制。启用调用链后，v8 提示还会携带限量冻结摘要。先另行批准摘要外发，未获批准时保持离线或关闭调用链接入。

在 `production.env` 用 `HOLMES_MODEL` 选择模型，默认 `openai/gpt-6.1-sol`。取值必须与部署版本的模型清单键完全一致。更改后沿用当前生产 Compose 文件及覆盖配置，重新创建 Agent。上下文限制为 16384，输出限制为 1200，最多 4 步。 [模型清单](../agent/holmes-models.yaml) · [调查调用契约](../agent/README.md#模型与费用)

`MODEL_DAILY_BUDGET_USD` 留空时，应用不限制每日额度，仍写入待核对的费用记录。需要启用每日预算时，同时填写 `MODEL_DAILY_BUDGET_USD` 和 `MODEL_RESERVATION_USD`。Java 在提交事务中写入模型调用授权，切换至 Holmes 模式前创建且没有授权记录的任务仍会被 Agent 拒绝。平台管理员在「模型预算 → 按模型统计」查看当天 UTC 账本日的调用、输入和输出 token、估算及已记录的实际费用，再按供应商账单核对未知费用。

## 初始化和启用异地备份

数据库、恢复库与备份工具使用同一 PostgreSQL 18.7 Bookworm 镜像摘要。更新镜像前先保留当前摘要和可用快照，确认数据目录与挂载未变。备份工具使用 restic 0.20.0。已有 0.19.1 仓库应先在隔离副本上检查旧快照，恢复到空数据库并核对数据与权限。回退演练还要用原版工具读取新快照。不要对现有仓库重复初始化。

配置 RESTIC_REPOSITORY、RESTIC_PASSWORD 和存储服务凭据。仓库应位于独立于该主机的位置，凭据权限只覆盖专属备份前缀。仓库加密密码和恢复操作说明另存离线副本，避免主机丢失后无法解密。

首次初始化专属仓库，已有仓库跳过 init：

~~~sh
docker compose --project-directory . --env-file production.env -f deploy/compose/production.yaml --profile maintenance build backup
docker compose --project-directory . --env-file production.env -f deploy/compose/production.yaml --profile maintenance run --rm backup init
docker compose --project-directory . --env-file production.env -f deploy/compose/production.yaml --profile maintenance run --rm backup
~~~

备份在共享暂存卷上使用flock互斥，重叠任务返回失败，正在生成的备份保持原状。获得锁后注册退出清理，普通成功和失败路径都清除暂存明文；强制终止遗留的暂存用于排查，恢复使用通过归档摘要和隔离恢复校验的完整恢复集。恢复使用单事务导入，并重新撤销业务账号对迁移历史的写权限。

备份包含一致 pg_dump、摘要和版本记录。定时备份记录配置的 APP_RELEASE。升级前备份从当前或已停的旧 app 容器读取镜像摘要，记录为 `pre-upgrade:<旧镜像摘要>`；使用标签启动的旧容器记录实际镜像 ID。旧 app 容器已移除时标记 `pre-upgrade:unknown`。每个快照的 `/config` 包含备份当时的 production.env、两份生产 Compose 文件、heartbeat.env、secrets/、deployment/（包括主机定制的采集目标、日志标签和数据源）及 `agent/holmes-observations.yaml` 和 `agent/holmes-models.yaml`。恢复旧快照时若缺少模型清单，先从对应版本源码取回并核对站点定制项。配置归档沿用旧的 `/config/deployment/` 与 `compose.production.yaml`、`compose.observability.yaml` 名称；新布局还在归档的 deployment/compose/ 中保存对应文件。灾难恢复时以快照所对应的发布版本为准，将配置按该版本的路径放回发布目录（新版本为 `deploy/` 与 `deploy/compose/`），再运行密钥初始化脚本校正权限并保留恢复值。配置内容敏感，即便是加密归档也需限制访问。工作卷使用固定暂存文件；restic历史快照不自动prune。保留/清理先预览并按所有者确认的策略执行。

安装 deploy/systemd 中 causelume-backup.service、causelume-backup.timer，启用后每12小时触发。BACKUP_HEARTBEAT_URL 指向独立的备份检查，只有备份与仓库校验成功后才发送心跳。

## 隔离恢复和回退

~~~sh
docker compose --project-directory . --env-file production.env -f deploy/compose/production.yaml --profile restore build restore-check
docker compose --project-directory . --env-file production.env -f deploy/compose/production.yaml --profile restore run --rm restore-check
docker compose --project-directory . --env-file production.env -f deploy/compose/production.yaml --profile restore stop restore-postgres
~~~

恢复任务只连接独立 restore 网络的临时PostgreSQL。它先校验加密仓库和归档摘要，恢复到独立库，使用迁移角色建表并验证应用角色可读取核心业务表计数。scratch数据库与恢复目录使用临时内存存储，较大备份应提前调整容量。脚本不会替换在线数据库。

首次和每月使用同一流程演练，并检查关键工单、证据和反馈。主机灾难恢复时，从备份恢复配置和secret到受限路径，初始化独立角色，恢复匹配版本数据库，通过应用登录/只读/API验证后再切换入口。使用异地仓库在新主机上演练，记录最近可恢复时间与恢复耗时，核对RPO24小时、RTO2小时的目标。

数据库已应用新迁移后，旧镜像是否可用取决于兼容性。回退需采用已验证的兼容版本或一整套恢复集，保留原失败现场。

## 机外探测

初始化脚本从 deploy/systemd/heartbeat.env.example 创建 /opt/causelume/heartbeat.env，保留已有值。填真实 PUBLIC_HEALTH_URL、EXTERNAL_HEARTBEAT_URL，权限0600。DISK_CHECK_PATH 指向实际 Docker 数据目录（用 docker info --format 检查 DockerRootDir），MIN_FREE_DISK_KIB 默认为5 GiB。安装 causelume-heartbeat.service/timer，按服务商要求设置周期和宽限。探测脚本先检查主机该分区空间、公网TLS/数据库健康，再发送心跳；任何检查失败都不发送成功心跳。应用容器的磁盘指标覆盖其工作目录所在文件系统，其他宿主分区按路径单独检查。备份年龄由独立备份心跳的周期和宽限监控，需在机外服务设定不超过24小时的告警窗口。

在独立于平台主机的探测服务中配置通知，覆盖整机停电或网络中断。分别停止平台和备份心跳，确认告警能送达。

外部资源配置完成且首次手工备份/恢复通过后，安装并启用定时任务：

~~~sh
sudo install -m 644 deploy/systemd/causelume-*.service deploy/systemd/causelume-*.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now causelume-backup.timer causelume-restore.timer causelume-heartbeat.timer
systemctl list-timers 'causelume-*'
~~~

启用后，用 `journalctl -u causelume-backup.service`、`journalctl -u causelume-restore.service` 检查结果，并验证机外服务的漏心跳通知。

管理员可在控制台「备份与恢复」查看最近一次执行结果、最近一次成功时间和最后一次备份心跳发送状态。升级后，维护镜像需要按上面的命令重建，状态会在下一次维护任务完成后出现。生产 Compose 的 `recovery-status` 卷仅保存脱敏状态，应用以只读方式挂载。若备份距最后一次成功已超过 24 小时，页面会标记超期。实际漏报通知、收件人及整机断联由机外服务验收。

## 发布与升级

切换前保存旧的镜像摘要、来源注册表、站点 Compose 覆盖、密钥和模型配置。单独保护 Prometheus、Loki、Alloy 和 Alertmanager 数据卷及外部 OAP 的恢复点。应用的 PostgreSQL 备份不包含这些数据。回退到 v1.5.1 时还原旧注册表和站点挂载，旧 Agent 会拒绝包含 `skywalking` 字段的注册表。重建服务后检查来源检测、旧任务权限与历史证据。

每次升级先核对目标 Release 的 `images.json`、安全扫描与数据迁移结果。脚本先按当前源码构建备份/恢复维护镜像，失败时不停止业务。随后停止app进入备份窗口，备份失败时保留停机状态且不执行迁移，由操作者排查后恢复。应用升级时，独立migrate任务先完成迁移及权限收紧，运行进程不持迁移密码。切换代码和 production.env 前，保留与旧版本对应的配置快照。release.sh 按 Compose 解析出的 PostgreSQL 数据卷名称判断是否首装。无卷且无运行中的数据库时直接拉取；有卷、数据库正在使用该卷时，即便 app 已停也先执行加密备份，备份成功后才拉取并更新。若数据库已停或挂载不匹配，脚本在拉取和迁移前中止。用旧版本兼容的 PostgreSQL 恢复数据库服务，核对挂载和数据后再执行升级。维护中安排停止业务写入，检查未知调查与通知。发布后核对历史数据和MFA，记录实际使用提交和镜像摘要。定期扫描依赖与镜像，补丁更新重跑直接影响的恢复与业务验收。

## 镜像发布权限排障

发布工作流使用仓库 GITHUB_TOKEN 的 packages:write 权限，镜像附带本仓库 source/revision 标签。若 GHCR 返回 denied，由包所有者在 GitHub Packages 的包设置中核对关联仓库为 WangJinyangX/Causelume，并在 Manage Actions access 中授予该仓库 Write。具体步骤见 [GitHub官方权限说明](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry)。凭据通过GitHub Secrets或标准输入提供，发布流程保留安全扫描；推送成功后，从发布工作流的 `release-manifest` 制品取得 `images.json`，将其中的完整摘要引用填入生产配置。
