# Lanveriq 工程成熟度自评（非发布许可）

**ACTIVE · 2026-12-03 · `main` · 工程 71/100 · 发布 Gate 0/10 已关闭 · v0.1 NOT RELEASE READY。** 维护者自定义刻度，不是行业基准、独立审计、安全认证或上市批准。只由[唯一 G-01～G-10 发布门禁](release-gap-register.md)决定正式发行。

## 当前评分（100 分）

| 维度 | 满分 | 得分 | 已有事实 / 核心未完成项 |
| --- | ---: | ---: | --- |
| 成熟技术栈复用 | 20 | **15** | Java25/Boot4.2/JPA/PG18.7、Rust/SQLx、Next16、GPUI Kit；[技术文档](../development/technology.md) |
| 维护架构与单一入口 | 15 | **12** | 单 Next.js Web + Agent/Server/Desktop 分工；生产能力仍锁定 |
| 实际 L1/L2 自动验收 | 20 | **19** | [Rust/mTLS/PG18/Next.js + 跨 GitHub runner PG18 原生恢复，三个 job SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/45742025955)；非 L3 |
| 安全默认拒绝 | 15 | **13** | mTLS、ACK、Polkit 拒绝；正式 MFA/CA、发行根、外部 WORM 缺失 |
| 文档与目录治理 | 10 | **9** | [CURRENT_STATUS](../CURRENT_STATUS.md)、[发布门禁](release-gap-register.md)、目录清单、文档 CI |
| 可实际安装与正式发行 | 20 | **3** | 真 Agent 仅在隔离测试容器临时安装；**无**获批签名安装包、可用 GUI 安装、受审最小权限 broker、COSMIC L3 |
| **合计** | **100** | **71** | 15+12+19+13+9+3；**分数绝不是发布阈值** |

## 当前评分依据

2026-11-26 跨 runner PG18 恢复 L2 [#45742025955 三 job SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/45742025955) 将自动验收 18→19，总分 70→71（同一 GitHub 管理域，非独立 L3）。实体机 DR 与签名 APT/安装准备均不加分；原始证据及历史失败见[修订前固定评分](https://github.com/kunlong-luo/lanveriq/blob/87c83ec02fa50510774e0a3caea30883ea915850/docs/planning/project-scorecard.md)及[发布门禁](release-gap-register.md)。

**本机 16/16（限定本机），WEB-UI-01 DONE：** 见[本机任务账本](local-mvp-tasks.md)。PF-01 BLOCKED、G-05 FROZEN（Gate OPEN）；完整合成 TLS/Agent/Chromium、独立 history 交付/核验与原生交互证据、原失败和分层退出限制保留于[固定前版评分](https://github.com/kunlong-luo/lanveriq/blob/15c0289b83ca8ee1ba8e5259e7a38ad58e51300f/docs/planning/project-scorecard.md)及[ACTIVE PLAN](linux-v01-reuse-first-delivery-path-2026-11-24.md)。完整隔离配对/导入/激活的本机观察、独立 L3 和发行许可未取得。

**2026-12-03 基础治理复评：** 单库/Redis/日志/目录、Gradle、Next/Orval 与私有 health（15c0289b、bd44396）CI SUCCESS，详见[目录审计](../governance/repository-layout-audit-2026-11-24.md)。不重复加分；真实共享实例、可信依赖、生产拓扑和独立签收仍缺。

**PF-01 复评（2026-12-05）：** Agent V2/GPUI bridge PASS；c99aa569 8/8 SUCCESS；8c399657 独立离线关闭核心 6/6 SUCCESS（[PG18 #47302067210](https://github.com/kunlong-luo/lanveriq/actions/runs/47302067210)，5631f2b0 TLS/browser PASS）。d3c519ff 本机只读报告工具 [#47303007834](https://github.com/kunlong-luo/lanveriq/actions/runs/47303007834) 43/43 PASS；同 SHA 7 项 SUCCESS、GPUI SUCCESS；维护者 3504d24c 本机报告 FAIL（PG18/监听 PASS；checkout/V34 FAIL），已定位未跟踪 scripts/、V30/零失败，V31–V34 限定迁移维护者实报 PASS：归档/恢复/完整逻辑流比对、零失败、新开发记录为空、原 public 业务行不变；原恢复 FAIL 与空日志 STOP 保留；14cee856 本机只读 5/5 PASS、4 NOT_RUN、overall NOT_RUN，DB-SCOPE 十表/六表只读 PG18 PASS，历史 FAIL 保留；8ac3ae68 6/6 PASS、ebb3312a 并发原型最终 6/6 SUCCESS（仅 issue，非正式事务）；15dd5521 8/8 PASS，[18a96683](https://github.com/kunlong-luo/lanveriq/commit/18a96683b39e25b418ef048c76ef101c6d43b8b3) Web 运行期撤回候选 CI 待完成（非 OS 强制撤回），可信写入/交接未完，实际权限/CA/四端/关闭恢复 NOT RUN，见 [ACTIVE PLAN](linux-v01-reuse-first-delivery-path-2026-11-24.md)。71/100、Gate 0/10 不变。

**2026-12-02 优化规划：** 长期目标 90/100（18+14+20+14+10+14），非性能实测、非发行阈值；按 [ACTIVE PLAN](linux-v01-reuse-first-delivery-path-2026-11-24.md) 和[性能规范](../testing/strategy.md#performance)逐项取得证据。安装/安全需独立批准，当前仍 71/100。

## 生产发布能力：NO-GO（0/10 已关闭）

| Gate 集合 | 阻断条件 |
| --- | --- |
| **G-01/G-03/G-04** | 官方 FIDO 根及可信时间、真人 WebAuthn MFA、正式设备 CA/HSM/撤销均缺 |
| **G-02/G-08** | 独立 WORM/KMS/高水位、实际不同物理机器恢复、真实 RPO/RTO、SRE/安全/法务签收未验 |
| **G-05/G-09** | 签名发行件、获批逐次 Polkit broker、Pop!_OS 24.04 COSMIC 实机 L3 未完成 |
| **G-06/G-07/G-10** | 合法真实设备业务链、隐私/许可审批及 Windows/RustDesk 首发范围决议未完成 |

目前 [GitHub Releases](https://github.com/kunlong-luo/lanveriq/releases) 无正式发行件；`v0.1.0-dev.1` 只有**未发布源码预览候选**，不能提供给普通终端用户作为产品安装器。仅可在允许的隔离开发环境运行合成 CI 或断网界面预览。

**下一次实质加分需要**经授权的真实 Pop!_OS 用户安装/升级/卸载 L3、受审签名与 Polkit 授权、外部 WORM/物理恢复与独立签收、正式 MFA/CA 和法务许可。未取得前，**G-01–G-10 全部 OPEN；生产联网、采集、自动恢复、远控、CA 签发和未经授权安装 OFF；v0.1 NOT RELEASE READY。**
