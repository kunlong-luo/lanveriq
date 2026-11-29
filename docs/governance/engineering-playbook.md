# Lanveriq 工程协作与交付规范

**ACTIVE · 2026-11-22 · 仅批准源码研发，v0.1 NOT RELEASE READY。**

## 核心工程决策
1. **成熟生态优先**：标准库/平台能力 → 官方框架 SDK → 活跃维护的成熟依赖 → 小量适配 → 证明必要才自研。核对版本锁文件、许可、安全更新、平台兼容和退出策略。不能因复用库就省掉权限/事务/可靠性测试。
2. **单主分支**：当前维护者要求只在 `main` 迭代，先核对远端 SHA，使用非强推提交，失败保留原 SHA+修复 SHA。多人协作和生产前需重新评估分支保护。
3. **Linux-first**：首发目标 Pop!_OS 24.04。实机桌面环境 COSMIC/KDE、会话 X11/Wayland 必须实测，不能按早期计划假定。Windows11 和 RustDesk 另行验收。
4. **安全默认拒绝**：生产联网、采集、自动恢复、远控 RD-2、CA 签发、正式 FIDO 可信根、管理员 WebAuthn MFA 默认 OFF。合成根、签名、CRL、TLS 声明、PostgreSQL 摘要和未托管离线见证不能自己授权。
5. **云中立默认原则**：Lanveriq 的正常设备/管理/后端功能不要求 S3 或 AWS SDK。G-02 只规定独立不可回退见证的安全性质，不规定云厂商；供应商 SDK 不能未经具体部署批准进入默认后端依赖。自建对象存储的 API Object Lock **不等于**抵御同一物理/集群管理员的删除攻击；必须做跨行政域、底层特权攻击、密钥和可信时间的真实负向测试。[ADR-0012](../architecture/adrs/0012-independent-fido-witness-object-lock.md) · [独立介质选型矩阵](../security/independent-worm-provider-evaluation-d4-c18f-2026-11-22.md)。
6. **技术栈以源码为准**：`apps/web` 唯一 Next.js16/React19/Tailwind4/Base UI；Java25 Gradle/Spring Boot4/JPA/Hibernate/Flyway/PG18；Rust/Tokio/SQLx SQLite/reqwest-rustls TLS1.3/mTLS/严格 ACK。无 Vite/`web-next`、Maven、裸 JDBC DAO、自造协议。

## 每次任务的固定工作流
- **核对**：当下 `main`、[CURRENT_STATUS](../CURRENT_STATUS.md)、相关源码/测试、[ADR](../architecture/adrs/README.md)、[发布差距](../planning/release-gap-register.md)。
- **定义**：功能范围、不可打开的生产能力、角色/设备/会话/数据边界和能自动断言的失败路径。
- **实现**：优先维护好的上游库；认证/证书/权限/数据库/ACK 同时写负向测试。Flyway 只向前迁移，校对历史升级计数和回滚，数据库审计真正原子化。
- **证据**：L1 真实执行单元/类型，L2 disposable PG18/Caddy/TLS/Agent/Chromium，L3 授权 Pop!_OS 实机/实际组织审查。报告精确 **功能 SHA、workflow/run ID、环境、PASS/FAIL/PENDING/NOT RUN**。不能借另一 SHA/只编译/伪造 XML/未触发工作流说 PASS。
- **文档**：每次功能改动同步 SPEC、CURRENT_STATUS、相关发布 Gate 和接口/测试规范；架构取舍写 ADR（有 Alternatives/Status/Supersedes），详见 [文档生命周期](document-lifecycle.md)。
- **交接**：具体修改与文件、验证到哪里、缺少什么外部信任/实机证据、下一任务的退出标准。不虚构上线时间。

## 本机联调体验（维护者要求 2026-11-29）

日常优先三入口：IDEA 专用本机后端配置、Web `pnpm dev:local`、原生桌面 Cargo Run；个人连接路径一次性保存于 XDG 私有目录，不进仓库。默认配置仍断开或拒绝，只有明确授权的本机入口临时接通。将依赖、构建、安全负测、临时入口与恢复自动化；不要求所有人重复执行已有精确 SHA 的 CI。真实登录、实机体验及不能自动证明的外部权限/收尾仍须据实确认。日常启动不等于验收通过；统一 `accept:local` 或相应本机工具按任务 DoD 收集一次脱敏报告。异常、未执行及生产 Gate 保留，禁止为简化流程关闭 TLS/RBAC 或扩大授权。见[本机 Web 执行卡](../operations/mvp13-local-owner-web.md)。

核心 L1 统一为仓库根 `tools/check.py unit <web|server|agent|desktop>`（隔离 GitHub Actions 专用），沿用既有原生命令及组件 workflow；失败停止、未执行单列、结构化报告携带 SHA 和范围。其他专项安全/集成门禁原样保留。日常不运行完整测试；只有排障时可选 `python3 tools/check.py status`（仅监听状态，不启动服务/不代表认证或验收）。正式本机结果一次回传，禁止为了减少人工步骤而将 NOT_RUN 写为 PASS。详见[统一测试策略](../testing/strategy.md)。

## UI 与信任边界
- Next.js 应始终表达无数据/未连接/权限不足/未验证状态；不编造在线设备数、操作成功或监控图。复用 [设计系统](../development/frontend-design-system.md)、Base UI，响应式、滚动、键盘、无障碍和减少动画须可验证。Craftwork 只作方向参考，不拷贝未授权素材。
- Rust Agent 在数据库确认后才承认 ACK，未知提交必须保留待审状态；UI WSS 是提示，不代替服务端事务。mTLS/Host/Origin/RBAC/会话绑定在服务器端。
- FIDO D4-C9–C16 只能输出 untrusted，真实官方根和 CRL、组织审核密钥、外部 WORM/可信时间、管理员硬件 WebAuthn MFA 与生产 CA 仍是 [OPEN Gate](../planning/release-gap-register.md)。

**完成标准**：[DoD](../planning/definition-of-done.md) · [L1/L2/L3](../testing/strategy.md) · [当前技术](../development/technology.md) · [复用优先](../development/reuse-first-policy.md)。
