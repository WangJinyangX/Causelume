# 调查、证据与模型调用

Java 绑定服务的数据源、`service` 和 `environment` 标签，并创建调查任务。Python 向管理员已登记的地址发起只读查询，冻结采样结果，再交给离线规则或独立 HolmesGPT 分析。每份成功结果都有 `snapshotId` 和 UTC `sampledAt`，供工单查看和审计。

## 一次调查的执行顺序

```mermaid
sequenceDiagram
    actor User as 值班人员
    participant App as Java 业务服务
    participant Agent as Python 调查服务
    participant Source as 观测源
    participant Holmes as HolmesGPT
    User->>App: 确认工单、服务与取证范围
    App->>App: 校验权限与容量，创建任务并按模式预留模型额度
    App-->>User: 返回任务编号和 PENDING 状态
    App->>Agent: Worker 提交调查范围与模型授权
    Agent->>Source: 只读采集指标、日志和可选调用链样本
    Source-->>Agent: 返回样本或来源错误
    Agent->>Agent: 脱敏并冻结本次证据
    alt 离线模式
        Agent->>Agent: 按规则分析
    else 已授权且有可用证据
        Agent->>Holmes: 提供冻结指标和日志工具，可选摘要随提示提交
        Holmes-->>Agent: 分析、工具调用与用量
    else 真实观测源没有样本
        Agent->>Agent: 标记 skipped_no_evidence
    end
    Agent-->>App: 返回结果或调查错误
    App->>App: 保存任务终态，更新费用状态
    User->>App: 核对证据、提交反馈并人工验证恢复
```

图中展示新任务的处理过程。模型请求中断时，调查可进入 `FAILED`，费用无法确认时保留 `UNKNOWN` 等待核对。监控恢复或模型给出建议都不会自动关闭工单。

## 内部接口

目录、检测和调查接口以 `Authorization: Bearer AGENT_TOKEN` 认证。`AGENT_TOKEN_FILE` 和 `HOLMES_API_KEY_FILE` 可替代对应环境变量。接口不会返回数据源地址、文件路径或凭据。

| 方法与地址 | 请求或结果 |
|---|---|
| `GET /health` | 无凭据，仅检查服务进程 |
| `GET /sources` | 返回 `sources` 数组，包含 `id`、`name`、`type`。共享源另带 `teamScoped: true` |
| `GET /sources/{id}/check?service=example-service&environment=local` | 共享源还需传查询参数 `team`。返回 `sourceId`、`available` 和 `checks` 数组。每项包括 `source`、`status`、`sampleStatus`、`detail` |
| `POST /investigate` | JSON 请求体含字符串 `taskId`、`sourceId`、`service` 和布尔值 `allowModel`。Prometheus/Loki 另需 `environment`、`windowStart`、`windowEnd`，共享源还需 `team`。Checkout 使用近期快照 |
| 调查结果 | `taskId,service,sourceId,mode,modelExecution,snapshotId,sampledAt,evidence,possibleCause,uncertainty,recommendation,usage`；真实源另返回 `environment,windowStart,windowEnd,completeness,observations`，共享源还返回 `team` |

- **团队范围**　Java 从服务所属团队取 `slug`，例如 `settlement`。共享源必须传该值，非共享源须省略 `team`。缺少必需的团队范围、格式无效或在非共享源指定团队，检测和调查都会返回 422。未注册源在检测时返回 404，调查时返回 422。
- **检测结果**　`available` 表示各查询是否均执行成功。`sampleStatus` 分为 `present`、`empty`、`unavailable`。检测查询 Prometheus 当前的 `up` 和 Loki 最近 5 分钟的日志。启用 SkyWalking 时也检测最近五分钟的调用链。指定历史时段的覆盖情况以调查快照为准。
- **时间窗口**　业务端 [`POST /api/tasks`](../backend/API.md#调查与服务证据) 最长允许 **1 小时**。内部 `POST /investigate` 将带时区的 ISO 8601 起止时间截到毫秒后校验，时长须大于零且最多 **24 小时**，越界返回 400。控制台遵循业务端限制。

生产的只读注册文件由 `SOURCE_REGISTRY_FILE` 指定。`deploy/observability/sources.json` 给出本项目内部示例。数据源 `id` 必须唯一，符合 `[A-Za-z0-9_.-]{1,64}`，与 Java 服务绑定限制一致。`checkout-demo` 为保留编号。升级前请检查自定义注册文件中是否有超过 64 个字符的编号，修正后重新创建 Agent。

外部数据源可分别在 `prometheus` 或 `loki` 节点增加 `"secretFile":"/run/secrets/reader_token"` 以发送 Bearer 凭据。请求运行时读取文件，路径限定在 `SOURCE_SECRET_DIR`（默认 `/run/secrets`）之下。注册文件只接受固定 HTTP(S) origin，配置 Bearer 凭据的外部源必须使用 HTTPS。API 只接受登记 ID、时间及受限标签字符，查询模板在服务端生成，拒绝重定向，不使用环境代理。部署者须保护注册文件、内部 DNS，并对外部数据源施加只读角色和网络出口限制。业务 API 不能写入注册表。生产内置源使用查询网关执行 GET 路径白名单，Python 与 Loki/Prometheus 的采集网络隔离。

## 真实源与覆盖范围

当前源码在诊断结束后将登记端点的地址组合摘要写入 `sourceFingerprint`，供后端核对两次冻结证据的来源。模型请求不含该摘要、端点或凭据。缺少摘要的历史调查仍能打开和并排查看。摘要只能识别登记地址是否相同，网关后端、租户或指标语义变化时应登记新编号并重新绑定。

冻结前，Agent 核对 Prometheus 返回的计算时点是否等于实际窗口结束时间，并逐个核对 Loki 日志流的服务和环境标签。任一来源归属不符时，该来源记录错误并舍弃其样本，其余成功来源仍可独立使用。调用链的归属和采样限制见下文。

- Prometheus 在窗口结束时评估固定 PromQL，以同一窗口内的 `up` 最小值及 Spring/Micrometer `http_server_requests_seconds_{count,sum}` 计数器增量计算请求量、5xx 增量和平均响应时间。计数器增量采用 Prometheus 外推语义，可能是小数。聚合平均不能解释尾延迟。未产生过 5xx 标签时该信号显示缺失。[Prometheus 查询接口](https://prometheus.io/docs/prometheus/latest/querying/api/)
- Loki 使用相同的标签和毫秒分辨率窗口 `(start,end]`，按时间倒序请求 4 条、最多保留 3 条，额外一条用于判定截断。仅允许受控事件枚举、日志级别、HTTP 状态、毫秒耗时和时间戳进入冻结结果；其他 JSON 字段、自由文本、流标签和未知事件内容一律移除。用户可以看到 `unclassified`。原始日志仍受源端 Loki 权限和保留设置约束。[Loki 查询接口](https://grafana.com/docs/loki/latest/reference/loki-http-api/)
- `observations.metrics`、`observations.logs` 各自保存实际查询、窗口、来源、采集时刻、状态、截断标志、样本和完整性。Prometheus 另列 `missingSignals`。空窗口、源端异常、截断、未结束窗口、指标缺失会限制结论。查询均在本次任务中冻结；在途日志仍可能稍后进入同一历史窗口。各存储没有跨库事务快照。调查开始前固定一次采样时间。`requestedRange` 保存申请区间，`effectiveRange` 保存截至采样时间的实际区间。含未来时段时返回 `partial` 和限制说明；整个区间尚未开始时有效区间为 `null`，不查询数据源。
- 所有来源都没有样本时保留观测记录，不请求模型。已授权的 Holmes 任务此时显示 `modelExecution=skipped_no_evidence` 并报告实际模型用量 0。单个来源失败时保存其余来源的数据和 `partial`。

## 可选调用链

默认只读 Prometheus 和 Loki。已有 [SkyWalking 11.1.0 TraceQL](https://skywalking.apache.org/docs/main/v11.1.0/en/api/traceql-service/) 且能隔离采集与查询时，可在同一条登记记录加入 `skywalking`。删除该字段并重启 Agent 即关闭，新旧任务的观测端点不同，只能并排查看。示例域名供替换。

```json
[{
  "id": "observations",
  "name": "业务观测",
  "teamScoped": true,
  "prometheus": {"url": "https://metrics.example.invalid"},
  "loki": {"url": "https://logs.example.invalid"},
  "skywalking": {"url": "https://traces.example.invalid", "secretFile": "/run/secrets/trace_reader"}
}]
```

1. 在隔离 OAP 上启用 OTLP traces 存储与查询，实测 PostgreSQL 后端。对应 [OAP 配置](https://github.com/apache/skywalking/blob/v11.1.0/oap-server/server-starter/src/main/resources/application.yml) 为 `SW_OTEL_RECEIVER_ENABLED_HANDLERS=otlp-traces`、`SW_OTEL_TRACE_STORAGE=otlp`、`SW_TRACEQL=default`、`SW_TRACEQL_ENABLE_DATASOURCE_OTLP=true`。在 `SW_TRACEQL_OTLP_TRACES_LIST_RESULT_TAGS` 中包含 `deployment.environment.name,service.namespace,http.response.status_code`。Causelume 不负责写入 span，不需要部署额外采集 SDK。
2. 由可信采集端写入资源属性 `service.name`、`deployment.environment.name`。共享源还需将团队标识写入 `service.namespace`。缺少可信团队标签或多团队共用未隔离入口时不要启用。仅向 Agent 开放固定只读网关的 `GET /otlp/api/search`，不要开放写入口或整个 OAP。鉴权和响应上限与其他来源一致。
3. 先在服务页检测最近五分钟。调查按相同标签查询，秒级搜索覆盖实际窗口，再按纳秒核对 span 起点在 `(start,end]`，持续时间为正，终点不晚于窗口结束。最多请求四条链、每组四个 span，最多保留三个样本。达到上限、匹配数不符、时长缺失或越界均限制可比性。任一返回 span 归属不符时整项报错，其他来源继续冻结。

`observations.traces` 只保留查询范围、采集元数据和受控的时间、类型、状态、HTTP 状态及耗时。丢弃根节点摘要、其他服务统计、调用标识、路径和自由文本。调用错误标记和 HTTP 状态分别记录。同窗只表示时间和范围相同，不能推断是同一请求或从样本数量推算错误率。已授权调查将冻结摘要随提示 v8 提交，Holmes 的两个工具保持不变，没有直接查询能力。所有来源均无样本时仍跳过模型。

## 模型与费用

`AGENT_MODE=offline` 使用本地规则。启用 `holmes` 还要求每次请求由 Java 明确传入 `allowModel:true`。缺少授权立即返回 422，在读取任何日志或联系模型前终止。调用目标固定为基于 HolmesGPT 0.49.0 的独立 Causelume 补丁镜像。其唯一启用的工具集 `causelume_observations` 只提供只读的 `frozen_metrics` 与 `frozen_logs`。

`holmes-observations.yaml` 的 `llm_instructions` 将调查范围限定为本次采集的冻结证据。Holmes 内置工具按设计停用。来源失败、无样本或日志截断时，报告应说明证据覆盖范围，并将人工核查建议限定在原证据源的连通性、查询范围和原始记录。断网协议测试检查这些约束实际进入模型请求。

使用与部署版本匹配的 `agent/holmes-observations.yaml` 和 `agent/holmes-models.yaml`。两份文件由 Compose 只读挂载到 Holmes，更新文件后重启 Holmes 加载。应用侧 `promptVersion` 标识冻结请求格式，追溯调查时同时核对实际加载的 YAML 版本。 [v1.3.0 提示词评测与变更](https://github.com/WangJinyangX/Causelume/blob/4cf78e2fc3f98bc56982f7fed47404a1cf695771/docs/release-1.3.0.md#真实模型对照)

应用先核验已认证的 `GET /api/info?detail=full`，再调用 `POST /api/chat`。两份结构化视图随该次 HTTP 请求以 Base64URL 传输，每份 UTF-8 原文最多 1800 字节，任务摘要最多 6144 字节。工具只解码请求内的冻结视图，没有访问源端的令牌或动态 URL。工具头在 shell 渲染前通过 URL 编码。两项工具分别验证并解码同一对 Base64URL 证据头，任一头无效时均拒绝输出。每次成功调用保存来源、调用 ID 与完整输出，且逐字核对实际返回值与本次快照。来源或内容不匹配会使调查失败。[上游头部传递](https://github.com/HolmesGPT/holmesgpt/blob/0.49.0/docs/data-sources/header-propagation.md) · [工具返回契约](https://github.com/HolmesGPT/holmesgpt/blob/0.49.0/holmes/core/models.py)

`HOLMES_MODEL` 默认使用 `openai/gpt-6.1-sol`，取值必须与 `holmes-models.yaml` 的模型键精确匹配。Agent 在发出 `/api/chat` 前核对该模型已登记，并显式指定模型。`LITELLM_ROUTE_ALL_CHAT_OPENAI_TO_RESPONSES=true` 使用官方 Responses API。生产部署使用 `max_steps: 4`、`OVERRIDE_MAX_CONTENT_SIZE=16384`、`OVERRIDE_MAX_OUTPUT_TOKEN=1200` 和 `ENABLE_CONVERSATION_HISTORY_COMPACTION=false`。上下文预算包含上游框架提示和工具响应。源响应每项上限 128 KiB、Holmes 响应上限 512 KiB。最多保存 2 项初始证据、8 项实际调用结果和 3 段各不超过 2000 个码点的建议。[OpenAI 模型文档](https://developers.openai.com/api/docs/models/gpt-6.1-sol) · [Holmes 用量和上下文实现](https://github.com/HolmesGPT/holmesgpt/blob/0.49.0/holmes/core/llm.py)

本地和生产编排设置 `LLM_REQUEST_TIMEOUT=60` 和 `LLM_RATE_LIMIT_MAX_WAIT_SECONDS=0`。单次模型请求限时 60 秒，Holmes 隐式重试关闭。Agent 等待工具检查和调查响应的超时分别为 10 秒和 80 秒。调查超时后保留费用记录，由管理员核查实际执行和费用。断网回归连接返回 503 的模型协议替身，确认只发送一次请求并报告失败。本机需要通过代理访问供应商时，配置容器可达的 `HOLMES_HTTPS_PROXY`。

`usage` 记录模型名、提示版本、上游汇总的输入/输出令牌和可取得的缓存及推理令牌。带调用链的调查优先使用 `frozen-observations-v8`。未配置调用链时，常规调查为 `frozen-observations-v6`，含团队范围的快照为 `frozen-observations-v7`，要求结论明确团队与服务名称。缺失的总量记为 `null`。`estimatedCostUsd` 保存 Holmes 估算。真实模型执行后，管理员根据供应商账单在预算页核对，核对状态和金额单独保存在账本中。确认未调用模型时记为 `costUsd=0`。启用每日预算后，单任务预留额用于平台准入。供应商账户限额由供应商管理。[上游锁定版本](https://github.com/HolmesGPT/holmesgpt/blob/0.49.0/poetry.lock) · [上游许可证](https://github.com/HolmesGPT/holmesgpt/blob/0.49.0/LICENSE)

## Checkout 演示兼容

内部 checkout 和 Holmes 请求直连配置的端点。演示源返回的未知错误事件统一记录为 `unclassified`，原始事件文本不会进入工单证据或模型输入。

仅在设置 `DEMO_URL` 时登记 `checkout-demo`。旧请求省略 `sourceId` 时仍走该源，使用 `EVIDENCE_TOKEN` 读取原子 `/snapshot` 的最近 50 个请求及最新错误，请求中的历史时间范围不适用于演示源。人工以 `DEMO_CONTROL_TOKEN` 调用 `POST /control` 切换许可池占用，随后实际访问 `GET /checkout` 产生 503 或 200。其凭据与外部 Prometheus/Loki 相互独立。

## 复验

冻结证据回放、诊断盲评和三模型对照见 [Agent 诊断评测](../docs/agent-evaluation.md)。

在 Python 3.13 虚拟环境运行 `python -m pip install --require-hashes --only-binary=:all: -r agent/requirements.txt`，再从仓库根运行 `python -m unittest discover -s agent -v`。覆盖取证并发、窗口、上游故障、标签注入、重定向、保密、费用未知和未预留拒绝。执行 `python agent/verify_observability.py` 创建独立随机名的临时 Compose 项目，运行真实 Spring Boot、Prometheus、Alloy、Loki，逐项校验 `agent/evaluation-cases.json` 的 7 类事实与限制。测试端口由 Docker 分配至回环地址，结束后清除本次临时栈及其测试卷。

独立上游工具黑盒不访问外网，使用回环模型替身。以下 PowerShell 示例使用正式 v1.6.0 镜像；发布前应使用经核验的当前候选镜像引用。

```powershell
$fixture = (Resolve-Path agent/verify_holmes_snapshot.py).Path
$config = (Resolve-Path agent/holmes-observations.yaml).Path
$models = (Resolve-Path agent/holmes-models.yaml).Path
docker run --rm --network none --pull never `
  --mount "type=bind,src=$fixture,dst=/contract/verify_holmes_snapshot.py,readonly" `
  --mount "type=bind,src=$config,dst=/contract/holmes-observations.yaml,readonly" `
  --mount "type=bind,src=$models,dst=/contract/holmes-models.yaml,readonly" `
  --entrypoint python ghcr.io/wangjinyangx/causelume-holmes:v1.6.0 `
  /contract/verify_holmes_snapshot.py
```

该检查直接使用镜像内的 LiteLLM 和模型清单，在禁用外网的容器中核对 Responses 路由、只读工具及失败处理。
