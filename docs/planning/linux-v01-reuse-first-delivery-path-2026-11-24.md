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
| PF-06 | 管理员日常设备管理、组/权限、撤销、诊断与审计 | PF-01/05 | 复用 AdminScope、DeviceRevocationService、session/audit；核对现有 UI/API 缺口，隔离有权操作、越权/CSRF/Origin/撤销后接入拒绝及事务审计；不赋生产 MFA/管理员权限 | BLOCKED（既有管理L2/契约及查询实验PASS；新增授权/退出范围待批准） |
| PF-07 | 本机统一操作与故障可见性 | PF-01～06 | 复用 IDEA/Web/GPUI 三入口，提供首次连接→状态→管理→诊断的完整引导；取消/失败可恢复且不覆盖数据；同源合成链与必要的一次性获批本机观察，安装器禁用状态诚实展示 | TODO |
| PF-08 | v0.1 Loop A 联合开发验收与差距复核 | PF-01～07 | 隔离真实 Rust/SQLite→Caddy mTLS→Spring/PG18→Chromium 联合流程、负测、清理及逐项 FR 证据；更新评分和 G-01～10 差距；没有独立许可不转正式发行 | TODO |

### 2026-12-05 维护者批准：集中产品交付与范围冻结（现行执行规则）

本节落实 [AGENTS.md 的产品优先执行规则](../../AGENTS.md#product-first-delivery-and-scope-freeze-2026-12-05-maintainer-approved)，不新增路线、任务编号、文档类别或审批机制，不改变上述三阶段及实际安全使用/发行退出要求；开发退出按最新分层决策执行。对 PF-01～08 按同一规则执行，以完整可运行的业务而非局部验证数量作为交付进度。

历史 PF-01 四检查点原表见固定原文；后续按各自产品任务的退出条件定义有限检查点，不复制 PF-01 的特定流程。

**范围冻结与问题处置：** 缺少本任务规定行为、必需安全约束失败、原数据/身份可能受损，属于必须修复的阻塞；无关性能优化、可选 UI 美化、工具扩展、架构替换及发行专项归现有后续 PF/Gate，不能自动纳入本任务。必要原型必须有明确待解决问题和退出判据，通过后下一源码动作应整合或退役原型，而非继续扩展局部测试链。涉及重大范围、权限、信任、架构或退出条件变更，先取得维护者明确批准。不能安全解决时记录具体 BLOCKED 与需要的决策，不无限循环、不降级安全或验收标准。

**执行与证据纪律：** 一个检查点以实际产品模块的成组可审查提交和必要安全负测为目标，而不是每个小发现都重新规划、重新验收。测试复用以代码/依赖/配置/信任/范围未变为前提，任何相关变化都补测，必需失败必须修复；昂贵联合验收集中于里程碑，不禁用既有必需自动测试。每个有意义的功能交付及结项更新现有权威文档，事实变化及时同步；当前交接覆盖更新、用固定 SHA/CI 链接追溯历史，保留所有失败、审批与未运行项。不新增重复日志文档、任务账本、工具工程或路径；文档提交和原型通过不增加工程评分。

**安全硬边界不变：** PF-01～05 限定开发 DONE，PF-06 BLOCKED（新增授权待决策），G-05 FROZEN，生产/正式发行 OFF。保护本机唯一已迁移 V35 PostgreSQL、既有 Redis、设备身份及 PKI；不得重复迁移，任何新增迁移执行、实际权限授予、真实 CA 签发、设备注册、信任变更及写入验收仍须原独立批准。不得要求通过降低安全约束换取阶段 DONE。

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

**2026-12-07 PF-06 已获维护者开发授权，IN PROGRESS（远端候选验收）：** 基线 [96731723](https://github.com/kunlong-luo/lanveriq/commit/967317232ca250c2a629c4748ff7f3b3dc6a829c)，PF-05 限定 DONE；[固定完整前版交接及失败记录](https://github.com/kunlong-luo/lanveriq/blob/967317232ca250c2a629c4748ff7f3b3dc6a829c/docs/planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)。已直接核实功能 c495b69f 的5/5 push CI及 [Batch A #47976163007](https://github.com/kunlong-luo/lanveriq/actions/runs/47976163007) 三 jobs SUCCESS；沿用已验证范围，不重跑 PF-01～05。

- 源码基线与复用：AdminScopeService/JpaAdminScopeRepository 实时角色及组授权；DeviceDirectory 现有授权查询、受限网络审计与 UUID 分页；DeviceRevocationService/JpaDeviceRevocationRepository 已有设备锁、锁后授权、终态幂等及事务审计，但无 HTTP 入口且显式排除 development_pair_approval_id 非空设备；不得绕过 PF-01 可信关闭边界。AdminSessionRevocationService/JpaAdminSessionRevocationRepository 已有稳定 UUID 用户锁、实时同组授权、全局 session_version 与原子审计，无 HTTP 入口；同组授权不自动等于跨组全会话管理权，开放前需验证影响范围并对不明确授权默认拒绝。现有 Settings 为静态工程状态，非真实管理工作区。
- 有限检查点 A：整合现有 Server 管理 API、设备/组/权限、撤销、脱敏诊断和事务审计；精确路由默认 OFF、实时组/角色授权、锁后重查，保留 PF-01 逐动作批准和 PF-05 事务后通知，不新增全局授权或权限缓存。B：复用现有 Web 设计系统、会话/CSRF、目录及状态刷新完成管理入口，危险动作明确确认，未知或撤权清数据。C：现有 L1/L2 隔离 PG18/TLS/Chromium 业务与跨组/CSRF/Origin/撤权后接入、并发、审计抑制/回滚负测；实测查询预算、HTTP 延迟/错误率、相关 UI 和资源指标，未测不加分。D：最终功能 SHA、实际 CI、V2.1 复评与现有文档，限定 DONE 后停止。
- 当前实际证据：文档 [b02c6f98](https://github.com/kunlong-luo/lanveriq/commit/b02c6f9866a93f5033f909ce3e030d788251a958) 4/4 SUCCESS（#47981000128/#47981000235/#47981000176/#47981000096）。本地复查仍无工作树、Git DNS失败、Java21非25；改用 GitHub 原子提交与现有远端 CI 验证内部收紧候选，不开放 HTTP。JpaAdminSessionRevocationRepository 在锁后 UPDATE 加其他组 membership NOT EXISTS 条件；多组目标（即使调用者也有另一组 owner）拒绝该单组全会话动作，同组多角色允许，不新增全局权限。单元 SQL 断言及真实 PG18 跨组拒绝/零版本零审计/移除其他组后正常操作测试已提交；既有 PG18 workflow 精确路径补齐。功能 [a736f85e](https://github.com/kunlong-luo/lanveriq/commit/a736f85e4d8e507940a56778258b2b7751f9f07a) 实际6/8 SUCCESS、1 FAIL、1 RUNNING：PG18 [#47981439278](https://github.com/kunlong-luo/lanveriq/actions/runs/47981439278) job147191430576 日志确认12个Testcontainers类、至少153项通过且无失败/跳过，包含新增强制跨组测试；编译#47981439231、docs#47981439249、Next#47981439318、RD2#47981439330、preview#47981439299 SUCCESS。Server [#47981439214](https://github.com/kunlong-luo/lanveriq/actions/runs/47981439214) job147191430029 在Caddy Python源码检查FAIL（49项、1失败，Java单元未执行）：PF-05分页将首/后页语义改为afterCursor || equality，旧断言未同步。本提交修复现有断言，明确保留默认首屏等值、hasMore严格大于、后页授权范围及同数量身份变化检查，不改产品行为；修复 [1afc4de5](https://github.com/kunlong-luo/lanveriq/commit/1afc4de59fe1e27253a0a4176863b19a47857e50) 5/5 SUCCESS：Server #47982568220、Next #47982568330、docs #47982568479、RD2 #47982568269、preview #47982568340。原 Batch A [#47981439657](https://github.com/kunlong-luo/lanveriq/actions/runs/47981439657) 3/3 SUCCESS（jobs147191431528/147191431847/147197811511），未重跑。本地未运行；性能 NOT RUN。无新增目录、依赖、迁移或真实授权；PF 5/8，V2.1 76.5/100、性能4/10不变。
- 当前源码候选：普通设备 POST /api/v1/devices/{id}/revoke 复用 DeviceRevocationService、精确独立安全链、会话/CSRF/Origin/Host、HTTPS、UUID绑定确认头、无请求体或查询、同一204幂等及403拒绝。HTTP新增独立默认OFF开关，原服务/目录/会话门禁均需显式启用；独立PF-01模式及已绑定开发配对设备仍拒绝。事务锁后校验 session_version 并锁定用户/组授权，新增真实PG18等待锁期间epoch变化的强制负测及MockMvc真实过滤链负测。无新迁移、权限或Caddy生产路由；目前未接真实Web/Caddy或更新生成契约，HTTP端到端L2仍待完成。[68d8cb3c](https://github.com/kunlong-luo/lanveriq/commit/68d8cb3c03f4a16acd98e95eeeb109af3b179ae0) 9/9 SUCCESS：Server #47987475456、PG18 #47987475327（job147211331987 日志12类至少154项通过，无失败/跳过，强制epoch锁等待负测）、compile #47987475593、PF01 #47987475253、docs #47987475183、Next #47987475216、RD2 #47987475152、preview #47987475211；Batch A [#47987475174](https://github.com/kunlong-luo/lanveriq/actions/runs/47987475174) 3/3 SUCCESS（147211332496/147211332749/147217608869）。本轮无在途旧验收；撤销新增HTTP真实TLS联合仍未证明。
- 新候选：AdminManagementService/Controller 精确独立默认OFF普通管理路径，当前 owner 的组与成员 UUID keyset（1–100，单语句范围与会话epoch）、只允许既有同组非owner目标 IT/operator 或 security auditor 角色增删（禁止自授/owner、最后角色、跨组、独立配对组/真实授权扩张），用户UUID稳定锁序→组锁→锁后owner/epoch重查→角色更新及精确事务审计。审计显式管理用途、组内元数据、逆序UUID分页、成功读取必须原子记录审计，不返回活动/凭据。新增真实PG18范围/审计抑制/实际用户锁等待期间epoch撤销及MockMvc CSRF/确认头负测；目标组membership预检避免锁任意外组UUID，锁后重查，审计读REQUIRES_NEW确保提交后才返回。PG18强制AdminAuditAtomicity 8→11。[76540a41](https://github.com/kunlong-luo/lanveriq/commit/76540a41bbb959e5b034fb8827f7968b626b13a9) 9/9 SUCCESS：Server #47996393888、PG18 #47996393905（job147240662633 日志12类至少157项通过、无失败/跳过）、compile #47996393829、PF01 #47996393868、docs #47996393831、Next #47996394008、RD2 #47996394085、preview #47996393961；Batch A #47996393904 3/3 SUCCESS（147240662546/147240662881/147246803484）。现有 Batch A main 并发策略改为不取消正在执行的必要验收，新相关变更排队（非main保留原策略），不削减测试或改变门禁；未接Web/Caddy、生成契约、设备组创建/改名/移动/完整成员入退及诊断仍待落实。不将局部候选认定完整业务。
- 组改名候选：复用同一管理门禁/实时owner/epoch锁后授权，POST /api/v1/admin/groups/{group}/rename，精确组确认及旧名SHA256（UTF8），1–480字节严格UTF8纯文本、1–120码点且无控制/格式字符，旧名不符拒绝、同名无写，数据库唯一冲突统一拒绝，名称和审计原子提交；保留UUID、成员/设备及凭据；PF01 lineage与V35审计守卫拒绝受保护写入，local-test-devices保留。新增PG18审计抑制/重复名/越权/旧名冲突与MockMvc负测，强制测试12项。[8b8ca6b6](https://github.com/kunlong-luo/lanveriq/commit/8b8ca6b6a82a74a2c68fdff15ec336da6ac02764) 8/8 SUCCESS：Server #47998093297、PG18 #47998093306（job147246284769 12类至少158项、零失败/跳过）、compile #47998093207、docs #47998093194、RD2 #47998093497、Next #47998093304、preview #47998093296、Batch A #47998093268 3/3（147246936466/147246936705/147253580340）。新建组涉及新增owner权力，跨组设备转移涉及历史可见范围，当前不擅自开放；完整成员入退及诊断/Web/生成契约仍待实施。
- 会话撤销HTTP候选：POST /api/v1/admin/groups/{group}/members/{target}/revoke-sessions，现有管理门禁默认OFF、HTTPS/Origin/CSRF、精确组/目标确认头、空体/无query、204不返回epoch。复用原事务，锁前组scope与锁后issuer epoch及更新SQL重查，仍拒绝多组目标和开发lineage，V35审计保护不变。显式非幂等操作，禁止自动重试；单节点60/min全局、12/min每actor有界Caffeine/Bucket4j限流（非分布式保证），新增MockMvc与PG18真实锁等待epoch负测，强制测试13项。[2c9108c8](https://github.com/kunlong-luo/lanveriq/commit/2c9108c8dbcde41a148b8a3a144a1f5dddd24a0f) 6/8 SUCCESS：Server #48002806145、compile #48002806349、Next #48002806190、docs #48002806101、RD2 #48002806221、preview #48002806264；PG18 #48002806208 job147261761605 和 Batch A #48002806186 job147261761168 同一失败（216项1 FAIL），PostgreSqlRoleSeparationIT.realSpringJpaSessionRevocationRollsBackIfRuntimeCannotWriteAudit 第362行成功阶段 AuthException/PSQLException；新增lineage查询的列权限未纳入V1–34隔离runtime manifest。Batch A Agent/Chromium job147261761411、restore147269026905 SUCCESS。保留失败证据。诊断、Web、完整组/成员生命周期、生成契约及新HTTP真实TLS仍待落实。
- 本轮修复候选：只修改隔离 V1–34 RoleSeparationIT 的测试列级 SELECT（enrollment_tokens.group_id/development_approval_id、devices.group_id/development_pair_approval_id），保留业务SQL、审计缺权回滚及原最小权限；额外验证撤销lineage列读取即使可写审计也拒绝，恢复后成功，禁止整表、凭据和标记写入。真实生产ACL仍未批准。Web复用DeviceDetailTabs新增只读诊断标签与纯快照解释，区分未知/延迟/终态身份、队列及缺口证据，不推断根因、不主动探测/自动恢复，Vitest三项增量，未接新管理API。[47dff9ae](https://github.com/kunlong-luo/lanveriq/commit/47dff9aea9ceb0ebeb4794a8761ddf335a8b7f4f) 13/13 SUCCESS、0 FAIL：PG18 #48007325880（job147276579517 12类至少159项、零失败/跳过）、Server #48007325879、compile #48007325891、docs #48007325873、RD2 #48007325877、Next #48007325918、preview #48007325914、Chromium #48007325875、Owner HTTPS #48007325876、owner build #48007325904、local smoke #48007325882、Pages #48007325903。Batch A #48007325894 PG18 job147276579466 SUCCESS，真实Agent/Chromium147276580114、restore147283726789 SUCCESS，联合3/3。性能 NOT RUN。
- Web管理候选：复用StagedConsoleRouteBoundary、现有Owner设备工作区/详情、设计系统Card/Table/Input、createStagedNextConsoleAuth。仅通过已有development edge proof且非独立注册模式、显式LANVERIQ_LOCAL_DEV_ADMIN_MANAGEMENT=1 UI挂载（现有启动器不设置；默认OFF），公开静态、普通只读及PF01入口不变。StagedAdminManagementPanel显式读取组/成员/审计50条keyset，组改名、同组受限角色、会话撤销和设备撤销二次确认；transport严格字段、UUID/分页及同源no-store，前后同principal复查、写前新CSRF、精确确认头、不自动重试。每次操作清旧管理页，成功写后重新验证并刷新父目录，未知/失败/可见性/断网/登出清空并锁定，AbortSignal超时和卸载取消。新增Vitest传输与SSR门禁测试；未开放Caddy、未设置实际开关、未生成正式契约或进行新管理HTTP真实浏览器L2，组/成员完整生命周期仍缺；CI待验，性能NOT RUN。
- [44f0ab15](https://github.com/kunlong-luo/lanveriq/commit/44f0ab15e197eab41262fa7a9b5fb05a084642ed) 10/10 SUCCESS：Next #48008276669、Chromium #48008276458、Owner HTTPS #48008276562、build #48008276685、smoke #48008276548、Pages #48008276587、docs #48008276539、RD2 #48008276551、preview #48008276565、PF01 browser #48008276700；原工作流不证明新管理操作。新候选复用原Owner HTTPS native matrix（archive保持只读），新增仅非root GitHub-hosted Linux + owner/native/bridge/console/browser/Next且非PF01/business的显式PF06开关，隔离Spring三项管理开关；现有临时Caddy API代理，无生产路由变更。原浏览器读验收后仅隔离PG18新增合成组/owner/成员，真实Web UI改名、角色授予/撤销、会话轮换、显式审计与设备撤销，跨组403/缺审计头400，检查准确PG18提交及审计；[e2e29c1c](https://github.com/kunlong-luo/lanveriq/commit/e2e29c1cd573f93e35c4c77dfeeb91eeab1296f3) 实际 [Owner HTTPS #48011714435](https://github.com/kunlong-luo/lanveriq/actions/runs/48011714435) archive147290965059/native147290965397 双SUCCESS；native日志明确 PF-06 SYNTHETIC MANAGEMENT PASS，UI改名/角色授撤/会话轮换/审计/设备撤销及准确PG18提交、跨组拒绝、缺CSRF、只读对照及离线登出通过。10/10 SUCCESS：Server #48011714424、Next #48011714421、docs #48011714371、RD2 #48011714547、preview #48011714485、统一检查 #48011714382、PF01 TLS #48011714420/browser #48011714406；Batch A #48011714415 PG18 job147290965693 PASS、Agent/Chromium147290965316、恢复147299006049 PASS，Batch A 3/3。完整组/成员生命周期及性能仍待；不得触及本机实际ACL。
- 契约候选：复用原Springdoc隔离MockMvc、Python exact allowlist/fixture负测与Orval里程碑流水线，纳入3管理GET、4管理POST（组/成员/审计、改名/角色/会话/设备撤销）；明确cookie、必需Origin/CSRF/确认头、无查询写入、rename text/plain 1–120码点、空204及拒绝、会话429，六种强类型白名单模型；服务端页DTO保持已有JSON字段。Orval检查路径/头/生成模型必需属性，不把生成hooks接入运行时或开放文档端点。[0494e926](https://github.com/kunlong-luo/lanveriq/commit/0494e9264dbd9d7bbace2f1c4aa462995b0f5a56) 9/10 SUCCESS：Server #48012591322、PG18 #48012591141、compile #48012591225、Owner HTTPS #48012591138、Next #48012591230、smoke #48012591184、docs #48012591180、RD2 #48012591317、preview #48012591269；契约 #48012591296 job147293883332 FAIL 于 Orval 8.44.0 OpenAPI validation（header参数缺schema/content）；此前真实Springdoc 11 GET/8 POST 与Python验证均PASS，非业务回归。修复候选在真实Controller显式声明所有管理header string schema，Python门禁拒绝缺失schema；保留原全部确认头、默认OFF、无新文档/依赖/迁移。
- 性能候选：复用原Owner HTTPS native隔离Chromium，在实际UI管理成功后测量groups/members/audit三个HTTP读接口，各3轮×30次计时（共270次）、每轮每端点5次warmup（45次），顺序请求、50条上限、真实HTTPS/mTLS/PG18、10秒超时、no-store及投影断言；p50/p95/p99 nearest-rank、错误即失败，仅输出数字摘要。审计读每次保留真实审计，不删除样本或优化权限。小规模warm基线，非负载/冷启动/生产容量/渲染/查询计划证明；[beb9eba6](https://github.com/kunlong-luo/lanveriq/commit/beb9eba6d9eea854527cf628d5a7efc8a8ac06d7) 10/10 SUCCESS、0 FAIL：契约 #48014918574 job147301521381 实际Springdoc 11 GET/8 POST及Orval PASS；PG18 #48014918652 job147301522258 12类至少159项、零失败/跳过；Owner HTTPS #48014918605 双PASS，native147301521177 实际270次零错、P95中位10.5/10.8/14.8ms、最差P95 15.4ms/P99 26.1ms，L2再次PASS；Server #48014918592、compile #48014918684、Next #48014918571、docs #48014918551、RD2 #48014918606、preview #48014918567；Batch A #48014918608 PG18 job147301522247 PASS、Agent147301521752/restore147309404765 SUCCESS，Batch A 3/3。详见[性能策略](../testing/strategy.md#performance)。
- 退组候选：显式 POST /api/v1/admin/groups/{group}/members/{target}/remove；复用当前owner/epoch与稳定用户→组→scope锁、保护PF01谱系及V35审计，目标须已有同组受限it_operator/security_auditor、非self/owner/reviewer；锁定既有data grants，存在active独立grant即拒绝，不自动撤销/重启独立grant。精确删除当前组全部受限角色并原子admin.member.remove审计，不删除用户、不轮换全局epoch或改变其他组；重复请求拒绝。HTTP精确确认头/CSRF/HTTPS/空体，Web二次确认与清除/刷新，生成契约增加1 POST；PG18覆盖跨组、自身、active grant、审计抑制回滚及保留其他组/账号/epoch（AdminAuditAtomicity强制14），Vitest确认头及真实native Chromium退组/PG状态通过。[b9dd1583](https://github.com/kunlong-luo/lanveriq/commit/b9dd158302292305670478c62f2bfc1ce9ae121b) 15/15 SUCCESS、0 FAIL：PG18 #48017360192 job147309575017 12类至少160项零失败/跳过；Owner HTTPS #48017360172 archive147309574945/native147309575308 双PASS，实际 PF-06 MEMBER OFFBOARDING PASS；契约 #48017360096 job147309574326 11 GET/9 POST、Orval PASS；Server #48017360091、compile #48017360217、Next #48017360216、smoke #48017360103、build #48017360085、Pages #48017360210、Chromium #48017360060、docs #48017360383、RD2 #48017360079、preview #48017360150、PF01 browser #48017360047；Batch A #48017360117 PG18 job147309614631 SUCCESS，Agent147309615257、restore147317822283 PASS，Batch A 3/3。第二轮HTTP270次+45预热零错，P95中位9.6/7.1/10.0ms，但审计round1 P95 223.5/P99 423.3ms，超过200ms目标，原因未知，保留全部样本，不认定优化收益。新建组/加入新成员、跨组设备迁移涉及新授权/历史访问规则，不擅自扩展；需要维护者明确设计边界。性能现有API部分分不重复计；待完整结项复评。
- 查询性能候选：复用PG18 AdminAuditAtomicityIT（强制15项），100同组+10000外组审计行，1/10/50页实际Hibernate计数预期groups/members各1、audited-read 6 SQL（含授权/锁/审计写）；同隔离事务内比较实际审计读子语句既有索引与候选(device_group_id,id DESC)，首/次页各3轮×30计时、5预热，共360+60，EXPLAIN ANALYZE BUFFERS仅输出过滤行/是否候选索引/数字延迟，逐页校验相同字段/顺序/内容，候选DDL整体回滚并验证不存在。非完整服务加速、无新Flyway迁移。[2023f0ef](https://github.com/kunlong-luo/lanveriq/commit/2023f0ef82cdaea3613a8c96a7e5934202805887) 7/8 SUCCESS，Batch A 在途：PG18 #48018731680 job147314174512 12类至少161项零失败/跳过；Server #48018731662、compile #48018731666、Next #48018731758、docs #48018731660、RD2 #48018731607、preview #48018731794 PASS；Batch A #48018731715 PG18 job147318033528 SUCCESS；Agent job147318033048 在途，不取消。两份实际JUnit artifacts [16149331742](https://github.com/kunlong-luo/lanveriq/actions/runs/48018731680/artifacts/16149331742)、[16149592935](https://github.com/kunlong-luo/lanveriq/actions/runs/48018731715/artifacts/16149592935)，各15/15，1/1/6 SQL预算PASS，720计时+120预热，首屏外组过滤10000→0，两次索引被选择；首/次页三轮P95中位（µs）A 2577.704→1547.270 /1967.905→1561.737，B 1464.792→1537.679 /1946.344→1496.477。结果/DDL回滚断言PASS，固定先后顺序、无索引写入开销及代表性并发，不认定整体提速，不把HTTP尾延迟归因于索引，不批准迁移。完整数据见性能策略。V2.1同口径76.5→77.5（管理/诊断/统一流程2→3，真实L2及契约/退组证据），性能仍4/10；其余不变。
- 新增授权决策（待维护者批准，非新增任务）：现行同组Owner模型只授权既有组/成员操作，不能从已验API推导创建新组的自授Owner、跨组成员加入或设备转组的历史数据访问权。建议新组创建采用明确独立授权或限定已有Owner的原子创建+Owner绑定+审计；加入仅明确指定已存在账号且经独立审批/目标确认，不暴露全局账号、不复活历史data grant；跨组设备迁移须定义双组审批、既有事件/库存历史归属、证书/ACK及WSS撤权（优先考虑新身份重新注册、旧数据保留原组），禁止直接UPDATE group_id绕过。未批准前这些路径保持BLOCKED，已通过功能不重复开发或降级。
- 停止条件与交接（2026-12-08）：已验现有设备管理、组编辑/受限成员权限与退出、设备/会话撤销、只读诊断、事务审计、生成契约及有界查询/HTTP证据。剩余新增组Owner绑定、新成员授权、跨组设备与历史数据归属属于授权边界决策，不得用常规“继续”视作实际授权或范围变更。PF-06 BLOCKED，非DONE；维护者须选择 A：批准上述新增授权设计方向后在同一PF内完成必要设计/实现/验收（真实权限仍另批），或 B：明确批准限定现有已验范围结项，将未实现能力及具体安全缺口保留在现有账本，不宣布完整生命周期。建议B，避免重复开发。最终功能CI及本次文档治理CI仍须核实，相关失败仅修必要回归；未获决策前停止新增源码/性能实验，不自动启动PF-07。保持 PF-01 独立审批，PF-07 未开始；G-05 FROZEN、A-03 BLOCKED，默认自动恢复及生产/发行 OFF，G-01～10 OPEN。本机 PG18/Redis/身份/PKI 未修改，真实权限及受保护操作仍须独立批准。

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

PF-02 完整结项证据和 PF-03 前置历史见[固定原文](https://github.com/kunlong-luo/lanveriq/blob/1c8c654ac9ac34b0d055e2eeb2ca5f89be690afd/docs/planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)及任务行。PF-01～05 限定 DONE、PF-06 BLOCKED（新增授权待决策）；G-05 FROZEN、生产及正式发行 OFF。
