# Lanveriq 工程成熟度自评（非发布许可）

**ACTIVE · 2026-12-11 · main · 评分 V2.1：79.5/100 · PF 6/8（PF-01～06 限定 DONE）· 发布 Gate 0/10 已关闭 · v0.1 NOT RELEASE READY。** 非发布许可。

## 评分 V2.1（100 分；2026-12-05 维护者批准）

工程质量、PF 限定产品结项、[G-01～G-10 发布门禁](release-gap-register.md)独立记录。冻结 G-05 不限制其他工程维度得分；只有 Gate 决定发行。旧版 V1 **71/100**（15+12+19+13+9+3）保留于[固定基线 b12169c9](https://github.com/kunlong-luo/lanveriq/blob/b12169c9c5a0317a2a70269cf1fa964b1284d966/docs/planning/project-scorecard.md)；[V2.0 70/100](https://github.com/kunlong-luo/lanveriq/blob/58e0ee3b961e1b0c2b116e6b011d90db2ff984b4/docs/planning/project-scorecard.md) 固定留档；V2.1 仅细分性能维度，总权重不变。跨版本差值非工程增减。

| 维度 | 满分 | 得分 | 子项得分（分子/上限）及证据、缺口 |
| --- | ---: | ---: | --- |
| 架构设计与技术选型 | 15 | **13** | 成熟栈 5/5：四应用依赖；职责/数据边界 5/5：单 Web/Server、PG/SQLite；配置与部署 3/5：单持久库、Redis 默认 OFF；独立运行拓扑/故障隔离缺证。 |
| 代码质量与可维护性 | 15 | **12** | 分层/复用 4.5/5：GPUI 五方法、SQLite 共用读；依赖/契约/构建 4/5：locks/Orval；生命周期 3.5/5：Web scope、有界读及回归；全仓复杂度未评。 |
| 产品功能完整度 | 20 | **16.5** | 注册 4/5：PG18六动作与合成联合PASS，独立全链未验；心跳/资产 5/5：PF-02 心跳及 PF-03 f0f959be 完整限定资产联合PASS；恢复/监控 4.5/5：PF-04同源恢复/缺口，PF-05真实WSS/多页/撤权；自动恢复与独立实机未验；管理/诊断/统一流程 3/5：PF06限定DONE；L2/契约/退组，三项授权缺口保留。 |
| 安全与权限体系 | 15 | **12** | 认证/传输 4/5：合成双 mTLS、会话/Origin/CSRF/RBAC；事务授权 5/5：六动作绑定、RLS/ACL、审批/撤回/过期/原子审计；身份/密钥/运行隔离 3/5：custody/拒绝证据，真实独立 OS/transport/审批发布未验。 |
| 自动化测试与 CI/CD | 10 | **9** | L1 3/3：单测/构建/类型；L2 4/4：真实 PG18、TLS、Rust、Chromium；证据与回归治理 2/3：强制 JUnit、联合PASS及失败保留，独立四端未验。 |
| 性能与资源效率 | 10 | **5** | 算法/数据结构 1.5/1.5、并发/调度 1/1.5、查询/存储 1/2、CPU/RSS 0.5/2、API/吞吐 1/2、桌面/Web 渲染 0/1。PG18/SQLite/HTTP；有界心跳及空闲资源达标，ACK无确定延迟收益；GPUI V3 RSS221.96MB未达标。详见[性能证据及计分](../testing/strategy.md#performance)。 |
| 用户体验与操作流程 | 10 | **7** | Web 3/4：统一设计、Chromium 与两步签发；桌面 3/4：GPUI 唯一入口、KDE/X11 12/12 所有人报告；跨端操作 1/2：合成三动作、普通导入/取消/恢复PASS；独立全链未验。 |
| 文档与工程治理 | 5 | **5** | 权威/目录 2/2、证据/交接 2/2：单账本、路径 CI 与固定 SHA；评分可复核性 1/1：同口径复评、固定 SHA/CI 与差值。 |
| **合计** | **100** | **79.5** | 13+12+16.5+12+9+5+7+5=79.5；不是发布阈值。 |

## 首次评分依据与复评规则

V2.1 基线 `6faf6d6a`；历史 L1/L2、断网/恢复/查询池证据见 [ACTIVE PLAN](linux-v01-reuse-first-delivery-path-2026-11-24.md) 与[性能证据](../testing/strategy.md#performance)。非独立四端或全仓压测。

0=无证据，部分分=有界证据，满分=约定能力及必要验证成立。检查点退出或证据实质变化时复评，记录功能 SHA/CI/环境、旧→新、理由及缺口；允许扣分，PENDING/NOT RUN 不计新分，不重复计分，不为提分扩大 PF。口径调整须维护者批准、固定前版；90/100 仅愿景。

**复评 71→73：** [固定前版及 PF-02 证据](https://github.com/kunlong-luo/lanveriq/blob/d69fe309b5a03715e4836f56cccf84ca0f91fc01/docs/planning/project-scorecard.md)，心跳/资产+1、治理+1。

**复评 75.5→76.5：** PF05恢复/监控+0.5、API+0.5，见[固定前版及证据](https://github.com/kunlong-luo/lanveriq/blob/b9dd158302292305670478c62f2bfc1ce9ae121b/docs/planning/project-scorecard.md)。
**2026-12-08 复评 76.5→77.5：** b9dd1583，[真实管理L2](https://github.com/kunlong-luo/lanveriq/actions/runs/48017360172)、PG18 #48017360192、契约 #48017360096 PASS；管理/诊断2→3，新增授权缺口保留。性能4/10不变。方案B结项：2023f0ef 8/8、Batch A 3/3；77.5不变，未达85/6。

**2026-12-10 复评 77.5→78.5：** 六项优化通过，详见 ACTIVE PLAN。GPUI 980c5d37 原生 #48446585968、SQLite 7f0beb50 #48452647709，复用4→4.5；Web dd85d83b #48446991088 双模式、Agent 392ac19b 有界读，生命周期3→3.5；最终 d4e9d418 6/6（Server #48459379338、Agent #48459379358）。架构/其余不变；无可比性能样本，4/10；本机观察未验，不是 PF07 结项。

## 生产发布能力：NO-GO（0/10 已关闭）

G-01～10 全部 OPEN，G-05 FROZEN；PF-01～06 限定 DONE，PF-07 IN PROGRESS、PF-08 TODO。真实 MFA/CA、独立 WORM/KMS/物理恢复、发行签名/Polkit broker、COSMIC L3、法务/隐私/许可仍由[唯一发布门禁](release-gap-register.md)约束。不因评分或开发结项改变；生产联网/采集/自动恢复/远控/CA 签发 OFF。无正式发行件，v0.1 NOT RELEASE READY。

**2026-12-11 复评 78.5→79.5：** 性能4→5，CPU/RSS 0→0.5、API/吞吐0.5→1；9390b11b Batch A #48493733119、5497a3a0 Agent #48555253910 双 job PASS。仅有界心跳与空闲资源证据；同 runner ACK 未证实延迟收益，查询/存储不加分。详见[性能策略](../testing/strategy.md#performance)。其余维度不变，非 PF07 结项或发行许可。
