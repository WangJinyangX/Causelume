# Causelume v1.5.1

本次补丁面向使用工单、值班通知和只读调查的小型团队。数据库架构保持 Flyway V10，默认本地模式仍可离线运行。

## 值班与调查

- 同一批邮件发送期间若服务进入维护，领取下一封待发邮件时重新检查维护状态。此变更无法撤回已交给 SMTP 的邮件。
- 本队管理员可在工单页面调整处理中的优先级、重新打开已关闭的工单。导出复盘及新增改进仍需负责人或系统管理员权限。
- 诊断复核会校验评分对应的答案和评分标准。评测身份纳入 Agent 镜像配方及带哈希的完整运行依赖锁。请为新评测选择空目录，避免沿用旧评分。
- 生产配置备份纳入 Holmes 模型清单。恢复旧快照时，须从匹配的版本取回缺少的文件，并核对站点定制。

## 安装与升级

1. 按 [快速开始](https://github.com/WangJinyangX/Causelume/blob/v1.5.1/README.md#快速开始) 安装。Linux/amd64 镜像包括 app、agent、holmes，checkout 复用 agent。仅在明确配置后启用外部模型。
2. 已有环境先按 [本地说明](https://github.com/WangJinyangX/Causelume/blob/v1.5.1/docs/local-guide.md) 或 [生产接入手册](https://github.com/WangJinyangX/Causelume/blob/v1.5.1/docs/production-setup.md) 备份并验证恢复。保留项目名、数据卷、私有配置和密钥。生产样例移至 `deploy/compose/production.env.example`，实际 `production.env` 仍在根目录。
3. 核对 `SHA256SUMS` 中的项目源码、第三方对应源码和两份清单。若配置了镜像覆盖，用 `images.json` 的 `version.registryReference` 更新对应引用。重建服务后检查健康、原工单与调查记录，再验证重启持久化。异常时停止写入，用原版本和已验证的恢复点隔离核对。

[交付工作流](https://github.com/WangJinyangX/Causelume/actions/workflows/release.yml) 验证隔离环境的恢复、离线故障处理与 Holmes 回环协议。外部模型效果、真实邮件、生产观测和异地恢复取决于站点配置，须单独验收。
