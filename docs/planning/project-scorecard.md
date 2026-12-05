# Lanveriq 工程成熟度自评（非发布许可）

**ACTIVE · 2026-12-05 · main · 评分 V2：70/100 · PF 0/8（PF-01 检查点 1 PASS，2 实施中）· 发布 Gate 0/10 已关闭 · v0.1 NOT RELEASE READY。** 维护者自定义刻度，非行业基准、认证或发布许可。

## 评分 V2（100 分；2026-12-05 维护者批准）

工程质量、PF 限定产品结项、[G-01～G-10 发布门禁](release-gap-register.md)独立记录。冻结 G-05 不限制其他工程维度得分；只有 Gate 决定发行。旧版 V1 **71/100**（15+12+19+13+9+3）保留于[固定基线 b12169c9](https://github.com/kunlong-luo/lanveriq/blob/b12169c9c5a0317a2a70269cf1fa964b1284d966/docs/planning/project-scorecard.md)；V1/V2 权重不同，70 不代表工程倒退，禁止直接比较差值。

| 维度 | 满分 | 得分 | 子项得分（分子/上限）及证据、缺口 |
| --- | ---: | ---: | --- |
| 架构设计与技术选型 | 15 | **13** | 成熟栈 5/5：四应用依赖；职责/数据边界 5/5：单 Web/Server、PG/SQLite；配置与部署 3/5：单持久库、Redis 默认 OFF；独立运行拓扑/故障隔离缺证。 |
| 代码质量与可维护性 | 15 | **11** | 分层及复用 4/5：Spring 服务/JPA/Flyway、Rust 模块；依赖/契约/构建 4/5：Gradle、pnpm/Cargo locks、Orval；生命周期 3/5：单入口、受限工具；全仓复杂度、重复率、跨端生命周期仍待评。 |
| 产品功能完整度 | 20 | **12** | 注册 4/5：六动作正式服务/PG18、Web 两步签发，独立四端未闭环；心跳/资产 3/5：本机 ACK 与合成库存；恢复/监控 3/5：断网重送/精确 ACK/Web 查询；管理/诊断/统一流程 2/5：本机 MVP，后续 PF 未结项。部分能力非 DONE。 |
| 安全与权限体系 | 15 | **12** | 认证/传输 4/5：合成双 mTLS、会话/Origin/CSRF/RBAC；事务授权 5/5：六动作绑定、RLS/ACL、审批/撤回/过期/原子审计；身份/密钥/运行隔离 3/5：custody/拒绝证据，真实独立 OS/transport/审批发布未验。 |
| 自动化测试与 CI/CD | 10 | **9** | L1 3/3：单测/构建/类型；L2 4/4：真实 PG18、TLS、Rust、Chromium；证据与回归治理 2/3：强制 JUnit、失败保留，独立四端回归未完成。 |
| 性能与资源效率 | 10 | **2** | 查询预算 1/2、连接池基线 1/2（实测）；Agent CPU/RSS 0/2、GPUI 启动/RSS 0/2、API P95/持续负载 0/2：无足够可重复达标数据；目标与工具不计实测分。 |
| 用户体验与操作流程 | 10 | **7** | Web 3/4：统一设计、Chromium 与两步签发；桌面 3/4：GPUI 唯一入口、KDE/X11 12/12 所有人报告；跨端操作 1/2：本机分层证据，普通完整注册/取消/恢复仍缺。 |
| 文档与工程治理 | 5 | **4** | 权威/目录 2/2、证据/交接 2/2：单账本、路径 CI 与固定 SHA；评分可复核性 0/1：V2 首次建立，尚无后续同口径复评。 |
| **合计** | **100** | **70** | 13+11+12+12+9+2+7+4=70；不是发布阈值。 |

## 首次评分依据与复评规则

评估基线 `b12169c9`：核对四应用树、依赖清单、application.yml（Flyway target=34）、规范及以下证据；非全仓独立代码审计。
- [技术/配置规范](../development/standards.md)、[目录审计](../governance/repository-layout-audit-2026-11-24.md)、[本机 MVP 16/16 限定账本](local-mvp-tasks.md)；所有人报告非 L3。
- [Server 0e3c4c75 PG18 #47473439024](https://github.com/kunlong-luo/lanveriq/actions/runs/47473439024) 与 [Batch A #47473439045](https://github.com/kunlong-luo/lanveriq/actions/runs/47473439045) 6/6；root/transport 观察为测试替换。[Web 95fdd568 TLS #47474129999](https://github.com/kunlong-luo/lanveriq/actions/runs/47474129999)、[Next #47474130038](https://github.com/kunlong-luo/lanveriq/actions/runs/47474130038) 最终 8/8，首轮 CSRF fixture FAIL 保留；非独立真实四端。
- [断网重送 #45554279736](https://github.com/kunlong-luo/lanveriq/actions/runs/45554279736)、[跨 runner PG18 恢复 #45742025955](https://github.com/kunlong-luo/lanveriq/actions/runs/45742025955) SUCCESS；非物理机灾备。[查询/池 #47025500392](https://github.com/kunlong-luo/lanveriq/actions/runs/47025500392) SUCCESS；[性能规范](../testing/strategy.md#performance)目标未达标证明。

按表子项上限逐项复评：0=无有效证据，部分分=已实现且有界证据，满分=约定工程能力及必要验证成立。后续逐分说明新增/失效证据及缺口，禁止重复计分（各维度评价不同属性）。正式检查点退出或证据实质变化时复评，记录功能 SHA、CI/环境、旧→新、理由及未验证项；允许扣分，PENDING/NOT RUN 不计新分。无关任务不得为提分进入当前 PF。权重/口径调整须维护者批准并保存固定前版；90/100 仅长期愿景，不继承 V1 分项目标。

## 生产发布能力：NO-GO（0/10 已关闭）

G-01～10 全部 OPEN，G-05 FROZEN；PF-01 BLOCKED、PF-02 未开始。真实 MFA/CA、独立 WORM/KMS/物理恢复、发行签名/Polkit broker、COSMIC L3、法务/隐私/许可仍由[唯一发布门禁](release-gap-register.md)约束。不因评分或开发结项改变；生产联网/采集/自动恢复/远控/CA 签发 OFF。无正式发行件，v0.1 NOT RELEASE READY。
