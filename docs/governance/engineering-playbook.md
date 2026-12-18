# Lanveriq 工程协作与交付规范

**ACTIVE · 2026-11-22 · 仅批准源码研发，v0.1 NOT RELEASE READY。**

## 核心工程决策
1. **成熟生态优先**：标准库/平台能力 → 官方框架 SDK → 活跃维护的成熟依赖 → 小量适配 → 证明必要才自研。核对版本锁文件、许可、安全更新、平台兼容和退出策略。不能因复用库就省掉权限/事务/可靠性测试。
2. **单主分支**：当前维护者要求只在 `main` 迭代，先核对远端 SHA，使用非强推提交，失败保留原 SHA+修复 SHA。多人协作和生产前需重新评估分支保护。
3. **Linux-first 验收**：Windows/Linux 为产品支持目标，首台真实验收 Pop!_OS 24.04 KDE/X11；COSMIC/Wayland、Windows 仍需独立实机证据，RustDesk/RD-2 OFF。SO-01 是唯一当前授权开发任务。
4. **安全默认拒绝**：生产联网、采集、自动恢复、远控 RD-2、CA 签发、正式 FIDO 可信根、管理员 WebAuthn MFA 默认 OFF。合成根、签名、CRL、TLS 声明、PostgreSQL 摘要和未托管离线见证不能自己授权。
5. **云中立默认原则**：Lanveriq 的正常设备/管理/后端功能不要求 S3 或 AWS SDK。G-02 只规定独立不可回退见证的安全性质，不规定云厂商；供应商 SDK 不能未经具体部署批准进入默认后端依赖。自建对象存储的 API Object Lock **不等于**抵御同一物理/集群管理员的删除攻击；必须做跨行政域、底层特权攻击、密钥和可信时间的真实负向测试。[ADR-0012](../architecture/adrs/0012-independent-fido-witness-object-lock.md) · [独立介质选型矩阵](../security/independent-worm-provider-evaluation-d4-c18f-2026-11-22.md)。
6. **技术栈以源码为准**：`apps/web` 唯一 Next.js16/React19/Tailwind4/Base UI；Java25 Gradle/Spring Boot4/JPA/Hibernate/Flyway/PG18；Rust/Tokio/SQLx SQLite/reqwest-rustls TLS1.3/mTLS/严格 ACK。无 Vite/`web-next`、Maven、裸 JDBC DAO、自造协议。

## 多会话协作与单一写入（2026-12-07 维护者批准）

一个 Lanveriq ChatGPT Project，按需保留项目总控、架构与技术、产品/UI、质量与发行四类长期分析会话；它们可并行只读，但不各自维护计划。Codex 或其他获授权实施工作区负责单一 PF 任务的源码、测试、必要文档与 Git 提交。Git main、源码/锁/迁移、现有权威文件与确切功能 SHA 的 CI 是确定事实来源，聊天只作讨论与交接入口。

同一时刻只允许一个写入会话（含文档）。启动或续作须先确认写入权、最新 HEAD、任务状态及实际 CI；交接以已提交检查点、未提交工作归属、剩余退出项和下一具体动作为准，不能覆盖他人改动。当前 main-only 禁止擅建并行分支/worktree、强推或并发修改；团队化后另行审批分支策略。

以完整用户业务而非端或微小测试为任务边界。当前任务在 ACTIVE PLAN 内记录基线、目标/依赖、范围与非目标、复用、安全负测、有限检查点、性能测量、退出标准和证据。优先集中源码、必要优化与测试，在稳定功能检查点提交，核实必要 CI 并覆盖更新交接；无需每个格式修复或普通失败征询继续。待 CI 可做本任务内不干扰在途验收的工作，但不得伪报 PASS、因频繁提交取消必要验收，或转做未授权下一 PF。实际授权、重大变更、不可自动代替的本机观察或无安全解法才请求维护者。满足 DoD 后限定 DONE 停止；必需证据未通过则保留 IN PROGRESS/BLOCKED，明确下一动作。

## 每次任务的固定工作流
- **核对**：当下 `main`、[CURRENT_STATUS](../CURRENT_STATUS.md)、相关源码/测试、[ADR](../architecture/adrs/README.md)、[发布差距](../planning/release-gap-register.md)。
- **定义**：功能范围、不可打开的生产能力、角色/设备/会话/数据边界和能自动断言的失败路径；新增路径必须先应用 [目录与文档准入](document-lifecycle.md#新增目录与文档准入)，能更新既有权威就不创建。
- **实现**：优先维护好的上游库；认证/证书/权限/数据库/ACK 同时写负向测试。Flyway 只向前迁移，校对历史升级计数和回滚，数据库审计真正原子化。
- **证据**：L1 真实执行单元/类型，L2 disposable PG18/Caddy/TLS/Agent/Chromium，L3 授权 Pop!_OS 实机/实际组织审查。报告精确 **功能 SHA、workflow/run ID、环境、PASS/FAIL/PENDING/NOT RUN**。不能借另一 SHA/只编译/伪造 XML/未触发工作流说 PASS。
- **文档**：每次功能改动同步 SPEC、CURRENT_STATUS、相关发布 Gate 和接口/测试规范；架构取舍写 ADR（有 Alternatives/Status/Supersedes），详见 [文档生命周期](document-lifecycle.md)。
- **交接**：具体修改与文件、验证到哪里、缺少什么外部信任/实机证据、下一任务的退出标准。不虚构上线时间。

## PF-01 产品优先分层结项（2026-12-03 维护者批准）

集中完成普通操作入口、独立材料交付及错误收敛；停止把逐轮像素/键盘焦点自动化当成开发关键路径。保留自动安全 L1/L2，昂贵原生联合按里程碑触发；现有证据按准确 SHA 与未改变范围复用，失败如实保留。一次必要的获批开发环境普通用户操作观察补充交互证据，不能替代独立安全/生产 L3。详见 [测试策略](../testing/strategy.md) 与 [ACTIVE PLAN](../planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)。PF-01 未完成不进入 PF-02，生产和发行门禁不变。

## 工程效率与可维护性（2026-12-02 维护者批准）

- **P0：提交前质量检查。** 优先复用 `tools/check.py` 的统一范围定义及现有原生命令，提交前运行受影响组件格式化/检查（Rust fmt、Clippy、test；Java Gradle test/现有检查；Web lint/typecheck/test）。无可用本机构建环境时记录限制，先用精确 SHA 的快速 CI 核实，不假装本地执行。格式修复与功能结果分开。
- **P0：CI 收敛。** 以现有 65 个 workflow（2026-12-02 基线文件计数，不等于 65 个必跑 job）为审计起点，测量关键路径耗时、重复构建、排队、失败/取消比例；抽取共享构建步骤或 reusable workflow，保留路径过滤和独立安全证据。Cargo/Gradle/pnpm 缓存按 OS/架构/工具链/锁文件及构建配置隔离，锁定依赖、禁止不可信缓存绕过签名/来源验证；冷缓存定期复验。不要频繁提交使关键同 SHA 联合验收被取消；快速失败先修复，重型任务按变更风险及里程碑执行。减少冗余不是删除独立安全负测，必须保留所需 L2/L3、历史失败及原始证据。
- **P0：运行时与验收分离。** 把已证实的注册、导入、激活、身份恢复收敛为可复用领域模块，独立测试脚本仅驱动真实产品入口；不将 hosted-CI 环境变量、假回执、临时父进程或合成签名当正式授权。遵循[目标架构](../architecture/system-overview.md)。
- **P1：契约、可观测性、性能与依赖。** 复用 Springdoc/Orval 契约及类型生成、结构化脱敏日志、Actuator 和按需 Micrometer；避免高基数敏感标签；使用真实负载与资源基线优化查询、GUI/Agent、连接池及构建。性能方法以[测试策略](../testing/strategy.md#performance)为准。依赖分组升级、锁文件、许可证与漏洞审计优先于追逐版本；保留回退 SHA。
- **P1：文档治理。** 本规范只管理工程规则，技术策略、性能目标、实施顺序分别归技术文档、测试策略、ACTIVE PLAN；CURRENT_STATUS 只写当前事实。历史独立失败/攻击证据不删除，重复叙述用固定 SHA 或唯一权威链接。按[文档生命周期](document-lifecycle.md)更新。

上述为渐进实施要求，不表示 CI 已重构、缓存已启用或性能达标；不新增独立平行任务，不修改发布审批。工程优化应随当前 PF 任务完成。

## 本机联调体验（维护者要求 2026-11-29）

日常优先三入口：IDEA 专用本机后端配置、Web `pnpm dev:local`、原生桌面 Cargo Run；个人连接路径一次性保存于 XDG 私有目录，不进仓库。默认配置仍断开或拒绝，只有明确授权的本机入口临时接通。将依赖、构建、安全负测、临时入口与恢复自动化；不要求所有人重复执行已有精确 SHA 的 CI。真实登录、实机体验及不能自动证明的外部权限/收尾仍须据实确认。日常启动不等于验收通过；统一 `accept:local` 或相应本机工具按任务 DoD 收集一次脱敏报告。异常、未执行及生产 Gate 保留，禁止为简化流程关闭 TLS/RBAC 或扩大授权。见[本机 Web 执行卡](../operations/mvp13-local-owner-web.md)。

核心 L1 统一为仓库根 `tools/check.py unit <web|server|agent|desktop>`（隔离 GitHub Actions 专用），沿用既有原生命令及组件 workflow；失败停止、未执行单列、结构化报告携带 SHA 和范围。其他专项安全/集成门禁原样保留。日常不运行完整测试；只有排障时可选 `python3 tools/check.py status`（仅监听状态，不启动服务/不代表认证或验收）。正式本机结果一次回传，禁止为了减少人工步骤而将 NOT_RUN 写为 PASS。详见[统一测试策略](../testing/strategy.md)。

## UI 与信任边界
- Next.js 应始终表达无数据/未连接/权限不足/未验证状态；不编造在线设备数、操作成功或监控图。复用 [设计系统](../development/frontend-design-system.md)、Base UI，响应式、滚动、键盘、无障碍和减少动画须可验证。Craftwork 只作方向参考，不拷贝未授权素材。
- Rust Agent 在数据库确认后才承认 ACK，未知提交必须保留待审状态；UI WSS 是提示，不代替服务端事务。mTLS/Host/Origin/RBAC/会话绑定在服务器端。
- FIDO D4-C9–C16 只能输出 untrusted，真实官方根和 CRL、组织审核密钥、外部 WORM/可信时间、管理员硬件 WebAuthn MFA 与生产 CA 仍是 [OPEN Gate](../planning/release-gap-register.md)。

**完成标准**：[DoD](../planning/definition-of-done.md) · [L1/L2/L3](../testing/strategy.md) · [当前技术](../development/technology.md) · [复用优先](../development/reuse-first-policy.md)。
