# Lanveriq Server — Spring Boot / Gradle / PostgreSQL

**ACTIVE SOURCE · Java 25 · Spring Boot 4.2.0 · Gradle (Wrapper) · Hibernate JPA · Flyway · PostgreSQL 18.x · v0.1 NOT RELEASE READY。**

这是 Lanveriq 的唯一中央业务及安全后端。**不要新增 Maven/pom.xml、手写 JDBC DAO、平行数据库真相源、默认开放的生产 REST 或公网入口。**

## 目录作用

| 路径 | 职责 |
| --- | --- |
| `build.gradle`、`settings.gradle`、`gradlew`、`gradle/` | 唯一 Java 构建/工具链入口；开发者无需系统 Maven/Gradle |
| `src/main/java/` | Spring/JPA 业务域、登录/会话/设备、mTLS 严格身份绑定与安全拒绝 |
| `src/main/resources/` | application 默认安全设置、Flyway schema 迁移 |
| `src/test/`、`src/integrationTest/`（如存在） | 单元/隔离 PostgreSQL18 Testcontainers 集成和安全负测 |
| `tools/` | Linux/Caddy/PG18/Chromium 合成验收、回退/诊断工具；不能直接用于生产部署 |
| `build/contracts/openapi.json` | Springdoc 测试生成的真实契约；客户端生成/类型检查统一在 [Web](../web/README.md) |

## 已证明什么，仍未批准什么

真实 Ubuntu 24.04 **隔离 CI** 复验了 PostgreSQL18.7/JPA 事务、双跳 TLS1.3 mTLS、已注册合成设备的激活/心跳/库存严格 ACK，以及管理员当前组的受控 API/Chromium 页面显示。最新 [同来源 Linux 库存→Web L2](../../docs/testing/linux-readonly-os-cpu-ram-to-nextjs-l2-2026-11-24.md)。

这**不是**真实 Pop!_OS 设备、生产 CA、可信 FIDO 来源、正式管理员 WebAuthn MFA、独立 WORM、员工设备/数据授权，也不等于正式生产 Web 登录或业务端点已开放。系统安全开关默认关闭，未获授权时拒绝。

## 开发者使用

要求 JDK 25。**只在开发机/CI 中**运行：

```bash
cd apps/server
./gradlew test
# Docker/Testcontainers 在隔离条件满足时：
./gradlew integrationTest
```

Gradle 在 `apps/server` 下，不在仓库根目录。需要带数据库启动 Spring 时，必须先由 [开发环境/安装手册](../../docs/operations/installation.md) 核验独立 `lanveriq` 角色与数据库、SCRAM、隔离绑定、开关关闭和服务生命周期；不要直接把开发命令暴露到生产 LAN/WAN，也不要操作同一宿主机上其他业务的数据库/卷。

### Gradle 依赖与缓存审计

[专用审计工作流](../../.github/workflows/server-gradle-configuration-audit.yml) 使用官方 Gradle dry-run 生成待审依赖 SHA-256 元数据，并在隔离 runner 测试本地编译缓存与严格配置缓存。它不启用全局缓存，不发布应用，不自动批准候选校验文件；日常测试命令不变。已验编译可按需使用 `./gradlew --build-cache compileJava compileTestJava compileIntegrationTestJava`，正式测试不得用缓存结果替代实际执行。项目禁止 Test 任务输出缓存，配置缓存仍需按任务显式启用并严格验证。详细审核流程与实际证据以[工程标准](../../docs/development/standards.md)为准。

### 配置弃用检查

`./gradlew test` 包含 `BundledConfigurationMetadataTest`，使用实际解析依赖的配置元数据扫描五份应用 YAML（含 mTLS overlay），禁止重新引入已知弃用键；不要求启动数据库、读取私有配置或安装额外依赖。不替代真实 TLS/PG18 验收或自定义属性校验。

### 普通环境配置（dev / test / prod）

| 配置 | 使用范围 |
| --- | --- |
| [application.yml](src/main/resources/application.yml) | 公共安全基线；无默认激活的普通环境 |
| [application-dev.yml](src/main/resources/application-dev.yml) | 显式单独选择 dev；固定专用 loopback DB/角色、127.0.0.1 监听、默认 18081；数据库密码由外部配置提供，不继承 test fixture |
| [application-test.yml](src/main/resources/application-test.yml) | 现有个人开发/验收 fixture；IDEA 当前入口不变 |
| [application-prod.yml](src/main/resources/application-prod.yml) | 保留配置；无 HTTP listener、Flyway/SQL init 关闭，代码在正常 bean 创建前拒绝 prod 启动，直到独立生产批准 |
| [application-mtls.yml](src/main/resources/application-mtls.yml) | 显式专项 overlay；必须最后激活 mtls，支持 dev,mtls / test,mtls 或隔离 CI mtls；TLS1.3、loopback:8443、client-auth=need、外部秘密及原 pin |

普通环境仅 dev/test/prod；专项 mtls 可最后叠加到 dev 或 test。其他组合（含反序、prod,mtls、dev,test）拒绝启动。隔离 CI 单独使用 mtls，继续显式提供临时 DB/PKI 参数。dev 与 test 固定同一专用 loopback DB/角色，不是两个隔离数据库；dev 密码使用受保护外部 YAML 的 spring.datasource.password（兼容 LANVERIQ_DB_PASSWORD），不继承 test fixture。旧 application-local.yml、local/local-test 与两个旧 acceptance profile 已退休，旧名称拒绝启动；旧 upstream-mtls.yml 已删除，不再用 spring.config.additional-location 加载它。数据库角色隔离仍由 PostgreSqlRoleSeparationIT 显式 runtime-only 参数验证。

**prod 不是可部署模板，选择 prod 不构成生产许可；不得移除拒绝保护以尝试运行。** 任何正式生产配置、独立秘密/迁移角色、信任和网络审批另行实施。依据 [Spring Boot profiles](https://docs.spring.io/spring-boot/reference/features/profiles.html) 与 [外部化配置](https://docs.spring.io/spring-boot/reference/features/external-config.html)。

### 本机配置文件驱动（维护者要求 2026-12-08）

日常 Server 使用 `dev`，现有获批 Local Web 使用 `dev,mtls`。不再要求 IDEA 逐个维护 LANVERIQ_* 环境变量。保留五份打包配置和原有 CI/脚本兼容占位符、固定数据库/监听/Redis/TLS guard、全部默认关闭门禁；不新增打包 profile 或仓库配置目录。真实秘密只存私有外部文件，不能写入 src/main/resources 或 Git。使用 Spring Boot 原生 ConfigData，无自研 loader。

- **维护者最终选择（2026-12-08）：** 仅在现有项目 `apps/server/application-dev.yml` 直接编辑本机私有配置（文件0600），仓库根 `.gitignore` 精确忽略此路径；不新建 config 目录，不使用 XDG 额外 Server 配置文件。不要将真实秘密填入同名但被 Git 跟踪并打包的 `src/main/resources/application-dev.yml`。已有私有文件不得覆盖；创建前确认未被 Git 跟踪，迁移已批准的实际值，不打印、上传或强制添加到 Git。已有 XDG 文件如曾创建，保留原件，停止引用，不自动删除。
- IDEA 只需 Working directory=`$PROJECT_DIR$/apps/server`（不能用仓库根），Active profiles=`dev` 或 `dev,mtls`；迁移所有实际必要值后 Environment variables、VM options、Program arguments 无须项目专用设置。Spring Boot 原生默认搜索当前工作目录并加载 profile 文件，外部同名 YAML 覆盖打包默认值，无需 `spring.config.additional-location`、额外 import 或自研 loader。移除旧 profile/配置位置参数及已迁移变量；未确认值保留，不盲删。避免在工作目录放其他 application*.yml/properties 或 config/ 下冲突配置；不自动移动或删除旧文件。普通 dev 缺少有效 DB 密码、mtls 缺少有效 TLS 参数时仍拒绝启动，不回退至不安全模式。
- 下例为结构示意（不是可直接运行的证书或凭据）；将原 IDEA 已批准的实际值在本机复制到相应字段。第二个 YAML document 仅在 mtls 激活时加载，普通 dev 不开启 Console：

```yaml
spring:
  datasource:
    password: 'REPLACE_WITH_EXISTING_DB_PASSWORD'
---
spring:
  config:
    activate:
      on-profile: mtls
server:
  ssl:
    key-store: 'REPLACE_WITH_EXISTING_KEYSTORE_LOCATION'
    key-store-password: 'REPLACE_WITH_EXISTING_KEYSTORE_PASSWORD'
    trust-store: 'REPLACE_WITH_EXISTING_TRUSTSTORE_LOCATION'
    trust-store-password: 'REPLACE_WITH_EXISTING_TRUSTSTORE_PASSWORD'
lanveriq:
  agent:
    ingress:
      trusted-proxy-cert-sha256: 'REPLACE_WITH_EXISTING_APPROVED_PIN'
  console:
    auth:
      enabled: true
      origin: https://console.lanveriq.internal
  device-directory:
    enabled: true
    http-enabled: true
```

上例仅用于已批准的本机只读 Console 入口，普通 dev 的 Console/directory 仍 OFF。现有已批准 Flyway/DB 覆盖必须逐项迁移为同名 Spring 属性，不能改变现有 V35 或默认目标34、自动执行迁移、变更角色或重发证书。Redis 默认 OFF；已有独立批准的 Redis 才迁移其原密码及启用设置。禁止把旧注册/心跳/库存/管理写入/远控开关复制到此只读配置。迁移不等于本机验收；当前 PF-07 仅观察、登出及既有专用入口收尾。若私有文件或证书不可用，停止并报告脱敏错误，不启用 insecure 或自动恢复。实际属性绑定及拒绝逻辑继续由 OrdinaryEnvironmentConfigurationTest 等覆盖。

### 本机测试配置（显式 test）

维护者批准的公开、可丢弃测试数据库默认值已集中在 [application-test.yml](src/main/resources/application-test.yml)，仅适用于本机个人开发库，不是秘密或生产凭据。IDEA Working directory 为 `apps/server`，Active profiles 为 `test`，移除重复的数据库环境变量和 VM 参数。无需额外创建 YAML 或输入数据库密码。仅已获批准的双跳 mTLS 测试：Active profiles 改为 `test,mtls`，移除旧 Program arguments 中的 `--spring.config.additional-location` 指向旧文件的参数；保留原 TLS 秘密环境变量和验证参数。普通 IDEA 仍用 `test`；使用 dev 时可显式 `dev,mtls`。旧本机 `config/application-local.yml` 未被 Git 跟踪；先确认私有值已迁移至 IDEA 环境变量或受限外部秘密存储，再由维护者删除；保留 ignore 防误提交。不得移除 TLS 验证或重新生成未批准 pin。离线 `initialize-local-device.sh prepare|register` 使用同一 profile；固定 loopback JDBC、角色及监听地址，拒绝其他库、角色和生产 profile 混用。所有业务能力默认 OFF。数据库密码如需改为独立秘密，使用环境变量/受限外部配置覆盖；禁止将任何真实秘密提交 Git，退出测试阶段必须更换公开测试凭据。

同一 `application-test.yml` 中的 `lanveriq.test-credentials.admin` 记录公开可丢弃的管理员测试用户名、初始密码和设备组；bootstrap.login/group 复用配置，bootstrap.enabled=false，初始密码只供操作者查看和手动输入，不被认证服务作为万能密码使用。已有数据库账号及 Argon2id 哈希不被自动创建、覆盖或重置；若之前设置不同密码，仍以实际密码为准。真正秘密只允许环境变量或受限外部配置，禁止提交。离开个人测试阶段必须轮换公开 fixture。旧 profile 名称 `local-test` 已移除。

源码与规范： [Java 技术栈](../../docs/development/technology.md) · [工程配置](../../docs/development/standards.md) · [设备通信](../../docs/architecture/device-communication-stack.md) · [身份/准入](../../docs/architecture/enrollment-bootstrap.md) · [测试分级](../../docs/testing/strategy.md) · [当前事实](../../docs/CURRENT_STATUS.md) · [发布缺口](../../docs/planning/release-gap-register.md)。

**v0.1 NOT RELEASE READY；生产联网/采集/自动恢复/远控/生产 CA 签发均未批准。**

### 统一数据库、Redis 与日志

仅一个持久业务库 `lanveriq`、同名受限角色；dev/test 从 application.yml 继承同一 JDBC/角色，dev 外部密码、test 保留已批准的个人开发 fixture；真实业务数据进入前须审计、备份、轮换公开 fixture，禁止在持久业务库运行破坏性合成测试。旧第二注册测试库初始化入口退休，不再创建第二库；已有旧库/角色不自动删、迁、合。CI 仍使用隔离 disposable PostgreSQL 与独立最小权限角色；Agent SQLite 保留。唯一初始化入口对已有及新建本机角色校验非超级用户、无 createdb/createrole/replication/bypassrls 及无直接角色成员关系，已有 LOGIN 或启用 LOGIN 前必须有 SCRAM verifier；失败停止人工复核，不自动改角色授权或已有密码。本机开发 owner 可运行 Flyway，不是正式生产运行角色。

Redis 复用现有 `spark-redis`（默认 loopback 6379、逻辑库 0），`LANVERIQ_REDIS_ENABLED` 单一显式开关默认 false，连接由 Boot/Lettuce 管理；`lanveriq:v0_1:` 键前缀仅命名隔离，不能代替 ACL。共享实例禁止 FLUSHALL/FLUSHDB；不存登录态、权限、心跳事实或审计。项目专属 ACL 用户通过 `LANVERIQ_REDIS_USERNAME`（默认 lanveriq）和 `LANVERIQ_REDIS_PASSWORD` 外部配置；dev/test 启用时拒绝 default 或其他项目用户名，密码独立非空。实际用户及最小权限需管理员另行审核配置，不使用共享管理员密码，不自动创建或修改 ACL。真实连接及 ACL 尚待授权验收。dev/test（含 mtls 叠加）启用 Redis 时在普通 Bean 初始化前由 Boot Binder 校验实际属性：固定 loopback:6379/DB0、非空外部密码、禁用 repositories、无 URL/Sentinel/Cluster 目标替代，健康开关与业务开关一致；失败仅固定分类，不输出原始配置或异常。关闭 Redis 不要求密码或连接。

日志统一 application.yml：INFO，Boot 默认控制台格式，SQL/绑定/提取与 HTTP wire 日志关闭，Lettuce/PG JDBC WARN；无默认日志文件。如本机确需文件，先准备仅当前用户可访问的 XDG state 日志目录，再通过 Spring Boot `LOGGING_FILE_NAME` 显式指定绝对路径；滚动 10MB、7 个日周期、归档总量 100MB（不是当前文件的硬磁盘上限）。未来 prod 保留 ECS JSON stdout 格式，生产 guard 仍拒绝启动。不得记录密码、token、Cookie、私钥、CSR 原文、设备原始材料；运行日志不替代事务审计，日志级别设置不等同于已证明全部代码脱敏。依据 [Boot 日志规范](https://docs.spring.io/spring-boot/reference/features/logging.html)；参考 [Merchivra 工程规范（固定参考 SHA）](https://github.com/kunlong-luo/merchivra/blob/771fb18a31895050131b4799fcf5c59e91c646e6/docs/governance/engineering-standards.md)，保留 Lanveriq 专有安全边界与现有环境变量契约。

Redis 隔离集成验收：复用 `integrationTest`，`RedisSharedAclIT` 使用一次性官方 Redis 8.2.11 Alpine 容器和随机合成 ACL 凭据、真实 Lettuce 与现有 hint bean，验证 90 秒上限、真实过期、跨项目 GET/SET 拒绝、ACL DRYRUN 危险命令拒绝及错误认证降级。它不启动共享 `spark-redis`，不等于实际主机 ACL 验收。普通 `test` 仍不启动容器。

私有 health：现有 `bash tools/verify-local-server.sh [port]` 仅用于普通本机 HTTP 回环服务，200/JSON UP 且无组件详情，随后匿名设备列表必须 403；拒绝 curlrc、代理、跳转、非 JSON、重复字段、超限响应；不打印原文。mTLS 独立验收，不允许为探针关闭 TLS。无应用生产 Dockerfile/Compose，正式容器拓扑仍待独立批准。
