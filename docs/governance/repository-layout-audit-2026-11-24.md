# Lanveriq 仓库目录治理与去重审计

**ACTIVE STRUCTURE AUDIT · 2026-11-24 · main · v0.1 NOT RELEASE READY。** 唯一事实在 [CURRENT_STATUS](../CURRENT_STATUS.md)，唯一发布审批缺口在 [release-gap register](../planning/release-gap-register.md)，实施路线在 [Linux v0.1 计划](../planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)。本文件说明保留/删除原因，**不**作 CI/生产签收。

## 现行目录：保留什么

| 目录 | 保留理由与用途 |
| --- | --- |
| `apps/web/` | **唯一 Next.js 16 / React 19 管理 Web**；Pages 断开式演示，真实后端业务仅隔离合成验收 |
| `apps/server/` | Java 25 / Spring Boot 4 / Gradle / Hibernate-JPA / Flyway / PostgreSQL 18，业务 API、迁移与安全测试 |
| `apps/agent/` | Rust/Tokio/SQLx SQLite/reqwest-rustls Agent、持久 ACK/outbox、Linux 采集只读隔离验证 |
| `apps/desktop/` | GPUI Kit 原生 Rust 只读本机预检与 GUI（2026-11-28 源码切换，迁移后 CI PASS）、未安装 Polkit 拒绝规则、OCI APT/DBus 实验；**不是正式安装器** |
| `deploy/caddy/`、`deploy/network/` | 双 mTLS 和 LAN/WAN 边界的参考配置/隔离负测，**非公网部署模板** |
| `deploy/rustdesk/`、`deploy/rustdesk-synthetic/` | RustDesk/RD-2 许可证及默认拒绝负测；远控 **OFF** |
| `.github/workflows/` | 快速 L1、隔离 L2、源码预览的只读发布前检查及专门安全/文档 CI，不是 Pop!_OS 真机 L3 |
| `docs/architecture/` (`adrs/`)、`docs/security/`、`docs/product/` | 架构、信任边界、隐私/产品需求与有版本 ADR |
| `docs/development/`、`docs/testing/` | 技术规范与逐阶段唯一测试/失败/攻击证据，**不得批量删除** |
| `docs/planning/` | 仅 [Linux 当前路线](../planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)、[开放 Gate](../planning/release-gap-register.md)、[DoD](../planning/definition-of-done.md)、[评分](../planning/project-scorecard.md)及[历史验收账本](../planning/release-readiness-2026-11-13.md) |
| `docs/governance/` (`archive/`)、`docs/operations/` | 文档权威/固定 Git 历史索引、受限的运维与开发手册 |
| `docs/diagrams/`、`docs/visuals/` | Mermaid/SVG 概念图，**不是产品真实运行截图** |
| `tools/release/` | `v0.1.0-dev.1` source-only 预览发行的本地元数据拒绝门禁与负测；**没有发布或上传权限**，不提供 Agent 安装器 |

根 `README.md`、`README.zh.md`、`AGENTS.md`、`CONTRIBUTING.md`、`SECURITY.md`、`CHANGELOG.md` 保留；根不是 Gradle 项目。不存在第二 Web (`apps/web-next/`)、Vite Web、Maven 后端或可获 root 的 GUI shell；不能借清理之名删除仍被 workflow/代码使用的 `tools/`、测试、`docs/visuals/assets/` 或尚未批准的安全门禁。

## 本轮真正从工作树移除的内容

在基线 [`cea6cfd4`](https://github.com/kunlong-luo/lanveriq/commit/cea6cfd4c9ff1e1734c47efa418208c97baba752) 的 Git tree 中有 **860 个跟踪文件，211 个 `docs/**/*.md`**。三个剩余早期 planning 全文的「未实施」「待迁移」描述已超出现行真实状态，且当前决策/验收分别有权威入口；故替换所有查得的相对引用后从工作树移除：

| 移除路径 | 原大小（约） | 不丢失的可复核原文 |
| --- | ---: | --- |
| `docs/planning/backlog.md` | 23.5 KB | [固定 Git SHA](https://github.com/kunlong-luo/lanveriq/blob/cea6cfd4c9ff1e1734c47efa418208c97baba752/docs/planning/backlog.md) |
| `docs/planning/roadmap.md` | 7.0 KB | [固定 Git SHA](https://github.com/kunlong-luo/lanveriq/blob/cea6cfd4c9ff1e1734c47efa418208c97baba752/docs/planning/roadmap.md) |
| `docs/planning/v0.1-batched-delivery-plan-2026-11-08.md` | 6.9 KB | [固定 Git SHA](https://github.com/kunlong-luo/lanveriq/blob/cea6cfd4c9ff1e1734c47efa418208c97baba752/docs/planning/v0.1-batched-delivery-plan-2026-11-08.md) |

先前已移除的 `v0.1-implementation-sequence.md` 和旧 AGENTS/docs 快照继续以[历史归档索引](archive/README.md)回溯。约 10 KB 的本审计历次过程/CI FAIL→修复长版也用[原文固定 SHA](https://github.com/kunlong-luo/lanveriq/blob/234850dfef72b4fbe4dcc5f4157270c4dc7860e6/docs/governance/repository-layout-audit-2026-11-24.md)保存，本页只维护**当前目录决策**，不重复日记。**删除文件不代表删除 Git 历史**。

**当时清理提交**的 Git tree 为 857 个跟踪文件、208 个 docs Markdown（从 860/211 实际减少 3）；2026-11-25 新的 `tools/release/`、发布候选文档与验收报告是在此之后的**有实际用途增量**，数字不应误认为当前树固定大小。代码、工作流、测试夹具及生产安全默认值均不变。

## 自动防止误删或旧内容复活

[文档源代码守卫](../../tools/verify-documentation-baseline.mjs) 的 `verifyRepositoryLayout` 禁止恢复旧 Vite/Maven/三份旧 planning 等路径；`verifyNoRetiredSnapshotLinks` 拒绝在各 docs/root Markdown 中相对链接到已退休的文件；`verifyAllDocumentationLinks` 检查所有 `docs/**/*.md` 本地相对目标。负例覆盖重新加入过时文件及从非导航页链接它们。[docs-governance](../../.github/workflows/docs-governance.yml) 执行检查，不能替代逐行调用图、外部链接/标题锚验证、PG18/Agent 联调或独立 L3。

**下一步仍是**实际 Agent→mTLS→Spring Boot→PostgreSQL→Next.js 合成设备业务闭环以及 G-05 官方发行信任、APT 防回退高水位和 Pop!_OS COSMIC L3；独立 WORM/法务/SRE 等 Gate 均 OPEN。**v0.1 NOT RELEASE READY，生产联网/采集/远控/自动恢复/CA OFF。**

**2026-12-03 配置/文档治理：** 退休 local 示例与旧 Gradle 示例移出工作树；现行 backend-stack 轻量兼容索引，standards 与 docs 首页精简并固定原文，IDEA 版本校正。原始证据见[归档索引](archive/README.md)。保护退休路径不复活；本机私有忽略配置、独立安全验收、有效 ADR 和历史失败不删除。完整 CI 待复核；不是 PF-01 结项或生产许可。

**契约工程收敛：** 8434f32d 的真实生成/双层类型验证及五项 Web/RD-2 CI 已通过；原契约上传隐藏目录 FAIL 保留。旧 `apps/server/contract-client-check/` 九文件已移除，单一 Web 锁及 [contract-check](../../apps/web/contract-check/orval.config.mjs)，修复后的完整 CI 待复核。原内容见[归档索引](archive/README.md)。

**目录与文档准入（2026-12-03 维护者要求）：** 本页仅维护职责图；精确跟踪路径由 [repository-paths.json](repository-paths.json) 登记，新目录、新文档与根文件按 [生命周期准入](document-lifecycle.md#新增目录与文档准入) 处理。沿用现有文档检查器与工作流，对所有 main push/PR 运行；历史基线不等于对遗留路径逐项批准。脚本分类迁移仍为独立维护事项，本轮不批量移动或删除安全证据。

首轮路径门禁 77955199 的 #47033978696 FAIL：将 Next.js 合法 `[id]` 动态路由误判为通配符。修复允许仅 `apps/web/src/app/` 内框架合法参数/捕获路由段，仍拒绝任意通配符；新增动态/捕获路由及 Markdown 命名负测，保留原失败。修复 CI 待核实。

**工具归属迁移（维护者批准）：** 第一阶段 bd6bcb23 将仓库级文档治理检查及单测移至根 `tools/`，治理 #47034946460 SUCCESS；全仓 git grep 只输出文件路径的引用审计完成。第二阶段将剩余 35 Server + 33 Web 工具文件同层移到各自 `tools/`，同步工作流、Java/Python/Node/Shell 调用、package.json 命令、相对文档链接和登记；旧 `apps/web/scripts/`、`apps/server/scripts/` 禁止复活，固定历史 SHA 不改。第二阶段功能 SHA [5a1db0d0](https://github.com/kunlong-luo/lanveriq/commit/5a1db0d07f604102232d2ef8874f402422cb2b12) 的 19 项 push 工作流已核对：17 SUCCESS（含治理 [#47035864300](https://github.com/kunlong-luo/lanveriq/actions/runs/47035864300)、Server unit #47035864328、Web unit #47035864244、契约 #47035864296、PF-01 TLS/browser #47035864277/#47035864363），1 FAIL（[Linux Batch A #47035864411](https://github.com/kunlong-luo/lanveriq/actions/runs/47035864411)，恢复 job 144013729231：`source SHA/run/runner-host/fingerprint mismatch`；其 PG18 事务与 Rust→Chromium 两 job SUCCESS），1 RUNNING（MVP-13 HTTPS #47035864290，查询时）。恢复脚本已正确定位并执行，联合身份/摘要条件中的具体失败项尚未定位；不得将其归因于目录移动或放宽安全断言。完整 CI 尚未通过。 尚未完成数据库/跨应用分类或废弃工具去重。


### 剩余工具职责审查（只读源码证据，迁移 NOT RUN）

- 数据库：`setup-local-postgres.sh` 与 `setup-local-enrollment-postgres.sh` 共享现有容器、PG18、SCRAM 和受限角色检查，但前者允许经明确同意的部分创建恢复、后者拒绝任何既有测试角色/库。只提取不改变授权的公共检查，不合并两种写入策略；SQL、Flyway 和 Server 专属验证保持单一权威。
- 恢复：`pg_backup_evidence.py` 与其单测为同管理域归档校验；CI 跨 runner 恢复和 G-08 物理隔离演练具有不同的许可、主机、网络与证据边界。先定位上述红灯，再审查生产者、消费者、指纹 SQL、workflow 路径过滤及历史引用；仅共享纯校验，不合并实际恢复入口。
- 联合验收：Web `local-owner-renewal.py` 已复用 `local-owner-heartbeat.py`，后者已复用 `local-owner-web.py`。Server TLS/浏览器联合验证与这些 owner 入口存在跨应用依赖；按真实调用图迁移，保留既有用户命令及权限边界。Agent SQLite 离线只读诊断与 Server 证书/数据库预检目的不同，不因命名相似而删除。
- 删除与结项：先全仓扫描 CI/代码/文档/手工入口及相对路径，再进行小批次源码迁移、负测、完整受影响 CI 与登记同步。当前仅完成上述候选审查，未迁移或删除脚本、未新增目录/文档；工程 71/100，G-05 FROZEN、PF-01 BLOCKED、生产及正式发行门禁关闭。

**2026-12-03 恢复诊断收敛：** 上一轮文档提交 45f3934e 的四项 CI SUCCESS（治理 #47036660235、RD-2 #47036660215、source preview #47036660293、Web #47036660231）。原恢复 #47035864411 FAIL 保留；生产者已有提交/运行编号/指纹/来源主机绑定，原接收端合并报错无法确定具体失败项。本轮将接收端拆为 commit、run、host separation、fingerprint 四个固定脱敏拒绝原因，额外拒绝空目标主机；复用现有 `test_pg_backup_evidence.py` 加入七个合成负例，使用无效归档和替身 Docker，恢复 job 下载前先执行单测。真实恢复、根因确认及新 CI PENDING，不改变同管理域、网络隔离、无生产恢复授权等边界。未迁移或删除工具、未新增目录/文档。

**本机数据库公共预检第一批收敛：** 恢复诊断 f3b8eeaa 的 Server unit [#47036895621](https://github.com/kunlong-luo/lanveriq/actions/runs/47036895621) SUCCESS（含归档/恢复绑定拒绝测试），治理 #47036895529、RD-2 #47036895537、source preview #47036895631 SUCCESS；真实跨 runner #47036895581 仍在执行，根因未确认。独立提取根 `tools/local-postgres-common.sh`，两个既有 Server 手工入口共用容器、维护库管理员、PG18/SCRAM 预检；统一显式拒绝 CI、非交互及参数，保留 enrollment 独有 loopback 约束与原先各自的固定角色/数据库、确认及恢复策略。既有 SQL/命令路径不变；扩展现有 provisioning 单测（Docker shell 替身、非交互拒绝、入口复用），Server CI 同步路径过滤和语法检查。新增一个既有 tools 内源码文件，不新增目录、文档、工程或依赖；新提交 CI PENDING，真实数据库写入 NOT RUN。剩余共享恢复及跨应用迁移、废弃清理 NOT RUN。

**验收复核与 LIVE 文档修复（2026-12-03）：** f3b8eeaa [Linux Batch A #47036895581](https://github.com/kunlong-luo/lanveriq/actions/runs/47036895581) 三 job SUCCESS（PG18 事务 144015258088、Rust→Chromium 144015258435、跨 runner 恢复 144016665207）。恢复端 13 个 unittest PASS，实际 PG18.7 无发布端口恢复、重启及完整 inventory/Flyway 指纹一致 PASS；原 #47035864411 FAIL 不删除，根因未复现，不能归因于目录迁移；仍为同 GitHub 管理域，G-02/G-08 OPEN。f3b8eeaa Web #47036895583 SUCCESS，六项 push CI 全 SUCCESS。5a1db0d0 原 MVP-13 HTTPS #47035864290 SUCCESS，最终 18 SUCCESS/1 FAIL。2d710762 的 [Server unit #47037248168](https://github.com/kunlong-luo/lanveriq/actions/runs/47037248168) SUCCESS（job 144016424378，初始化预检 unittest 7/7，未触及真实 Docker/DB），RD-2 #47037248227 与 source preview #47037248306 SUCCESS；治理 [#47037248154](https://github.com/kunlong-luo/lanveriq/actions/runs/47037248154) 及 Web #47037248128 FAIL，原因是 CURRENT_STATUS.md 超过现有 8000 字节 LIVE 上限。原文及全部历史证据固定于 [2d710762 状态页](https://github.com/kunlong-luo/lanveriq/blob/2d710762417f0990aa73e14a82dc17285a0a7075/docs/CURRENT_STATUS.md)。本轮只精简状态页的工程目录治理段，保留当前事实与本审计引用；检查器、上限、安全策略不变。新 CI PENDING；下一批先审查共享归档校验调用图，再迁移至既有 tools，保留隔离恢复入口。评分 71/100，PF-01 BLOCKED、G-05 FROZEN、生产/正式发行 OFF。

**共享归档校验迁移（2026-12-03）：** e4059985 文档修复四项 push CI SUCCESS（治理 #47037524444、Web #47037524662、RD-2 #47037524512、source preview #47037524373）。将 `pg_backup_evidence.py` 原样迁至根 `tools/`，配套 `test_pg_backup_evidence.py` 同迁并修复跨 runner 负测定位；移除旧两文件，不保留兼容副本。同步 TLS 生产者五处调用、恢复消费者一处调用、Server unit 与 Linux Batch A 的路径过滤/单测入口，以及 backup 手册和工程标准。源码校验、JSON schema、同管理域约束、数据库指纹 SQL、两个实际执行入口均不改。GitHub 代码检索未返回可靠索引，已逐文件核对已知执行方、相关工作流、恢复报告及操作手册；全仓最终引用扫描仍待 CI/后续核实。无新增目录、Markdown、依赖或独立工程，路径登记无需增加（既有 tools 中普通源码）。新迁移 CI PENDING，真实写入 NOT RUN；工程 71/100，G-05 FROZEN、PF-01 BLOCKED，生产/发行 OFF。

**跨应用 owner 工具第一批迁移（2026-12-03）：** 4b2728de 五项 CI SUCCESS（Server #47065762559、治理 #47065762569、Web #47065762550、RD-2 #47065762487、preview #47065762507）；Linux PG18 #47065762648、PF-01 TLS/browser #47065762770/#47065762573、owner HTTPS #47065762498 RUNNING（查询时）。将 `local-owner-heartbeat.py`、`local-owner-renewal.py` 及两个配套 unittest 从 Web tools 移至既有根 tools，不保留旧副本。修复 Web helper/Agent inspector 的定位、Server 根路径、heartbeat 已提交源码绑定及 renewal 工作树检查（新增两个迁移后的精确路径），保持其余原安全断言。同步现有 owner helper CI 的过滤、单测与动态 import，MVP-15 操作卡命令更新，历史启动器链接固定原 SHA；Web 专属 helper、package.json 与普通开发命令不变。已核对已知调用方、相关 workflow、操作卡、账本，尚无完整 git grep 证据。新增目录/文档/依赖均 0，路径登记不变；新 CI PENDING，未执行真实心跳、续期、证书签发或主机变更。工程 71/100，G-05 FROZEN、PF-01 BLOCKED、生产及发行关闭。

**跨应用迁移回归修复（2026-12-03）：** 4b2728de 九项 CI 全 SUCCESS（补齐 Linux #47065762648、PF-01 #47065762770/#47065762573、owner HTTPS #47065762498）。377f695c 八项 SUCCESS（owner helper #47066399500、治理 #47066399644 等），[PG18 #47066399634](https://github.com/kunlong-luo/lanveriq/actions/runs/47066399634) job 144114388273 FAIL：178 tests/1 failure，PostgreSqlCertificateRegistrationIT.realPasswordManifestOpenSslAndPostgresCommitInstallSameIdentity 在 bridge exit assertion 387；源码发现 test-local-renewal-chain.py 仍加载旧 Web 路径，集成 CI 过滤也遗漏新路径。修复桥接根路径，补全续期/心跳/Web helper/Agent inspector 的精确触发路径。既有治理检查器增加全仓 git ls-files 跟踪可执行/配置源码中的已退役归档及 owner 工具路径检查，覆盖旧相对 import 和 workflow 引用，拒绝只报文件名；历史 Markdown 不作为可执行调用检查，已有链接检查不变。配套正负例和实际仓库检查复用既有测试。新 CI PENDING；原失败保留，不改事务、证书校验、真实操作权限。暂无进一步工具迁移/删除，新增文件、目录、文档和依赖均 0；工程 71/100，PF-01 BLOCKED、G-05 FROZEN、生产/发行关闭。

**跨应用 Chromium 探针迁移（2026-12-03）：** 9c6bb794 六项 CI 全 SUCCESS（PG18 #47067689076、Server #47067689288、治理 #47067689121、Web #47067689212、RD-2 #47067688960、preview #47067689018），377f695c 的旧桥接失败保留。将两套合成浏览器探针和 `test_verify_synthetic_static_boundary.py` 共三文件迁至根 tools，原文件删除；Rust-chain 探针及静态测试源码原样，Console 探针两处 SQL fixture 定位改为仓库根相对路径，Server SQL 不移动。同步 TLS 调用、Linux Batch A/Console HTTPS/owner HTTPS CI 路径和测试入口、现有治理检查与负例。已知引用核对完成，全仓退役路径扫描与真实隔离浏览器复验 PENDING。无新增目录/文档/依赖、无真实主机操作、无生产批准；保持 PF-01 BLOCKED、G-05 FROZEN、71/100。

**浏览器迁移回归与恢复隔离标识修复（2026-12-03）：** ebc7ba69 九项 CI 中五 SUCCESS（owner HTTPS #47069028973、PF-01 browser/TLS #47069028888/#47069028920、RD-2 #47069028881、preview #47069028866），四 FAIL：治理 #47069028886 job 144123380209 历史 inventory reconnect 报告旧链接；Web #47069028922 同治理失败；Server #47069028874 job 144123380481 Caddy 47 tests/11 errors（旧 console browser 路径）；Linux #47069028913 两源 jobs SUCCESS，接收 144125285709 FAIL `source/receiver host separation mismatch`。本轮修复 Caddy 源码测试与历史报告旧路径；源/接收交接新增 boot ID SHA-256（七文件严格集合），hostname 非空仅作元数据，严格 UUID/digest 格式及不同 boot identity 才能进入归档验证；保持 SHA/run/权限/网络/PG18 行指纹。测试覆盖同 boot 拒绝、缺失/错误摘要拒绝、同 hostname 异 boot 到达归档拒绝，绝不连接真实 Docker。实际 hostname 未披露，无法断言原失败由相同或空值中的哪一项造成。详见原跨 runner 报告；新 CI PENDING，保留历史红灯，不认定独立物理主机、外部 WORM 或生产恢复。未扩大迁移，无新跟踪文件/目录/文档/依赖。工程 71/100，G-05 FROZEN、PF-01 BLOCKED、生产/发行关闭。

**治理诊断收敛（2026-12-03）：** 29f938d4 Server unit #47071018359、RD-2 #47071018600、preview #47071018378 SUCCESS；治理 #47071018571 job 144130143251 与 Web #47071018537 FAIL，首个错误为 `docs/testing/agent-to-nextjs-single-device-l2-2026-11-24.md` 旧 Console probe 链接；源码同页另有 Rust-chain probe 旧链接，均修复。Linux #47071018457（PG18 事务 job 144130144230 已 SUCCESS、Rust→Chromium RUNNING，接收未执行）、owner HTTPS #47071018785、PF-01 TLS/browser #47071018707/#47071018389 RUNNING（查询时）。本轮现有治理工具在单次链接扫描内收集全部缺失来源/无效链接并去重排序；退役工具扫描收集全部受影响跟踪源文件名，不输出其源码；增加两项合成回归，不改变拒绝规则、长度上限或扫描范围。不新增文件/目录/文档/依赖，不改正在运行的 TLS/恢复 workflow 或安全逻辑；新 CI PENDING，暂不扩大迁移。工程 71/100、G-05 FROZEN、PF-01 BLOCKED、生产及正式发行关闭。

**治理基线复验与跨 runner 接收入口归根（2026-12-03）：** 29f938d4 七项 CI SUCCESS（Server #47071018359、Linux #47071018457、PF-01 TLS/browser #47071018707/#47071018389、owner HTTPS #47071018785、RD-2 #47071018600、preview #47071018378），治理/Web 两 FAIL 已在 9df48c76 修复，后者治理 #47071421147、Web #47071421067、RD-2 #47071421154、preview #47071421040 四项 SUCCESS。Linux 接收 job 144132223766 实际 13 unittest PASS、PG18.7 原生恢复与重启全行/Flyway 指纹一致、无宿主端口 PASS；同管理域，不证明独立物理主机/外部保管。现将 CI-only `verify-pg18-cross-runner-recovery.sh` 从 Server tools 移到根 tools，保持 100755 模式，仅修改 ROOT 定位；同步 Linux workflow 的过滤/语法/实际执行入口、归档测试路径、既有治理退役路径负例、专项报告链接和工程标准。源 TLS harness、数据库专属 SQL、物理演练、七文件/boot digest/SHA/run/权限/网络/内容断言不变。旧路径删除，无兼容副本；无新增目录/文档/依赖。新迁移 CI PENDING；真实操作 NOT RUN，71/100、G-05 FROZEN、PF-01 BLOCKED、生产/发行关闭。

**设备预检公共逻辑收敛（2026-12-03）：** eff90a97 五项 CI SUCCESS（Server #47074059874、治理 #47074059765、Web #47074059825、RD-2 #47074059819、preview #47074059940）；Linux #47074059851 事务 job 144140570866 SUCCESS，Rust→Chromium job 144140570280 RUNNING（查询时）。TLS 主 harness 约 2500 行，包含临时 CA/leaf、Spring/Caddy/PG18、Rust、PF-01、owner Web、归档与浏览器编排；涉及多个 workflow、Caddy 源码检查及 Server 专属 fixtures，暂不整体迁移以免取消在途联合验收。独立将既有 PostgreSQL helper 的只读容器检查提取为 local_pg_require_running，管理员初始化仍先容器检查再管理员/PG18/SCRAM；设备身份预检复用交互与容器检查，不调用管理员预检或 query，继续证书/SAN/SPKI/普通角色只读事务。空 CI/GITHUB_ACTIONS 变量也拒绝（与初始化入口一致），不新增授权；原命令及 SQLite 诊断保留。扩展已有 provisioning 测试，Docker shell 替身四种容器状态、静态权限边界及非交互拒绝，Server CI 加入语法检查。无新增文件/目录/文档/依赖；新 CI PENDING，真实主机/DB/证书操作 NOT RUN，71/100、PF-01 BLOCKED、G-05 FROZEN、生产/发行 OFF。

**TLS 联合验收入口归属收敛（2026-12-03）：** eff90a97 六项 CI 全 SUCCESS（Linux #47074059851、Server #47074059874、治理 #47074059765、Web #47074059825、RD-2 #47074059819、preview #47074059940）；1115c10e 五项全 SUCCESS（Server #47074579800、治理 #47074579845、Web #47074579919、RD-2 #47074579775、preview #47074579773）。将联合编排 `verify-agent-upstream-tls.sh` 与 Console HTTPS 会话探针 `verify-synthetic-console-session.sh` 移至根 tools（原 100644 模式保留，bash 调用），主入口只改 ROOT 及子入口定位，子入口内容不变；原路径删除。同步九个已知 CI workflow、Caddy 四个源测试、相关历史报告本地链接及治理退役路径负例。现有手动/合成开关、隔离 CA、权限、事务、浏览器、恢复断言与各 workflow 触发模式保留；仅修正移动文件的依赖过滤，Server SQL、诊断与 PF-01 fixtures 保留原位。不拆分安全事务/不新建目录、文档、依赖；已知调用核对完成，仍需全仓治理、Server 源码负例、真实 TLS/PG18/Chromium CI 验证。未运行真实宿主操作，G-05 FROZEN、PF-01 BLOCKED、71/100、生产/正式发行 OFF。下一步核实 CI 后执行重复/废弃工具审查及最终目录验收。

**TLS 迁移回归与重复工具初审（2026-12-03）：** 709a77b0 六项 CI SUCCESS（Linux #47075247897、PF-01 browser/TLS #47075247772/#47075247631、owner HTTPS #47075247815、RD-2 #47075247884、preview #47075247929）；三 FAIL：治理 #47075247757 job 144144666527 聚合列出 documentation-gate、local-mvp-tasks、nextjs-nxt03-manual 三份旧 Console session 链接，Web #47075248003 同治理；Server #47075248116 job 144144668472 的 DB runtime profile 4 tests/1 error，test_db_runtime_separation_profile.py 将根 tools 误按 Server ROOT 拼接，FileNotFoundError。现修复全部已报告链接及测试独立 REPOSITORY 定位，保留原三处 mTLS profile 断言和应用资源 ROOT；不改 TLS 主脚本或 CI 触发模式。完整 Git tree 75fb4fee 未截断，对根 tools、apps/*/tools、deploy/*/tools 与 deploy/*/tests 下 209 tracked blobs 按 Git blob SHA 分组，无相同 blob（不证明语义无重复）。Web dev/dev:local 是同一命令别名，不是两实现；local-dev 已导入 owner helper，持久开发与临时受限验收不同；run-local-console-probe 是提交归档隔离 launcher，install-local-owner-web 是限定 archive 的路由安装器，不能互代；Server localhost smoke 与独立 disposable PG18 smoke 职责不同；Linux inventory verifier 为独立事实佐证，不能以 Agent 自证替代。暂不删除这些入口；全仓语义/手工调用审查仍未完成。无新增文件/目录/文档/依赖，修复 CI PENDING，真实操作 NOT RUN，71/100、PF-01 BLOCKED、G-05 FROZEN、生产/发行关闭。

**数据库初始化确认与前置顺序收敛（2026-12-03）：** b7704084 六项 CI 全 SUCCESS（治理 #47078101390、Server #47078101302、PG18 #47078101253、Web #47078101459、RD-2 #47078101276、preview #47078101282），709a77b0 历史三 FAIL 保留；主要跨应用迁移已取得对应 CI。复核两套数据库初始化：共享 local_pg_confirm 精确匹配原操作词，普通库 CREATE/RECOVER/SECURE/PASSWORD 与独立测试库 CREATE 权限仍分离；独立注册测试库的 loopback 检查因此前公共预检提取曾位于只读管理员 SQL 之后，本轮以显式 --require-loopback 恢复先容器、端口后管理员 SQL 顺序，未知参数拒绝。测试覆盖同一固定端口、通配/IPv6/空/多绑定拒绝且不调用管理员 SQL，以及错误/空/额外空格确认词拒绝；使用 shell 替身，不操作真实 DB。复核 FIDO JUnit 与 PG18 JUnit、普通 Web SSR/静态 Pages/导入图检查、四类独立合成路由安装器：各有独立证据/权限/构建范围，暂不合并安全门禁或删除。无新增文件/目录/文档/依赖，当前未确认可退役的其余工具，CI PENDING；真实操作 NOT RUN，71/100，PF-01 BLOCKED、G-05 FROZEN、生产/发行关闭。

同批自查：Bash `read -r` 默认 IFS 会裁剪首尾空白，与精确确认词及新增空格拒绝负例不符；公共确认改 `IFS= read -r` 保留输入字节，固定操作词不变，修订后 CI 待验。原先可能接受带首尾空白的确认词，本轮明确收紧，不是扩大授权。

**统一 PostgreSQL/Redis/日志（2026-12-03，维护者要求并参考 Merchivra）：** 7413cecf 三 CI SUCCESS（治理 #47078971089、RD-2 #47078971047、Server #47078971084）。核对 Merchivra 771fb18a 的 application*.yml、compose.spark-db.yaml、工程标准 LOG-01、AGENTS：复用共享 PG/Redis、项目独立库/角色、stdout、可选限额滚动、敏感 SQL/wire 禁止。Lanveriq dev/test 同一库，公共 JDBC/角色去重，保留原 test 密码及本机 guard、prod 拒绝、独立 CI；删除已无日常用途的第二注册测试库初始化脚本，唯一初始化入口继承严格 loopback 检查，保留既有精确确认、SQL/角色策略，加入退役路径与缺失文件负例，未操作旧库/角色。Redis 逻辑库 0、单一业务开关联动健康、现有短 TTL 和键前缀不变；仍默认 OFF，无新服务或调用者。日志公共 INFO/SQL bind extract/wire OFF、PG/Lettuce WARN、原 Boot 控制台与可选 rolling 10MB/7/100MB、保留 prod ECS 配置；实际依赖元数据与 profile 继承检查纳入现有 Java 测试。未采用 Merchivra 的短环境变量、独立 test 库或生产启动策略，不添加新文档/目录/依赖；新 CI PENDING，实际主机、真实数据、Redis ACL/认证与日志输出/采集 NOT RUN。保留旧失败、PF-01 BLOCKED、G-05 FROZEN、71/100、生产/发行 OFF。

**本机 Redis 配置启动边界（2026-12-03）：** 08e6ef4f 七项 CI SUCCESS（Server #47080085435、治理 #47080085214、Linux #47080085236、PF-01 TLS #47080085307、Web #47080085608、RD-2 #47080085319、preview #47080085286）。参考 Merchivra 771fb18a 的 Boot Binder 早期有效属性校验，复用现有 LocalTestProfileConfiguration guard 覆盖 dev/test 及叠加 mtls；启用 Redis 时固定 loopback/6379/DB0、非空外部密码、关闭 repositories、拒绝 URL/Sentinel/Cluster，健康与业务开关一致；绑定错误不传播原始值或异常。扩展既有 Java 测试覆盖正负、环境变量宽松绑定及 dev/mtls 复用；独立合成 mtls、prod 拒绝、PG guard 与默认 Redis OFF 不变。无新增文件/依赖/目录；真实 Redis ACL/认证、连接、日志采集 NOT RUN；新 CI PENDING。PF-01 BLOCKED、G-05 FROZEN、71/100、生产/发行 OFF。

**Redis 负例回归修复与 Gradle 基线核对（2026-12-03）：** 8070ec20 五项 CI SUCCESS（治理 #47081402986、Next #47081403118、PG18 源码编译 #47081403028、RD-2 #47081403086、preview #47081403014）；Server #47081403051 job 144166011277 FAIL，385 tests/1 failed/4 skipped，LocalTestProfileConfigurationTest.redisRequiresExplicitAuthenticatedSingleLocalTarget 在 Map.ofEntries 重复 spring.data.redis.port 键时抛 IllegalArgumentException，负例循环未执行。修复为 List.of(Map.entry(...)) 保留全部负例及原 guard，不放宽断言。Gradle 源码复核：settings 集中 Maven Central/FAIL_ON_PROJECT_REPOS、插件独立、Gradle 9.9.2 分发 SHA、9.8.2 官方 JAR、Java25/BOM/UTF-8、全量 warnings、Test 不缓存输出均已有；专项审计保留候选摘要非信任和本地缓存实验。常规 Server unit 在首个 gradlew 调用前增加已固定官方 JAR 摘要验证；不换二进制、不新增镜像/依赖、不启全局缓存，不重复专项工作流。专项最近 run 未能获取（查询端点拒绝），不宣称新审计 PASS。修正标准中第二初始化入口历史现行表述；新 CI PENDING。真实 Redis/日志、可信依赖独立审信 NOT RUN；71/100、PF-01 BLOCKED、G-05 FROZEN、生产/发行 OFF。

**单库 PostgreSQL 权限复核（2026-12-03）：** 96d5ac46 五项 CI SUCCESS（Server #47083349287、治理 #47083349362、Next #47083349340、RD-2 #47083349256、preview #47083349383），8070ec20 原负例失败留证。参考 Merchivra 同实例独立库/角色规范，Lanveriq 唯一手动初始化 SQL 显式 NOBYPASSRLS，固定只读检查五类集群特权及 pg_auth_members.member，已有 role 恢复前及新建后、设置密码后复核；已有 LOGIN 与即将 LOGIN 均核对 SCRAM verifier 布尔值，拒绝缺失/异常，绝不显示 verifier、自动修复成员关系或重置已有密码。扩展既有 Python 静态及 shell 替身正负测试，非实际 PostgreSQL 执行。保留 owner/PUBLIC、精确确认、PG18 与 loopback；Hikari 默认池容量/超时不猜测，正式 migrator/runtime 分离及现有隔离备份恢复证据保持，备份手册补充单库范围，不重复新增入口。无新增文件/目录/依赖；新 CI PENDING，真实库权限/备份/Redis/日志 NOT RUN，71/100、PF-01 BLOCKED、G-05 FROZEN、生产/发行 OFF。

**共享 Redis ACL 源码及真实隔离测试（2026-12-03）：** 7f8e8da7 五 CI SUCCESS（Server #47084251207、治理 #47084251103、Next #47084251114、RD-2 #47084251438、preview #47084251078）。参考 Redis 官方 ACL，公共 YAML 显式 `LANVERIQ_REDIS_USERNAME` 默认 lanveriq，现有 Boot Binder guard 拒绝 default/其他项目/空用户名，保留 loopback/DB0/密码/健康/无替代目标；扩展现有单元及元数据测试。新增一个与既有 integrationTest 根 package 同目录的 `RedisSharedAclIT.java`（无新目录），随机合成用户密码、一次性 Redis 8.2.11 Alpine、真实 Spring Data Lettuce + hint bean、90s TTL/实际缩短后过期、其他项目键 GET/SET 拒绝、ACL DRYRUN 危险命令拒绝、错误认证降级；不触及真实 Redis，不执行破坏命令。现有 PG18 集成 workflow 及 JUnit gate 增补第十二类必测证据与镜像 provenance，普通 unit 仍无容器。保留原 PG18 十一类和全部负例，无新增依赖/工作流/目录/文档。新 CI PENDING；真实共享实例 ACL/连接、日志、生产 NOT RUN。71/100、PF-01 BLOCKED、G-05 FROZEN、生产/发行 OFF。

同批 CI 注册自查：29b5f375 的 PG18 integration workflow #47085139505 FAILURE，jobs 为空，新增 Redis 镜像摘要命令使用 YAML 普通 scalar 且含冒号空格；改为 block scalar 后复验 PENDING。该失败不是 Redis 实际测试结果，保留原记录；不改变测试、镜像、ACL 或权限。

**Redis 隔离复验及 Next.js 类型覆盖（2026-12-03）：** 99235140 PG18/Redis #47085250914 job 144179447987 SUCCESS（查询时 run 尚 in_progress；job 已完成），原生日志 `BUILD SUCCESSFUL`、12 Testcontainers classes、至少 152 passing tests、无 failed/errored/skipped，实际 Redis 8.2.11-alpine digest sha256:da23c2478319ceb4903857d77a2fd7aa5137d9e9d4c8165dafbacedac6403e95，三次 PG18 pool saturation recovered=1；治理 #47085250820、RD-2 #47085251027 SUCCESS。29b5f375 Server #47085142711、集成源码编译 #47085142703、Next #47085142696、治理 #47085142772、RD-2 #47085142844、preview #47085142450 SUCCESS；原 YAML 注册 FAIL #47085139505 保留，PF-01 TLS #47085142655、Linux #47085142556 查询时 RUNNING。真实共享 Redis ACL/连接仍 NOT RUN。核对 Merchivra 771fb18a 的三 tsconfig 继承及生成声明规范，Lanveriq 单 Next 无需额外 base/Pages 配置；将 next.config.ts 纳入现有 tsconfig，复用 typescript-ast parseJsonConfigFileContent 检查 strict/noEmit/isolatedModules、noCheck/strictNullChecks/noImplicitAny 负例、固定 alias、全 src（含 owner/测试）/现有生成声明 root、不混入契约根。扩展现有 runtime isolation 测试并在实际 typegen/build 后重复 real root 检查，TS7 编译及原 import graph 保留。普通 dev/build/Pages/契约模式与锁不改。无新增文件/目录/文档/依赖；新 CI PENDING，PF-01 BLOCKED、G-05 FROZEN、71/100、生产/发行 OFF。

**Next.js 复验及 Orval 契约收敛（2026-12-03）：** 7b16f889 六 run SUCCESS（Web #47085949938、Pages #47085949702、native dev #47085949712、治理 #47085949650、RD-2 #47085949689、preview #47085949646），Chromium #47085949711 job 144181912253 SUCCESS（已完成 job，查询时 run 尚 in_progress）；29b5f375 Linux #47085142556、PF-01 #47085142655 最终 SUCCESS，99235140 三 run 最终 SUCCESS，原 YAML FAIL 保留。核对 Merchivra e5710a3e Orval config、ensure-orval-generated 和 drift gate；采用统一入口、GET/POST hook 分型与生成物防漂移，不引入多域静态 JSON 或输出缓存。现有 Server validator 拒绝外部 $ref/$dynamicRef、受保护 security 仅 [{consoleSession:[]} ]（OR 匿名/异种认证拒绝），补合成负例；pnpm api:generate 先校验真实 Springdoc JSON。DTO required/optional 断言集中既有 typecheck.ts，generated-client.ts 保留原桥接导出并检查实际 login/logout mutation、list/current query 类型，不调用 hook。现有 milestone CI 清理固定旧生成文件、禁构建缓存并 rerun-tasks 真生成、验证生成文件未跟踪/忽略，增精准触发；旧双层编译、原验证、artifact 与普通隔离保持。无新文件/目录/文档/依赖，新 CI PENDING；真实服务/日志 NOT RUN，71/100、PF-01 BLOCKED、G-05 FROZEN、生产/发行 OFF。

**Orval 复验与 Docker/私有 health 准入（2026-12-03）：** 7b16f889 七项最终 SUCCESS（Chromium #47085949711）；0a56fa89 九项 SUCCESS（contract #47086528656、Server #47086528788、Web #47086528663、owner build #47086528601、native #47086528823、Pages #47086528772、docs #47086528804、RD-2 #47086528738、preview #47086528726）。核对 Merchivra e5710a3e Server/Web Dockerfile、healthcheck.cjs、Compose：多阶段/非 root/私有端点和严格健康检查可复用规范，Lanveriq 实际应用容器拓扑未批准，不照搬其 HTTP 内部服务地址或新建生产配置。原 RustDesk pilot/lab 与 GPUI OCI 保留。加固现有本机 health shell：curl --disable 首选项、noproxy、http-only、5s/64KiB、端口位数界限，严格 HTTP 200 与 JSON media/status UP，仅允许 status/标准 groups，重复键/组件详情拒绝、原匿名设备 GET 403 不变，固定提示不输出响应原文；合成 HTTP fixture 新增正负/恶意 curlrc/超限/跳转测试，不接触真实服务。安装/监控/部署/Server README/标准同步未来非 root、权限、资源、日志、私有网络、mTLS、回滚准入；修正无任何 compose 的过时陈述。无新增文件/目录/依赖，CI PENDING；真实部署、共享 DB/Redis、日志 NOT RUN；PF-01 BLOCKED、G-05 FROZEN、71/100、生产/发行 OFF。

同批自查：357957bb 生成补丁时 Bash `$'\n'` 被 JavaScript 字符串 replacement 误解释，重复插入脚本后缀；独立修复 health_meta 的两处行分割，保持单一 Python 校验及设备请求，原提交保留，修复 CI PENDING。

## 本轮基础工程治理收尾（2026-12-03）

复核 15c0289b（tree 436e8af0）完整未截断 Git tree：1046 blob、113 目录；registry 111 baseline 目录 + 2 已登记迁移目录、7 根文件、252 baseline 文档 + 1 登记文件。原生治理 #47087989635 job 144189095856 `PASS: canonical documents, ALL docs local links, release boundaries and directory inventory verified`；Server #47087989033 job 144189137946 实际 health probe 10 tests PASS、Gradle BUILD SUCCESSFUL、13 FIDO source-time 必测证据 PASS；RD-2 #47087989659 SUCCESS。357957bb 治理 #47087928706、RD-2 #47087928797、Web #47087929360、preview #47087928843 SUCCESS，Server #47087928833 CANCELLED（原字符串替换缺陷及修复保留，不算 PASS）。根 tools、四应用 tools、deploy/*/tools/tests 208 tracked blobs，无相同 SHA；无旧 web-next、应用 scripts、server contract-client-check、第二库 initializer、application-local/upstream-mtls 或 tracked next-env.d.ts；5 个 application YAML（base/dev/test/prod/mtls）、唯一 Web pnpm lock，Rust 主 crate 与独立 IPC/集成 fixture 锁按职责保留。未证明全部语义等价或本机忽略文件不存在，不因无 CI 引用删除人工/安全证据工具。

| 基础治理范围 | 已取得的功能证据 |
| --- | --- |
| 单持久库、共享 Redis、日志、Profile | 08e6ef4f 七 CI SUCCESS；真实共享实例未验 |
| 有效属性 guard、Gradle Wrapper | 96d5ac46 五 CI SUCCESS；独立依赖审信未验 |
| PG 权限与备份 | 7f8e8da7 五 CI SUCCESS；真实备份/RPO/RTO 未验 |
| Redis ACL 隔离 | 99235140 #47085250914 SUCCESS，12 类至少 152 tests（无 fail/error/skip）；非宿主实例 |
| Next/TypeScript | 7b16f889 七 CI SUCCESS |
| Springdoc/Orval | 0a56fa89 九 CI SUCCESS |
| Docker 准入与私有 health | 15c0289b 三 CI SUCCESS；未建应用容器拓扑 |
| 全仓路径/退役/生成文件 | 15c0289b 治理 PASS；完整 tree 复核 |

本轮 12 项基础治理范围的功能证据齐备，收尾仅修改现有权威文档（bd44396 最终四项 CI SUCCESS：docs #47088729654、Next #47088729456、RD-2 #47088729533、preview #47088729567），不另设持续治理阶段。以工程评分现行尺度复评仍 71/100（15+12+19+13+9+3），不重复给已验 L1/L2、文档或准入规范加分；G-01～10 OPEN，G-05 FROZEN，A-03/PF-01 BLOCKED，PF 0/8。剩余真实宿主 DB/Redis/日志、可信依赖审信、负载性能、生产容器/回滚、独立 L3 与签收归原任务/Gate，均非本轮 PASS。下一步回归 ACTIVE PLAN 的唯一 PF-01，按维护者批准分层完成普通配对/审核/导入/激活与持久历史核验；不提前 PF-02、不解冻 G-05、不新增生产权限。此次无新增文件、目录、依赖，无真实宿主操作。
