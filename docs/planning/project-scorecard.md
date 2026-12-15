# Lanveriq 工程成熟度自评（非发布许可）

**ACTIVE · 2026-12-15 UTC · main · 评分 V2.1：81/100 · PF 8/8（PF-01～08 限定 DONE）· 发布 Gate 0/10 已关闭 · v0.1 NOT RELEASE READY。** 非发布许可。

## 评分 V2.1（100 分；2026-12-05 维护者批准）

工程质量、PF 限定产品结项、[G-01～G-10 发布门禁](release-gap-register.md)独立记录。冻结 G-05 不限制其他工程维度得分；只有 Gate 决定发行。旧版 V1 **71/100**（15+12+19+13+9+3）保留于[固定基线 b12169c9](https://github.com/kunlong-luo/lanveriq/blob/b12169c9c5a0317a2a70269cf1fa964b1284d966/docs/planning/project-scorecard.md)；[V2.0 70/100](https://github.com/kunlong-luo/lanveriq/blob/58e0ee3b961e1b0c2b116e6b011d90db2ff984b4/docs/planning/project-scorecard.md) 固定留档；V2.1 仅细分性能维度，总权重不变。跨版本差值非工程增减。

| 维度 | 满分 | 得分 | 子项得分（分子/上限）及证据、缺口 |
| --- | ---: | ---: | --- |
| 架构设计与技术选型 | 15 | **13** | 成熟栈 5/5：四应用依赖；职责/数据边界 5/5：单 Web/Server、PG/SQLite；配置与部署 3/5：单持久库、Redis 默认 OFF；独立运行拓扑/故障隔离缺证。 |
| 代码质量与可维护性 | 15 | **12** | 分层/复用 4.5/5：GPUI 五方法、SQLite 共用读；依赖/契约/构建 4/5：locks/Orval；生命周期 3.5/5：Web scope、有界读及回归；全仓复杂度未评。 |
| 产品功能完整度 | 20 | **17** | 注册 4/5：PG18六动作与合成联合PASS，独立全链未验；心跳/资产 5/5：PF-02 心跳及 PF-03 f0f959be 完整限定资产联合PASS；恢复/监控 4.5/5：PF-04同源恢复/缺口，PF-05真实WSS/多页/撤权；自动恢复与独立实机未验；管理/诊断/统一流程 3.5/5：PF06及EQ04 A2真实合成三方HTTPS、A3源退休/目标交付/SQLite分层；三项授权缺口保留。 |
| 安全与权限体系 | 15 | **12** | 认证/传输 4/5：合成双 mTLS、会话/Origin/CSRF/RBAC；事务授权 5/5：六动作绑定、RLS/ACL、审批/撤回/过期/原子审计；身份/密钥/运行隔离 3/5：custody/拒绝证据，真实独立 OS/transport/审批发布未验。 |
| 自动化测试与 CI/CD | 10 | **9** | L1 3/3：单测/构建/类型；L2 4/4：真实 PG18、TLS、Rust、Chromium；证据与回归治理 2/3：强制 JUnit、联合PASS及失败保留，独立四端未验。 |
| 性能与资源效率 | 10 | **6** | 算法/数据结构 1.5/1.5、并发/调度 1.5/1.5、查询/存储 1/2、CPU/RSS 0.5/2、API/吞吐 1/2、桌面/Web 渲染 0.5/1。PG18/SQLite/HTTP；有界心跳及空闲资源达标，ACK无确定延迟收益；Web三轮PASS；GPUI最新RSS221.05MB未达标，冷缓存未验。详见[性能证据及计分](../testing/strategy.md#performance)。 |
| 用户体验与操作流程 | 10 | **7** | Web 3/4：统一设计、Chromium、两步签发及 f389fe89 键盘焦点PASS；桌面 3/4：GPUI 唯一入口、KDE/X11 12/12 所有人报告；跨端操作 1/2：合成三动作、普通导入/取消/恢复PASS；独立全链未验。 |
| 文档与工程治理 | 5 | **5** | 权威/目录 2/2、证据/交接 2/2：单账本、路径 CI 与固定 SHA；评分可复核性 1/1：同口径复评、固定 SHA/CI 与差值。 |
| **合计** | **100** | **81** | 13+12+17+12+9+6+7+5=81；不是发布阈值。 |

## 首次评分依据与复评规则

V2.1 基线 `6faf6d6a`；历史 L1/L2、断网/恢复/查询池证据见 [ACTIVE PLAN](linux-v01-reuse-first-delivery-path-2026-11-24.md) 与[性能证据](../testing/strategy.md#performance)。非独立四端或全仓压测。

0=无证据，部分分=有界证据，满分=约定能力及必要验证成立。检查点退出或证据实质变化时复评，记录功能 SHA/CI/环境、旧→新、理由及缺口；允许扣分，PENDING/NOT RUN 不计新分，不重复计分，不为提分扩大 PF。口径调整须维护者批准、固定前版；90/100 仅愿景。

**历史复评与实测明细：** [PF-07 结项固定版](https://github.com/kunlong-luo/lanveriq/blob/a4a369ee3a0b252bdd4799fff75a57cd5bdfc626/docs/planning/project-scorecard.md) 及 ACTIVE PLAN；保留历次差值和失败，不重复计分。

## 生产发布能力：NO-GO（0/10 已关闭）

G-01～10 全部 OPEN，G-05 FROZEN；PF-01～08 限定 DONE。真实 MFA/CA、独立 WORM/KMS/物理恢复、发行签名/Polkit broker、COSMIC L3、法务/隐私/许可仍由[唯一发布门禁](release-gap-register.md)约束。不因评分或开发结项改变；生产联网/采集/自动恢复/远控/CA 签发 OFF。无正式发行件，v0.1 NOT RELEASE READY。

**历史复评：** [PF07/08、EQ01完整固定版](https://github.com/kunlong-luo/lanveriq/blob/80fa8545d1c61d979e9093c7ed7e1b1ee4fdb6be/docs/planning/project-scorecard.md)。PF08 80/100、5.5/10；EQ01并发/调度+0.5，总80→80.5、性能5.5→6，活动CPU/RSS预算未批。

**EQ02 限定DONE（方案A）：** 00852f05 8/8、Batch A 3/3；心跳未达标、独立注册未验、首轮队列根因未知。80.5→80.5、性能6→6。[固定完整复评](https://github.com/kunlong-luo/lanveriq/blob/6c84ddf68283070fa704ad0df2eff17a3ca90d49/docs/planning/project-scorecard.md)。

**EQ03 限定DONE（方案A）：** 158521b3 5/5，ThinLTO不采用；RSS221.05MB未达100MB，合成947.822ms/前次1527.769ms，冷缓存未验。80.5→80.5、性能6→6；85未达。[ACTIVE PLAN](linux-v01-reuse-first-delivery-path-2026-11-24.md)。

**EQ04 限定DONE（方案A）：** 4b788041 A2 HTTPS #49429239147 双jobs PASS、PG18 #49429239140 ≥191 PASS；a0a740e4 Agent #49427540626 跨身份SQLite PASS；8e6fec23 BatchA #49427017677 3/3。管理/诊断/统一流程3→3.5，产品16.5→17，总80.5→81；安全事务已5/5不重复计分，其他不变，性能6→6，85未达。A1/A3权源、三项PF06缺口、未验及在途CI保留，详见[ACTIVE PLAN](linux-v01-reuse-first-delivery-path-2026-11-24.md)。
