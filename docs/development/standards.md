> **2026-11-22 ACTIVE RULE LINKS:** [Engineering playbook](../governance/engineering-playbook.md), [DoD](../planning/definition-of-done.md), [CURRENT_STATUS](../CURRENT_STATUS.md), and [release gaps](../planning/release-gap-register.md) govern future work. Old component status is historical; production OFF. v0.1 NOT RELEASE READY.

# Monorepo 目录与工程约定（2026-12-03 当前源码）

**当前仓库已包含可编译代码**，不再是只有文档的脚手架。主线：
- `apps/server/`：Java 25/Spring Boot 4.2.0/Gradle Groovy，Hibernate/JPA + Flyway + PostgreSQL 18；API/Agent 入口仍需要逐项安全验收。
- `apps/agent/`：Rust/Cargo、SQLx SQLite/Reqwest/mTLS 源码；运行时仍为空闲循环，不能宣称实际注册或采集已上线。
- `apps/web/`：**唯一主线前端**，Next.js 16.4.5 App Router / React 19 / Tailwind4 / Base UI React/shadcn-style 源码组件；GitHub Pages 是断开式静态预览。
- **历史迁移：**旧 Vite 前端已于 NXT-23 从代码树删除，Next.js 于 NXT-24 从临时 `apps/web-next/` 目录移入 `apps/web/`。目前既无第二套 Web UI，也无 Vite 代理；历史源码仅可在 Git 历史中查阅。参见 [唯一 Web 路径验收](nextjs-path-rename-nxt24-2026-11-21.md)。
- `deploy/caddy/`：安全边界与合成参考配置，不是已批准的生产 ingress。
- `docs/`：技术决议、方案/实施状态、测试证据、运维和安全法律审批。`apps/desktop/` 已是唯一 GPUI 原生桌面入口。不要把尚未核实存在的独立 `crates/`、`packages/ui`、`compose.yaml` 画成实际项目结构。

**主线计划：**[ACTIVE PLAN PF-01～08](../planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)，[L1/L2/L3 测试](../testing/strategy.md)，[协议和库选择](../architecture/device-communication-stack.md)。直接 main 的变更要有真实结果和可回退记录；生产前另审分支保护与签名流程。

## Naming
Rust: snake_case modules, PascalCase types; Java: conventional packages such as `com.lanveriq.server.devices`; frontend: feature folders and explicitly named hooks/components. API resources kebab-case; JSON field names snake_case across server and agent with documented mapping in TS client. UUID device/event identifiers, UTC timestamps.

## 云平台中立 / G-02 独立见证约束（ACTIVE）

- 现行默认 Server、Agent 和唯一 Next.js UI **不依赖 AWS S3、MinIO 或供应商对象存储 API**；不要为了实验性安全见证而向 `apps/server/build.gradle` 引入云 SDK。CI 会检查这一点。
- 使用 Java/标准库及既有安全库进行不可变见证的**离线拒绝优先校验**，而非自行实现对象存储或加密底层；只允许窄且无生产调用方的 `ReadOnlyArchivePort`。真正 provider adapter 必须有经批准的单独部署/构建边界及真实管理域、保留与密钥审查。
- G-02 不是采用某个开源组件就自动闭环。必须验证底层管理员无法回退/删除外部高水位，执行真备份恢复及权限否定测试；详见 [ADR-0012](../architecture/adrs/0012-independent-fido-witness-object-lock.md)、[C18f 选型与验收](../security/independent-worm-provider-evaluation-d4-c18f-2026-11-22.md)。原 C18c/d 的 AWS 代码和 CI 只保留历史证据，不是当前依赖。

## Java backend build
**Gradle 9.9.2 Wrapper**, Groovy DSL `build.gradle`, Spring Boot Gradle plugin **4.2.0**, Java 25 toolchain and JaCoCo 0.8.16. Start with one `apps/server` Gradle module; Java domain packages stay logical modules. Use **Spring Data JPA/Hibernate** as the only direct application persistence API; use JPA native SQL for PostgreSQL-specific event/inventory operations within explicit transactions, and Flyway for schema migrations. No direct `spring-boot-starter-jdbc`. **Do not introduce Maven, a second Java build system or all dependencies from the unrelated IoT reference.** See [backend stack](backend-stack.md) and [Gradle reference](backend-gradle-reference.md).

## Mandatory reuse-first engineering policy
**The maintainer requires all future Lanveriq design, implementation and code review to start from a mature existing solution, rather than write a generic utility by default.** Prioritize standard platform/database capabilities, official SDKs, then actively maintained open-source dependencies; use bespoke code only for our business rules or a documented incompatibility. For UUIDs use PostgreSQL 18 `uuidv7()` (server), Rust `uuid` crate (Agent) and browser `crypto.randomUUID()` for disposable UI IDs. Do not reimplement randomness/UUID encodings. See [policy](reuse-first-policy.md) and [root AGENTS.md](../../AGENTS.md). Library adoption reduces low-level testing, **not** our integration/security/durability obligations.

## Dependency ownership
React uses pnpm + **Orval-generated OpenAPI REST/Query hooks**, Java uses Gradle + JPA/Hibernate, and Rust Agent uses Cargo + **SQLx SQLite**. Use reviewed third-party packages rather than homemade API code generation, SQLite migrations or OS-service runtimes. See [ADR-0007](../architecture/adrs/0007-mature-ecosystem-first.md) and [Rust Agent stack](rust-agent-stack.md).

## Versioning
Single pre-release project version, semver tags at verified milestone; Event `schema_version` and API `/api/v1` evolve compatibly. Avoid breaking installed agents without compatibility window. Database migrations via Flyway server and Rust versioned local migrations.

## Commit strategy
**Direct main** during v0.x pre-release; no feature branches or mandatory PRs. Commit in small functional/doc steps with descriptive conventional subjects (`docs:`, `feat:`, `fix:`, `test:`). No force push to main; revert bad commits, don't hide failures. Once more contributors or a production deployment, reconsider branches.

## Working hygiene
Tests for touched source, local compile/type/lint, formatting and secrets checks. **Daily L1** relevant path-filtered Java JUnit, Rust Linux portable tests and targeted Windows SCM/manifest changes, Next.js Vitest/typecheck/build; security changes must keep immediate targeted negative tests. **L2** explicit batch-wide synthetic PG18/Caddy/TLS; **L3** acceptance tags/dispatch for full Chromium/Windows/Linux and release gates. Do not mark a synthetic green run as real-device test or legal approval. See [testing strategy](../testing/strategy.md).

## Security
No hardcoded secrets, private employee data in fixtures, hidden monitoring, insecure TLS, database credentials in frontend, or network-public PostgreSQL. CI tokens minimal permissions; production logs redacted.

### Next.js 生成声明文件（2026-12-03）
`apps/web/next-env.d.ts`、`.next/`、`*.tsbuildinfo` 是本地/CI 生成物，不提交、不手改；保留 tsconfig include。`pnpm typecheck` 先 `next typegen` 再 `tsc --noEmit`；独立 Orval 契约 CI 也先 typegen。开发/构建由 Next 自动重建声明；不将开发与构建生成路径差异当业务源码。CI 检查文件生成且 Git 未追踪。不改变任何运行时授权或 PF-01 验收。

## 官方配置基线审计（2026-12-03）

维护者要求按后端、Web、桌面端顺序采用上游配置惯例；本轮限定构建配置与规范同步，不修改 PF-01 业务、认证、真实注册、安装或生产门禁。审计基线 `8a7380d2`。以下“已配置”是源码事实，不等于测试 PASS。

| 范围 | 源码已配置 / 本轮变更 | 后续验证 |
| --- | --- | --- |
| Java/Gradle | Java 25 toolchain、Wrapper 9.9.2 + SHA-256、JUnit Platform、Boot BOM；`b5afcc96` 显式 JavaCompile UTF-8 | exact SHA CI 待核实；依赖验证、配置缓存兼容、构建缓存收益另审，不盲目启用 |
| Spring Boot | 公共 application.yml 保持 loopback、graceful、forward headers none、Secure/HttpOnly/SameSite、JPA open-in-view=false、ddl-auto=validate、Flyway validate、Actuator health only；显式 test 与专用 mTLS acceptance profile 保留 | dev/test/prod 普通环境规划与专用合成验收边界分别审计；不得默认激活 test、复制 fixture 凭据或删除专用 TLS profile；连接池/事务/关闭超时需实测 |
| Web | strict TS、Next plugin、next typegen、生成声明忽略、private、pnpm 12.23.0、standalone 与断开 Pages 分离；`8e709d9e` 声明 Node 24.x engines | exact SHA CI 待核实；ESLint/typedRoutes 及依赖锁定兼容另审；不可让生产 build 识别 owner 路由或绕过类型错误 |
| Desktop | GPUI Kit/GPUI 精确锁、Cargo.lock 摘要、publish=false；`857c866a` 设置 Rust 1.100 为政策工具链下限（不是更老版本 MSRV 实验证明） | exact SHA CI 待核实；rustup 项目工具链、fmt/Clippy 与 XDG 应用图标接入后续核查，不修改锁、包身份或安装权限 |

官方依据：[Spring 外部配置](https://docs.spring.io/spring-boot/reference/features/external-config.html)、[Spring profiles](https://docs.spring.io/spring-boot/reference/features/profiles.html)、[Gradle Wrapper](https://docs.gradle.org/current/userguide/gradle_wrapper.html)、[Gradle CompileOptions](https://docs.gradle.org/current/dsl/org.gradle.api.tasks.compile.CompileOptions.html)、[Next.js TypeScript](https://nextjs.org/docs/app/api-reference/config/typescript)、[Next.js production checklist](https://nextjs.org/docs/app/guides/production-checklist)、[npm engines](https://docs.npmjs.com/files/package.json/#engines)、[Cargo manifest](https://doc.rust-lang.org/cargo/reference/manifest.html)、[rustup overrides](https://rust-lang.github.io/rustup/overrides.html)、[freedesktop Desktop Entry](https://specifications.freedesktop.org/desktop-entry/latest/recognized-keys)、[Icon Theme](https://specifications.freedesktop.org/icon-theme/latest/)。

不根据上游示例自动开放 Actuator、Swagger、代理信任、CORS 或 TLS 降级；不自动迁移真实数据库、安装/启用 systemd 或修改宿主机。CI、构建和本机验收未确认前不提高工程评分，不将配置调整算作 PF-01 DONE；G-05 FROZEN、PF-02 未进入，全部 release Gates OPEN。

### 后端配置深化（2026-12-03，源码维护增量）

- `b5afcc96` 后端单元 #47001050263、PG18 集成 #47001053034、集成编译 #47001050531、Caddy/PG18 联合 #47001050243 SUCCESS；`8e709d9e` Web 快速 #47001057320、owner build #47001057284、native dev #47001057361、Pages #47001057310 SUCCESS；`857c866a` 8/9 workflow SUCCESS、原生 #47001064231 在本次复核时 RUNNING；`5fdd7b3e` 文档 #47001162630、Web #47001162645、RD-2 #47001162681 SUCCESS。早期重复 RD-2 #47001050363/#47001057353 CANCELLED，不计 PASS。
- `b75e4892` 公共 application.yml 显式保留 Boot 4 的 `spring.mvc.log-request-details=false`、`spring.web.error.include-exception=false`、include-message/binding-errors/stacktrace=never；与框架安全默认一致，不改变业务错误 DTO，不是完整日志脱敏或禁止高优先级配置覆盖的证明。专用 TLS acceptance profile 与显式 test 原样保留。
- `ac82f35c` 新增 server/gradle.properties，仅 `org.gradle.warning.mode=all`，在构建时呈现逐条弃用警告，未开启远程缓存、未改变 JVM 内存、依赖或任务范围。Gradle 9 默认可复现归档，不重复覆盖 archive 默认值。
- 官方依据：[Boot 4 配置属性](https://docs.spring.io/spring-boot/appendix/application-properties/)、[Gradle 构建属性](https://docs.gradle.org/current/userguide/project_properties.html)、[Gradle 9 归档默认](https://docs.gradle.org/current/userguide/upgrading_major_version_9.html)、[依赖校验](https://docs.gradle.org/current/userguide/dependency_verification.html)、[配置缓存采用指南](https://docs.gradle.org/current/userguide/configuration_cache_adoption.html)。下一步须先由可信解析结果生成/审查依赖校验元数据，验证全部现行构建/集成任务及缓存命中和敏感状态隔离；没有元数据或测量不得声明完整性/性能提升。dev/prod profile、Actuator 更严格 access allowlist、连接池与事务超时仍待针对现有安全/运行契约审计，不新建空壳环境配置，不将 test fixture 带入 prod。新提交 CI 尚未结项，本地构建 NOT RUN，评分、PF-01 和生产/发行门禁不变。

### 后端仓库与管理端点治理（2026-12-03）

- 前批最终复核：`857c866a` 原生 #47001064231 SUCCESS，9/9 workflow SUCCESS；`ac82f35c` server unit #47002640099 与 RD-2 #47002640122 SUCCESS；`6f10bebd` docs #47002720601、RD-2 #47002720585、Web #47002720693 SUCCESS。
- `b75e4892` PF-01 TLS #47002619541 SUCCESS；联合 #47002619583 原始 attempt 的 PG18 事务 job 143899075170、Rust→Chromium job 143899075548 SUCCESS，跨 runner 恢复 job 143901590798 FAIL（交接 SHA/run/host/fingerprint 联合校验拒绝，未进入恢复，具体字段未确认）。原 unit/RD-2 #47002619528/#47002619503 CANCELLED。请求重跑原失败 job，平台最新 attempt 三项 job 143913609633/143913610928/143913611850 SUCCESS；恢复日志明确 PG18.7 在不同 disposable runner 恢复并重启、inventory/Flyway 内容一致、无宿主端口。未修改验证条件，具体首轮失败字段仍未确认；保留原失败，不关闭 G-08。
- `741336a7` 原子迁移普通依赖仓库至 settings.gradle 的 dependencyResolutionManagement，启用 FAIL_ON_PROJECT_REPOS；移除 build.gradle 重复 mavenCentral。插件仓库原样保留。依据 [Gradle 集中仓库](https://docs.gradle.org/current/userguide/centralizing_repositories.html) 与 [依赖最佳实践](https://docs.gradle.org/current/userguide/best_practices_dependencies.html)。未改变依赖版本、BOM、校验元数据或构建缓存策略；不能代替依赖签名/摘要校验。
- 同 SHA 公共 application.yml 设置 management.endpoints.access.default=none、max-permitted=read-only、management.endpoint.health.access=read-only，原 HTTP health-only 和 show-details=never 不变；依据 [Actuator endpoints](https://docs.spring.io/spring-boot/reference/actuator/endpoints.html)。在现有 PostgreSqlConsoleSecurityWiringIT 增加实际应用上下文 endpoint discovery 测试及配置断言；待 exact SHA CI，尚未证明环境覆盖或生产暴露边界。无真实注册/数据/权限、宿主变更。
- dev/test/prod 仍是普通环境目标：当前 test 为已有显式个人测试 fixture，两个 acceptance profiles 是独立受控 L2 边界（mTLS、数据库角色分离），不可合并进普通环境或删去；dev/prod 的有效差异及外部秘密加载需审计现有启动调用点后再实现，不默认激活。依赖校验需可信生成与审查，缓存需实测；无本机构建环境时不标 PASS。PF-01 BLOCKED、G-05 FROZEN、71/100、Gate 0/10，生产 OFF。

### 普通环境配置治理（2026-12-03）

- 上轮 `741336a7` 六项 workflow SUCCESS：server unit #47006767500、PG18 #47006767949、integration compile #47006767536、PF-01 TLS #47006768151、Caddy/PG18 #47006767865、RD-2 #47006767977。文档 `e7887d59` #47006886697/#47006886682/#47006886805 SUCCESS。既有 G-08 首轮 FAIL 保留。
- 功能 `9d59ad63`：公共 application.yml 不默认选择 profile；新增 application-dev.yml（专用本机 JDBC/角色、loopback、默认 18081、外部 DB 密码）与 application-prod.yml（保留占位，HTTP/迁移/SQL 初始化关闭、无 fixture 默认凭据）。test 与两个 acceptance 配置文件原样保留。复用 LocalTestProfileConfiguration 的专用 DB/监听保护；OrdinaryEnvironmentConfiguration 使用官方 BeanFactoryPostProcessor，在普通 bean 创建前拒绝 prod 及 dev 混合/隐式 profile、错误目标、空密码。此保护不构成完整生产安全审计，也不声明可抵御源码篡改。现有 test IDEA 和 mTLS 启动路径不迁移，无宿主机/DB/秘密变更。
- 新 OrdinaryEnvironmentConfigurationTest 覆盖 dev 正负例、隐式/混合 profile、prod 即使有属性覆盖也失败、默认/acceptance 不激活新 guard、YAML 无 fixture/能力覆盖及 prod 关闭设置。CI #47020098503 server unit（job 143959346392 实际 unit 步骤与 bootJar SUCCESS）、#47020098468 integration compile、#47020098452 RD-2 均 SUCCESS；本地与真实 dev/prod 启动 NOT RUN，完整 PG18 集成未触发，prod 不允许实际启动。依据 [Boot profiles](https://docs.spring.io/spring-boot/reference/features/profiles.html)、[外部化配置](https://docs.spring.io/spring-boot/reference/features/external-config.html)、[容器扩展点](https://docs.spring.io/spring-framework/reference/core/beans/factory-extension.html)。运行入口以 [server README](../../apps/server/README.md) 为准。
- 后续优先 Gradle 依赖完整性验证/缓存实测；不创建未审查的校验元数据、不打开生产门禁。当前评分 71/100、PF-01 BLOCKED、G-05 FROZEN、Gate 0/10。

### Gradle 依赖完整性与缓存采用审计（2026-12-03）

- 上轮文档 `3fbd8d56` 5/5 workflow SUCCESS（#47020279732/#47020279700/#47020279734/#47020279909/#47020279858）；`ae5c129f` 4/4 SUCCESS（#47020411993/#47020411978/#47020411982/#47020411991）。
- `28ec5773` 增加[专用审计 workflow](../../.github/workflows/server-gradle-configuration-audit.yml)，仅自身改动的 main push 或显式 dispatch；两个 job 分离校验候选与缓存实验，不取代日常 L1、PG18 L2 或发行 Gate。CI [#47021148523](https://github.com/kunlong-luo/lanveriq/actions/runs/47021148523)：dependency-candidate job 143962872049 SUCCESS，365 components / 704 SHA-256，artifact 15679006086（36,709 bytes），仍未审信；cache-audit job 143962871009 的三编译任务 FROM-CACHE 步骤 SUCCESS，严格 Configuration Cache 步骤在本次核对时 RUNNING，完整 job 未结项。两个 job 均使用 JDK25、受校验 Wrapper 9.9.2、禁用跨 runner Gradle 缓存、只读 GitHub 权限。
- 依赖：使用 Gradle 官方 `--write-verification-metadata sha256 help --dry-run`，验证候选 XML 非空与 SHA-256 格式，保留 7 天候选 artifact。生成文件仅为待审观察，**不提交为 verification-metadata.xml、不自动建立信任**。需独立核对官方仓库、签名/摘要、所有 Generated by Gradle 项及任务执行期间才解析的依赖，之后才提交已审元数据并运行实际构建/PG18/契约及篡改负测；不降低 strict 校验、不设 ignore/warn 逃逸。首次下载不等于可信。
- Build Cache：同一 disposable runner 比较禁用 cache、填充 cache 和 clean 后复用，要求三个 Java compile task 实际 FROM-CACHE；计时只作单 runner 观察，不是长期性能基线。安全单测与真实 DB 事务不得由历史 cache 输出替代。
- Configuration Cache：独立检查 strict fail 模式，两次执行 test/compileIntegrationTestJava/bootJar，要求配置缓存确实复用，且每次 --rerun-tasks --no-build-cache、验证实际 OpenAPI 契约。不上传配置缓存目录或密钥，不新增 CI secret、不启用全局或远程缓存。发现插件不兼容时保留失败，修复或记录局部 opt-out；不使用 problems=warn 掩盖。
- 官方依据：[依赖验证](https://docs.gradle.org/current/userguide/dependency_verification.html)、[Build Cache](https://docs.gradle.org/current/userguide/build_cache.html)、[Configuration Cache 采用](https://docs.gradle.org/current/userguide/configuration_cache_adoption.html)、[setup-gradle](https://github.com/gradle/actions/blob/main/docs/setup-gradle.md)。本轮未生成可信元数据、未启用缓存默认值、未实测本机，评分及 PF-01、G-05、Gate 均不变。

### Gradle 审计结论与 PostgreSQL 连接池基线（2026-12-03）

- `28ec5773` audit #47021148523 两 jobs SUCCESS：依赖候选 job 143962872049 生成 365 components / 704 SHA-256（仍未信任）；cache job 143962871009 三项编译 FROM-CACHE、strict configuration-cache reused、实际 test/bootJar 和 OpenAPI 校验 SUCCESS。原日志墙钟秒数：禁用 cache 首次 46.578、启用填充 12.330、clean 后恢复 6.853；配置缓存首次 37.648、复用 30.804。单 runner 单次观察，冷启动含依赖预热，不归因于单个变量、不宣称通用提升；至少三次可比实验才能建立性能阈值。前批文档 `6a58a012` 4/4、`bf8b4a90` 3/3 workflows SUCCESS。
- `5c1b1aa0` 在 build.gradle 对全部 Gradle Test 类型使用 outputs.doNotCacheIf，禁止任务输出缓存替代测试结果；不改变 UP-TO-DATE 机制，正式安全/数据库验收仍必须按原 fresh execution 约束执行。允许个人显式 `./gradlew --build-cache compileJava compileTestJava compileIntegrationTestJava` 复用编译，已验任务可用 `--configuration-cache --configuration-cache-problems=fail` 试用，禁止自动跨 runner 持久化配置缓存和密钥。全局 Build Cache/Configuration Cache 默认不启用；新 SHA 的缓存兼容性需另行复验。依赖校验仍未启用，候选摘要需独立审核，不自动提交。依据 [Gradle TaskOutputs](https://docs.gradle.org/current/javadoc/org/gradle/api/tasks/TaskOutputs.html) 和 [Build Cache](https://docs.gradle.org/current/userguide/build_cache.html)。
- 同 SHA 公共 application.yml 配置 Hikari pool-name=lanveriq-postgresql、register-mbeans=false、allow-pool-suspension=false；JPA show-sql=false、hibernate.generate_statistics=false；不打开 JMX/Actuator metrics HTTP 或 SQL 详情，不修改原 DB 地址、角色、迁移、权限、事务隔离及 TLS。连接池容量、最小 idle、获取/校验超时、idle/maxLifetime、Hibernate 批处理保持框架原默认，待负载实测。依据 [Spring Boot SQL](https://docs.spring.io/spring-boot/reference/data/sql.html)、[指标](https://docs.spring.io/spring-boot/reference/actuator/metrics.html)、[HikariCP](https://github.com/brettwooldridge/HikariCP)。
- 在现有 PG18 Testcontainers PostgreSqlConsoleSecurityWiringIT 添加 postgresPoolBaselinePreservesSafeDefaults：实际 DataSource unwrap、真实连接校验、Hibernate statistics 关闭及安全默认断言；仅输出 pool max/minIdle/timeout/lifetime/active/idle/waiting 与一次获取耗时，不输出凭据、URL、SQL 或身份。一次获取不是负载 P95 或容量证明；后续按[性能测量规范](../testing/strategy.md#performance)重复基线与饱和/并发实验后决定调参。功能 CI #47023595783/#47023595807/#47023595781/#47023595737/#47023595736/#47023595958 已触发，结果待核实。无本机或真实生产实测，不修改 PF-01、G-05、71/100 或 release gates。

### PG18 连接池与查询预算证据（2026-12-03）

- 上轮功能 `5c1b1aa0`：PG18 #47023595781、integration compile #47023595783、Caddy/PG18 #47023595737、PF-01 TLS #47023595736、RD-2 #47023595958 SUCCESS；原 unit #47023595807 CANCELLED，后续仅文档变更 SHA `3a897612` 的实际 unit #47023718739 SUCCESS；docs #47023718767、Web #47023718851、RD-2 #47023718772 SUCCESS。池样本在原 JUnit XML 内，未直接从原 runner 日志取得数值，不编造。新 SHA 的 Gradle 专项缓存复验未执行；候选依赖校验未审信。
- `b5d3cb83` 复用现有 PostgreSqlDeviceDirectoryIT，新增 scopedDirectoryReadUsesOneSqlStatementAcrossPageSizes：独立合成设备组，32 个可见设备、外组拒绝；对 1/10/100 请求页大小、可见/不可见详情分别断言 Hibernate prepareStatementCount 增量恰为 1。统计仅在该隔离测试范围启用，finally 恢复原开关。已有 JpaDeviceDirectoryRepository 原生 JPA projection / EXISTS / keyset pagination 保留，不修改 SQL、安全授权或索引。此为 repository/service 查询次数预算，不是 HTTP 总 SQL 数量、容量或 p95 延迟证明。
- 同 SHA 将池与 Actuator 两项真实 Spring Boot 测试、设备目录查询预算加入现有 assert-postgres18-junit.py 的 REQUIRED_CASES；CLI 仅从真实 suite XML 的 system-out 提取一个严格格式、范围一致的 POOL_BASELINE 数字行，拒绝缺失、重复、非法格式或越界，不转印其他日志。新增 Python 负例测试，合成 XML 只测试证据解析器，不作 DB 证据。连接池并发饱和、获取超时、执行计划/索引、事务超时、批处理尚待真实可比实验。依据 [Hibernate ORM Statistics](https://docs.hibernate.org/orm/current/javadocs/org/hibernate/stat/Statistics.html)、[Spring Boot JPA](https://docs.spring.io/spring-boot/reference/data/sql.html) 与现有[性能规范](../testing/strategy.md#performance)。
- 功能 CI：unit #47025500359、integration compile #47025500311、PG18 #47025500392、Caddy/PG18 #47025500394、RD-2 #47025500369 已触发，结果待复核。未改变公共配置、池容量、事务超时、生产开关或本机数据。PF-01 BLOCKED、G-05 FROZEN、71/100、Gate 0/10。

### HikariCP 饱和、超时与恢复（2026-12-03）

- 前轮 `b5d3cb83` 5/5 SUCCESS：unit #47025500359、integration compile #47025500311、PG18 #47025500392、Caddy/PG18 #47025500394、RD-2 #47025500369；文档 `0486b2b6` 4/4 SUCCESS。PG18 job 143977276932 日志确认全部 11 Testcontainers classes、至少 151 passing、无失败/跳过，设备目录单语句预算必测通过。实际 POOL_BASELINE max=10 minIdle=10 acquireTimeoutMs=30000 validationTimeoutMs=5000 idleTimeoutMs=600000 maxLifetimeMs=1800000 active=1 idle=9 waiting=0 sampleAcquireUs=17；单次热连接样本，不是容量或 P95 证据。
- `b0edbe95` 复用同一 PG18 Testcontainers 套件的 PostgreSqlConsoleSecurityWiringIT，新增 isolatedPoolSaturationTimesOutAndRecovers。独立临时 Hikari 池（2 connections、minIdle=0、acquisition timeout=1000ms、validation=500ms），不改变应用池；同一 runner 三轮同时占满两连接、第三个线程必须抛 SQLTransientConnectionException、实际等待 900–3500ms（容忍调度误差），归还后重新取得并校验连接、active/waiting 归零，关闭临时 pool/executor。JUnit 30s 保护，未修改普通运行参数。依赖复用 [HikariCP](https://github.com/brettwooldridge/HikariCP) 与 JUnit/PG18；仅 synthetic container，不是业务并发性能或生产容量实验。
- 原 JUnit evidence gate 新增必测 case，严格提取三条固定编号、数值范围、recovered=1 的 POOL_SATURATION，拒绝缺失、重复、超界、额外字段和未恢复；Python 负例不作为真实 DB 证据。功能 CI：PostgreSQL 18 integration (manual, synthetic-only) #47026680444 in_progress；Server unit tests #47026680476 in_progress；PostgreSQL integration source compilation (L1, no containers) #47026680541 in_progress；Linux Batch A Caddy Spring PG18 acceptance (isolated synthetic) #47026680486 in_progress；RD-2 fail-closed remote release guard #47026680440 success。待核实真实 PG18 结果后记录具体三轮耗时。不擅自调整真实 pool、Hibernate 批处理、全局事务超时或开启日志。工程评分 71/100、PF-01 BLOCKED、G-05 FROZEN、Gate 0/10。

### 持久化初始化、分页与事务局部超时（2026-12-03）

- 前轮 `b0edbe95`：RD-2 fail-closed remote release guard #47026680440 success；Server unit tests #47026680476 success；PostgreSQL integration source compilation (L1, no containers) #47026680541 success；PostgreSQL 18 integration (manual, synthetic-only) #47026680444 success；Linux Batch A Caddy Spring PG18 acceptance (isolated synthetic) #47026680486 cancelled。文档 `a2862a50` 4/4 SUCCESS。PG18 job 143981201609 日志记录 11 Testcontainers classes、至少 151 passing、无失败或跳过；临时池三轮超时 1002/1000/1000 ms、全部 recovered=1；应用池快照 max/minIdle=10/10，获取超时 30000ms、单次热连接 24µs。不是生产容量或尾延迟基准。
- `5d3ec798` 公共 application.yml 显式设置 spring.sql.init.mode=never，禁止 Boot 基础 schema.sql/data.sql 初始化；Flyway 仍为唯一迁移机制，保留 validate-on-migrate、JPA ddl-auto=validate，未修改任何已应用迁移。依据 [Spring Boot Database Initialization](https://docs.spring.io/spring-boot/how-to/data-initialization.html)。同时设置 hibernate.query.fail_on_pagination_over_collection_fetch=true：当集合 fetch join 的分页必须在内存中处理时拒绝而非静默放大读量；支持数据库内分页的合法查询不一律拒绝。依据 [Hibernate QuerySettings](https://docs.hibernate.org/stable/core/javadocs/org/hibernate/cfg/QuerySettings.html)。既有原生投影/游标分页不改。
- 同 SHA 复用 PostgreSqlDeviceDirectoryIT，增加 persistenceSafetyConfigurationIsEffective（真实 Hibernate SessionFactory options、statistics 关闭及 SQL init 属性断言）和 transactionLocalStatementTimeoutRollsBackAndDoesNotLeak。隔离 TransactionTemplate 内先插入合成 group，再 SET LOCAL statement_timeout=500ms，触发 pg_sleep(3) 的真实 PostgreSQL SQLSTATE 57014；断言原写入回滚、新事务超时恢复、连接继续可用。JUnit 20s 上限；不设置生产或应用全局 statement/transaction/lock timeout，不将单次超时试验当延迟基准。依据 [PG18 SET](https://www.postgresql.org/docs/18/sql-set.html)、[PG18 client settings](https://www.postgresql.org/docs/18/runtime-config-client.html)。现有 JUnit gate 加入两项必测与缺失负测。
- 源码审计：目录使用单 SQL scope projection、已有 devices(group_id) 与 user_role_scopes 主键/组索引；库存子项写入使用 native executeUpdate 循环，Hibernate ORM batch_size 不能保证自动合并这些独立原生 DML。先用隔离 EXPLAIN/代表性数据量和原子回滚证据，后续决定索引或 SQL 批处理，不凭经验增设全局批处理/超时。
- 本轮功能 CI：PostgreSQL integration source compilation (L1, no containers) #47027109721 in_progress；RD-2 fail-closed remote release guard #47027109742 success；Server unit tests #47027109668 in_progress；PostgreSQL 18 integration (manual, synthetic-only) #47027109642 in_progress；PF-01 actual isolated enrollment TLS #47027109671 in_progress；Linux Batch A Caddy Spring PG18 acceptance (isolated synthetic) #47027109741 in_progress。新测试结果按实际 CI 复核，未运行本机或生产环境。PF-01 BLOCKED、G-05 FROZEN、71/100、Gate 0/10 不变。

### 普通 Profile 收敛与专项外部配置迁移（2026-12-03，维护者批准）

- 上轮 `5d3ec798` 六项 CI SUCCESS：integration compile #47027109721、unit #47027109668、PG18 #47027109642、PF-01 TLS #47027109671、Caddy/PG18 #47027109741、RD-2 #47027109742。保留 `b0edbe95` 原联合工作流取消记录。
- `1716ec6a` 删除主资源 application-agent-upstream-mtls-acceptance.yml 与 application-db-runtime-separation-acceptance.yml，唯一公共及普通环境 YAML 为 application.yml/dev/test/prod。历史文档中的旧名是对应历史 SHA 记录，不再是现行启动说明。外部 TLS overlay 为 [config/acceptance/upstream-mtls.yml](../../apps/server/config/acceptance/upstream-mtls.yml)，不打包、不自动加载，使用 Spring 官方 [additional-location](https://docs.spring.io/spring-boot/reference/features/external-config.html) 必需文件，保留 loopback:8443、TLS1.3、client-auth need、HTTP/2、专用 truststore、host/pin 与环境变量秘密。三处真实 TLS launcher 迁移；CI 无普通 profile，仍使用隔离临时 PG18；专用 IDEA 使用 test 单独 + 明确外部文件（见 server README），普通 test 不读取 TLS overlay。
- PostgreSqlRoleSeparationIT.runtimeSpring 使用进程内显式高优先级 Spring 启动参数，不再依赖独立 Profile；WebApplicationType.NONE、Flyway/SQL init OFF、ddl validate、准确 disposable JDBC/独立 runtime 登录，无迁移凭据注入 Spring 配置。保持原真实 JPA 权限拒绝与事务测试。旧 Profile（包括单独激活）BeanFactoryPostProcessor 拒绝启动；test 只允许显式单独 test，不接受混用。L1 校验主资源四文件、外部 overlay 安全属性/三启动引用、独立角色参数与旧 profile 拒绝；不降低任何安全测试或默认门禁。工作流路径更新以匹配外部 overlay。CI #47027997741/#47027997787/#47027997803/#47027997700/#47027997578/#47027997671/#47027997611/#47027997511 已触发，完整结果待复核；本机 IDEA 配置未修改，需在下一次专用联调前一次性替换旧 profile 参数，不重置证书/DB。PF-01 BLOCKED、G-05 FROZEN、71/100、Gate 0/10 不变。

- 首轮 `1716ec6a` unit #47027997741 FAIL：Caddy 静态测试 test_synthetic_console_flags.py 仍读已删除主资源路径，未执行后续 Java unit；集成编译 #47027997787 与 RD-2 #47027997511 SUCCESS。修复同一测试的 overlay 路径及三处显式启动参数断言，保留 TLS/HTTP2/client-auth/loopback 条件；首轮失败不覆盖，修复 SHA CI 待复核。
