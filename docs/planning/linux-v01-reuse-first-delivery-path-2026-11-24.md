# Lanveriq Linux v0.1 — 复用优先的实施路线

**ACTIVE PLAN · 2026-12-01 · 只在 `main` 开发 · v0.1 NOT RELEASE READY。** 唯一事实与 Gate 分别以 [CURRENT_STATUS](../CURRENT_STATUS.md)、[release-gap register](release-gap-register.md) 为准。本文只描述**下一步如何实施、如何退出验收**；各阶段原始记录保留在[带日期的技术报告](../README.md)、[历史 CI 账本](release-readiness-2026-11-13.md) 和 Git 提交，不再把每次测试日志复制到路线图。

## 技术与产品决策保持稳定

- **终端首发：** Pop!_OS 24.04 COSMIC Linux-only；Windows/RustDesk 候选必须另取书面范围/许可证决定。合法告知/授权优先，不能做隐蔽采集或静默持久化。
- **唯一的控制端：** `apps/web` Next.js 16.4.5 + React19 + Tailwind4 + Base UI；`apps/server` Java25 + Spring Boot4.2 + Gradle + JPA/Flyway/PG18；`apps/agent` Rust1.100/Tokio/SQLx SQLite/reqwest-rustls；`apps/desktop` GPUI Kit 0.11.0 / GPUI 0.3.14 原生 Rust（唯一桌面）。四个应用不重造软件包管理/身份/协议基础设施。
- **现有成熟栈优先：** 原生 APT Signed-By、dpkg、Polkit/system D-Bus/PackageKit（仅作为经审批准入候选）；不写通用 root shell、不自制加密/验签框架、不再增加第二 Web 控制台或冗余终端进程。
- **独立 Agent：** 将来获审批后可作为可发现/可管理的独立 systemd 服务在后台运行，不出现常驻托盘，但**安装不是启动/boot enable/联网/采集授权**。当前 GUI 仅只读，所有这类权限 OFF。

## 历史可复用的真实 L2 积累（不等于生产 L3）

| 现成组件 | 实际证据 | 下一步怎么复用 |
| --- | --- | --- |
| **Rust Agent .deb + 系统 APT** | [L2B-23 真实 Signed-By install/reinstall/remove 9/9](https://github.com/kunlong-luo/lanveriq/actions/runs/45376989866) | 正式 signer/source 独立审批后复用 native APT，禁止直接信任临时 CI 密钥。[报告](../development/desktop-tauri-l2b23-real-agent-signed-apt-oci-2026-11-24.md) |
| **Signed-APT / 冷缓存双回放** | [不同 Git 源 ELF 15/15](https://github.com/kunlong-luo/lanveriq/actions/runs/45563578245) · [双 CI signer 17/17](https://github.com/kunlong-luo/lanveriq/actions/runs/45566961126) · [空缓存 RO 锚点 20/20](https://github.com/kunlong-luo/lanveriq/actions/runs/45569177575) | 旧 Release/不同旧 Packages/同序列真签名 witness 在空缓存有效，分离只读 CI 批准摘要拒绝双回放，缺锚点拒绝。**不是生产独立高水位**。[报告](../development/desktop-tauri-l2b33-cold-cache-double-replay-anchored-oci-2026-11-25.md) |
| **OS Polkit + D-Bus 真实身份** | [L2B-25 root-side sender 核验 + 拒绝](https://github.com/kunlong-luo/lanveriq/actions/runs/45382618806)、[L2B-26 OS 规则变 YES 仍拒绝](https://github.com/kunlong-luo/lanveriq/actions/runs/45385719766) | ReviewLab 只有隔离 OCI 内审查能力、无事务；未来固定操作 broker 需经过安全审核。[报告](../development/desktop-tauri-l2b26-malicious-polkit-rule-override-real-os-2026-11-24.md) |
| **Tauri GUI-only/只读预检** | [桌面集成 #45368842676 SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/45368842676) | 保留身份/兼容性/用户解释状态，不以组件按钮或勾选授权 root |
| **Linux→Spring/PG18→Next.js** | [只读 OS/CPU/RAM Linux 真 runner L2 #45365942781 SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/45365942781) | 合法设备注册、实际 CA/MFA/网络/隐私授权全部通过前不能切换生产 |

**2026-11-25 合成业务连续性增量：** [真实 Linux runner 的 Caddy 断网 → SQLite 待发 revision 2 → 恢复同源 mTLS 精确 ACK → PG18 current revision 2 → Chromium/Next.js 手动刷新](../development/linux-inventory-reconnect-exact-ack-nextjs-l2-2026-11-25.md) 已在功能 SHA `db570181` 的 [#45554279736](https://github.com/kunlong-luo/lanveriq/actions/runs/45554279736) 两个 L2 jobs 成功；revision 3 的过期/撤销拒绝也在同一运行通过。**这是 CI runner 上的显式测试，不是产品后台自动恢复。** 正式发行仍需独立发行信任/高水位/受限安装权限和 Pop!_OS 实机 L3。

**源码预览候选（2026-11-25）**：[v0.1.0-dev.1](../operations/source-preview-v0.1.0-dev.1.md) 源码发布前负测 [#45557337790 SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/45557337790)，只验证文档/配置中的源码限定、无二进制附件和 G 门禁不被错误标绿；**没有创建 tag/Release、没有部署或批准任何正式 Agent 安装能力**。它不能替代后续 G-05 高水位/发行签名/Polkit/实机事务测试。

**G-06 隔离 L2 连续性：** [恢复后乱序/冲突](../development/linux-inventory-post-reconnect-idempotency-l2-2026-11-25.md) 功能 9ba85399、[Linux #45571463449 两 jobs SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/45571463449)；[ACK 未送达 Rust 而 PG18 已提交后重送](../development/linux-inventory-ack-withheld-replay-l2-2026-11-25.md) 功能 f83aeab6、[Linux #45581861955 两 jobs SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/45581861955)。**本轮新阶段 L2 PASS：** [PostgreSQL18 SIGKILL/WAL 恢复→原 SQLite 请求重送](../development/linux-inventory-pg18-crash-wal-replay-l2-2026-11-25.md) 功能 3e5b7009、[Linux #45583968475 两 jobs SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/45583968475)。正式发行仍需 G-05 发行签收/Polkit、G-06 生产身份授权、G-08 灾备与 Pop!_OS 真机 L3。

**G-08：** [原生 PG18 恢复→重启/实测合成秒数](../development/linux-pg18-restored-restart-measured-drill-l2-2026-11-25.md) `e6a7ae12` / [#45615090308 PASS](https://github.com/kunlong-luo/lanveriq/actions/runs/45615090308)；下一项 [真实 Spring Boot/Hibernate 无 Web 接管恢复库](../development/linux-pg18-restored-spring-jpa-context-l2-2026-11-25.md) `dcde55e1` / [历史 #45616194271（当时 PENDING）](https://github.com/kunlong-luo/lanveriq/actions/runs/45616194271)。随后优先经独立 SRE/法务许可的跨主机备份保管/真实 DR，而非反复新增密码学单测。

## 当前优先级：完整 v0.1 产品功能（2026-12-01 维护者批准）

**G-05 专项 FROZEN，发行 Gate 仍 OPEN；A-03 BLOCKED / NOT RUN 保留。** 暂停安装器正向集成、重复 LAB 与发行专项，不删代码、不撤销现有安全拒绝或验收要求。以 [G-05 冻结点](../product/linux-desktop-installer-v01.md) 为恢复依据。基线 [9cfc139c](https://github.com/kunlong-luo/lanveriq/commit/9cfc139c31a773ff600238cf6de76ef17ed484f6)；MVP-01～16、WEB-UI-01 已限定结项，不重开。现有 PRD 的 Loop A 与 FR-01～06、14、16～20、22 是 v0.1 功能主线；不是正式产品发行。

### 2026-12-03 维护者批准：PF-01 产品优先、分层结项

历史证据与旧方案（非当前执行指令）见[精简前固定原文](https://github.com/kunlong-luo/lanveriq/blob/1c8c654ac9ac34b0d055e2eeb2ca5f89be690afd/docs/planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)；现行任务和安全边界以本账本及 release-gap register 为准。

### 2026-12-04 维护者批准：PF-01 剩余三阶段集中交付（阶段划分保留，退出条件以最新分层结项为准）

本节保留 PF-01 三阶段划分；2026-12-06 最新维护者批准的开发/独立安全分层退出规则（见本账本末节及任务行）覆盖此前必须同时完成独立部署验收的要求，替代历史 VM 优先、逐轮预检/交接及过细的拆分提案；历史证据与失败原样保留。仍为同一个 PF-01，不新增任务编号、不降低安全标准。以源码和实际验收决定退出，不以文档提交或阶段数量计分。2026-12-05 维护者批准进一步冻结范围、集中交付：下列三个阶段不再拆成新的计划或 PF 编号；阶段 3 内明确区分集中验收与正式限定结项两个检查点。

| 阶段 | 集中实施与退出条件 | 当前状态 |
| --- | --- | --- |
| 1. Server 注册业务 | 复用现有 Spring/JPA/Flyway/PG18、审批与注册服务。实现逐业务写入的独立限时审批、持久唯一消费及重放拒绝；在受限角色与精确事务范围中原子化消费、业务写和审计，以 DB 实时时钟检查期限，确立可信计时器来源；绑定管理员/会话/组→token→CSR→设备→审核→公有证书登记→激活完整归属链，拒绝跨组、错绑、过期、撤权、并发重放和部分提交，验证回滚与原身份不变。不能将只读基线或锁前置当成写入许可。完成这一完整 Server 模块后再进入阶段 2。 | 检查点1 PASS：0e3c4c75 6/6，同角色 V35 六动作服务及负测；独立 OS/HTTP 归检查点2，宿主不迁移 |
| 2. 四端业务集成 | 在现有 Web、Server、Agent、GPUI 正式产品入口保留同一身份六动作、明确同意、审批/撤回/期限、失败恢复、准确状态及审计；观察不授权写入、无权限默认拒绝。真实独立运行部署证据与开发测试分层。 | PASS（限定开发）：6d964ffa 6/6，7ad6fa3e #47611656722 SUCCESS；首轮 #47607368206 FAIL 保留 |

PF-01 分阶段完整历史与失败、审批见[固定原文](https://github.com/kunlong-luo/lanveriq/blob/1c8c654ac9ac34b0d055e2eeb2ca5f89be690afd/docs/planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)，当前不重开。

### 产品任务账本（一次一个任务，后续会话以本节为准）

| ID | 完整用户功能 / 复用优先 | 依赖 | 开发退出标准（合成或获批本机，非 L3） | 状态 |
| --- | --- | --- | --- | --- |
| PF-01 | 安全设备注册工作流：Web 管理员发起、GPUI 配对/CSR、服务端审核/激活状态 | MVP-10/13/16 | 正式四端入口及签发/配对/审核/登记/激活/关闭六动作可信约束不变；复用同范围 L1/L2 PG18 正负测、Web/Agent/GPUI 回归，现有 native 同身份合成联合里程碑实际 SUCCESS（取消、拒绝、导入、激活、重启、清理按工作流真实范围）。真实独立运行/审批/PKI/普通独立模式全链及关闭转既有 G-03/04/06/08/09 安全验收，仍为 NOT RUN；限定开发 DONE 非实际独立信任/发行批准 | DONE（2026-12-06 限定开发；6d964ffa 6/6、7ad6fa3e #47611656722 SUCCESS；#47607368206 FAIL 保留；独立验收 NOT RUN） |
| PF-02 | Agent 可控运行与健康心跳：配置、状态、显式开始/停止 | PF-01、MVP-15 | 复用 runtime、heartbeat_runtime/schedule、SQLite 与 epoch；隔离受控连续运行、重启、取消、过期/吊销 fail-closed；GUI 状态真实；安装与启动/自启/联网授权仍分离 | DONE（2026-12-06 限定开发；350113f4 16/16、1c7b7768 5/5、#47628437515 三 jobs SUCCESS；真实独立宿主/发行 NOT RUN） |
| PF-03 | 完整资产清单：OS/CPU/RAM/磁盘/网卡、时间与来源覆盖 | PF-02、MVP-14 | 逐字段比对 PRD 与实际支持，复用 inventory_platform/store/transport 与 JPA；合成字段采集/上传/详情、未知/不支持/拒绝态、修订去重；敏感标识默认关闭，不新开真实采集 | DONE（2026-12-07 限定开发；f0f959be 13/13 SUCCESS，#47743209889 三 jobs、#47743209886 双方式 SUCCESS；实际敏感采集/独立 L3 NOT RUN） |
| PF-04 | 队列、断网、恢复及明确数据缺口 | PF-02/03 | 复用 durable outbox、严格 ACK、已有 WAL/断网 L2；隔离有界队列、重复/迟到/冲突、背压与明确 gap 展示；禁止开启产品默认自动恢复 | DONE（限定开发，2026-12-07；1a16f8ee 14/14，Batch A 3/3、GPUI 4/4） |
| PF-05 | Monitoring Center 和设备详情完整业务体验 | PF-02～04 | 复用 MonitoringOverview/Directory service、Web 设计系统；真实隔离 REST/WSS 授权、断开重连 REST 重同步、在线/过期/离线、队列和覆盖；跨组订阅/详情拒绝；不伪造推送或监控数据 | DONE（2026-12-07 限定开发；c495b69f 5/5、Batch A #47976163007 3/3，真实多页/同数量撤权/HTTP 360+60 PASS；独立 L3/生产 NOT RUN） |
| PF-06 | 管理员日常设备管理、组/权限、撤销、诊断与审计 | PF-01/05 | 复用 AdminScope、DeviceRevocationService、session/audit；核对现有 UI/API 缺口，隔离有权操作、越权/CSRF/Origin/撤销后接入拒绝及事务审计；不赋生产 MFA/管理员权限 | DONE（2026-12-08 方案B限定开发；2023f0ef 8/8、Batch A 3/3；管理L2/退组/契约PASS；新增授权三项未实现） |
| PF-07 | 本机统一操作与故障可见性 | PF-01～06 | 复用 IDEA/Web/GPUI 三入口，提供首次连接→状态→管理→诊断的完整引导；取消/失败可恢复且不覆盖数据；同源合成链与必要的一次性获批本机观察，安装器禁用状态诚实展示 | IN PROGRESS（2026-12-08，方案B获批，待一次性本机观察及最终复评） |
| PF-08 | v0.1 Loop A 联合开发验收与差距复核 | PF-01～07 | 隔离真实 Rust/SQLite→Caddy mTLS→Spring/PG18→Chromium 联合流程、负测、清理及逐项 FR 证据；更新评分和 G-01～10 差距；没有独立许可不转正式发行 | TODO |

### 2026-12-05 维护者批准：集中产品交付与范围冻结（现行执行规则）

本节落实 [AGENTS.md 的产品优先执行规则](../../AGENTS.md#product-first-delivery-and-scope-freeze-2026-12-05-maintainer-approved)，不新增路线、任务编号、文档类别或审批机制，不改变上述三阶段及实际安全使用/发行退出要求；开发退出按最新分层决策执行。对 PF-01～08 按同一规则执行，以完整可运行的业务而非局部验证数量作为交付进度。

历史 PF-01 四检查点原表见固定原文；后续按各自产品任务的退出条件定义有限检查点，不复制 PF-01 的特定流程。

**范围冻结与问题处置：** 缺少本任务规定行为、必需安全约束失败、原数据/身份可能受损，属于必须修复的阻塞；无关性能优化、可选 UI 美化、工具扩展、架构替换及发行专项归现有后续 PF/Gate，不能自动纳入本任务。必要原型必须有明确待解决问题和退出判据，通过后下一源码动作应整合或退役原型，而非继续扩展局部测试链。涉及重大范围、权限、信任、架构或退出条件变更，先取得维护者明确批准。不能安全解决时记录具体 BLOCKED 与需要的决策，不无限循环、不降级安全或验收标准。

**执行与证据纪律：** 一个检查点以实际产品模块的成组可审查提交和必要安全负测为目标，而不是每个小发现都重新规划、重新验收。测试复用以代码/依赖/配置/信任/范围未变为前提，任何相关变化都补测，必需失败必须修复；昂贵联合验收集中于里程碑，不禁用既有必需自动测试。每个有意义的功能交付及结项更新现有权威文档，事实变化及时同步；当前交接覆盖更新、用固定 SHA/CI 链接追溯历史，保留所有失败、审批与未运行项。不新增重复日志文档、任务账本、工具工程或路径；文档提交和原型通过不增加工程评分。

**安全硬边界不变：** PF-01～06 限定开发 DONE，PF-07 IN PROGRESS、PF-08 TODO，G-05 FROZEN，生产/正式发行 OFF。保护本机唯一已迁移 V35 PostgreSQL、既有 Redis、设备身份及 PKI；不得重复迁移，任何新增迁移执行、实际权限授予、真实 CA 签发、设备注册、信任变更及写入验收仍须原独立批准。不得要求通过降低安全约束换取阶段 DONE。

### 单任务协议与范围

- 每次先读 AGENTS、CURRENT_STATUS、本 ACTIVE PLAN、本机历史账本、相关源码/锁/ADR/PRD 和 release-gap；按依赖选一个 PF ID，遵守上文范围冻结与集中交付规则，优先复用实际已有实现，不重复构建已经通过的同范围证据。历史长段按当前任务的具体证据需求查阅，不重新推导已定决策。具体实现以现有接口和负测为准；未实现与未验收分别记载。
- 状态 TODO / IN PROGRESS / BLOCKED / DONE（限定开发）；记录精确功能 SHA、run ID、L1/L2/必要获批本机观察及 NOT RUN、失败与清理。任务完成更新本节行和当前交接、相关 SPEC/CURRENT_STATUS；不自动进入下一项。无真实权限时使用独立可销毁合成环境；未授权操作保留 NOT RUN，不能用文档或 mock 冒充真实联合验收。
- 不为实现功能打开任何生产开关、部署产品 broker、执行真实注册/CA 签发、开启员工采集/自动恢复/远控/MFA。真实本机写入、网络、特权及凭据操作须按原规则单独批准。G-05 冻结期间可维护必要编译兼容和 fail-closed 回归，但不新增安装专项。
- v0.2 Loop B（明确授权的活动/审计、检索、留存）与 v0.3 Loop C（披露、OS 授权的录制与受控回放）仍是未来产品阶段；PF-08 后重新核对需求与授权，不提前实现真实活动采集或录制。Windows、RustDesk、直播屏幕另行决策。

### 性能与工程优化纳入现有任务（2026-12-02 维护者批准）

保持 PF-01～08 原依赖顺序与单任务范围，不增加并行 PF 编号，不重开 G-05。技术选型见[技术规范](../development/technology.md)、[目标架构](../architecture/system-overview.md)，工程约束见[工程手册](../governance/engineering-playbook.md)，唯一指标和测量口径见[测试策略](../testing/strategy.md#performance)。

| 任务 | 随任务落实的优化重点（计划，未验收） |
| --- | --- |
| PF-01 | P0 收敛真实 Rust 注册/导入/激活/恢复执行入口、受限类型化 IPC、普通用户输入交付与重启状态；将 fixture 与产品运行分离；先验证当前 CI，再减少重复编译/格式错误和取消，不绕过权限 |
| PF-02～04 | 低资源后台 Agent、可取消有界调度、连接复用、资产变化检测、SQLite 批量事务/队列/背压；收集 CPU/RSS/PSS、心跳延迟、恢复与 gap 的可重复基线 |
| PF-05～06 | 现有 Spring/JPA/PG18 查询热点与授权索引、DTO/游标分页、虚拟线程对照（有证据才切换）、REST/WSS 与 Web 渲染/请求性能；复用 Orval 契约 |
| PF-07～08 | GPUI 冷启动/内存/真实交互、统一操作与诊断、CI reusable workflow/安全缓存、整链容量和性能回归，汇总各阶段指标与发布差距 |

工程优化不替代当前任务业务 DoD，也不因新增工具而加分；实际测量及验收归确切功能 SHA，未运行标 NOT RUN。90/100 为长期愿景，不是发行阈值。

**评分规则：** [V2.1 唯一评分权威](project-scorecard.md)，八维固定权重；同口径真实证据复评，不以文档、提交数、未测性能或策略变化加分。阶段目标85/100、性能6/10，旧 V1/V2.0 基线固定保留。

### 任务卡与有限检查点（2026-12-07 维护者批准）

沿用本表任务 ID、目标、依赖、退出与状态；仅为当前授权任务补充：基线 main/功能 SHA、现有实现与复用模块、允许修改的业务范围/非目标、必要安全不变量与负测、有限检查点、相关性能指标与基线、验收证据及下一动作。不要为每个检查点建文件或新任务 ID。常规实现和范围内修复自主集中完成；需要扩大范围、改变安全/架构/授权、真实受保护操作或无安全解法时才停下报告。继续会话从已提交检查点和未完成退出项接续，禁止重启已验工作。参考 [工程手册](../governance/engineering-playbook.md) 与 [DoD](definition-of-done.md)。

**PF-04 已执行的实施组织（原范围）：** A：Agent/SQLite 有界队列、持久化、背压、严格 ACK；B：现有 Server 与 Web/GPUI 相关入口的重复/迟到/冲突及真实 gap 展示；C：必要 L1/L2、断网/WAL/重启、负测、可比性能证据与正式限定结项。复用现有实现，不进入 PF-05，不启用默认自动恢复；具体修改文件按实际源码确定。

### 当前交接（覆盖更新，不累积日志）

**2026-12-08 PF-07 启动检查点（IN PROGRESS，候选不等于通过）：** 基线 `c5f55f10`，最终功能 `2023f0ef` 8/8、Batch A #48018731715 三 jobs SUCCESS；基线后两提交仅文档，基线 push 4/4 SUCCESS。不重验 PF-01～06。范围冻结为三入口首次连接→状态→设备管理→诊断、显式取消与安全恢复、诚实安装禁用；三项 PF-06 授权缺口保留。首个源码候选复用 GPUI 页导航，概览添加四个现有页面快捷入口，侧栏与快捷入口共享原有清理/取消逻辑；增加模型与只读边界回归断言。候选功能 [8192fb42](https://github.com/kunlong-luo/lanveriq/commit/8192fb42ea5e9bf005697d74069fec6f3de0c55f)：只读边界 #48032073062、离线 GUI 证据/发行拒绝 #48032072752 等已 SUCCESS；文档 #48032072834 job 147359351957、Next #48032072768 job 147359352090 同因 CURRENT_STATUS 超 8000 bytes FAIL，保留原失败，本次仅压缩状态页与同步账本/评分状态，不放宽门禁；最终 8192fb42 13/15 SUCCESS（仅上述两项文档失败）；原生 #48032072900 4/4、Batch A #48032072703 3/3、PF01 #48032072945 SUCCESS；修复 b88952b2 4/4（docs #48032361988、Next #48032362022、RD2 #48032362000、preview #48032361974）。原生 job147359351842：59 PASS/4 ignored、另5 PASS及两个独立1 PASS；七页键盘、主题、窄窗、合成配对/取消PASS，新增快捷入口自身的定向原生操作仍待验。完整 PF07 未完成，不加分。后续候选复用既有性能工具，加入配置页三次内存快照、VmHWM、RSS 分类、离线草稿交互像素代理；修正注册/前台心跳页描述，保留权限和独立批准。性能候选 f47dbba2 最终13/13，原生 #48052869506 4/4、Batch A #48052869635 3/3；配置 RSS中位221.86MB、PSS192311KiB、file133716KiB（最大类），详见性能策略，未达目标。Web e2f37a45 最终11/11，Next #48053926934 21测试文件 PASS，owner HTTPS #48053927012 native/archive jobs147434406717/147434407307 实际挂起请求取消→锁定/清空 PASS，Batch A #48053926985 3/3；统一会话文案和既有入口引导已合 main。新候选将概览快捷入口前移、同页重复导航不通知重渲染，原生键盘快捷入口与侧栏目标页标题匹配测试；复用性能工具增加固定分类 RSS/PSS（不输出路径/地址）。候选 [8c9a17f2](https://github.com/kunlong-luo/lanveriq/commit/8c9a17f28b28439d59668b21a88facdf874e022c) 最终14/14 push SUCCESS，docs #48196499078、Next #48196499096、只读 #48196499064、APT #48196499201、Polkit #48196499106 PASS；原生 #48196498958 4/4，candidate job147937584764 定向快捷入口标题 RGB delta=0.0 PASS，七页及取消/超时/迟到响应/Wayland PASS；V3 artifact16234822903，Release 配置 RSS221.96MB、图形库94.79MB（42.7%），详见性能策略。Batch A #48196499173 3/3，实际 Rust/Chromium job147937585930、PG18 job147937586893、第二 runner 恢复 job147945782248 SUCCESS；文档 bfa3cf7d 4/4 SUCCESS。实际内存未达100MB，无安全可控且证据支持的配置/依赖优化已识别；不将软件渲染归因当作实机 GPU 结果，不虚报收益。维护者随后批准方案B限定退出与一次性本机只读观察；观察结果仍 NOT_RUN，见下方批准记录。8192fb42 实际 Release RSS 中位213.52 MB、首像素478.878ms，未达内存目标；详见性能策略，非可比优化收益，评分仍77.5/100、性能4/10。无本机工作树/真实 Cargo 环境可核验，不执行宿主操作；远端只允许非强制快进，不改权限、数据、身份或 PKI。G-05 FROZEN、PF-08 TODO、默认自动恢复与生产/发行 OFF。

**PF-07 剩余退出核对（仍为原范围，不新增任务或放宽条件）：** 以本次功能 SHA 8c9a17f2 及后续必要修复的精确 SHA 为准。前两轮 13/13、11/11 与 Web 双模式取消 PASS 不重跑；原生及 Batch A 已全部 SUCCESS，不以文档 SHA 替代功能证据；dc3b6a60 文档 4/4 SUCCESS（docs #48199538248、Next #48199538079、RD2 #48199538270、preview #48199538336）。
 
| 剩余检查 | 最少必要证据 / 停止条件 | 当前 |
| --- | --- | --- |
| 原生快捷入口 | 现有真实 X11 keyboard/pixel 定向对照侧栏目标，保持七页导航、主题、窄窗与离页取消负测；源码静态确认同页选择不重置草稿，运行以 CI 为准 | PASS（实际首个快捷入口定向对照，其他入口模型/共享路径） |
| 资源优化 | V3 六类 RSS/PSS 定位可控热点，若产品源码或已有配置有明确安全优化，实施一次有依据的候选并进行必要可比测量；若主要开销来自固定上游/软件渲染且无安全可控收益，明确实际差距及阻塞，不循环加工具或假定物理 GPU 收益；不自行更改目标或退出条件 | V3 归因 PASS；目标未达，221.96MB >100MB，方案B批准保留差距 |
| 同源跨端 | 精确功能 SHA 的 Batch A 实际 Agent/TLS/PG18/Chromium 与原生 GPUI 必需正负例通过；现有已验 Web 取消、PF-01～06 事务证据复用，不为缺席的真实授权动作造新数据 | PASS（8c9a17f2 同源合成，非 L3） |
| 一次性获批所有人观察 | 仅既有三入口，按下列清单记录真正依赖人工的本机业务/视觉状态；不代填、不重复旧功能验收；不可用记 NOT_RUN 并停在对应阻塞 | 已批准，NOT_RUN（待真实报告） |
| 复评与结项 | 按 V2.1 实际证据复评，列出未达性能目标及独立 Gate；方案B仅保留性能缺口，必要本机观察与安全收尾仍须通过；未通过则明确 BLOCKED，不自动 DONE、不进入 PF-08 | PENDING |

本机观察仅在必要 CI 结束且获独立批准后发起一次：沿 [既有三入口执行卡](../operations/mvp13-local-owner-web.md) 复用 IDEA Local Web、Web `pnpm dev`（既有 profile，不重复 setup）及 GPUI Cargo Run；若需要精确 SHA 先核对工作树与版本，不自动覆盖本机修改。只观察 (1) 概览快捷入口可见、键盘/鼠标进入连接配置、设备注册、代理服务和安全诊断；离线草稿校验、返回后无过期授权状态；(2) 既有获批管理员会话中设备清单/详情的注册、连接、队列状态语义，已启用的监控/管理仅观察，未启用明确不可用；(3) 安装禁用、页面取消/返回与安全登出后无旧授权数据、无自动重连；(4) 停止本次 Web/桌面与专用 IDEA，关闭开发入口按既有执行卡恢复；不得停止共享服务、签发 CA、重注册、修改权限、迁移数据库或执行管理写入。若无安全的现有会话/入口，不新造身份、信任或权限。回传一次脱敏结果：功能 SHA、四项 PASS/FAIL/NOT_RUN 与一个具体阻塞（如有），不回传密码、token、设备 ID、密钥、路径或截图内敏感信息；所有人报告不是独立 L3。**2026-12-08 维护者明确批准方案 B：** 批准上述一次性本机只读联合观察及限定产品功能结项，保留 RSS、物理 GPU、真实冷启动与交互就绪性能缺口，不降低100MB/85/6目标，不改变 V2.1 权重或独立安全验收。必要 CI 前置全部通过，观察尚 NOT_RUN；仅复用既有安全可用的本机三入口与会话，允许原有安全登出及本次专用入口按执行卡收尾，不新增信任、权限、注册、CA签发、迁移、管理写入或自动恢复。若既有入口不可用，记录具体阻塞，不自动 setup/recover、改配置或覆盖本机改动。远端实施会话无实际本机访问，必须由维护者报告观察结果，不能把批准或合成 CI 当作本机 PASS。四项必要观察及安全收尾通过后统一复评并限定 DONE，停止 PF-07，不提前 PF-08。G-05 FROZEN，生产及正式发行 OFF，PF-06 三项授权缺口原样保留。

**PF-07 本机入口配置修正（2026-12-08 所有人报告）：** IDEA 仍使用已退休 test,agent-upstream-mtls-acceptance，被 LocalTestProfileConfiguration 在数据库初始化前正确拒绝，未完成观察。维护者要求将 IDEA 环境变量集中迁移至配置文件，按 [Server README](../../apps/server/README.md#本机配置文件驱动维护者要求-2026-12-08) 使用 dev/显式 dev,mtls，a3754aaf 的真实 ConfigData 加载/守卫回归及文档全部5/5 SUCCESS（Server #48201813755、docs #48201813783、Next #48201813832、RD2 #48201813753、preview #48201813777）。584596b6 后续5/5 SUCCESS（Server #48207516351、docs #48207516467、Next #48207516436、RD2 #48207516652、preview #48207516357）。维护者最终明确只编辑现有 apps/server/src/main/resources/application-dev.yml，不创建 XDG 或工作目录覆盖文件。现将 dev 的 TLS 材料及默认OFF的只读 Console 参数集中在同文件 mtls 条件文档；application-mtls 保留固定安全约束，非 dev 的 test,mtls/独立CI 仍用原兼容占位符；IDEA 只选 dev 或 dev,mtls，无额外路径参数、环境变量。资源被跟踪及打包，禁止提交本机秘密或启用开关，禁止把真实长期秘密写进打包资源；仅经批准可丢弃开发值。旧忽略规则保留防泄露，不再推荐额外配置，不自动删除本机文件。不改 guard/授权、不新增文件/目录/依赖；新增基于现有打包资源合成副本的直接编辑 ConfigData 回归，fd88cfd9 8/8 SUCCESS（Server #48208092811、docs #48208092441、Next #48208092220、RD2 #48208092837、preview #48208092399、PF01 TLS #48208092396、browser #48208092497、Batch A #48208092817）。所有人下一次启动日志显示无 active profile、8080 HTTP、SCRAM 无密码（SQLSTATE08004），启动失败。按维护者明确要求统一 application.yml 默认 active=dev；仅本机必要时改 dev,mtls，IDEA 所有项目专用参数留空。dev 密码空值在原 guard 提前拒绝；不继承公开 test fixture，不猜实际密码。显式隔离测试/工具继续 default 基线、现有 test/mtls 覆盖兼容，prod/退休组合仍拒绝；新增无启动参数真实 ConfigData 测试。Flyway 默认目标、DB/PKI/Redis、业务权限与安全门禁不变；默认 dev 修正 092cb240 最终13/13 SUCCESS（Server #48211211363、PG18 #48211211439、compile #48211211465、owner HTTPS #48211211482、PF01 TLS #48211211288、browser #48211211300、Batch A #48211211420 等）。维护者要求清理五份 YAML 重复属性；保留原唯一公共密码默认、dev 本机注释覆盖、test 取消 Hikari 同源重复、prod SQL init 继承公共 never、TLS 材料统一 mtls，Console/directory 公共默认仅一处，dev 只提供明确可选本机覆盖；保留固定监听/端口、test fixture、prod 拒绝等有意覆盖。现有 ConfigData 测试按实际资源修改，并增加属性交集白名单；无新文件、依赖、权限、数据或秘密改动。最终配置候选 [26f8dcaf](https://github.com/kunlong-luo/lanveriq/commit/26f8dcaf33e983b1cd5f78d8f94a3be93249ca40) 8/8 SUCCESS：Server #48212891278 job147993330629 BUILD SUCCESSFUL，docs #48212891244、Next #48212891370、RD2 #48212891226、preview #48212891235、PF01 TLS #48212891240、browser #48212891322、Batch A #48212891482 3/3（jobs147994690677/147994691145/148002179507）。日志确认实际 Tomcat mTLS/PG18 Flyway 启动、Rust SQLite 精确 ACK、授权 Chromium DOM、WSS 撤权/清理及第二 disposable runner PG18.7 恢复全库存/Flyway 一致。2026-12-10 核实配置治理阶段完成，停止无依据的 YAML 重构；最终只使用现有 resources 五文件，dev 只覆盖差异，TLS 材料唯一在 mtls，保留 CI 兼容变量。合成隔离 PASS 不证明维护者本机密码、证书或有效配置；此前本机 SCRAM 08004 是旧版本失败，尚无新版本启动报告。仅待本机一次性观察及最终复评，当前 NOT_RUN；77.5/100、性能4/10 不变，PF07 IN PROGRESS，不提前 PF08。

**2026-12-10 维护者批准全项目配置一致性维护（非新增产品功能）：** 前置 43d869df 文档/Server/Next/RD2/preview 5/5 SUCCESS。只复用现有文件和 CI：Web generated-only tsconfig 继承公共策略并保留严格隔离差异，解析测试验证实际根与有效选项，契约 CI 覆盖主 tsconfig/.node-version 漂移并核对实际工具版本；Agent 示例 TOML 复用真实解析与默认桌面 fixture，Desktop 工具链变更触发现有 Agent 一致性检查。独立 Cargo locks、broker review 目标、Agent/GPUI 版本化配置契约、固定安全 host/port、Web owner/preview 隔离及兼容命令保持，不引入共享运行配置或新目录。Server 五文件不再重构。f48c617b 首轮 Web fast #48438454328 / native dev #48438454472 FAIL：新增测试错误地从 typecheckFixture 取未返回的 write（TypeError），修正为已有 fixture 写入合成 generated root，不删除或放宽任何断言；f48c617b 最终12/14 SUCCESS，除已记录的两项 Web fixture 失败，契约 #48438454318/job148783430102 实际 Springdoc→Orval 双层类型验收、Agent #48438454325/job148783430016、Windows #48438454366、custody #48438454310、GPUI readonly #48438454320、APT #48438454358、Polkit #48438454436、Chromium #48438454416、Pages #48438454395、docs #48438454340、RD2 #48438454353、preview #48438454500 均成功。修正 [41da052f](https://github.com/kunlong-luo/lanveriq/commit/41da052f93c2486fca4026ea567bd788b7a1fdd5) 最终7/7 SUCCESS（Next fast #48438618116/job148784013153、native dev #48438618101/job148784011995、Chromium #48438618144、Pages #48438618070、docs #48438618230、RD2 #48438618184、preview #48438618188）。两处实际日志均通过 generated contract inherits shared compiler policy without mixing source roots；Next 21/21 Vitest 文件通过；native dev 实际证明断开预览、精确 route proof、源码热更新、撤销/不安全 launch 拒绝。Agent/桌面源码及锁不因 Web 测试修正变化，复用对应同范围证据。2026-12-10 四端配置治理验收完成，冻结现有配置文件结构，不增加配置层、运行时重构或重复验收。仍需原一次性本机观察及最终复评，当前 NOT_RUN；77.5/100、性能4/10 不变，PF-07 IN PROGRESS，PF-08 TODO，G-05 FROZEN，生产/发行 OFF。

**2026-12-10 维护者批准只读源码质量审计（不扩大 PF-07）：** 基线 [36eff752](https://github.com/kunlong-luo/lanveriq/commit/36eff7528eb6f414954365417e9d81ff4055d0d1) 文档4/4 SUCCESS（docs #48440186970、Next #48440187010、RD2 #48440187028、preview #48440186942）。按 Git 树源码文件规模筛选并读取8个候选文件（非全仓逐行审计，行数含测试及空行）；以下均是待实施/测量候选，不作为已交付或性能分：
- Agent config.rs:40–55：路径 metadata 后 read_to_string，实际读期间未限制增长；候选使用已有 std::io 有界读取64KiB+1，保持文件/绝对路径/UTF8/schema/未知字段/5–300s拒绝，针对超限、精确边界和非法输入单测；不新增 schema 或配置文件。transport.rs:1292–1335：serde_json::to_vec 后借用再 body.to_vec，候选只对已有 owned 请求体转移所有权，保留库存原始字节、大小限制、TLS、ACK/CAS，先核对全部调用/实测分配；不以少一次复制宣称整链提速。store.rs 2143行，库存校验1825–1923的复制/规范化/摘要是完整性证据，不能删；后续仅在原事务与测试边界内评估职责提取。
- Desktop main.rs 1282行，Render:402起承载多个页面及 async listener；候选在已有模块内提取独立页面渲染/事件逻辑，保留 navigate_to、generation、取消/授权清理、七页及 ID。已测 V3 221.96MB（图形库42.7%），不把拆函数或改变依赖当作内存收益；方案B保留真实冷启动/物理GPU/交互就绪缺口，不重复无决策价值的实验。
- Web staged-console-route-boundary.tsx 689行，79–208会话数据/epoch/AbortController/清空/读后身份复核集中；候选只提取无副作用状态转换或既有取消清理复用，保证过期/迟到响应不恢复数据、真实 session复核及 owner/preview 隔离；不得通过省略授权请求、缓存授权或并行改变一致性提高速度。
- Server EnrollmentSelectionService.java 757行（含原子审批/关停等安全事务）、AdminManagementService.java 369行（分页与锁/审计）、JpaDeviceDirectoryRepository.java 308行（193–269原生 scoped cursor/单详情、68–109同 MVCC 授权及有界子项）；已观察到 EXISTS/参数化/分页上限/实时授权检查，不据此声称 N+1 或索引不足。若后续 PF08 有真实热点，用既有 PG18 查询预算、EXPLAIN/代表数据核验；事务职责提取须保持六动作审批及锁序、原子审计与拒绝，不重开 PF01–06。
本轮只读审计已记录，不变更产品源码、配置、锁、数据库、权限或评分；无本机性能测量。原计划一般优化在 PF-07 后进行；2026-12-10 维护者随后明确要求先继续优化，批准优先处理已定位的低风险资源边界缺陷，不改变 PF-07 本机观察、任务编号、授权或退出条件。审计提交 332f2b21 最终4/4 SUCCESS（docs #48440728335、Next #48440728427、RD2 #48440728080、preview #48440728170）。本次仅 Agent config.rs：保留 path metadata 检查并检查打开文件句柄，Read::take(64KiB+1) 实际有界读取，超限拒绝且不解析截断前缀，UTF8错误保持 Read/InvalidData；原绝对路径、普通文件、schema/未知字段/5–300s 均保持。新增无限源、精确上限、合法前缀超限、实际超限文件、目录、非法UTF8回归，复用原 L1；无新增依赖/配置、锁、数据库、信任、权限，不宣称完整路径竞态防护或实测 CPU/RSS 收益。392ac19b 最终10/10 SUCCESS（Agent #48441502966 job148794117679 核心121/121，bounded_read_refuses_unbounded_input_and_accepts_exact_limit 与 load_rejects_oversized_files_directories_and_invalid_utf8 均实际 PASS；Windows #48441502905、custody #48441502770、GPUI readonly #48441502827、APT #48441502845、Polkit #48441502850、Next #48441502885、docs #48441502830、RD2 #48441502854、preview #48441502886）。按维护者继续优化请求，本次 transport.rs 仅改变已有私有 POST helper 的 buffer 所有权：serde_json::to_vec 结果直接传给 bounded_json_body→reqwest::Body::from(Vec)，去除第二次应用层 Vec 分配/复制，activation/heartbeat/event batch 路径受益；inventory 仍保留 original PendingInventory 供原 ACK classifier 与 CAS，调用端一次显式原样复制，不改变存储/digest/重新序列化/重试。512KiB 请求、4KiB 响应、TLS及原严格 ACK/CAS 不变。现有 activation tests 加入真实 reqwest::Body 的精确字节、UTF8原始库存片段、边界和空/超限拒绝测试（不联网）。减少一次显式 O(n) copy 是源码事实，未实测分配器、CPU/RSS或吞吐，不宣称全链零复制；复用受影响原 L1/L2，候选待 CI。2026-12-10 继续维护：d92a8784 前置 CI 核实5/11 SUCCESS，Agent #48446111500、PF01 TLS #48446111515、browser #48446111736、Batch A #48446111450、APT #48446111646、Polkit #48446111442 仍在途；不标记传输最终通过。按继续优化授权，仅在 Desktop 现有 main.rs 提取5个私有展示方法（appearance/idle preview/graphics preflight/diagnostics/locked actions），保留单 Desktop entity、原 sibling 顺序、元素 ID/文案/处理器及所有 state/权限/async 生命周期，注册、心跳、导航、清理原块不动；无新增 wrapper、文件、依赖或配置。静态比较 Render impl 862→792 行（含空行），并核对 Button/section_title/SelectableText、notify/spawn/background_spawn、导航与禁用调用计数不变；非全仓复杂度或性能实测，原生七页/主题/键盘/配置/诊断、只读边界及受影响联合CI仍须执行。当前候选待验；2026-12-10 再核实 d92a8784 7/11 SUCCESS（Agent #48446111500、browser #48446111736 新通过）、APT #48446111646 CANCELLED（须核对后续同源证据），PF01 TLS、Batch A、Polkit 三项在途；980c5d37 9/13 SUCCESS（docs/RD2/Next/preview/GPUI readonly/GUI denial/owner helper/icon/intent），native #48446585968、APT #48446585797、Polkit #48446586141、Batch A #48446585798 未完成，不宣称最终验收。继续 Web 现有 staged-console-route-boundary：每挂载独立 createRouteOperationScope 统一 begin/invalidate/owns/current/snapshot/isCurrentEpoch；替换双 refs 与重复失效块、统一监控/管理的 lockCurrentOperation，失效先撤除 active 再 abort，过期 controller 或 epoch 不得提交、清除新会话或触发刷新。保留所有 auth/session/reader/网络/登出调用位置与数量、读后身份复核、query.clear、原状态语义、10s 请求超时与默认无恢复。原测试加替换顺序/迟到结果/独立实例断言；无新文件/依赖/权限，不声明 CPU/RSS 改善；候选待实际 Web、owner HTTPS、真实合成负测。2026-12-10 继续：d92a8784 最终10/11 SUCCESS（PF01 TLS #48446111515、Polkit #48446111442、Batch A #48446111450 新通过），APT #48446111646 CANCELLED 保留，980c5d37 同 Agent 代码/锁的 APT #48446585797 SUCCESS；GPUI 980c5d37 11/13 SUCCESS（APT/Polkit新通过），native #48446585968 与 Batch A #48446585798 在途。Web dd85d83b 最终10/10 SUCCESS：Next #48446991069 job148813126258 21/21 Vitest 文件、route boundary 27项；owner HTTPS #48446991088 native job148813126529/archive job148813126890 SUCCESS；native dev #48446991072、owner build #48446991121、browser TLS #48446991067、Chromium #48446991164、Pages #48446991215、docs #48446991037、RD2 #48446991108、preview #48446991161 PASS。继续 SQLite 低风险维护：store.rs 的 stage_inventory_snapshot 与 load_verified_pending 共用 read_inventory_rows，在原 caller transaction 内用 SELECT 1 锚点及两 LEFT JOIN 读取两个 PK singleton；2条 SQL→1条（不是减少 DB 行数或实测延迟），绝不隐藏 orphan pending。保留四态、设备绑定、128KiB/SHA-256/规范化/semantic digest、原事务、严格 ACK/CAS 及原始字节；已解码 String 校验后 move，不再 to_owned。现有 store_inventory_tests 新增四态/字节/跨设备/孤儿 ACK 负测，原篡改、重启、回滚与最新修订证据不放宽；无迁移、索引、依赖、配置或权限变化，不宣称测得吞吐/RSS收益。c760f719 首轮实际核实6/10 SUCCESS、3 FAIL、Batch A #48448770994 在途。Agent #48448770900/job148819272232、Windows #48448770932/job148819272707、Polkit #48448770982/job148819272632 均因新增 store_inventory_tests.rs 三处 rustfmt 差异失败（Agent 核心 unit/Clippy NOT_RUN），不据此判断 SQL 功能通过或失败。此次严格按实际日志仅修复两处 assert_eq! 换行与一处链式 await 格式，保留全部断言及 store.rs 不变；修正候选待验，Server 源码优化暂不叠加。GPUI 980c5d37 最终13/13 SUCCESS（native #48446585968、Batch A #48446585798 新通过）；实际原生结果以该 SHA CI 为准，不宣称实测性能改善。2026-12-10 再核实 SQLite 修正 7f0beb50 4/9 SUCCESS，#48452647709/job148832517769 核心 L1 format/unit/examples/Clippy 步骤 SUCCESS，完整 Agent/Windows/APT/Polkit/Batch A 仍在途。基于明确的核心回归通过继续独立 Server 定向维护（不取消在途验收）：AdminManagementService.changeRole 原 SELECT id ... ORDER BY id FOR UPDATE 同时投影 disabled_at IS NULL，保持锁定目标的当前状态，省略授予专用第二条 enabled 查询；授予/幂等预算源码预期10→9、8→7，原 actor/target锁序、scope、组锁、Owner epoch/lineage/成员复核、禁用拒绝、撤销限制及原子审计不变。既有 PostgreSqlAdminAuditAtomicityIT 增加实际目标锁等待期间禁用负测（复用原 Owner 锁等待协调）和 9/7 语句预算、禁用幂等拒绝与撤销回归；JUnit gate 15→17 并要求两个新增确切用例，测试 gate 缺失拒绝。保留现有 PG18 历史 query/index 证据，不做索引迁移、不新增配置/文件、不拓展 PF06 权限；候选实际 PG18/L1/L2 待验，未测时延或吞吐，不重开已完成 PF。77.5/100、性能4/10 不变，PF-08 TODO、G-05 FROZEN、生产/发行 OFF。

**2026-12-08 PF-06 正式限定开发 DONE（维护者明确批准方案 B）：** 基线96731723；PF-05 前置及CI已核实。保留[固定完整开发、失败、修复、测试及授权决策记录](https://github.com/kunlong-luo/lanveriq/blob/82dbf41f2bf7630c8b3c9f05dbb88a263a22cd23/docs/planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)，历史候选/PENDING非当前事实。本次批准仅调整退出范围，不授新权限。
- A/B PASS：复用AdminScope、DeviceRevocationService、Session/Audit、Directory、Monitoring与Web设计系统；现有普通设备撤销、组查询/改名、现有成员受限it_operator/security_auditor角色授撤及显式退组、同组会话撤销、只读诊断、显式组内事务审计和Web管理中心。端点及UI默认OFF，精确范围/确认头、HTTPS/Origin/CSRF、稳定用户→组锁与实时epoch/scope复查、事务审计/回滚、失败不自动重试、清除失效数据；独立PF01谱系/审计与PF05机制保留。退组不删除账号、其他组权限或全局epoch；原只读入口及公开预览不变。
- C 实际产品验收：[b9dd1583](https://github.com/kunlong-luo/lanveriq/commit/b9dd158302292305670478c62f2bfc1ce9ae121b) 15/15 SUCCESS；[Owner HTTPS #48017360172](https://github.com/kunlong-luo/lanveriq/actions/runs/48017360172) archive147309574945/native147309575308 双PASS，真实Chromium/Next/Caddy/Spring/PG18管理事务及PF-06 MEMBER OFFBOARDING PASS；PG18 #48017360192 job147309575017 至少160项；[契约 #48017360096](https://github.com/kunlong-luo/lanveriq/actions/runs/48017360096) job147309574326 Springdoc/Python/Orval 11 GET/9 POST生成及类型检查PASS。e2e29c1c、beb9eba6各10/10（Batch A各3/3）；权限与Orval历史FAIL→修复留存于固定前版。
- 最终功能 [2023f0ef](https://github.com/kunlong-luo/lanveriq/commit/2023f0ef82cdaea3613a8c96a7e5934202805887) 8/8 SUCCESS：Server #48018731662、compile #48018731666、Next #48018731758、docs #48018731660、RD2 #48018731607、preview #48018731794、[PG18 #48018731680](https://github.com/kunlong-luo/lanveriq/actions/runs/48018731680) job147314174512 12类至少161项零失败/跳过；[Batch A #48018731715](https://github.com/kunlong-luo/lanveriq/actions/runs/48018731715) 三 jobs147318033048/147318033528/147326419641 全SUCCESS（真实Rust双mTLS/Chromium、PG18事务、第二可销毁runner恢复，同GitHub管理域）。最终功能无在途/失败；[固定前次文档82dbf41f](https://github.com/kunlong-luo/lanveriq/commit/82dbf41f2bf7630c8b3c9f05dbb88a263a22cd23) docs #48022295476、preview #48022295228、RD2 #48022295307、Next #48022295153 4/4 SUCCESS。本次纯文档结项，文档CI独立核实，不重复功能验收。
- 性能：两次真实HTTP 540计时+90预热零错，审计一轮P95 223.5ms/P99 423.3ms超目标，原因未定。两份PG18 JUnit artifacts 16149331742/16149592935 各15/15，1/1/6 SQL预算、720计时+120预热，候选索引首屏过滤10000→0、结果一致与DDL回滚PASS，首屏延迟收益不稳定；未批准索引迁移。完整数据见[性能策略](../testing/strategy.md#performance)。代表性并发/持续负载、写入成本、CPU/RSS、渲染、独立L3未证明。V2.1 76.5→77.5（管理/诊断2→3已计分），本次77.5→77.5、性能4/10，不重复加分，目标85/6未达。
- **三项未实现授权缺口（非本次退出项，不宣称完整生命周期）：** (1) 新建设备组及初始Owner绑定须明确新组创建权限、独立批准或受限原子绑定/审计；(2) 新成员加入须明确账号指定、独立批准/目标确认、无全局账号枚举、不复活旧data grant；(3) 跨组设备迁移须定义双组授权、历史数据归属、身份/证书/ACK及WSS撤权，禁止直接UPDATE group_id绕过。保持无此三类API/UI，不自行安排实施；另行取得明确开发与实际操作批准。方案B不是新增授权批准。
- **D 交接及停止：** PF-01～06 限定 DONE（6/8），PF-07/08 TODO。当前唯一写入会话结项后停止，无本会话未提交源码候选、无本机操作请求；PF-07仅经另行维护者授权，由后续唯一写入会话按最新main/AGENTS/CURRENT_STATUS/账本接续，复用IDEA/Web/GPUI，不重复已验任务。G-05 FROZEN、A-03 BLOCKED，G-01～10 OPEN，默认自动恢复及生产/发行OFF；本机唯一PG18 V35、Redis、设备身份/PKI未修改，实际权限/注册/证书/受保护写入及迁移仍独立审批。

**2026-12-07 PF-03 正式限定开发结项（前置证据）：** [固定上一版完整交接与历史失败](https://github.com/kunlong-luo/lanveriq/blob/d69fe309b5a03715e4836f56cccf84ca0f91fc01/docs/planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)。最终功能 [f0f959be](https://github.com/kunlong-luo/lanveriq/commit/f0f959be8f91d96114b40b12d18048fa20fdf25d) 13/13 push SUCCESS：docs #47743209912、RD-2 #47743209934、preview #47743209960、Pages #47743209952、owner generated #47743210064、Next #47743209845、PG18 compile #47743209819、native smoke #47743209881、Server #47743209901、Chromium preview #47743210003、PG18 #47743209992、[owner HTTPS #47743209886](https://github.com/kunlong-luo/lanveriq/actions/runs/47743209886) native/archive jobs 146378989728/146378989479、[Batch A #47743209889](https://github.com/kunlong-luo/lanveriq/actions/runs/47743209889) 三 jobs 146378990184/146378989861/146384093438 全 SUCCESS。实际日志：固定合成资产重排保持同修订，原宿主 OS/CPU/RAM 白名单采样，固定合成卷/NIC/地址真实 Rust→SQLite→双 mTLS→Spring/PG18→Chromium，精确子行/来源/观察及接收时间、未知/不支持/拒绝态、同修订授权概要与撤权/临时 grant 清理；重复/迟到/冲突/过期/吊销/跨组拒绝、精确 ACK 不误清未来修订，原 SQLite 保留；WAL 恢复及第二 runner 全库存行/Flyway 一致、无宿主端口，同 GitHub 管理域非独立 DR。独立受限 GET 原始 IP/MAC 默认不在健康 JSON，精确显式头、实时组/角色/数据类别、成功审计提交、抑制审计拒绝、浏览器同修订绑定/隐藏/撤权重读、会话及离线清理均按已验范围 PASS；5e7cd795 生成契约 #47639821839 SUCCESS，Web JSX 修复后通过。两份实际 JUnit artifacts 16027121301/16027205768 各12/12 directory tests，1620样本、100/1000/10000 台、单条 SQL/精确审计预算，详见[性能规范](../testing/strategy.md#performance)；非完整 HTTP/CPU/RSS/容量，性能不加分。上一版文档 d69fe309 四项 CI SUCCESS（#47743946421/#47743946248/#47743946180/#47743946258），不代替功能验收。既定 PF-03 开发退出全部满足，限定 DONE，PF 3/8；V2.1 73→74（心跳/资产4→5，完整限定合成资产及真实受限详情/来源/修订/权限闭环；其余不变，性能3/10）。真实宿主磁盘/NIC/员工采集、实际新 grant/独立 PKI/物理 L3、生产性能及独立 DR NOT RUN，沿原 G-01～10 约束；本机唯一 PG18 V35/Redis/身份/PKI 未操作，无新目录/依赖/迁移或生产授权。停止 PF-03，不重开 PF-01/02。下一轮仅在维护者授权后启动 PF-04：复用 durable outbox、严格 ACK、已有断网/WAL 证据，完成有界队列、背压、重复/迟到/冲突和明确数据缺口展示，不提前 PF-05、不打开默认自动恢复。G-05 FROZEN，生产及正式发行 OFF。

**完整历史：** [精简前 ACTIVE PLAN（含 PF-01～04、所有历史失败、旧候选、所有人授权与 NOT RUN）](https://github.com/kunlong-luo/lanveriq/blob/1c8c654ac9ac34b0d055e2eeb2ca5f89be690afd/docs/planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)；[历史索引](../governance/archive/README.md)。以下旧小节仅为保留导航，不构成重新授权。

#### PF-01 剩余验收退出决策（2026-12-04，预案，非新授权）

历史证据与旧方案（非当前执行指令）见[精简前固定原文](https://github.com/kunlong-luo/lanveriq/blob/1c8c654ac9ac34b0d055e2eeb2ca5f89be690afd/docs/planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)；现行任务和安全边界以本账本及 release-gap register 为准。

#### 2026-12-04 复验触发退出预案（实际证据与准备交接）

历史证据与旧方案（非当前执行指令）见[精简前固定原文](https://github.com/kunlong-luo/lanveriq/blob/1c8c654ac9ac34b0d055e2eeb2ca5f89be690afd/docs/planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)；现行任务和安全边界以本账本及 release-gap register 为准。

#### 本机普通 GPUI 观察入口（2026-12-03，已观察；后续隔离验收未执行）

历史证据与旧方案（非当前执行指令）见[精简前固定原文](https://github.com/kunlong-luo/lanveriq/blob/1c8c654ac9ac34b0d055e2eeb2ca5f89be690afd/docs/planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)；现行任务和安全边界以本账本及 release-gap register 为准。

### 正式发行工作（暂缓，不豁免）

G-05 恢复须重新获得独立图形 VM 范围与信任交接、真实产品逐次 Polkit 授权、完整锁内事务和生命周期验收；正式发行还需独立 signer/见证/可信时间/撤销/高水位、COSMIC L3 与 G-01～10 全部适用 Gate 的独立批准。G-02/G-08 外部 WORM/物理 DR 等真实验收不因调整优先级而取消。不得用产品功能 DONE 替代任一发行门禁。旧优先级及完整证据见 [冻结前固定路线](https://github.com/kunlong-luo/lanveriq/blob/9cfc139c31a773ff600238cf6de76ef17ed484f6/docs/planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)。

## 开发/文档治理

- 每阶段先核对同一功能 SHA、准确 GitHub Actions job 状态与原生负测，再更新 [专项验收报告](../development/)、[当前状态](../CURRENT_STATUS.md) 和 [Gate 清单](release-gap-register.md)；历史失败不能改写为从未失败。
- 旧 [2026-11-24 路线图长版](https://github.com/kunlong-luo/lanveriq/blob/80a743739b32333881b926c0f63e953299ad1ba7/docs/planning/linux-v01-reuse-first-delivery-path-2026-11-24.md) 的 L2B-1～26 行动细节通过 Git 历史与每项专题继续可追溯；本文删除重复段落不是删除功能或验收证据。
- 真实上线需满足 [L1/L2/L3 验收矩阵](../testing/linux-desktop-installer-acceptance.md)；禁止将 L1 设计、L2 受控运行或自评分替代 L3/法务/独立发行批准。

**v0.1 NOT RELEASE READY。真实联网、采集、远控、自动恢复、CA 签发 OFF。**

### 2026-12-06 维护者批准：PF-01 产品开发结项与独立安全验收分离（最新现行退出）

PF-01 限定开发 DONE：6d964ffa 6/6、7ad6fa3e [#47611656722 SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/47611656722)，先前失败保留。完整批准退出、实际原生合成与 PG18 六动作证据、原失败及限制见[固定原文](https://github.com/kunlong-luo/lanveriq/blob/1c8c654ac9ac34b0d055e2eeb2ca5f89be690afd/docs/planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)。

独立安全验收：真实独立保管/发布撤回、OS账号及权限/持久owner/ACL/未来身份、HBA/DB 最小权限、测试 PKI/transport-v2/受保护 edge、真实独立普通四端全流程与逐动作批准、关闭/恢复及原环境保护仍 NOT RUN；保留登记至既有 [release-gap register](release-gap-register.md) 的 G-03/04/06/08/09，在产品阶段后集中实际验证，未通过不得开放真实独立信任使用或生产/发行。保留前次授权的边界，不重跑 N2 或 V35，不要求主机操作作为开发结项前置；不撤销任何运行时安全门禁、不授权真实注册或宿主写入。

PF-02 完整结项证据和 PF-03 前置历史见[固定原文](https://github.com/kunlong-luo/lanveriq/blob/1c8c654ac9ac34b0d055e2eeb2ca5f89be690afd/docs/planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)及任务行。PF-01～06 限定 DONE、PF-07 IN PROGRESS、PF-08 TODO；G-05 FROZEN、生产及正式发行 OFF。
