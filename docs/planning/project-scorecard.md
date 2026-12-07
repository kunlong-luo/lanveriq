# Lanveriq 工程成熟度自评（非发布许可）

**ACTIVE · 2026-12-07 · main · 评分 V2.1：75.5/100 · PF 4/8（PF-01～04 限定 DONE）· 发布 Gate 0/10 已关闭 · v0.1 NOT RELEASE READY。** 非发布许可。

## 评分 V2.1（100 分；2026-12-05 维护者批准）

工程质量、PF 限定产品结项、[G-01～G-10 发布门禁](release-gap-register.md)独立记录。冻结 G-05 不限制其他工程维度得分；只有 Gate 决定发行。旧版 V1 **71/100**（15+12+19+13+9+3）保留于[固定基线 b12169c9](https://github.com/kunlong-luo/lanveriq/blob/b12169c9c5a0317a2a70269cf1fa964b1284d966/docs/planning/project-scorecard.md)；[V2.0 70/100](https://github.com/kunlong-luo/lanveriq/blob/58e0ee3b961e1b0c2b116e6b011d90db2ff984b4/docs/planning/project-scorecard.md) 固定留档；V2.1 仅细分性能维度，总权重不变。跨版本差值非工程增减。

| 维度 | 满分 | 得分 | 子项得分（分子/上限）及证据、缺口 |
| --- | ---: | ---: | --- |
| 架构设计与技术选型 | 15 | **13** | 成熟栈 5/5：四应用依赖；职责/数据边界 5/5：单 Web/Server、PG/SQLite；配置与部署 3/5：单持久库、Redis 默认 OFF；独立运行拓扑/故障隔离缺证。 |
| 代码质量与可维护性 | 15 | **11** | 分层及复用 4/5：Spring 服务/JPA/Flyway、Rust 模块；依赖/契约/构建 4/5：Gradle、pnpm/Cargo locks、Orval；生命周期 3/5：单入口、受限工具；复杂度等待评。 |
| 产品功能完整度 | 20 | **15** | 注册 4/5：PG18六动作与合成联合PASS，独立全链未验；心跳/资产 5/5：PF-02 心跳及 PF-03 f0f959be 完整限定资产联合PASS；恢复/监控 4/5：同源背压/缺口/精确 ACK/恢复；自动恢复与完整监控未验；管理/诊断/统一流程 2/5：本机 MVP，后续 PF 未结项。部分能力非 DONE。 |
| 安全与权限体系 | 15 | **12** | 认证/传输 4/5：合成双 mTLS、会话/Origin/CSRF/RBAC；事务授权 5/5：六动作绑定、RLS/ACL、审批/撤回/过期/原子审计；身份/密钥/运行隔离 3/5：custody/拒绝证据，真实独立 OS/transport/审批发布未验。 |
| 自动化测试与 CI/CD | 10 | **9** | L1 3/3：单测/构建/类型；L2 4/4：真实 PG18、TLS、Rust、Chromium；证据与回归治理 2/3：强制 JUnit、联合PASS及失败保留，独立四端未验。 |
| 性能与资源效率 | 10 | **3.5** | 算法/数据结构 1.5/1.5、并发/调度 1/1.5、查询/存储 1/2、CPU/RSS 0/2、API/吞吐 0/2、桌面/Web 渲染 0/1。PG18 与 SQLite 1440 样本；其余待验。详见[性能证据及计分](../testing/strategy.md#performance)。 |
| 用户体验与操作流程 | 10 | **7** | Web 3/4：统一设计、Chromium 与两步签发；桌面 3/4：GPUI 唯一入口、KDE/X11 12/12 所有人报告；跨端操作 1/2：合成三动作、普通导入/取消/恢复PASS；独立全链未验。 |
| 文档与工程治理 | 5 | **5** | 权威/目录 2/2、证据/交接 2/2：单账本、路径 CI 与固定 SHA；评分可复核性 1/1：同口径复评、固定 SHA/CI 与差值。 |
| **合计** | **100** | **75.5** | 13+11+15+12+9+3.5+7+5=75.5；不是发布阈值。 |

## 首次评分依据与复评规则

V2.1 评估基线 `6faf6d6a`，仅重核性能子项；其余沿用 V2.0 证据。非全仓压测。
- [技术/配置规范](../development/standards.md)、[目录审计](../governance/repository-layout-audit-2026-11-24.md)、[本机 MVP 16/16 限定账本](local-mvp-tasks.md)；所有人报告非 L3。
- PF-01 及历史 L1/L2 见 ACTIVE PLAN；非独立四端。
- [断网重送](https://github.com/kunlong-luo/lanveriq/actions/runs/45554279736)、[PG18 恢复](https://github.com/kunlong-luo/lanveriq/actions/runs/45742025955)、[查询/池](https://github.com/kunlong-luo/lanveriq/actions/runs/47025500392) SUCCESS；非物理灾备或性能达标证明。

0=无证据，部分分=有界证据，满分=约定能力及必要验证成立。检查点退出或证据实质变化时复评，记录功能 SHA/CI/环境、旧→新、理由及缺口；允许扣分，PENDING/NOT RUN 不计新分，不重复计分，不为提分扩大 PF。口径调整须维护者批准、固定前版；90/100 仅愿景。

**复评 71→73：** [固定前版及 PF-02 证据](https://github.com/kunlong-luo/lanveriq/blob/d69fe309b5a03715e4836f56cccf84ca0f91fc01/docs/planning/project-scorecard.md)，心跳/资产+1、治理+1。

**2026-12-07 复评 73→74→74.5：** [固定前版证据](https://github.com/kunlong-luo/lanveriq/blob/980d7d79ba485ac7f74e77e4c98c65b5aaf45a98/docs/planning/project-scorecard.md)，PF-03 心跳/资产+1，PF-04 算法+0.5。**74.5→75.5：** 1a16f8ee 14/14，[Batch A #47789444195](https://github.com/kunlong-luo/lanveriq/actions/runs/47789444195) 3/3、GPUI #47789444079 4/4；恢复/监控3→4（同源背压、显式缺口、精确ACK及恢复，隔离L2），性能3.5不变；PF-04限定DONE。目标85/性能6/质量13/架构14未达。PF-05 共享统计检查点 981ec347 的 [Next CI #47803858072](https://github.com/kunlong-luo/lanveriq/actions/runs/47803858072) 134/135 PASS，五个相关工作流同一 SSR 断言 FAIL；修复待 CI，完整监控和新增性能实测 NOT RUN。现有 PF-04 已验范围与 V2.1 75.5/3.5 基线不变，本检查点不增分。

## 生产发布能力：NO-GO（0/10 已关闭）

G-01～10 全部 OPEN，G-05 FROZEN；PF-01～04 限定 DONE、PF-05 IN PROGRESS。真实 MFA/CA、独立 WORM/KMS/物理恢复、发行签名/Polkit broker、COSMIC L3、法务/隐私/许可仍由[唯一发布门禁](release-gap-register.md)约束。不因评分或开发结项改变；生产联网/采集/自动恢复/远控/CA 签发 OFF。无正式发行件，v0.1 NOT RELEASE READY。
