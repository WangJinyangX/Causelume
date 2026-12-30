# Causelume v1.6.0

## 恢复前后证据对照

在同一工单选择两次完成的调查，查看来源、实际采样窗口、指标和日志。两次任务分别校验权限。只有来源、服务、环境、团队、查询口径和窗口长度一致，时间有序且不重叠，证据完整时才计算差值。Checkout 的近期采样、零请求、查询失败或缺失信号会显示限制。5xx 减少不能单独证明故障已恢复，仍需人工验证、关单和复盘。

Prometheus 和 Loki 仍是默认观测来源。可选的 [SkyWalking 接入](https://github.com/WangJinyangX/Causelume/blob/v1.6.0/agent/README.md#可选调用链) 仅经固定只读网关取得同一窗口的限量摘要。启用模型前须获得摘要外发授权。HolmesGPT 仍只有两个冻结工具。应用不会把模型接到生产查询接口，也不会授权模型更改工单状态。

[诊断评测](https://github.com/WangJinyangX/Causelume/blob/v1.6.0/docs/agent-evaluation.md)记录了合成故障、三种真实模型的重复回放与评分限制。模型调用成功和诊断通过分别统计。调用链联调样本不足以估计生产恢复率。

## 安装、升级和回退

1. 确认版本已转为正式发布且附件齐全后，按 [快速开始](https://github.com/WangJinyangX/Causelume/blob/v1.6.0/README.md#快速开始) 安装。Linux/amd64 发布 App、Agent 和 Holmes 镜像，Checkout 复用 Agent。默认离线。核对附件 `SHA256SUMS` 和 `images.json`，如配置了镜像覆盖，更新为对应的 `version.registryReference`。
2. 已有环境按[本地说明](https://github.com/WangJinyangX/Causelume/blob/v1.6.0/docs/local-guide.md)或[生产手册](https://github.com/WangJinyangX/Causelume/blob/v1.6.0/docs/production-setup.md)保留旧镜像摘要、卷、私有配置和密钥。在隔离环境恢复备份，核对历史工单、调查、权限和重启持久化。保留项目名和原始挂载。
3. 本次更新了 Java 与 Python 构建环境、备份工具和可选观测栈。另行备份观测卷并演练旧数据读取与回退。PostgreSQL 备份不包含观测卷或外部 OAP。启用新调用链后回退到 v1.5.1 时，一并恢复旧的来源注册表和站点配置。旧 Agent 会拒绝带 `skywalking` 字段的配置。
4. 出现异常先停写，使用已验证的备份和旧镜像在隔离环境核对。真实邮件、外部模型、站点观测和异地恢复取决于站点配置，需分别验收。

## 交付检查

[交付工作流](https://github.com/WangJinyangX/Causelume/actions/workflows/release.yml)在晋级前核验成品身份，并单独保留基础镜像、构建阶段和验收辅助镜像的扫描原件。成品检查不覆盖所有上游工具及操作系统公告。使用方应按实际启用的组件和版本复核上游安全更新。
