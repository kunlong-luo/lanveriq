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

## 维护性查询优化（2026-12-10）

现有 AdminManagementService.changeRole 在原用户行锁查询同时读取目标 disabled_at IS NULL，去掉授予路径单独的 enabled 查询；保留 actor/target 稳定锁序、组锁、实时 Owner/session epoch 复核、目标成员及开发 lineage 检查、权限拒绝与原子审计。撤销禁用成员权限仍按原限制执行。合成 PG18 既有集成套件新增 9/7 条服务级 SQL 预算（授予/幂等，998adb4a 实际 PG18 #48453402697 强制 JUnit PASS）和实际用户锁等待时禁用目标负测，原 Owner 轮换负测复用同一测试协调代码；两新用例为现有 JUnit gate 必选。不改迁移、索引、HTTP、授权范围或生产配置，不声明延迟收益。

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
| [application.yml](src/main/resources/application.yml) | 公共安全基线；源码默认 active=dev，其他环境显式替换 |
| [application-dev.yml](src/main/resources/application-dev.yml) | 默认 dev 或显式选择；固定专用 loopback DB/角色、127.0.0.1 监听、默认 18081；继承公共密码，必要时在 dev YAML添加本机已批准可丢弃密码覆盖，不继承 test fixture |
| [application-test.yml](src/main/resources/application-test.yml) | 现有个人开发/验收 fixture；仅显式选用，不依赖 IDE |
| [application-prod.yml](src/main/resources/application-prod.yml) | 保留配置；无 HTTP listener、Flyway/SQL init 关闭，代码在正常 bean 创建前拒绝 prod 启动，直到独立生产批准 |
| [application-mtls.yml](src/main/resources/application-mtls.yml) | 显式专项 overlay；必须最后激活 mtls，支持 dev,mtls / test,mtls 或隔离 CI mtls；TLS1.3、loopback:8443、client-auth=need、外部秘密及原 pin |

普通环境仅 dev/test/prod；专项 mtls 可最后叠加到 dev 或 test。其他组合（含反序、prod,mtls、dev,test）拒绝启动。隔离 CI 单独使用 mtls，继续显式提供临时 DB/PKI 参数。dev 与 test 固定同一专用 loopback DB/角色，不是两个隔离数据库；dev 密码继承公共 spring.datasource.password（兼容 LANVERIQ_DB_PASSWORD），本机可在 dev YAML添加已有可丢弃密码覆盖；不继承 test fixture。旧 application-local.yml、local/local-test 与两个旧 acceptance profile 已退休，旧名称拒绝启动；旧 upstream-mtls.yml 已删除，不再用 spring.config.additional-location 加载它。数据库角色隔离仍由 PostgreSqlRoleSeparationIT 显式 runtime-only 参数验证。

**prod 不是可部署模板，选择 prod 不构成生产许可；不得移除拒绝保护以尝试运行。** 任何正式生产配置、独立秘密/迁移角色、信任和网络审批另行实施。依据 [Spring Boot profiles](https://docs.spring.io/spring-boot/reference/features/profiles.html) 与 [外部化配置](https://docs.spring.io/spring-boot/reference/features/external-config.html)。

### 本机配置文件驱动（维护者要求 2026-12-08）

从仓库根目录进入 `apps/server` 后，使用 Gradle Wrapper 启动：

```bash
cd apps/server
./gradlew bootRun
```

Ctrl+C 仅停止本次进程。IDEA 内可使用 Terminal 执行相同命令；从 main 类绿色按钮运行可能自动创建临时 Run Configuration，不作为规范入口。IDEA 的 Run → Edit Configurations 中删除本项目所有已保存/临时实例（先停止相关进程，核对旧配置中的必要私有值已安全保留）；不删除 `.idea` 整体、项目 SDK、Gradle 设置、其他项目的配置或真实秘密。根 `.gitignore` 忽略 `.idea/` 与 `.run/`；忽略规则不删除本机文件或已跟踪文件。使用 `git ls-files -- ':(glob)**/.idea/**' ':(glob)**/.run/**' ':(glob)**/*.run.xml'` 核对跟踪情况，不输出私有配置内容。

**最终选择：只修改现有 `src/main/resources/` 的五份 YAML。** 日常入口为 [application.yml](src/main/resources/application.yml) 和 [application-dev.yml](src/main/resources/application-dev.yml)，TLS 专项统一在 [application-mtls.yml](src/main/resources/application-mtls.yml)。 不创建 XDG Server 配置、工作目录同名覆盖、config 目录或额外 profile。`application.yml` 的 `spring.profiles.active: dev` 默认加载普通开发配置；需要已批准 Local Web 时，仅在本机将同一值改为 `dev,mtls`。**2026-12-11 维护者要求不保留任何项目 IDEA Run Configuration：** IDE 仅用于编辑、Gradle 导入及 Terminal；在 `apps/server` 运行 `./gradlew bootRun`，不保存 Spring Boot/Gradle/Application 启动配置，不传额外 profile、VM 或程序参数。旧配置内仍需使用的真实秘密必须先安全保留在受限存储，不能为了清空 IDE 而写入打包资源；若无法安全迁移，停止联调。除维护者明确批准的 mtls Web 三项默认覆盖外，不提交本机启用开关或真实秘密。Gradle 测试及隔离的无 profile 合成启动显式选择 `default` 公共基线；原 test/mtls CI 显式覆盖默认值；prod 仍拒绝启动。

公共 application.yml 单一维护 JDBC/角色/密码默认、Redis、Flyway、日志和业务默认开关；dev 只保留 loopback/18081（需要时添加实际已批准可丢弃 DB 密码，注意不要覆盖其他 spring 节点），test 仅覆盖 fixture 密码/端口及测试账户，Hikari 继承 datasource 密码；prod 保留拒绝生产所需覆盖，SQL init 继承公共 never。application-mtls.yml 由文件名选择 mtls，单一 YAML 文档，不声明 on-profile 或重复节点；仅支持标准 profile 加载，不显式 import 该文件。它单一维护全部 TLS 证书路径、密码、pin、8443、TLS1.3/client-auth=need；dev,mtls、test,mtls 和隔离 mtls 都复用原兼容占位符。仅本机联调时填入已批准可丢弃的对应值，无额外 import/路径参数。dev 不保留条件段；维护者 2026-12-11 明确要求将已登录验证的本机 Console/directory 覆盖集中到 mtls 文件，维护者随后要求去掉第二文档，直接合并现有 lanveriq 节点。公共三个开关仍 OFF；所有显式 mtls 组合默认启用这三项，独立 CI 继续显式传入原授权开关值，非 Web TLS 测试可显式覆盖 false；观察结束恢复普通 dev 并关闭开发入口。已有本机 dev TLS 覆盖迁入 mTLS 文件前保留原值，不覆盖未提交改动。保留已批准的 Flyway 覆盖，不改变现有 V35 或打包默认目标34、不新增迁移/权限/证书。Redis 默认 OFF；不复制历史心跳、注册、库存、管理写入或远控开关。

### SO-01 单 Owner 注册 HTTP（默认关闭）

隔离验收显式选择 `singleowner,mtls`。须同时启用现有 Console 登录、Enrollment Console 与客户端证书校验，另设 `lanveriq.enrollment.registration-http-enabled=true`、`lanveriq.enrollment.single-owner-id=<现有组 Owner UUID>`、`lanveriq.enrollment.single-owner-console-peer-sha256=<Console 上游客户端证书 DER SHA-256>`。此 profile 与 bootstrap、普通 dev/test/prod 和独立审批开发模式互斥。Agent 配对、激活、心跳以及目录继续使用各自的开关、TLS 和授权边界。

隔离 Console 的「离线签发用公开 CSR 复核记录」提供可交付的 JSON。独立 Linux 管理电脑上的签发工具接收这份 JSON、独立确认的设备 UUID 和 CA 证书指纹。它验证 P-256 CSR 签名及 CSR/SPKI 摘要，签发一天期单一 clientAuth 叶证书，并拒绝同一 CA/CSR 的重复输出。工具需要 Python 3 和系统 `python3-cryptography`（40 或以上），私钥放在管理员本人拥有的 0700 目录，文件为 0600 或 0400。Owner 可先用 `--check-only` 检查公开 CSR、设备 UUID、公有 CA 证书和钉扎摘要。该模式拒绝私钥参数，检查通过后显示 `PUBLIC_REVIEW_VALID_NO_ISSUANCE`。加密 PEM 使用 `--encrypted-key` 交互解锁。签发后只交回公开叶证书，保留原签发结果以防重复。Linux 真机退出条件见 [ACTIVE PLAN](../../docs/planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)。


五份 Server YAML 不保留注释；说明与本机示例集中于本 README。仅在已批准本机范围添加以下覆盖，不提交这些修改。dev 主文档如需覆盖已批准可丢弃密码或 Flyway 目标，合并进同一 `spring` 节点，仅填写实际已批准值：

```yaml
spring:
  datasource:
    password: 'REPLACE_WITH_EXISTING_DISPOSABLE_DEV_PASSWORD'
  flyway:
    target: 'REPLACE_WITH_EXISTING_APPROVED_TARGET'
```

本机 Web 登录配置已集中在 application-mtls.yml 的单一文档，不再手工追加到 dev 文件或重复编辑。选择 dev,mtls 即加载 Console 认证、规范 Origin 和设备目录三个开关；仍须既有批准的本机 PKI、数据库、Caddy 与管理员账号。普通 dev/test 保持公共默认 OFF；单独 mtls、test,mtls 同样继承专项默认，原隔离 CI 的显式开关覆盖不变；退出本机窗口时恢复 dev 并关闭开发入口。

TLS 约束：仅非生产使用既有批准材料；后端证书 DNS SAN 为 `spring-backend.lanveriq.internal`，信任库使用专用 Caddy 上游客户端 CA 而非 Agent CA，Caddy 客户端私钥仅由 Caddy 持有；Caddy 独立校验后端 CA 和主机名。HTTP/2 只在 TLS 上启用，不允许 h2c/明文。保留原有 pin 与外部秘密，不猜测或重签。

**这些文件被 Git 跟踪且参与打包。** 仓库只保留公共默认值、已批准的 mtls Web 覆盖和兼容占位符，不提交实际秘密或其他本机启用开关；本机只允许经批准的可丢弃开发值，真实/长期/共享/生产秘密仍不得进入打包资源或 Git，不使用本机修改后的资源制作发行件。已有秘密必须留在受限存储，不能为清空 IDEA 而泄露；未取得实际值或批准时不猜测。已创建的旧私有文件保留原件、停用旧配置来源，禁止自动删除或覆盖；工作目录同名文件仍保留忽略以防误提交，但不再作为推荐入口，需本机确认没有冲突覆盖。此前外部覆盖验证作为历史证据保留；新的同源 ConfigData 回归从实际打包 YAML 的合成副本测试直接编辑、dev/mtls 隔离与拒绝。实际本机启动未验证。配置治理最终 [26f8dcaf](https://github.com/kunlong-luo/lanveriq/commit/26f8dcaf33e983b1cd5f78d8f94a3be93249ca40) 8/8 CI SUCCESS（[Server](https://github.com/kunlong-luo/lanveriq/actions/runs/48212891278)、[Batch A](https://github.com/kunlong-luo/lanveriq/actions/runs/48212891482) 3/3）；前置默认 dev 092cb240 13/13。2026-12-10 核实后冻结五文件配置结构，不再新增或重复整理；实际本机启动与 PF-07 观察仍待所有人报告。

### 本机测试配置（显式 test）

维护者批准的公开、可丢弃测试数据库默认值已集中在 [application-test.yml](src/main/resources/application-test.yml)，仅适用于本机个人开发库，不是秘密或生产凭据。此为历史兼容测试 profile，不保留 IDEA 运行配置；需要已批准的 test 或 test,mtls 时由现有 profile 选择机制显式选择，真实 TLS 秘密仍由原批准的受限来源提供，不使用已退休 additional-location。日常 `./gradlew bootRun` 由 application.yml 默认 dev，需要已批准联调仅本机改 dev,mtls。旧本机 `config/application-local.yml` 未被 Git 跟踪；先确认私有值已迁移至 IDEA 环境变量或受限外部秘密存储，再由维护者删除；保留 ignore 防误提交。不得移除 TLS 验证或重新生成未批准 pin。离线 `initialize-local-device.sh prepare|register` 使用同一 profile；固定 loopback JDBC、角色及监听地址，拒绝其他库、角色和生产 profile 混用。所有业务能力默认 OFF。数据库密码如需改为独立秘密，使用环境变量/受限外部配置覆盖；禁止将任何真实秘密提交 Git，退出测试阶段必须更换公开测试凭据。

同一 `application-test.yml` 中的 `lanveriq.test-credentials.admin` 记录公开可丢弃的管理员测试用户名、初始密码和设备组；bootstrap.login/group 复用配置，bootstrap.enabled=false，初始密码只供操作者查看和手动输入，不被认证服务作为万能密码使用。已有数据库账号及 Argon2id 哈希不被自动创建、覆盖或重置；若之前设置不同密码，仍以实际密码为准。真正秘密只允许环境变量或受限外部配置，禁止提交。离开个人测试阶段必须轮换公开 fixture。旧 profile 名称 `local-test` 已移除。

源码与规范： [Java 技术栈](../../docs/development/technology.md) · [工程配置](../../docs/development/standards.md) · [设备通信](../../docs/architecture/device-communication-stack.md) · [身份/准入](../../docs/architecture/enrollment-bootstrap.md) · [测试分级](../../docs/testing/strategy.md) · [当前事实](../../docs/CURRENT_STATUS.md) · [发布缺口](../../docs/planning/release-gap-register.md)。

**v0.1 NOT RELEASE READY；生产联网/采集/自动恢复/远控/生产 CA 签发均未批准。**

### 统一数据库、Redis 与日志

仅一个持久业务库 `lanveriq`、同名受限角色；dev/test 从 application.yml 继承同一 JDBC/角色，dev 外部密码、test 保留已批准的个人开发 fixture；真实业务数据进入前须审计、备份、轮换公开 fixture，禁止在持久业务库运行破坏性合成测试。旧第二注册测试库初始化入口退休，不再创建第二库；已有旧库/角色不自动删、迁、合。CI 仍使用隔离 disposable PostgreSQL 与独立最小权限角色；Agent SQLite 保留。唯一初始化入口对已有及新建本机角色校验非超级用户、无 createdb/createrole/replication/bypassrls 及无直接角色成员关系，已有 LOGIN 或启用 LOGIN 前必须有 SCRAM verifier；失败停止人工复核，不自动改角色授权或已有密码。本机开发 owner 可运行 Flyway，不是正式生产运行角色。

Redis 复用现有 `spark-redis`（默认 loopback 6379、逻辑库 0），`LANVERIQ_REDIS_ENABLED` 单一显式开关默认 false，连接由 Boot/Lettuce 管理；`lanveriq:v0_1:` 键前缀仅命名隔离，不能代替 ACL。共享实例禁止 FLUSHALL/FLUSHDB；不存登录态、权限、心跳事实或审计。项目专属 ACL 用户通过 `LANVERIQ_REDIS_USERNAME`（默认 lanveriq）和 `LANVERIQ_REDIS_PASSWORD` 外部配置；dev/test 启用时拒绝 default 或其他项目用户名，密码独立非空。实际用户及最小权限需管理员另行审核配置，不使用共享管理员密码，不自动创建或修改 ACL。真实连接及 ACL 尚待授权验收。dev/test（含 mtls 叠加）启用 Redis 时在普通 Bean 初始化前由 Boot Binder 校验实际属性：固定 loopback:6379/DB0、非空外部密码、禁用 repositories、无 URL/Sentinel/Cluster 目标替代，健康开关与业务开关一致；失败仅固定分类，不输出原始配置或异常。关闭 Redis 不要求密码或连接。

日志统一 application.yml：INFO，Boot 默认控制台格式，SQL/绑定/提取与 HTTP wire 日志关闭，Lettuce/PG JDBC WARN；无默认日志文件。如本机确需文件，先准备仅当前用户可访问的 XDG state 日志目录，再通过 Spring Boot `LOGGING_FILE_NAME` 显式指定绝对路径；滚动 10MB、7 个日周期、归档总量 100MB（不是当前文件的硬磁盘上限）。未来 prod 保留 ECS JSON stdout 格式，生产 guard 仍拒绝启动。不得记录密码、token、Cookie、私钥、CSR 原文、设备原始材料；运行日志不替代事务审计，日志级别设置不等同于已证明全部代码脱敏。依据 [Boot 日志规范](https://docs.spring.io/spring-boot/reference/features/logging.html)；参考 [Merchivra 工程规范（固定参考 SHA）](https://github.com/kunlong-luo/merchivra/blob/771fb18a31895050131b4799fcf5c59e91c646e6/docs/governance/engineering-standards.md)，保留 Lanveriq 专有安全边界与现有环境变量契约。

Redis 隔离集成验收：复用 `integrationTest`，`RedisSharedAclIT` 使用一次性官方 Redis 8.2.11 Alpine 容器和随机合成 ACL 凭据、真实 Lettuce 与现有 hint bean，验证 90 秒上限、真实过期、跨项目 GET/SET 拒绝、ACL DRYRUN 危险命令拒绝及错误认证降级。它不启动共享 `spark-redis`，不等于实际主机 ACL 验收。普通 `test` 仍不启动容器。

私有 health：现有 `bash tools/verify-local-server.sh [port]` 仅用于普通本机 HTTP 回环服务，200/JSON UP 且无组件详情，随后匿名设备列表必须 403；拒绝 curlrc、代理、跳转、非 JSON、重复字段、超限响应；不打印原文。mTLS 独立验收，不允许为探针关闭 TLS。无应用生产 Dockerfile/Compose，正式容器拓扑仍待独立批准。
