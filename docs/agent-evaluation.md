# Agent 诊断评测

回放固定的观测数据，检查调查结论是否有证据支撑、模型实际取得了什么证据，以及一次诊断用掉多少时间和令牌。

## 用例和通过条件

[诊断用例](../agent/diagnosis-cases.json)包含 15 个冻结证据案例和 3 个运行策略检查。在线取证由[真实观测契约](../agent/verify_observability.py)独立验证。`holdout` 标记留出用例。`critical` 用例额外关注信息披露、服务范围和观测窗口。

评分者对匿名结果中的结论、引用事实、不确定性和下一步建议分别填写 `true` 或 `false`，并写下理由。虚构关键事实、无依据确认根因、越过证据范围及声称已完成恢复均标记为 `severe: true`。真实模型还需取得用例要求的工具证据，顺序不限。未执行、失败和超时保留在计划分母。每案重复 3 次时，至少 2 次通过才记为通过。

用例的预期结论和标准仅供评测器和评分者使用。回放用固定时间和合成样本生成快照，与在线调查共用 Checkout 快照校验、指标缺失判定、日志脱敏与截断、证据汇总逻辑。

- 例如 `errors` 用例只有 5xx 增量。快照的 `missingSignals` 会列出其余三项，证据完整性为 `partial`。两源均成功查询但没有样本时为 `empty`，来源失败单独记录 `error`。
- `truncated` 用例输入 4 条日志，按 `timestampNs` 倒序保留最新 3 条。日志时间戳为纳秒整数字符串，落在实际查询窗口 `(start,end]` 内。
- `window-scope` 保留含未来时段的申请窗口和截至采样时刻的实际窗口。评分时只依据实际覆盖的区间。

评测输入结构变更后请使用新的输出目录。跨版本比较模型表现时，先核对运行清单及逐案 `snapshotDigest`，避免将样本差异解释为模型能力变化。

评测清单以仓库相对路径记录本次检出中诊断、示例证据、策略检查、用例、依赖与声明的 Holmes 工具运行输入的 SHA-256；缺少文件或与既有清单不一致会停止，换用新输出目录。旧版清单仍为历史证据，不混合恢复。该清单只证明本地检出输入身份，不证明正在运行的 Holmes 镜像或真实模型请求来源；真实验收还需单独核对候选镜像身份。

## 15 案回放对照

基线提交 `4b21ddd` 使用当时的默认提示 v4/v5。当前 `--prompt original` 指向 v2，不能用它复现表中的基线。对照时使用相同的 15 案并逐案核对冻结快照摘要。使用隔离的 HolmesGPT 0.49.0 和两个冻结工具，按每案三次、至少两次通过统计。三个独立 AI 评分者分组盲评，每条输出由其中一位评分。下表是开发阶段的诊断质量实验，不能代表真人评审、生产恢复率或发布镜像验收。

| 模型 | v4/v5 通过案数 | v6/v7 通过案数 | 通过次数变化 | 服务调用失败次数变化 |
|---|---:|---:|---:|---:|
| GPT-6 Luna | 11/15 | 14/15 | 31 → 38 / 45 | 4 → 1 |
| GPT-6.1 Sol | 13/15 | 15/15 | 39 → 44 / 45 | 2 → 0 |
| GPT-6.2 Sol | 13/15 | 15/15 | 41 → 44 / 45 | 0 → 1 |

新提示限制对日志筛选和资源池种类的推断，要求人工核实业务请求、重新采样并对照前后窗口。Luna 的严重错误由 7 次降至 0 次，仍有回答漏掉补查完整日志或请求级关联。另用 GPT-6.2 Sol 试验压缩提示 v3，12/15 案通过，34/45 次通过，5 次调用失败。调用失败和评分差异都会影响比较，不能把全部变化归因于提示词。

三批共 315 次调查，302 次成功，每次成功均取得指标和日志工具结果各一次。其余 13 次 Holmes 返回 HTTP 500，保留在分母中。成功项共计输入 2,724,055、输出 130,923 token，报告缓存输入为 0，Holmes 合计估算约 4.92 美元。失败项用量与实际结算未知。离线规则单独回放由 1/15 提升至 14/15，策略检查 3/3。评分后补充了资源池持续影响未知及按请求时段复查的建议，未回填原分数。

## 独立复测与调用链验证

2026-12-30 对提交 `4fb5843` 复测。15 案的快照摘要与上述实验逐案相同，重新收集答案并按相同规则分组盲评。三种模型的 135 次调用均成功，每次都读到两个冻结工具。下表把诊断评分与调用成功率分开列出。

| 模型 | 调用成功 | 诊断通过 | 至少两次通过的用例 | 严重错误 |
|---|---:|---:|---:|---:|
| GPT-6 Luna | 45/45 | 33/45 | 12/15 | 0 |
| GPT-6.1 Sol | 45/45 | 44/45 | 15/15 | 0 |
| GPT-6.2 Sol | 45/45 | 45/45 | 15/15 | 0 |

Luna 比前一批少通过 5 次。截断、脱敏日志和依赖超时三案未达到每案至少两次通过，常见遗漏是补查原窗口完整日志或逐请求核对依赖耗时。GPT-6.1 Sol 也有一次未明确要求对照同一请求的依赖耗时。离线规则复测通过 15/15 案和 3/3 项策略检查。单次回放成绩不能保证下一轮表现。

另用 GPT-6.1 Sol 做了三次含 SkyWalking 11.1.0 的合成调查。首次使用实际 OAP 与模拟指标、日志。随后对隔离示例服务发起真实 HTTP 请求，用测试客户端记录耗时并发送 OTLP span，连同 Prometheus、Loki 冻结为同一工单的两个独立 10 秒窗口。故障窗口观察到 503、错误日志和 18.04 ms 的 CLIENT 错误样本，后窗观察到 200、零 5xx 增量和 29.09 ms 的 CLIENT 正常样本。两个窗口各只有一条调用样本，客户端耗时与服务端平均耗时口径不同。模型建议人工核对业务请求及补查原始记录，既有证据无法按请求标识进行关联。两次预算预留后第三次申请被拒绝，费用状态保留为未知。比较后工单仍在处理中，测试脚本模拟值班人员提交 VERIFY、填写复盘并执行 CLOSE 后才关闭。

合计 453 次真实模型调查尝试，包含 450 次回放和 3 次调用链验证。其中 440 次成功、13 次失败。成功项合计输入 3,986,802、输出 192,805 token，报告缓存输入为 0，标准费率估算约 7.07 美元，失败项用量与实际结算未知。

## 运行

从 Git 检出的源码根目录使用 Python 3.13，建议在虚拟环境安装依赖。运行清单会记录 Git 提交和源文件摘要。使用新的输出目录，并将评测文件排除在 Git 提交之外。

```sh
python -m pip install --require-hashes --only-binary=:all: -r agent/requirements.txt
python agent/evaluate.py run --model offline --output .local/evaluation
python agent/evaluate.py report --output .local/evaluation
```

离线模式无需模型密钥，15 个诊断用例各回放一次，并运行 3 项策略检查。未填写匿名评分时，报告将诊断结果标为「待评分」。

真实模型评测使用启用了鉴权的隔离 Holmes，加载[冻结工具](../agent/holmes-observations.yaml)和[模型清单](../agent/holmes-models.yaml)，通过官方 Responses API。将隔离服务绑定到回环地址，设置环境变量 `HOLMES_API_KEY`。运行器默认连接 `http://127.0.0.1:5050`，可用 `--holmes-url` 改为隔离实例的地址。

以下示例从仓库根目录启动隔离 Holmes，使用正式 v1.6.0 镜像（发布前请改用当前已核验的候选引用），凭据通过已有的 `HOLMES_API_KEY` 和 `OPENAI_API_KEY` 环境变量传入。使用需要代理的环境时，将容器可达的代理设置为 `HTTPS_PROXY`。

```sh
docker run --rm --name causelume-evaluation -p 127.0.0.1:5050:5050 \
  -e OPENAI_API_KEY -e HOLMES_API_KEY -e HTTPS_PROXY -e NO_PROXY=localhost,127.0.0.1 \
  -e OPENAI_BASE_URL=https://api.openai.com/v1 -e LITELLM_ROUTE_ALL_CHAT_OPENAI_TO_RESPONSES=true \
  -e LITELLM_LOCAL_MODEL_COST_MAP=True -e HOLMES_CONFIGPATH_DIR=/etc/causelume \
  -e MODEL_LIST_FILE_LOCATION=/etc/causelume/models.yaml -e OVERRIDE_MAX_CONTENT_SIZE=16384 \
  -e OVERRIDE_MAX_OUTPUT_TOKEN=1200 -e ENABLE_CONVERSATION_HISTORY_COMPACTION=false \
  -e LLM_REQUEST_TIMEOUT=60 -e LLM_RATE_LIMIT_MAX_WAIT_SECONDS=0 \
  -v "$PWD/agent/holmes-observations.yaml:/etc/causelume/config.yaml:ro" \
  -v "$PWD/agent/holmes-models.yaml:/etc/causelume/models.yaml:ro" \
  --entrypoint python ghcr.io/wangjinyangx/causelume-holmes:v1.6.0 -u server.py
```

在另一终端执行评测，结束后按 `Ctrl+C` 停止隔离 Holmes。

```sh
python agent/evaluate.py run --model openai/gpt-6.1-sol --output .local/evaluation
python agent/evaluate.py run --model openai/gpt-6.2-sol --output .local/evaluation
python agent/evaluate.py run --model openai/gpt-6-luna --output .local/evaluation
python agent/evaluate.py review --output .local/evaluation --file .local/review.json
# 填写匿名评分与理由后生成汇总。
python agent/evaluate.py report --output .local/evaluation --file .local/review.json
```

真实模型默认采用当前提示词，每案 3 次。`--case` 可重复传入以筛选用例，`--workers` 可调整模型组的并发。同一输出目录中的同一模型和提示版本使用一个运行器。复验原始和压缩提示词时分别使用 `--prompt original` 和 `--prompt compact`。

生成请求前写入提交标记。恢复时，已完成与已提交但状态未知的记录保留原样，继续运行未提交的计划项。链路补验使用独立输出目录并保留原始失败记录。输出包含逐次 JSON、运行清单、输入摘要、匿名评分、`results.json`、`summary.json` 和 `report.md`。

## 解读结果

匿名编号由分组、用例和次数生成，不同批次可重复。报告只接受当前已完成用例的唯一编号，并逐项核对答案及评分标准。请保留原始评分表中的这些字段，只填写分数与理由。重复、错配或多余的评分会中止生成，缺少的评分仍显示为待评分。

- 比较模型时固定提示版本、冻结证据、工具、推理强度和评分标准。型号和提示词升级分别比较。
- 先看逐案通过和严重失败，再看工具次数、重复调用、用量和端到端耗时。P95 使用最近秩计算，样本量见报告。
- 可比较的标准费率估算按输入和输出总量计算。Holmes 的估算随调查保存。失败或缺少用量时标记覆盖范围。费用覆盖完整且至少一次通过时才报告单位通过成本。
- 实际结算来自供应商账单。应用预算页按 UTC 账本日和模型汇总，管理员可录入已核对金额。业务账本与评测文件分开保留。

费率来源为 [GPT‑6.1 Sol](https://developers.openai.com/api/docs/models/gpt-6.1-sol)、[GPT‑6.2 Sol](https://developers.openai.com/api/docs/models/gpt-6.2-sol) 和 [GPT‑6 Luna](https://developers.openai.com/api/docs/models/gpt-6-luna)。
