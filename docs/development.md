# 源码开发与测试

[快速开始](../README.md#快速开始) 使用的是正式镜像；修改当前分支源码后，可选择 Docker 构建或宿主机测试。先阅读公开 [AGENTS.md](../AGENTS.md) 与[贡献指南](../CONTRIBUTING.md)。

## Docker 源码构建

需要 Git、Python 3.13、Docker/Compose。首次新检出先执行 `python scripts/init_env.py`；已有 `.env` 不应覆盖。为开发选择未使用的 Compose 项目名、空业务卷及可用端口（示例 `causelume-dev`），不得复用实际日常环境。从当前检出的仓库根目录执行：

~~~sh
docker compose -p causelume-dev -f compose.yaml -f deploy/compose/build.yaml up -d --build --wait --wait-timeout 180 app agent checkout
~~~

这会从当前源码构建本地 `causelume-app`、`causelume-agent` 和 `causelume-checkout` 镜像，联网下载 Java/Python 构建依赖。后续相关开发操作沿用同一 `-p` 项目名及这两个 `-f` 参数，本机有覆盖文件时再显式追加 `-f compose.override.yaml`。省略构建覆盖文件会恢复使用正式发布镜像。避免把已有日常业务卷用于开发验证。

应用和观测示例的 Java 镜像使用 Maven 3.10.3 和 Temurin 21。`build-base` 阶段先更新 Alpine 系统包。`build` 阶段按服务和 POM 摘要隔离缓存，启用严格校验，忽略传递依赖引入的仓库。构建成功后在 `/src/maven-repository` 保留该 POM 对应的插件和依赖，便于与产出的 JAR 一起核对。该目录不会复制到运行镜像。验收时分别记录基础镜像、系统更新层、构建层和成品的身份与扫描结果。

两个模块各自基于 Spring Boot 父 POM，观测示例使用独立的构建上下文。更新 Tomcat 或 Maven 插件时，同步核对两个 POM。用 `mvn -f backend/pom.xml dependency:tree dependency:resolve-plugins` 检查应用依赖及插件，对示例将路径换为 `deploy/observability/example/pom.xml`。解析结果会包含站点生成等未在 `verify` 中执行的插件。插件依赖的版本约束放在 `pluginManagement` 中，不会把它们添加到应用类路径。

## 宿主机开发

需要 Java 21、Maven、Node.js 22、Python 3.13；Docker 用于集成和恢复验证。使用独立测试环境。创建 Python 虚拟环境：

~~~sh
python -m venv .venv
~~~

Windows PowerShell 激活 `.\.venv\Scripts\Activate.ps1`；Linux/macOS 可用 `source .venv/bin/activate`。激活并确保 `java`、`node`、`mvn` 在 PATH 后，从仓库根执行：

~~~sh
python -m pip install --require-hashes --only-binary=:all: -r agent/requirements.txt
npm --prefix frontend ci
cd frontend
npx playwright install chromium
npm run test:unit
npm test
cd ..
mvn -f backend/pom.xml verify
python -m unittest discover -s agent -p "test*.py"
python -m unittest discover -s scripts -p "test_*.py"
python -m unittest discover -s scripts/release -p "test_*.py"
~~~

可使用 `CAUSELUME_BROWSER` 指定本机 Edge/Chromium 可执行文件。前端交互及可复现真实合成截图见 [frontend/README.md](../frontend/README.md)。

## 跨模块验收

先完成对应 Maven 构建，再执行依赖本地 JAR 的验证命令：

~~~sh
python scripts/verify_local.py
python scripts/verify_postgres.py
python scripts/verify_backup.py
python agent/verify_observability.py
python agent/verify_alertmanager.py
python scripts/verify_candidate.py
~~~

上述脚本覆盖 API、真实浏览器、数据库迁移、告警通知、观测取证、工具协议与备份恢复。只有 `verify_postgres.py` 支持 `--maven`，`verify_local.py` 不接受此参数。 `verify_local.py` 使用临时数据库、独立测试进程，结束后关闭；自动化验收使用合成数据、Mailpit 和离线调查，不操作真实业务或通知。

完整 PR 与合并后主线 Verify 工作流另有适用检查。实际发布候选包含镜像、源码及许可和质量门禁，按 [release-1.6.0.md](release-1.6.0.md) 了解交付内容，对新版本重新核查；CI 通过不等同于实际部署。真实模型付费评测按[评测方法](agent-evaluation.md)使用单独隔离环境和授权。

## 更新调查服务依赖

使用 CPython 3.13（Linux 与 Windows x86-64、macOS）。在干净虚拟环境解析两个直接依赖 Flask 和 waitress，核对传递依赖版本、上游许可及 PyPI 发布文件摘要。更新同一份 [运行锁](../agent/requirements.txt)，保留 Ubuntu、Alpine、macOS 与 Windows 对应 wheel 的 SHA-256。使用上面的安装命令和 `python -m pip check` 复验。CI 对比 Ubuntu 安装清单与 Alpine 镜像中的实际包清单，发布时再从镜像收集对应源码。锁文件也参与评测指纹，调整后请使用新的评测输出目录。

[调查镜像](../agent/Dockerfile) 的 `python` 阶段先更新 Alpine 系统包，安装依赖和运行服务都基于这一层。`dependencies` 阶段按 SHA-256 校验 PyPI 发布的 pip 26.3.1 wheel，再按运行锁安装依赖。更新 pip 时请同时核对 wheel 地址、摘要和内置依赖。运行阶段只从安装阶段复制 `/opt/dependencies`，并移除基础镜像自带的 pip 和 ensurepip。验收时分别检查原始镜像、系统更新层、依赖安装层和运行镜像。
