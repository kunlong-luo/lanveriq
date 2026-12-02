# Lanveriq 工程成熟度自评（非发布许可）

**ACTIVE · 2026-12-02 · `main` · 工程 71/100 · 发布 Gate 0/10 已关闭 · v0.1 NOT RELEASE READY。** 维护者自定义刻度，不是行业基准、独立审计、安全认证或上市批准。只由[唯一 G-01～G-10 发布门禁](release-gap-register.md)决定正式发行。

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

**本机 16/16（限定本机），WEB-UI-01 DONE：** 详细证据与 NOT RUN 见[本机任务账本](local-mvp-tasks.md)。G-05 FROZEN（Gate OPEN）；PF-01 1d9925d2 隔离执行/重启联合 PASS，GPUI 输入 3aff72a8 原生联合 PASS，intent-only 26c0ff78 core PASS、旧 rustfmt FAIL 后 0ace43e3 Agent PASS；0ace43e3 期限/短值联合 PASS，实际回传联合、真实期限/取消负测、规范凭据 core、82735f1e 实际 Agent CLI PASS；GPUI 只读边界 PASS，c0d001d6 同源实际只读连接 OCI PASS（独立 root 摘要未部署），8a43224e TLS 双组/未消费过期 marker PASS、core 撤权 429 FAIL，独立撤权/过期 core PASS，Web 公有单叶交付 joint PASS，独立批准离线导入 Rustfmt FAIL 后六处修复、二次核验及实际 CLI OCI 2531cff5 PASS，9902f8fd source-generated OpenAPI L1 PASS（Orval NOT RUN），普通 GPUI 固定离线导入 boundary/bridge OCI/独立 native e1d73bce PASS、普通业务窗口未验，注册分页 9badc222 PG18/Server/Next/core PASS、joint 登录后断言 FAIL，旧提示修复待验，实际 Agent loopback pairing Rustfmt 修复后 99/100 单测 FAIL（非法 CA 留 bundle），06c6c151 实际 Agent pairing core PASS（合法 CA），单证书预校验 4ae30411 L1 101/101、TLS/browser PASS；普通 GPUI 回环配对 73cab1c7 boundary/L1/bridge TLS PASS、普通窗口未验，实际独立批准激活 1548802b Rustfmt FAIL 后九处修复，9e99da75 Agent L1 104/104、actual non-root activation TLS #46859380940 exact ACK/重复拒绝 PASS；同 SHA Batch A 三 jobs SUCCESS（旧 restore mismatch FAIL 保留），joint 最终 CANCELLED 保留；普通 GPUI 激活及导入状态衔接 75dd74c0 15/15 workflows SUCCESS（同源 bridge core #46861847964、原生隔离父进程 joint #46861847970）；本轮 Orval main 验收触发和生成检查候选待验，普通窗口/授权交付/可信重启/Orval 未验收，PF 0/8。详见 [ACTIVE PLAN](linux-v01-reuse-first-delivery-path-2026-11-24.md)。独立 L3 和发行许可未取得，71/100 不变。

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
