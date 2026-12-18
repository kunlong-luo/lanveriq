# Lanveriq 文档导航 / Documentation home

**ACTIVE INDEX · 2026-11-26 · v0.1 NOT RELEASE READY。** [中文项目首页](../README.zh.md) · [English README](../README.md)。只在这里寻找当前文件入口；历史报告中的「下一步」「未实现」应按其日期理解。

> **2026-11-21 current Web baseline:** `apps/web` 是唯一 Next.js 16 Console；[NXT-24 旧 Vite→Next.js 迁移](development/nextjs-path-rename-nxt24-2026-11-21.md) 是历史验收。桌面端已迁移为唯一原生 GPUI Kit/Rust（[ADR-0014](architecture/adrs/0014-gpui-desktop-candidate.md)）；不存在旧 Vite Web 或 `apps/web-next`。

## 唯一现行权威

| 问题 | 现行唯一入口 |
| --- | --- |
| 什么已经实现、哪次真实 CI 通过？ | [CURRENT_STATUS.md](CURRENT_STATUS.md)（LIVE-FACT） |
| 能上线了吗、哪些 G-01～G-10 还缺外部批准？ | [release-gap register](planning/release-gap-register.md)（LIVE-GAP） |
| 下一阶段优先实施什么？ | [核心产品交付路线](planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)（ACTIVE PLAN：SO-01 唯一当前任务；M2～M4 待批准；PR-01～06 暂缓，G-05 FROZEN，Gate OPEN） |
| 如何一个任务一个会话完成本机 MVP？ | [本机 MVP 任务与交接清单](planning/local-mvp-tasks.md)（LOCAL TASK LEDGER，不替代发布 Gate） |
| 后端环境和启动方式？ | [server README](../apps/server/README.md)、[IDEA](development/intellij-idea.md) |
| 工程配置和依赖规范？ | [standards](development/standards.md) |
| 桌面客户端布局与视觉规范？ | [原生桌面设计系统](development/desktop-design-system.md)（ACTIVE SPEC） |
| 架构/技术/协议依据？ | [ADR](architecture/adrs/README.md)、[设备通信协议](architecture/device-communication-stack.md)、[技术栈](development/technology.md) |
| 性能目标、容量估算与可重复测量？ | [测试策略：Performance](testing/strategy.md#performance)（初始目标，非实测）；[技术优化方向](development/technology.md#性能架构与依赖演进2026-12-02-维护者批准的工程方向) |
| 工程规约、DoD 与项目评分？ | [AGENTS](../AGENTS.md)、[工程手册](governance/engineering-playbook.md)、[DoD](planning/definition-of-done.md)、[评分](planning/project-scorecard.md) |

## 每个子目录负责什么

| 目录 | 权威或代表入口 | 不应误解为 |
| --- | --- | --- |
| `architecture/`、`adrs/` | [系统架构](architecture/system-overview.md)、[ADR](architecture/adrs/README.md) | 历史 ADR 自动赋予生产许可 |
| `security/` | [身份](security/identity-and-access.md)、[FIDO 边界](security/fido-trust-boundaries.md) | 已建成正式 CA/FIDO/WORM |
| `development/` | [工程版本](development/technology.md)、[Web 设计系统](development/frontend-design-system.md)、[原生桌面设计系统](development/desktop-design-system.md)、[L2B-28](development/desktop-tauri-l2b28-apt-replay-evidence-boundary-2026-11-24.md) | 每份日期报告都代表当前进度 |
| `testing/` | [L1/L2/L3 规则](testing/strategy.md)、[Linux/COSMIC 安装验收](testing/linux-desktop-installer-acceptance.md) | Ubuntu/合成 CI 等于真机 L3 |
| `planning/` | [唯一 Gate](planning/release-gap-register.md)、[唯一 Linux 路线](planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)、[本机 MVP 单任务清单](planning/local-mvp-tasks.md)、[原始验收账本](planning/release-readiness-2026-11-13.md) | 旧 roadmap、backlog、批次旧稿仍是现行计划 |
| `governance/`、`archive/` | [生命周期](governance/document-lifecycle.md)、[目录审计](governance/repository-layout-audit-2026-11-24.md)、[固定 Git SHA 归档](governance/archive/README.md) | 归档内容需要复制回工作树 |
| `operations/`、`product/` | [开发环境](operations/installation.md)、[发行规则](operations/release.md)、[Linux GUI 用户旅程](product/linux-desktop-installer-v01.md) | 用户端已可安装 |
| `diagrams/`、`visuals/` | [Mermaid 图](diagrams/README.md)、[SVG 图](visuals/README.md) | 产品运行截图 |

## 源码预览发布候选（不等于发行）

[预览版 v0.1.0-dev.1 说明](operations/source-preview-v0.1.0-dev.1.md)、[源级门禁](../tools/release/verify_source_preview.py)和 [#45557337790 实际 L1 SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/45557337790)。**NOT PUBLISHED**，无 tag/Release/正式 Agent 安装包；所有生产 G 门禁 OPEN。

## 历史证据

当前验收及准确功能 SHA 以 [CURRENT_STATUS](CURRENT_STATUS.md)、[当前任务账本](planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)、[发布缺口](planning/release-gap-register.md) 为准。原导航中的 Linux ACK、PG18 恢复及 Tauri/APT 安全试验列表保留在[固定历史原文](https://github.com/kunlong-luo/lanveriq/blob/250e2a871bc39c7bc693e8f8ee3d318c72453c49/docs/README.md)；专题测试报告不删除。

## 去重与防断链

新增目录、文档和根文件必须遵循[目录与文档准入](governance/document-lifecycle.md#新增目录与文档准入)及[路径登记](governance/repository-paths.json)；优先维护已有权威。

已删除旧 `docs/planning/backlog.md`、`roadmap.md`、`v0.1-batched-delivery-plan-2026-11-08.md` 和 `v0.1-implementation-sequence.md` 的**工作树副本**；原始完整内容仍在[固定 Git SHA 历史索引](governance/archive/README.md)。旧全文 AGENTS/目录快照、早期审计也在那里可查。真正独立的失败、攻击负测、FIDO/WORM 和 Agent/PG18 报告保留原专题，不按文件大小批量删。

`docs-governance` 递归检查全部 `docs/**/*.md` 本地相对链接并拒绝重新引入过期目录。它不验证外部网址、标题锚、正式签名、真实用户许可或 Pop!_OS 实机。

**发行边界：无可正式分发的 Agent 安装包；G-01～G-10 OPEN；生产联网、采集、远控、自动恢复和 CA 签发 OFF；v0.1 NOT RELEASE READY。**
