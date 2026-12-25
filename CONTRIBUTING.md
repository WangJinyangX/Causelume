# 参与开发

欢迎提交问题和改进。先按 [README](README.md#快速开始) 启动项目，再从 [源码入口](README.md#源码阅读入口) 了解相关模块。开发环境和完整验证命令见 [源码开发与测试](docs/development.md)。

## 反馈问题

在 [Issues](https://github.com/WangJinyangX/Causelume/issues) 提供提交号或镜像摘要、复现步骤、预期与实际结果，以及相关脱敏日志。安全漏洞通过 [私密报告入口](SECURITY.md) 反馈。

## 修改与验证

从最新 `main` 创建分支，围绕一个具体问题提交改动，沿用现有命名、架构和错误处理方式。数据库变更增加新的 Flyway 迁移；修改接口或配置时同步调用方和文档。

README 的快速开始运行已发布镜像。验证本地源码修改时，使用 [源码开发与测试](docs/development.md) 中的 `deploy/compose/build.yaml` 覆盖文件或对应模块的测试命令。

提交说明用简短的祈使句描述实际变化；仓库没有额外的提交前缀或签名要求。贡献内容按 [MIT 许可证](LICENSE) 提供，直接复用第三方代码或素材时保留原许可证、版权和来源，并更新 [第三方说明](THIRD_PARTY_NOTICES.md)。

按改动范围运行检查：

| 改动 | 检查 |
|---|---|
| 前端交互 | 在 `frontend` 执行 `npm run test:unit` 与 `npm test`，覆盖路由数据和对应浏览器流程 |
| Java 业务 | `mvn -f backend/pom.xml verify` |
| Python 调查服务 | `python -m unittest discover -s agent -p "test*.py"` |
| 跨模块、迁移或部署 | 运行 [开发指南](docs/development.md#跨模块验收) 中对应的集成与验收脚本 |
| 文档 | 核对命令、链接及其与当前实现的一致性 |

流程测试使用独立数据，调查默认使用离线模式。真实模型测试由执行者配置凭据并确认费用；提交内容使用示例配置和脱敏资料。

## 提交 PR

说明解决的问题、改动后的行为和验证结果。依赖变更同步锁文件，注明引入原因。创建 PR 后检查 GitHub Actions，处理与本次改动相关的失败。完整 Verify 工作流在 PR 和合并后的 `main` 推送上运行；普通开发分支单独推送不会触发重复的完整构建，不代表已经通过 CI。候选制品与正式发布仍需独立验收。
