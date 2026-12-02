# Lanveriq 工程成熟度自评（非发布许可）

**ACTIVE · 2026-12-01 · `main` · 工程 71/100 · 发布 Gate 0/10 已关闭 · v0.1 NOT RELEASE READY。** 维护者自定义刻度，不是行业基准、独立审计、安全认证或上市批准。只由[唯一 G-01～G-10 发布门禁](release-gap-register.md)决定正式发行。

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

**本机 16/16（100%，限定本机）：** MVP-01～16 限定 DONE；MVP-14 93c1bdee 七项 CI/L2 PASS，所有人业务、安全及四项收尾 PASS；本机多页/跨组与独立 L3 NOT RUN。MVP-15 限定 DONE（方案 A L1/L2/helper、联合 PG18、最终 Linux attempt 2 PASS；首轮 FAIL 保留；所有人续期、7 ACK、状态转换及四项收尾 PASS；独立 L3 NOT RUN）；MVP-16 方案 A 经维护者明确批准，分层证据、联合业务 L2 原始日志、统一入口及发布差距复核完成；真实连续宿主流程、新注册、签名安装/broker 与独立 L3 NOT RUN，无新功能证据，不加分。新增本机功能闭环不自动提高成熟度；当前自动验收已 19/20，未取得新增独立发布证据，各维度保持原分。WEB-UI-01 独立非编号任务 DONE（限定设计/隔离验收；55 独立截图、759次重点对比度采样及业务安全回归 PASS），没有新增评分维度依据，评分不增加；完整分层证据和 NOT RUN 见[任务账本](local-mvp-tasks.md)。无独立 L3 或发行授权，**71/100、Gate 0/10**。

**2026-12-01：** G-05 专项 FROZEN（Gate OPEN），99d67a6a 八项 CI SUCCESS 仅限既有 OCI/源码范围；图形 VM/完整系统锁/真实授权及 L3 NOT RUN。转向 [PF-01～08 产品功能](linux-v01-reuse-first-delivery-path-2026-11-24.md)，新任务 0/8，不是独立评分维度；本轮仅规划，无新增功能验收，不加分，71/100 不变。

**PF-01（2026-12-02）：** 单窗口 #46802881070、Agent/core/browser、PG18/Linux PASS；[8ea37f6a](https://github.com/kunlong-luo/lanveriq/commit/8ea37f6a13f0f72c32eed5ac205db517c1100151) [重启联合 #46804194975](https://github.com/kunlong-luo/lanveriq/actions/runs/46804194975) SUCCESS（job 143197962199，原历史身份离线核验），同 SHA Agent/core/browser/GPUI boundary/Server/APT/Polkit SUCCESS；native build 查询时 RUNNING。普通产品执行/输入仍未实现，本机 NOT RUN；PF 0/8、71/100 不变。[ACTIVE PLAN](linux-v01-reuse-first-delivery-path-2026-11-24.md)。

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
