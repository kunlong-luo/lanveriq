# 文档权威与生命周期

**ACTIVE · 2026-11-24 · v0.1 NOT RELEASE READY。** 规则变更必须以源码和实际 SHA/CI 为依据；文档不是信任根、发行许可证或产品开关。

| 类别 | 唯一权威 | 维护规则 |
| --- | --- | --- |
| LIVE-FACT | [CURRENT_STATUS](../CURRENT_STATUS.md) | 当前功能、确切 SHA/CI、真实测试范围；不能复制每个旧日志 |
| LIVE-GAP | [release-gap register](../planning/release-gap-register.md) | G-01～G-10 未完成项目及真实退出条件 |
| ACTIVE PLAN | [Linux 交付路线](../planning/linux-v01-reuse-first-delivery-path-2026-11-24.md) | 当前 SO-01/M2～M4 核心产品实施顺序、单任务状态/交接；历史 PF/EQ/PR 固定证据，不再引用旧 roadmap/backlog 为权威 |
| LOCAL TASK LEDGER | [本机 MVP 单任务交接](../planning/local-mvp-tasks.md) | 一次只做一个本机开发任务：前提、可改范围、验收、状态与交接；不替代 LIVE-FACT、ACTIVE PLAN、LIVE-GAP 或安全许可 |
| NORMATIVE | [AGENTS](../../AGENTS.md)、[工程手册](engineering-playbook.md)、[DoD](../planning/definition-of-done.md) | 版本、权限、安全与开发规则 |
| ADR/SPEC | [ADR](../architecture/adrs/README.md)、architecture/security/development | 决策、接口与信任边界；历史 ADR 要标记被替代 |
| HISTORICAL | [固定 Git SHA 归档](archive/README.md)、各日期报告与原始 CI | 只作追溯；保留独立真实失败、攻击与合成测试证据 |
| INDEX | [docs/README](../README.md)、[根中英文 README](../../README.zh.md) | 目录职责、入口与边界，不是日常 CI 时间线 |

## 跨会话权威与历史归档（2026-12-07 维护者批准）

ChatGPT/Codex 会话不得成为独立任务账本或权限来源。以 Git main 中上表权威文件、真实源码/锁/迁移及确切功能 SHA 的 CI 为准。项目总控、架构、设计和质量分析可只读并行；唯一授权写入会话集中更新权威文件，交接前核对 HEAD 并记录未完成项。

AGENTS 只保留稳定规范和现行安全边界，CURRENT_STATUS 只保留当前事实，ACTIVE PLAN 只保留当前任务顺序、范围、有限检查点、退出和必要证据/交接。已取代的逐轮开发日志、失败、取消、旧审批及完整验收记录先固定原始 Git SHA，再以现有 [历史索引](archive/README.md) 或原报告追溯；保留必要旧导航和仍有效的限制。不得将旧批准当新授权，不删除独立报告、不篡改历史结果、不重建重复计划/任务卡目录。

## 新增目录与文档准入

**2026-12-03 维护者要求：默认更新现有文件，不随意增加文档、目录或工程。** 此处是准入唯一权威规则，[目录审计](repository-layout-audit-2026-11-24.md) 是职责地图，[路径登记](repository-paths.json) 是机器可核验的精确路径清单。

| 对象 | 准入条件 |
| --- | --- |
| 源码/测试文件 | 放入职责一致的既有模块、框架惯用目录；不因单次任务增加平行目录 |
| 新目录 | 先证明无法复用现有结构；明确边界、用途、调用者/测试和迁移影响；禁止 temp/backup/old/new 等临时命名 |
| 文档 | 先更新唯一权威；只有独立规范、必要操作卡或不可替代的真实证据才新增；项目文档集中 docs/ 对应分类，组件 README 只说明自身入口 |
| 新根目录、应用、独立构建工程或文档分类 | 必须有维护者明确批准与职责图更新，不以 AI 自行登记代替批准 |
| 生成物、密钥、日志、临时草稿 | 不跟踪；按应用惯例忽略或使用受限 XDG 位置，历史文档用固定 SHA |

新路径在同一提交登记于 `additions`：`kind`（directory/document/root-file）、`path`（精确相对路径，不准通配符）、`purpose`（不可复用的理由）、`authority`（已存在的主要 Markdown 规范）、`decision`（维护者批准或已授权任务内的具体决定）。新文件若在既有源码目录且不是文档或根文件，无需逐个登记。新 Markdown 文档遵循小写 kebab-case（机器检查，README.md 例外），ADR 用既有编号，日期报告用 YYYY-MM-DD；Next.js App Router 合法 `[id]`、`[...slug]`、`[[...slug]]` 为精确目录名，不是通配符；必须链接自对应权威/索引，不复制状态、技术版本、计划或 CI 日志。目录移动同步调用、测试、CI、相对链接和登记；退役路径从清单移除并按需固定 SHA 归档，不再复活。

初始 `existing` 是 bbad01b8 的真实 Git 路径基线，不代表逐项新批准或每项均有保留必要；后续新增不应塞入基线，清理时可移除。自动检查读取 Git index，不扫描本机忽略目录；每次 main push/PR 核验所有跟踪目录、根文件、docs/ 文件及其他 Markdown/RST/AsciiDoc 文档，拒绝未登记、重复、过期和无有效说明/权威的新增记录。**机器只能验证登记和位置，不能判断真实业务必要性、重复语义、批准真实性或阻止直接 push；不得用修改检查器或清单绕过审核。** 当前单维护者 main 策略不变，不擅自修改仓库分支保护。

## 修改、清理和验收规则

1. 核对当前 `main` SHA、代码与测试、相关 ADR、功能标记和 [发布 Gate](../planning/release-gap-register.md)，再决定修改。
2. **删除前**确认文件已被当前唯一规范替代，不含独立证据、编译/运行依赖、真实失败或审批信息。历史原文保留固定 Git SHA，修改所有仍需引用它的相对链接。
3. [目录保留/删除审计](repository-layout-audit-2026-11-24.md) 维护当前结构。旧 `backlog.md`、`roadmap.md`、2026-11-08 批次计划、旧 implementation sequence 已从当前树清理；不能把历史「待开发」「框架迁移」当成今天的事实。
4. 更新相应 SPEC/ADR；测试实际 PASS 才写入 CURRENT_STATUS。记录 exact **functional SHA、run ID、环境、PASS/FAIL/PENDING/NOT RUN**，不要用 docs-only CI 替代产品验收；仅在真实外部验收变化时更新 LIVE-GAP。
5. 执行 `node tools/verify-documentation-baseline.mjs` 与 `node --test tools/test_verify_documentation_baseline.mjs`。[docs-governance workflow](../../.github/workflows/docs-governance.yml) 验证目录、入口、所有 `docs/**/*.md` 本地链接和过时路径负例；不验证外链/标题锚、法务批准或 Pop!_OS L3。

6. LIVE 页提交前按现有检查器核对 UTF-8 字节及行数：`CURRENT_STATUS.md` ≤ 8000 bytes / 65 行、`release-gap-register.md` ≤ 7500 bytes / 55 行、`project-scorecard.md` ≤ 5500 bytes / 55 行（按 LF split，含末尾空行）。用当前摘要和固定 SHA 链接替代旧交接，详细功能证据归 ACTIVE PLAN/既有报告；不增阈值、不绕过检查器。

早期目录清理出现过真实断链 FAIL [#45372711463](https://github.com/kunlong-luo/lanveriq/actions/runs/45372711463)，后经固定 SHA 引用修复；不得抹去失败历史。详细旧文档治理过程可从[本次精简前固定原文](https://github.com/kunlong-luo/lanveriq/blob/234850dfef72b4fbe4dcc5f4157270c4dc7860e6/docs/governance/document-lifecycle.md)查询。

**安全 Gate 全部 OPEN。v0.1 NOT RELEASE READY。**
