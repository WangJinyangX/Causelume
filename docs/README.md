# 文档导航

首次体验从[快速开始](../README.md#快速开始)进入，使用离线模式完成[一次 503 故障调查与恢复](../README.md#完成一条故障流程)。

## 使用与部署

| 目标 | 入口 |
|---|---|
| 本地使用、配置、升级、排错 | [本地使用指南](local-guide.md) · [手动体验](local-guide.md#手动体验) |
| 选择部署方式、核对上线条件 | [单机运维手册](operations.md) · [Linux 生产接入](production-setup.md) |
| 迁移 H2 到 PostgreSQL、管理账号与 MFA | [账号与数据迁移](../backend/STORAGE.md) |
| 接入指标、日志、团队告警和邮件 | [观测接入](../deploy/observability/README.md) · [多团队配置](production-setup.md#同一组织内的多团队接入) · [告警与通知](../backend/ALERTING.md) |
| 处理工单、邀请协作、验证恢复和复盘 | [工单与复盘](../backend/INCIDENTS.md) |

## 架构与开发

- 从[系统架构](../README.md#系统架构)和[源码阅读入口](../README.md#源码阅读入口)追踪工单到调查的调用链。
- 查阅 [API 契约](../backend/API.md)、[权限与故障处理](../backend/SECURITY.md)和[前端说明](../frontend/README.md)。
- [构建与测试](development.md) · [参与开发](../CONTRIBUTING.md) · [私密报告安全问题](../SECURITY.md)

## Agent 与模型评测

- [调查服务](../agent/README.md)说明取证范围、冻结快照、工具调用与费用状态。
- [诊断评测](agent-evaluation.md)说明如何回放固定样本、匿名评分和比较成本。[模型与预算](production-setup.md#模型和预算)说明如何配置真实调查。

## 版本与历史验收

**版本 v1.6.0** · [变更与升级](release-1.6.0.md) · [版本和附件](https://github.com/WangJinyangX/Causelume/releases/tag/v1.6.0)

[v1.5.1 变更与升级](release-1.5.1.md) · [v1.5.1 附件](https://github.com/WangJinyangX/Causelume/releases/tag/v1.5.1)

[v1.5.0 验收记录](https://github.com/WangJinyangX/Causelume/blob/7483f9809e34e579a6cb9a5fe754c041314dadfd/docs/release-1.5.0.md) · [v1.5.0 附件](https://github.com/WangJinyangX/Causelume/releases/tag/v1.5.0)

[v1.4.0 验收记录](https://github.com/WangJinyangX/Causelume/blob/7483f9809e34e579a6cb9a5fe754c041314dadfd/docs/release-1.4.0.md) · [发布附件](https://github.com/WangJinyangX/Causelume/releases/tag/v1.4.0) · [历史镜像摘要](https://github.com/WangJinyangX/Causelume/releases/download/v1.4.0/images.json)

维护者可查看[两阶段镜像工作流](https://github.com/WangJinyangX/Causelume/actions/workflows/release.yml)。历史记录中的命令、模型分数和部署条件仅适用于对应版本。

<details>
<summary>展开历史版本与阶段记录</summary>

旧报告和[历史截图](https://github.com/WangJinyangX/Causelume/tree/4cf78e2fc3f98bc56982f7fed47404a1cf695771/docs/images)保存在 v1.4.0 发布时的 Git 快照中。

- [v1.3.1 冻结工具与镜像补丁](https://github.com/WangJinyangX/Causelume/blob/4cf78e2fc3f98bc56982f7fed47404a1cf695771/docs/release-1.3.1.md) · [v1.3.0 三模型对照与镜像验收](https://github.com/WangJinyangX/Causelume/blob/4cf78e2fc3f98bc56982f7fed47404a1cf695771/docs/release-1.3.0.md)
- [v1.2.2](https://github.com/WangJinyangX/Causelume/releases/tag/v1.2.2) · [v1.2.0](https://github.com/WangJinyangX/Causelume/releases/tag/v1.2.0) · [v1.1.1](https://github.com/WangJinyangX/Causelume/releases/tag/v1.1.1) · [v1.1.0 真实模型补验](https://github.com/WangJinyangX/Causelume/blob/4cf78e2fc3f98bc56982f7fed47404a1cf695771/docs/release-1.1.0.md)
- [v1.0.3 安全修复与模型验收](https://github.com/WangJinyangX/Causelume/blob/4cf78e2fc3f98bc56982f7fed47404a1cf695771/docs/release-1.0.3.md) · [v1.0.2 告警重投与镜像分发](https://github.com/WangJinyangX/Causelume/blob/4cf78e2fc3f98bc56982f7fed47404a1cf695771/docs/release-1.0.2.md) · [v1.0.1 请求重投](https://github.com/WangJinyangX/Causelume/blob/4cf78e2fc3f98bc56982f7fed47404a1cf695771/docs/release-1.0.1.md) · [v1.0.0 源码发布](https://github.com/WangJinyangX/Causelume/blob/4cf78e2fc3f98bc56982f7fed47404a1cf695771/docs/release-1.0.0.md)
- [小团队交付](https://github.com/WangJinyangX/Causelume/blob/4cf78e2fc3f98bc56982f7fed47404a1cf695771/docs/team-release-2026-11-06.md) · [个人版验证](https://github.com/WangJinyangX/Causelume/blob/4cf78e2fc3f98bc56982f7fed47404a1cf695771/docs/personal-release.md) · [状态核验](https://github.com/WangJinyangX/Causelume/blob/4cf78e2fc3f98bc56982f7fed47404a1cf695771/docs/status-2026-11-06.md) · [实施记录](https://github.com/WangJinyangX/Causelume/blob/4cf78e2fc3f98bc56982f7fed47404a1cf695771/docs/implementation.md) · [早期验收](https://github.com/WangJinyangX/Causelume/blob/4cf78e2fc3f98bc56982f7fed47404a1cf695771/docs/verification.md) · [增量审查](https://github.com/WangJinyangX/Causelume/blob/4cf78e2fc3f98bc56982f7fed47404a1cf695771/docs/review-2026-11-06.md)

</details>
