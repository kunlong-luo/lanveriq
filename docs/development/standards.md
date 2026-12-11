> **2026-11-22 ACTIVE RULE LINKS:** [Engineering playbook](../governance/engineering-playbook.md), [DoD](../planning/definition-of-done.md), [CURRENT_STATUS](../CURRENT_STATUS.md), and [release gaps](../planning/release-gap-register.md) govern future work. Old component status is historical; production OFF. v0.1 NOT RELEASE READY.

# Monorepo 目录与工程约定（2026-12-03 当前源码）

**当前仓库已包含可编译代码**，不再是只有文档的脚手架。主线：
- `apps/server/`：Java 25/Spring Boot 4.2.0/Gradle Groovy，Hibernate/JPA + Flyway + PostgreSQL 18；API/Agent 入口仍需要逐项安全验收。
- `apps/agent/`：Rust/Cargo、SQLx SQLite/Reqwest/mTLS 源码；默认不授权真实注册、联网或采集；隔离实现与实际验收见 CURRENT_STATUS。
- `apps/web/`：**唯一主线前端**，Next.js 16.4.5 App Router / React 19 / Tailwind4 / Base UI React/shadcn-style 源码组件；GitHub Pages 是断开式静态预览。
- **历史迁移：**旧 Vite 前端已于 NXT-23 从代码树删除，Next.js 于 NXT-24 从临时 `apps/web-next/` 目录移入 `apps/web/`。目前既无第二套 Web UI，也无 Vite 代理；历史源码仅可在 Git 历史中查阅。参见 [唯一 Web 路径验收](nextjs-path-rename-nxt24-2026-11-21.md)。
- `deploy/caddy/`：安全边界与合成参考配置，不是已批准的生产 ingress。
- `docs/`：技术决议、方案/实施状态、测试证据、运维和安全法律审批。`apps/desktop/` 已是唯一 GPUI 原生桌面入口。不要把尚未核实存在的独立 `crates/`、`packages/ui`、`compose.yaml` 画成实际项目结构。

**主线计划：**[ACTIVE PLAN PF-01～08](../planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)，[L1/L2/L3 测试](../testing/strategy.md)，[协议和库选择](../architecture/device-communication-stack.md)。直接 main 的变更要有真实结果和可回退记录；生产前另审分支保护与签名流程。

## 新增文件与目录

新增目录、文档和根文件统一执行 [仓库准入规则](../governance/document-lifecycle.md#新增目录与文档准入)；先复用现有结构，确有必要再登记精确路径、职责、权威与决定。不得为单次开发会话建立新的计划、目录、独立工程或重复工具。

## 工具目录归属

应用专属构建、诊断与测试工具统一放在 `apps/<app>/tools/`；仓库级治理、跨应用联合验收及共享开发工具放在根 `tools/`；基础设施工具随 `deploy/<component>/`。维护者已批准 Web/Server 统一 `tools/`（旧 `scripts/` 禁止复活），全仓治理检查已归根 `tools/`。应用工具按现有职责保留，剩余跨应用/数据库工具按真实调用图分组迁移，不按扩展名或无 CI 直接引用批量删除；package.json 的 scripts 字段是标准命令入口，不受目录命名限制。迁移须同步调用入口、相对路径、锁与安全断言、路径登记和实际 CI，旧历史命令以固定 SHA 为准。

本机 PostgreSQL 初始化的公共容器/维护库管理员/PG18/SCRAM 预检归 `tools/local-postgres-common.sh`；供唯一持久库初始化及设备只读预检复用，source 不执行操作。保留 Server 专属 SQL 及固定写入/恢复策略，禁止将初始化挂到启动、Gradle、CI 或部署；CI 仅语法与合成替身负测。

共享 PG18 同管理域归档证据校验及单测归 `tools/pg_backup_evidence.py`、`tools/test_pg_backup_evidence.py`；CI 跨 runner 恢复接收入口归根 `tools/verify-pg18-cross-runner-recovery.sh`；跨应用 TLS 生产者归根 `tools/verify-agent-upstream-tls.sh`；Server 专属数据库指纹 SQL 保留原位。摘要校验不等于独立签名、WORM、恢复授权；跨 runner 与物理演练的安全边界不合并。

跨应用本机心跳与续期验收入口及配套测试归根 `tools/`（`local-owner-heartbeat.py`、`local-owner-renewal.py`）；复用 Web 专属 Caddy helper 和 Agent SQLite 只读诊断，保留提交绑定、私有文件、显式授权、互斥与恢复边界。普通 Web `pnpm dev`/`accept:local` 入口保持原位，真实证书续期或主机变更仍需单独批准。

共享工具迁移须同步跨语言测试桥接与 CI 路径触发；现有治理检查器对 Git 跟踪的可执行/配置源码校验已退役共享工具路径（含相对 import），历史 Markdown 保留固定证据，禁止将旧路径作为当前操作入口。

跨应用 Chromium 合成浏览器探针与静态资源边界测试归根 `tools/`（`verify-synthetic-rust-chain-browser.py`、`verify-synthetic-console-browser.py`、`test_verify_synthetic_static_boundary.py`），Server 专属 SQL fixture 保留 `apps/server/tools/`，由探针以仓库相对绝对路径定位；联合 TLS 执行入口与 Console 会话子入口归根 `tools/`，Server 专属 SQL/业务 fixture、诊断工具及各应用实现仍原位，保持原权限、证据和测试负例。

工具迁移的现有治理检查按扫描阶段聚合全部失效本地文档链接及退役可执行引用文件名，保持失败即拒绝，不只修首个错误后重复提交；退役源码检查不输出源码内容，历史证据仍以固定 SHA 保留。

本机设备身份只读预检复用 `tools/local-postgres-common.sh` 的无参数交互式入口和固定容器运行状态检查，不调用管理员预检或其 SQL 查询函数；原普通角色、证书链/SPKI/SAN、只读事务与固定数据库边界保留。复用现有 provisioning 测试覆盖独立容器门禁与非交互拒绝，不合并身份注册和数据库写入。

本机仅一个持久业务库 `lanveriq`，唯一初始化入口 `apps/server/tools/setup-local-postgres.sh`；管理员 SQL 前必须通过唯一 IPv4 loopback 绑定检查。原独立注册测试库初始化入口退休，已有数据库/角色不自动删除、迁移或合并。保留精确确认、NOLOGIN/SCRAM/所有权/恢复策略及普通角色只读检查；CI disposable PostgreSQL、角色隔离与 Agent SQLite 不合并。

**统一基础配置（2026-12-03）：** 参考 [Merchivra 工程规范（固定参考 SHA）](https://github.com/kunlong-luo/merchivra/blob/771fb18a31895050131b4799fcf5c59e91c646e6/docs/governance/engineering-standards.md) 的共享基础设施、每项目独立库和 LOG-01。公共 application.yml 统一 JDBC、Redis（一个现有实例、逻辑库 0、项目键前缀、单一显式开关默认 OFF）与 Boot-managed SLF4J/Logback INFO；禁止 SQL/绑定/提取、HTTP wire、完整敏感请求日志，默认 stdout，显式文件滚动 10MB/7 日周期/100MB 归档上限，prod 保留 ECS stdout 但拒绝启动。真实凭据不进 Git；现有 test fixture 仅个人开发，真实数据前另行审计/备份/轮换。禁止共享另一项目的库、角色、密码或清空 Redis，键前缀不是 ACL；事务审计与运行日志分离。保留现有 LANVERIQ_* 兼容契约（CI/脚本）；本机 IDEA 按维护者最终要求直接编辑 [src/main/resources 五份 YAML](../../apps/server/README.md#本机配置文件驱动维护者要求-2026-12-08)，公共值单一定义，dev 仅环境差异及可选本机覆盖，mtls 单一 TLS 材料，普通 dev 与 dev,mtls 分文档，无额外配置文件、无需 IDEA 环境变量/额外参数；该资源被跟踪且打包，只允许本机可丢弃开发值，真实秘密不进 Git/打包资源，默认门禁保持关闭；不照搬 Merchivra 的独立 test profile 语义或生产接入。2026-12-11 维护者进一步取消本项目全部 IDEA Run Configuration，标准启动使用 `apps/server` 的 `./gradlew bootRun`、Web `pnpm dev`、桌面 `cargo +1.100.0 run --locked --offline`，IDEA Terminal 同样适用；`.idea/`、`.run/` 不纳入版本控制，不移除项目 SDK/Gradle 导入及安全配置。实际配置元数据、继承、退役路径与拒绝条件由现有测试验证；真实 Redis/日志采集及生产容量仍待验。

**配置启动边界（2026-12-03）：** 参考 Merchivra 的 Boot Binder 早期校验，复用既有 dev/test 及 mtls 叠加目标 guard。Redis 启用时仅接受本机 127.0.0.1:6379/DB0、外部非空密码、关闭 repositories；拒绝 URL、Sentinel、Cluster 替代目标，健康开关必须与业务开关一致。绑定错误固定分类，不附原始异常或配置值。独立合成 mtls 与 prod 既有边界不变；此为属性检查，不是连接、ACL 或日志脱敏的实测证明。

**Gradle 基线复核（2026-12-03）：** 现有 settings.gradle 已集中 Maven Central 并 FAIL_ON_PROJECT_REPOS，插件仓库独立；Java 25、Boot BOM、UTF-8、全量弃用警告和 Test 禁止输出缓存均已具备。常规 Server unit 在首次执行 gradlew 前增加与专项审计一致的固定官方 9.8.2 Wrapper JAR SHA-256 校验；发行版仍为 9.9.2 且保留分发摘要。未经可信二进制审查不更新 Wrapper JAR，不自动引入镜像、依赖候选校验元数据或全局缓存。此项不是独立供应链认证。

**PostgreSQL 权限复核（2026-12-03）：** 唯一持久库初始化显式 NOBYPASSRLS；现有及新建本机 `lanveriq` 角色检查五类集群特权与直接角色成员关系，既有 LOGIN 角色及新密码设置后均只核对 SCRAM verifier 布尔结果，不读取/显示摘要原文。失败停止，绝不自动 REVOKE 角色成员关系、重置密码或操作其他数据库；已有库所有权/PUBLIC 检查保留。本机 owner 兼 Flyway 的开发约束不等于生产 runtime/migrator 权限分离；原隔离角色集成测试仍保留。HikariCP 池大小/超时保留实测前默认；不重复建设已有原生 PG18 备份/恢复链路，生产独立托管及 RPO/RTO 未验。

**共享 Redis ACL（2026-12-03）：** 仅一个既有私有实例，dev/test 启用时固定项目专属用户 `lanveriq`、非空独立外部密码、DB0、loopback:6379；拒绝 default/其他项目用户名。ACL 最小候选：`~lanveriq:v0_1:device-refetch:*`、GET/SET、连接握手与 health INFO 所需命令；禁全局扫描/清空/配置/ACL 管理/切库/PubSub，不给 `+@all`。90s TTL、唯一 UUID hint 值、故障降级不改。现有 integrationTest 追加真实 disposable Redis 8.2.11 ACL、Lettuce、跨项目键拒绝、TTL/认证失败负例，现有 JUnit 证据门禁强制该类，CI 记录镜像摘要；不新增工作流/目录/运行依赖。真实共享实例 ACL、密码及连接验收仍 NOT RUN；未自动修改 Redis 用户或服务。依据 [Redis ACL](https://redis.io/docs/latest/operate/oss_and_stack/management/security/acl/)。

**四端配置治理（2026-12-10）：** Server 五份 YAML 已冻结（26f8dcaf 8/8；文档 43d869df 5/5）。Web generated-only tsconfig 继承主 tsconfig 的公共编译策略，保留严格依赖声明检查、隔离根与显式差异；实际 parser 测试及契约 CI 核对继承和版本，主 tsconfig/.node-version 变化纳入契约触发。Desktop/Agent 保留各自独立 Cargo manifest/锁、相同本地 toolchain（独立 Desktop 变更也触发已有 Agent 检查）；Agent example TOML 直接复用为解析测试并与桌面默认预览 fixture 核对。安全端口、host、信任/权限校验及独立负测为跨端不变量，不强行合并成可编辑全局配置；无新增文件/目录/依赖、无运行权限改变。最终 f48c617b 12/14（两项新增测试 fixture 调用错误，原失败保留于 ACTIVE PLAN），修正 41da052f 7/7 SUCCESS；实际生成契约类型检查、Web 原生 dev 隔离、Agent/GPUI 相关 CI PASS。2026-12-10 四端配置结构治理完成，后续仅对真实缺陷或必要配置变化作定向维护；不据此提高评分或替代本机观察。

**Next.js 类型检查覆盖（2026-12-03）：** 参考 Merchivra 771fb18a 配置覆盖及生成物规则，不复制其 Vite/Pages 双工程。Lanveriq 唯一 tsconfig 增加 next.config.ts；保持 strict/noEmit/isolatedModules、全 src（含 owner-only/测试）、Next 生成声明及原 alias；现有锁定 TS AST parser 解析 root 列表，拒绝漏检、关闭严格选项或普通根混入契约生成物，CI 在实际 typegen/build 后再核对。真正编译仍由锁定 TypeScript 7 和 Next 执行，parser 不代替编译、import graph 或路由验收；不新增配置文件/依赖，不改变运行时隔离。

**OpenAPI/Orval 契约治理（2026-12-03）：** 参考 [Merchivra 生成生命周期](https://github.com/kunlong-luo/merchivra/blob/e5710a3e155027e5d3b8b44b0647437985691e85/apps/web/scripts/ensure-orval-generated.mjs) 的单一入口、GET query/POST mutation、生成物防漂移；Lanveriq 仅一份 Springdoc 实际生成契约，不复制静态多域 JSON 或生成缓存。复用 Server 校验器作为 api:generate 前置，拒绝非内部引用与非唯一 Cookie 认证替代项；CI 强制 fresh test、双层真实 typecheck、生成物未跟踪。DTO 断言在既有 typecheck.ts 集中，generated-client.ts 保留实际 hook 及 DTO 桥接，禁止以文本标记代替类型。普通/owner 运行时实现、路由与认证不变，不提前发布候选客户端。

**Docker/私有 health 准入（2026-12-03）：** 参考 Merchivra 多阶段构建、非 root、最小运行依赖、固定端点/超时/JSON 探针。Lanveriq 未批准 Server/Web 容器拓扑，不新增 Dockerfile/Compose 或直接复制跨容器 HTTP；保留现有 RustDesk/GPUI 隔离 fixture。复用本机 verify-local-server.sh，固定 HTTP loopback、禁 curlrc/代理/跳转、5s/64KiB、严格 200/JSON UP 且仅 status/标准 groups，匿名设备 GET 必须 403，拒绝详情、重复字段和超限；无响应原文。未来容器非 root/最小能力/私有网络/明确可写目录/镜像 provenance/日志及资源预算须单独验收，mTLS 不降级，管理端口不公开；生产仍 OFF。

## Naming
Rust: snake_case modules, PascalCase types; Java: conventional packages such as `com.lanveriq.server.devices`; frontend: feature folders and explicitly named hooks/components. API resources kebab-case; JSON field names snake_case across server and agent with documented mapping in TS client. UUID device/event identifiers, UTC timestamps.

## 云平台中立 / G-02 独立见证约束（ACTIVE）

- 现行默认 Server、Agent 和唯一 Next.js UI **不依赖 AWS S3、MinIO 或供应商对象存储 API**；不要为了实验性安全见证而向 `apps/server/build.gradle` 引入云 SDK。CI 会检查这一点。
- 使用 Java/标准库及既有安全库进行不可变见证的**离线拒绝优先校验**，而非自行实现对象存储或加密底层；只允许窄且无生产调用方的 `ReadOnlyArchivePort`。真正 provider adapter 必须有经批准的单独部署/构建边界及真实管理域、保留与密钥审查。
- G-02 不是采用某个开源组件就自动闭环。必须验证底层管理员无法回退/删除外部高水位，执行真备份恢复及权限否定测试；详见 [ADR-0012](../architecture/adrs/0012-independent-fido-witness-object-lock.md)、[C18f 选型与验收](../security/independent-worm-provider-evaluation-d4-c18f-2026-11-22.md)。原 C18c/d 的 AWS 代码和 CI 只保留历史证据，不是当前依赖。

## Java backend build
**Gradle 9.9.2 发行版（已校验 9.8.2 Wrapper JAR）**, Groovy DSL `build.gradle`, Spring Boot Gradle plugin **4.2.0**, Java 25 toolchain and JaCoCo 0.8.16. Start with one `apps/server` Gradle module; Java domain packages stay logical modules. Use **Spring Data JPA/Hibernate** as the only direct application persistence API; use JPA native SQL for PostgreSQL-specific event/inventory operations within explicit transactions, and Flyway for schema migrations. No direct `spring-boot-starter-jdbc`. **Do not introduce Maven, a second Java build system or all dependencies from the unrelated IoT reference.** See [技术版本](technology.md), [actual Gradle build](../../apps/server/build.gradle) and [settings](../../apps/server/settings.gradle).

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

## 算法、设计模式与性能工程规范（2026-12-05 ACTIVE）

采用符合业务边界的成熟算法与框架能力，不以模式数量、语言或框架品牌替代证据。变更热路径时说明数据规模、时间/空间复杂度（含最坏情况）、I/O 次数、内存/队列上限、并发冲突和失败恢复；对安全关键操作保留拒绝、审计与原子性。

| 组件 | 复用现有实现 / 优化优先项 | 必要约束 |
| --- | --- | --- |
| Agent Rust/Tokio/SQLite | 指数退避+有界抖动、防抖、持久 checkpoint、异步 I/O、精确 ACK；在现有采集/发送路径按测量引入增量采集、受限批处理及背压 | 不无限重试/排队；保留序列、revision、幂等与显式 gap；断网/重连/取消/重启一致性；不因性能启用未批准采集 |
| Server Spring/JPA/PG18 | Repository、service/facade、DI、事务工作单元；批量 INSERT/冲突去重，查询投影；按实际 EXPLAIN 与基线选索引/游标分页、受限并发、连接池 | 避免 N+1、无界全表/大事务、持锁网络 I/O；保持固定 RBAC/RLS/ACL、审批窗口和审计；Redis 仅经审查缓存非授权数据，默认 OFF |
| Web Next/React | 单一设计系统、查询策略、分页、按需加载；大列表虚拟化及请求合并仅在规模/测量需要时采用 | 缓存按身份与数据范围隔离；不缓存安全决定、凭据或撤回状态；保持取消、会话变化清空与无自动重试边界 |
| Desktop GPUI/Rust | 原生组件、异步任务、有界状态、按需渲染；根据 profiling 决定列表虚拟化、分配优化 | UI 线程不承担阻塞 I/O，保持键盘/输入法/可访问性、权限分离、历史状态真实；不为提速绕过原生 broker 或信任检查 |

性能变更走 **测量→定位→设计→实现→同条件复测**；以现有 [Performance](../testing/strategy.md#performance) 和 V2.1 评分子项为准。复杂抽象、微服务、CQRS、消息中间件、额外数据库、Redis 集群、虚拟线程或自制无锁算法不是默认方案；先证明既有能力不足，再经范围/成本/安全审查。复用现有工具、CI 与本机开发环境；不增加当前 PF 的独立任务或部署授权。性能目标未测不等同失败，也不等同达标。性能回归与安全正确性同时记录，安全优先。

## Security
No hardcoded secrets, private employee data in fixtures, hidden monitoring, insecure TLS, database credentials in frontend, or network-public PostgreSQL. CI tokens minimal permissions; production logs redacted.

### Next.js 生成声明文件（2026-12-03）
`apps/web/next-env.d.ts`、`.next/`、`*.tsbuildinfo` 是本地/CI 生成物，不提交、不手改；保留 tsconfig include。`pnpm typecheck` 先 `next typegen` 再 `tsc --noEmit`；Web Orval 跨应用契约 CI 也先 typegen。开发/构建由 Next 自动重建声明；不将开发与构建生成路径差异当业务源码。CI 检查文件生成且 Git 未追踪。不改变任何运行时授权或 PF-01 验收。

## 现行应用配置规范（2026-12-03）

| 范围 | 当前规则 |
| --- | --- |
| Java/Gradle | 自动用实际解析依赖的 Spring 配置元数据检查已知弃用 YAML 键（不检查所有未知键）；Java 25 toolchain、UTF-8、BOM、Wrapper JAR/发行版 SHA-256、Maven Central 集中管理 FAIL_ON_PROJECT_REPOS；插件入口保留 Gradle Plugin Portal；弃用警告全量输出。依赖候选未独立审信，不将自动生成摘要当成信任。 |
| 环境 | 公共 application.yml + dev/test/prod 三种普通 Profile；源码默认 active=dev，不默认激活 test；Gradle/隔离合成基线显式 default，独立测试按既有显式 profile；dev/test 限定个人 loopback 目标，prod 拒绝启动。专项 application-mtls.yml 位于主资源，显式 mtls 最后叠加 dev/test，隔离 CI 可单独 mtls；拒绝反序、生产组合、local/local-test 与旧 acceptance profile；数据库角色测试仍传入隔离参数。运行方式以 [server README](../../apps/server/README.md) 为准。 |
| HTTP 安全 | loopback、graceful shutdown、Boot 4.2 server.request.header.forwarded.strategy=none；不信任任意转发头。Secure/HttpOnly/SameSite cookie；请求详情和异常/堆栈默认不输出；Actuator 仅显式只读 health，无细节；OpenAPI/Swagger 默认关闭。 |
| 持久化 | Flyway 唯一迁移、validate-on-migrate、SQL init never、JPA ddl-auto validate、open-in-view=false、show-sql=false、统计默认关闭、集合 fetch 分页保护；原生 JPA SQL 参数绑定、事务回滚与明确 flush/clear；禁止平行 JDBC DAO。 |
| HikariCP / 性能 | 稳定池名、JMX/暂停关闭；连接池容量和超时保持框架默认，不能用临时两连接池证明业务容量。按 [性能测试](../testing/strategy.md#performance) 测量后再调池、索引、原生 DML 批处理和事务/HTTP 超时；不缓存身份、RBAC 或会话撤销。 |
| Gradle 缓存 | 编译输出与严格 Configuration Cache 已有隔离实验；仅按需开启，Test 不允许任务输出缓存；正式验收仍需实际执行。全局缓存、跨 runner 配置缓存和未经审查的依赖校验不启用。 |
| Web | 唯一 apps/web，strict TypeScript、next typegen、Node 24.x、pnpm 锁、standalone 与断开 Pages 分离；不绕过类型检查或生产 owner 路由限制。保留独立 tsconfig.contract.json（生成契约单独验收）、components.json（组件 CLI 配置）、postcss.config.mjs（Tailwind 4 构建）；生成 next-env.d.ts/.next 不追踪。dev:local 是兼容别名；未完成所有调用审计前不删。 |
| Agent / Desktop | 各自 rust-toolchain.toml 同为 1.100.0 / minimal / rustfmt + clippy，CI 检查文件一致与实际工具版本；独立 Cargo.lock（桌面另有 SHA-256）、均 publish=false；Agent rust-version 1.94、Desktop 1.100 为保留的 manifest 约束，不是较旧编译器兼容性证明。格式/Clippy 严格 gate 已用于 Agent，桌面先审计再决定全量 gate；GPUI 锁、包身份、权属声明与生产权限不变。 |

依赖准入：保持模块化单体与 JPA 事务边界；Redis 仅默认 OFF 的短 TTL 提示/健康检查，非权威；不新增 Kafka、InfluxDB、空间分析、通用规则引擎、云 SDK 或无实际消费者的监控代理。PKCS#10 使用成熟 BC/JCA，限流用 Bucket4j/Caffeine，不缓存授权；不无条件设 83% 覆盖率门槛。详见 [technology](technology.md)、[测试策略](../testing/strategy.md) 及 [AGENTS](../../AGENTS.md)。

官方依据：[Spring Boot 4.2 弃用属性](https://docs.spring.io/spring-boot/appendix/deprecated-application-properties/)、[外部配置](https://docs.spring.io/spring-boot/reference/features/external-config.html)、[Actuator](https://docs.spring.io/spring-boot/reference/actuator/endpoints.html)、[初始化](https://docs.spring.io/spring-boot/how-to/data-initialization.html)、[Gradle 仓库](https://docs.gradle.org/current/userguide/centralizing_repositories.html)、[依赖验证](https://docs.gradle.org/current/userguide/dependency_verification.html)、[配置缓存](https://docs.gradle.org/current/userguide/configuration_cache_adoption.html)、[HikariCP](https://github.com/brettwooldridge/HikariCP)、[Next TypeScript](https://nextjs.org/docs/app/api-reference/config/typescript)、[Cargo manifest](https://doc.rust-lang.org/cargo/reference/manifest.html)。

## 配置治理证据与剩余任务

- 过去所有工程配置增量的准确 SHA、CI、首轮失败、缓存计时、PG18 证据与安全约束，保留于[精简前固定全文](https://github.com/kunlong-luo/lanveriq/blob/250e2a871bc39c7bc693e8f8ee3d318c72453c49/docs/development/standards.md)；此处不再累计每日流水。
- 1716ec6a 专项 Profile 迁移：PG18 #47027997803、PF-01 TLS #47027997578、browser #47027997671、Caddy/PG18 #47027997700、MVP-13 owner Web #47027997611 SUCCESS；原 unit #47027997741 FAIL（Caddy 静态旧路径），250e2a87 修复后的 unit #47028273287 与 docs #47028273151 SUCCESS。原失败保留；本机专用 IDEA 参数需按 README 更新。
- 43b7dbbe 初迁移 Boot 4.2 forwarded property，unit #47029139044、PG18 #47029138980、compile #47029139006、RD-2 #47029138946 SUCCESS；真实 PF-01 #47029138969、Caddy/PG18 #47029139030 FAIL（guard 仍读取旧属性，拒绝启动）。5be1b6b6 docs #47029483580、Web fast #47029483618 FAIL（历史 DSL 相对断链）。修复 40f2f4ee 八项 SUCCESS：unit #47029722244、compile #47029722236、RD-2 #47029722358、docs #47029722251、Web #47029722233、PF-01 TLS #47029722235、PF-01 browser #47029722324、Caddy/PG18 #47029722264；原失败保留。Agent/Enrollment guard 要求新属性显式 none、旧属性不存在，负测覆盖非 none 及新旧并存。
- 本次文档收敛：移除旧 local 示例和历史 Gradle 示例全文；历史 backend-stack 保留轻量兼容入口，实际配置、版本与规则分别见 server README、technology 和本页。未自动删除本机忽略的 application-local.yml、独立安全证据或 Tauri 通用安全实验。后续继续审计前端/桌面/Agent 冗余配置和独立历史资料引用，避免按名称批量删除。
- 45853ec2 增加 BundledConfigurationMetadataTest：复用 Boot YAML loader、现有 Jackson 及实际依赖 META-INF/spring-configuration-metadata.json，检查四个普通 YAML 与外部 mTLS overlay 的精确已知弃用键（含 list 索引）；正向确认新旧 forwarded key 元数据存在、负例拒绝旧键；仅输出文件名/键名，不读取宿主私有配置或解析秘密。原 unit #47030395616 CANCELLED，RD-2 #47030395605 SUCCESS；仅文档变更 b00450ce 的实际 unit #47030501060 SUCCESS（job 143993968824），docs #47030501063、Web #47030501350、RD-2 #47030501019、source-preview #47030501126 SUCCESS；原取消记录保留。依据 [官方 metadata format](https://docs.spring.io/spring-boot/specification/configuration-metadata/format.html)。不保证未知键、已移除且无元数据的键、任意环境/CLI 覆盖或所有第三方配置合法。
- c3c1427d：新增桌面 rust-toolchain.toml 与 Agent 一致；原生 CI 与 Agent L1 校验实际 Rust 及组件可用性，原生 workflow 路径覆盖新文件；Agent Cargo.toml 加 publish=false，保持原 license、rust-version、依赖与锁文件不变。以 [rustup overrides](https://rust-lang.github.io/rustup/overrides.html)、[profiles](https://rust-lang.github.io/rustup/concepts/profiles.html) 与 [Cargo CI](https://doc.rust-lang.org/cargo/guide/continuous-integration.html) 为依据。CI #47030827114 Agent、#47030827116 GPUI、#47030826969 Windows、#47030827085 broker、#47030827117 Signed-By、#47030827105 Caddy/PG18、#47030827043 RD-2 已触发，待复核。组件可用性不等于全量 fmt/Clippy PASS；桌面全量格式与 Clippy 审计 NOT RUN。未新增 publish/release 权限或本机操作。
- 6a42a2ac：按维护者要求将 upstream-mtls.yml 迁至主资源 application-mtls.yml，删除旧文件；三处真实 TLS 启动统一 --spring.profiles.active=mtls。三普通环境 + 一个显式专项 overlay；dev,mtls / test,mtls 保留专用 DB guard，mtls guard 拒绝非 loopback:8443/TLS1.3/client-auth=need/转发头 none/Agent assertion 关闭及不允许组合；原 ingress pin 与业务 flags 保持。禁止 local/local-test 旧名启动；私有忽略文件不在 Git 树，保留 ignore、防误提交，不擅自删除宿主秘密。功能 CI #47031453565/#47031453657/#47031453525/#47031453562/#47031453611/#47031453617/#47031453536/#47031453566 已触发；另补真实 ConfigData profile 叠加负测及静态 Caddy launcher 路径修正，完整 CI 待核实。未批准真实注册、生产或发行。
- 8434f32d：Orval 8.44.0 合并到唯一 apps/web devDependencies，复用两份既有锁的 289 package/289 snapshot 条目（重合 30 条完全一致，原 integrity/版本不改）；保留 esbuild 构建白名单、严格 generated-only 检查及 Next 跨应用 tsconfig。五项 Web/RD-2 CI SUCCESS；契约 #47033222481 job 144002930073 实际 Springdoc、冻结锁安装、Orval、双层 typecheck、auth mutation/分页 header/sensitive marker SUCCESS；最终 artifact 上传因隐藏目录默认过滤 FAIL，原失败保留。修复限定 `.generated-contract/**/*.ts` 并显式 include-hidden-files，移除后端独立 Node 工程九文件、文档与防复活检查同步；修复 bbad01b8 契约 #47033501386 job 144003867295 SUCCESS（含实际上传）；只生成候选客户端，不替换运行时 API，不部署。
- 2026-12-03 本轮基础工程治理收尾：单持久库/共享 Redis、Boot 日志与有效属性 guard、Gradle Wrapper、PG 权限/备份边界、Redis 隔离 ACL、Next 类型覆盖、Orval、私有 health 和目录登记已取得对应 CI；详见[目录审计](../governance/repository-layout-audit-2026-11-24.md)。收尾 bd44396 四项 CI SUCCESS（详见目录审计）；不再为形式统一增建项目、配置或文档。可信依赖审信、实际负载/SQL/全链路预算、宿主机 DB/Redis ACL 与日志采集、应用容器拓扑及桌面独立 L3 归既有任务/Gate 按需处理，不视为已验。**回归 PF-01 BLOCKED（唯一产品任务），G-05 FROZEN、71/100、Gate 0/10；生产 OFF。**

