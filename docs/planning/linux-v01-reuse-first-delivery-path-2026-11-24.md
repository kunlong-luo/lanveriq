# Lanveriq — 复用优先的核心产品交付路线

**ACTIVE PLAN · 2026-12-17 · 只在 `main` 开发 · v0.1 NOT RELEASE READY。** 唯一事实与 Gate 分别以 [CURRENT_STATUS](../CURRENT_STATUS.md)、[release-gap register](release-gap-register.md) 为准。本文只描述**下一步如何实施、如何退出验收**；各阶段原始记录保留在[带日期的技术报告](../README.md)、[历史 CI 账本](release-readiness-2026-11-13.md) 和 Git 提交，不再把每次测试日志复制到路线图。

## 技术与产品决策保持稳定

- **产品支持目标：** Windows/Linux 混合办公；首台验收为 Linux Pop!_OS 24.04 KDE/X11。Windows 独立实机验收 NOT RUN；RustDesk/RD-2 保持 OFF。合法告知/授权优先，不能做隐蔽采集或静默持久化。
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

## 历史阶段：完整 v0.1 产品功能（2026-12-01 维护者批准）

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

### PF 历史任务账本（限定开发结项，不重开）

| ID | 完整用户功能 / 复用优先 | 依赖 | 开发退出标准（合成或获批本机，非 L3） | 状态 |
| --- | --- | --- | --- | --- |
| PF-01 | 安全设备注册工作流：Web 管理员发起、GPUI 配对/CSR、服务端审核/激活状态 | MVP-10/13/16 | 正式四端入口及签发/配对/审核/登记/激活/关闭六动作可信约束不变；复用同范围 L1/L2 PG18 正负测、Web/Agent/GPUI 回归，现有 native 同身份合成联合里程碑实际 SUCCESS（取消、拒绝、导入、激活、重启、清理按工作流真实范围）。真实独立运行/审批/PKI/普通独立模式全链及关闭转既有 G-03/04/06/08/09 安全验收，仍为 NOT RUN；限定开发 DONE 非实际独立信任/发行批准 | DONE（2026-12-06 限定开发；6d964ffa 6/6、7ad6fa3e #47611656722 SUCCESS；#47607368206 FAIL 保留；独立验收 NOT RUN） |
| PF-02 | Agent 可控运行与健康心跳：配置、状态、显式开始/停止 | PF-01、MVP-15 | 复用 runtime、heartbeat_runtime/schedule、SQLite 与 epoch；隔离受控连续运行、重启、取消、过期/吊销 fail-closed；GUI 状态真实；安装与启动/自启/联网授权仍分离 | DONE（2026-12-06 限定开发；350113f4 16/16、1c7b7768 5/5、#47628437515 三 jobs SUCCESS；真实独立宿主/发行 NOT RUN） |
| PF-03 | 完整资产清单：OS/CPU/RAM/磁盘/网卡、时间与来源覆盖 | PF-02、MVP-14 | 逐字段比对 PRD 与实际支持，复用 inventory_platform/store/transport 与 JPA；合成字段采集/上传/详情、未知/不支持/拒绝态、修订去重；敏感标识默认关闭，不新开真实采集 | DONE（2026-12-07 限定开发；f0f959be 13/13 SUCCESS，#47743209889 三 jobs、#47743209886 双方式 SUCCESS；实际敏感采集/独立 L3 NOT RUN） |
| PF-04 | 队列、断网、恢复及明确数据缺口 | PF-02/03 | 复用 durable outbox、严格 ACK、已有 WAL/断网 L2；隔离有界队列、重复/迟到/冲突、背压与明确 gap 展示；禁止开启产品默认自动恢复 | DONE（限定开发，2026-12-07；1a16f8ee 14/14，Batch A 3/3、GPUI 4/4） |
| PF-05 | Monitoring Center 和设备详情完整业务体验 | PF-02～04 | 复用 MonitoringOverview/Directory service、Web 设计系统；真实隔离 REST/WSS 授权、断开重连 REST 重同步、在线/过期/离线、队列和覆盖；跨组订阅/详情拒绝；不伪造推送或监控数据 | DONE（2026-12-07 限定开发；c495b69f 5/5、Batch A #47976163007 3/3，真实多页/同数量撤权/HTTP 360+60 PASS；独立 L3/生产 NOT RUN） |
| PF-06 | 管理员日常设备管理、组/权限、撤销、诊断与审计 | PF-01/05 | 复用 AdminScope、DeviceRevocationService、session/audit；核对现有 UI/API 缺口，隔离有权操作、越权/CSRF/Origin/撤销后接入拒绝及事务审计；不赋生产 MFA/管理员权限 | DONE（2026-12-08 方案B限定开发；2023f0ef 8/8、Batch A 3/3；管理L2/退组/契约PASS；新增授权三项未实现） |
| PF-07 | 本机统一操作与故障可见性 | PF-01～06 | 复用 IDEA/Web/GPUI 三入口，提供首次连接→状态→管理→诊断的完整引导；取消/失败可恢复且不覆盖数据；同源合成链与必要的一次性获批本机观察，安装器禁用状态诚实展示 | DONE（2026-12-11 方案B限定开发；38e8b767 9/9、Batch A #48791270307 3/3、本机4/4；性能及独立验收缺口保留） |
| PF-08 | v0.1 Loop A 联合开发验收与差距复核 | PF-01～07 | 隔离真实 Rust/SQLite→Caddy mTLS→Spring/PG18→Chromium 联合流程、负测、清理及逐项 FR 证据；更新评分和 G-01～10 差距；没有独立许可不转正式发行 | DONE（2026-12-12 限定开发；647531cb 9/9、1f2a7128 3/3、#48957100266 三 jobs SUCCESS；真实采集/独立L3/发行 NOT RUN） |

### 2026-12-05 维护者批准：集中产品交付与范围冻结（现行执行规则）

本节落实 [AGENTS.md 的产品优先执行规则](../../AGENTS.md#product-first-delivery-and-scope-freeze-2026-12-05-maintainer-approved)，不新增路线、任务编号、文档类别或审批机制，不改变上述三阶段及实际安全使用/发行退出要求；开发退出按最新分层决策执行。对 PF-01～08 按同一规则执行，以完整可运行的业务而非局部验证数量作为交付进度。

历史 PF-01 四检查点原表见固定原文；后续按各自产品任务的退出条件定义有限检查点，不复制 PF-01 的特定流程。

**范围冻结与问题处置：** 缺少本任务规定行为、必需安全约束失败、原数据/身份可能受损，属于必须修复的阻塞；无关性能优化、可选 UI 美化、工具扩展、架构替换及发行专项归现有后续 PF/Gate，不能自动纳入本任务。必要原型必须有明确待解决问题和退出判据，通过后下一源码动作应整合或退役原型，而非继续扩展局部测试链。涉及重大范围、权限、信任、架构或退出条件变更，先取得维护者明确批准。不能安全解决时记录具体 BLOCKED 与需要的决策，不无限循环、不降级安全或验收标准。

**执行与证据纪律：** 一个检查点以实际产品模块的成组可审查提交和必要安全负测为目标，而不是每个小发现都重新规划、重新验收。测试复用以代码/依赖/配置/信任/范围未变为前提，任何相关变化都补测，必需失败必须修复；昂贵联合验收集中于里程碑，不禁用既有必需自动测试。每个有意义的功能交付及结项更新现有权威文档，事实变化及时同步；当前交接覆盖更新、用固定 SHA/CI 链接追溯历史，保留所有失败、审批与未运行项。不新增重复日志文档、任务账本、工具工程或路径；文档提交和原型通过不增加工程评分。

**安全硬边界不变：** PF-01～08 限定开发 DONE，G-05 FROZEN，生产/正式发行 OFF。保护本机唯一已迁移 V35 PostgreSQL、既有 Redis、设备身份及 PKI；不得重复迁移，任何新增迁移执行、实际权限授予、真实 CA 签发、设备注册、信任变更及写入验收仍须原独立批准。不得要求通过降低安全约束换取阶段 DONE。

### 单任务协议与范围

- 每次先读 AGENTS、CURRENT_STATUS、本 ACTIVE PLAN、本机历史账本、相关源码/锁/ADR/PRD 和 release-gap；按当前核心交付账本选唯一已批准任务，遵守上文范围冻结与集中交付规则，优先复用实际已有实现，不重复构建已经通过的同范围证据。历史长段按当前任务的具体证据需求查阅，不重新推导已定决策。具体实现以现有接口和负测为准；未实现与未验收分别记载。
- 状态 TODO / IN PROGRESS / BLOCKED / DONE（限定开发）；记录精确功能 SHA、run ID、L1/L2/必要获批本机观察及 NOT RUN、失败与清理。任务完成更新本节行和当前交接、相关 SPEC/CURRENT_STATUS；不自动进入下一项。无真实权限时使用独立可销毁合成环境；未授权操作保留 NOT RUN，不能用文档或 mock 冒充真实联合验收。
- 不为实现功能打开任何生产开关、部署产品 broker、执行真实注册/CA 签发、开启员工采集/自动恢复/远控/MFA。真实本机写入、网络、特权及凭据操作须按原规则单独批准。G-05 冻结期间可维护必要编译兼容和 fail-closed 回归，但不新增安装专项。
- v0.2 Loop B（明确授权的活动/审计、检索、留存）与 v0.3 Loop C（披露、OS 授权的录制与受控回放）仍是未来产品阶段；PF-08 后重新核对需求与授权，不提前实现真实活动采集或录制。Windows 为正式支持目标但未验；只读实时观看/录像/审计按下方 M2～M4 独立批准，RD-2 OFF。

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

### 2026-12-12 维护者批准方案 A：v0.1 工程质量强化与发行差距治理

PF-01～08 限定 DONE，不重开；[固定结项账本23269a36](https://github.com/kunlong-luo/lanveriq/blob/23269a36c08ad3237881d98dac990ac28207f404/docs/planning/linux-v01-reuse-first-delivery-path-2026-11-24.md) 保存原始SHA、CI、失败及NOT RUN。23269a36 push docs #48959282355、Next #48959282368、preview #48959282382、RD2 #48959282396 均SUCCESS；1f2a7128最终3/3及Batch A #48957100266 三jobs SUCCESS。以下为同一唯一账本后续任务；单任务/单写入会话，目标85/100、性能≥6/10，V2.1不变、不预授分。

| ID | 范围与复用 | 依赖 | 有限退出 | 状态 |
| --- | --- | --- | --- | --- |
| EQ-01 | Agent活动资源、持续运行、背压、严格ACK、取消与恢复；Rust/Tokio/SQLite/mTLS/Batch A现有工具 | PF01～08 DONE | 三轮可比Release活动资源、可靠性新增证据、精确SHA/最终CI/复评；无安全可控路径记录BLOCKED | DONE（限定开发） |
| EQ-02 | 多设备全链性能、PG18查询/池/锁、持续吞吐与恢复 | EQ01 | 批准分级负载，延迟/错误/资源/数据正确性，达标或明确容量阻塞 | DONE（限定开发，方案 A） |
| EQ-03 | GPUI RSS/PSS/峰值、冷启动交互就绪、图形归因 | PF07/08；真实硬件需独立许可 | 固定Release/renderer对照，达标或明确阻塞，不改100MB/1s目标 | 限定 DONE（方案A；目标/缺口保留） |
| EQ-04 | 新组/Owner、成员加入、跨组迁移；现有AdminScope/Session/Audit | EQ01～03 限定DONE；2026-12-14 独立授权 | 三项授权矩阵、原子审计、越权/撤权负测；不赋真实权限 | DONE（方案A限定开发；A1/A3权源及三项缺口保留） |
| EQ-05 | 四端定向复杂度、生命周期、UI/UX | EQ01～04限定DONE；2026-12-14本地独立授权 | A–E有限检查点、可复核改善、受影响回归及联合验收；不全面重写 | DONE（限定开发，维护者批准方案A；保留差距） |
| EQ-06 | 集中工程复评与发行差距治理 | EQ01～05限定DONE；2026-12-14本地独立授权 | 精确SHA/CI/证据、V2.1及FR/Gate统一复核、停止 | DONE（维护者批准方案 A 限定开发；复评CI 4/4；结项修复ce3bb24f 4/4 SUCCESS，原目标及差距保留） |

EQ01 冻结范围：A 复用既有同源受限前台会话，真实Release活动基线三轮≥300s、固定30s cadence/12 ACK上限内，记录所有样本、单核CPU、RSS/PSS/HWM、线程/子进程、精确ACK、停止和持久checkpoint；不启用真实OS指标。B 复用现有有界SQLite/事件/断网证据，仅补活动积压、背压、事件提交后未收到ACK/恢复及取消的缺失证据。C 仅有明确热点或错误才改产品；必要受影响CI与一次联合退出、复评停止。不重复PF验收，不改空闲RSS≤30MB/CPU≤0.5%目标；活动预算需独立复核，不从空闲值外推、不事后降标加分。G05 FROZEN、Loop B/C不启动，禁止真实采集、默认自动恢复、安装/授权、真实注册/CA、宿主V36/V11迁移、生产/发行；EQ02不提前实施。

### 2026-12-16 本地 / 2026-12-17 UTC 维护者批准方案 A：v0.1 产品就绪与独立验收准备（PR-01～06）

总体阶段批准，独立实施授权仅PR01。PF01～08、EQ01～06限定DONE，不重开。PR02～06为本阶段未启动任务位；本次授权未逐项复述原任务卡，各自启动前核对维护者批准的具体范围，不自行重编或执行。阶段方向为安全权源、剩余性能、独立实机、发行差距与产品准备；原指标不变，V2.1目标85/100、性能≥6/10，基线83/6，不预授分。G05 FROZEN、A03 BLOCKED、Loop B/C不启动、生产/正式发行OFF。

| ID | 范围与依赖 | 有限退出 | 状态 |
| --- | --- | --- | --- |
| PR-01 | A1组织创建/独立审批权源、A2残余控制、A3独立目标注册/CSR-receipt绑定；复用AdminScope/Session/Audit/PG18/事务 | 逐项权源决策；批准范围内源码及定向L1/L2；实际CI、复评、权威文档及交接；无批准则明确BLOCKED | PAUSED（A2本人意向/epoch获批；A1/A3权源BLOCKED） |
| PR-02～06 | 总体批准，单项范围及独立授权待核对 | 各自冻结范围及退出，不继承实际权限 | NOT STARTED |

### 2026-12-17 维护者批准：核心产品交付（当前唯一执行账本）

定位：私有化部署的 Windows/Linux 企业终端管理与**经授权**可视化监控平台。沿用 Rust Agent/GPUI、Spring Boot、Next.js、PostgreSQL/SQLite、mTLS；媒体文件与 PG 索引分离。详细需求和性能目标分别见 [PRD](../product/requirements.md)、[非功能目标](../product/nonfunctional.md)。M2～M4 各自批准后才实施；媒体优先验证硬件编码、有界队列、资源预算、带宽限制、低帧率与可配置分辨率，保留员工告知、可见采集状态及访问审计。

| ID | 优先级 | 可用产品交付及验收 | 状态 |
| --- | --- | --- | --- |
| SO-01 | P0 | 单 Owner 注册→激活→受控心跳→设备目录及在线状态完整闭环；合成 L1/L2 与独立获批 Linux 真机，Windows NOT RUN | IN PROGRESS（源码/隔离 PASS；Linux 单设备真机准备获批，具体信任与操作条件待核） |
| M2 | P0 | 经授权只读实时屏幕观看；告知、可见采集状态、访问范围审计、撤权立即终止、真实 LAN 延迟/资源测量；无键鼠或执行通道 | TODO，待 SO-01 验收及独立批准 |
| M3 | P0 | 经授权的录制、检索、受控回放、时间轴/缺口、容量及 7/30/90 天留存、删除审计；越权与保留到期负测 | TODO，待 M2 及独立批准 |
| M4 | P1 | 最小必要范围应用使用、进程及授权文件事件；不采集密码、键盘、私信或剪贴板；权限/隐私/审计与缺口验收 | TODO，待 M3 及独立批准 |
| PR-01 | 暂缓 | 保留 A2 V39 基础及原未完成事务/负测/限流审计；A1/A3 权源 BLOCKED；仅阻塞核心交付所必需的安全缺陷按已授权范围处理 | PAUSED |
| PR-02～06 | 暂缓 | 原安全/独立验收和发行差距保留，各自需批准 | NOT STARTED |

#### SO-01 冻结范围、有限检查点

| 检查点 | 实施及必须验收 | 状态 |
| --- | --- | --- |
| SO-01.1 | 注册 HTTP 配置开关，默认 OFF；无开关拒绝，保留 mTLS、并发/重放、撤销、CSRF、RBAC 及原有审批隔离 | 合成 PASS；默认 OFF、错 profile 和 mTLS 钉扎定向测试 |
| SO-01.2 | 显式 singleowner profile 与配置联锁；默认、错误 profile、非 Owner、跨组/过期/撤权、审计或事务失败均拒绝；不改变 bootstrap/三方审批/历史迁移 | 合成 PASS；Owner UUID、事务内会话版本与现有组范围复验 |
| SO-01.3 | Owner 独立控制 Linux 管理电脑上的离线 CA 工具；复用 CSR/SPKI、PKIX、登记校验与审计；隔离临时合成密钥测试错误 CSR、错绑、过期、吊销、重复、非授权及清理；Java Server/Git/DB/Agent/CI 永不持有真实签发私钥 | 合成 PASS；签发工具 3/3，独立签发→登记及现有凭据负测 |
| 联合验收 | 一次实际 disposable Rust/SQLite→mTLS→Spring/PG18→Web 联合注册、激活、心跳、目录与在线/失联状态及拒绝/清理；定向与全量受影响 L1/L2、exact SHA/实际 CI | 合成 PASS；同设备精确 SQLite ACK、Chromium 在线／老化离线、登出与清理 |
| 真机退出 | 仅在隔离通过后提交一次 Linux 真实验收申请与命令，获批后实际 Owner 签发/注册/安装和端到端核实；Windows 独立 NOT RUN | IN PROGRESS（限定准备获批；具体签发/注册/安装条件待核，实际 NOT RUN） |

单 Owner 是明确、可审计的限定通道，不是绕过现有三方审批的替代方案；不得赋予普通管理员、跨组织或独立目标注册 A1/A3 权限。禁止改 bootstrap、历史迁移、原三方审批及安全负测；所有新开关默认 OFF。保护原工作区三处凭据配置；逐文件 stage，不修改、提交、显示或复制凭据。除下述单设备条件性真机验收外，真实 CA/注册/安装无授权；办公数据采集始终未授权，G-05 FROZEN、A-03 BLOCKED、RD-2 OFF、G-01～10 OPEN、正式发行 NO-GO。SO-01 未完成真机不得标整体 DONE。不得提前实现 M2～M4 或恢复 PR-01。

**当前交接：** SO-01 源码及隔离联合通过；2026-12-22 维护者批准限定 Linux 单设备真机验收准备，实际操作仍须核实具体授权与信任条件。功能 SHA [ae092e67](https://github.com/kunlong-luo/lanveriq/commit/ae092e67a2ba251f4f3c22222bda3c93f3c2a73c)，[Chromium 联合 #50241630117](https://github.com/kunlong-luo/lanveriq/actions/runs/50241630117) job 154955365285 SUCCESS。公开 CSR 复核记录、离线临时 CA、同 UUID 注册/激活、SQLite 精确心跳 ACK、PG18 目录到 Chromium 在线均实际通过。离线状态使用同一合成心跳的服务端时间老化验证；现有 PF-02 自然超时证据保留。登出和临时服务资源清理 PASS。产品常规 Web 构建继续断开业务，联合使用隔离入口。

**回归与复评：** 同 SHA [Server #50241630047](https://github.com/kunlong-luo/lanveriq/actions/runs/50241630047)、[实际 Agent 注册 TLS #50241630190](https://github.com/kunlong-luo/lanveriq/actions/runs/50241630190)、[Agent #50241630127](https://github.com/kunlong-luo/lanveriq/actions/runs/50241630127) SUCCESS；Java 本地 439 PASS/4 skipped、PG18 注册定向 40 PASS、Rust 全目标 223 PASS/2 ignored、Web 190 PASS 和类型检查、Caddy 50 PASS、签发工具 3 PASS。[PG18 全量 #50240897195](https://github.com/kunlong-luo/lanveriq/actions/runs/50240897195) SUCCESS（后端功能源码与 ae092e67 相同）。c745bb45 的 [Batch A #50240432878](https://github.com/kunlong-luo/lanveriq/actions/runs/50240432878) 三 jobs SUCCESS，后续配置断言和 SO-01 浏览器夹具修复不改 Batch A 受测路径。初次 [Chromium #50240757745](https://github.com/kunlong-luo/lanveriq/actions/runs/50240757745) 心跳阶段 FAIL，补虚拟机回环 DNS 后复跑通过。文档体积及两项配置断言首轮失败保留于原 CI（#50240432891 / #50240432933 / #50240507105 / #50240507059 / #50240757762），修复后 [文档 #50241630105](https://github.com/kunlong-luo/lanveriq/actions/runs/50241630105) 通过。V2.1 83→83、性能 6→6，新增合成证据仍缺实际保管、物理设备与运行拓扑，不增分。

**Agent 首次心跳交接：** 功能 SHA [aeaf4744](https://github.com/kunlong-luo/lanveriq/commit/aeaf4744a6fa6b0cbefb38a6e173ebf77a3f5968)。只读诊断区分缺失目录和受保护的既有运行目录。签发工具支持仅使用公开输入的核对。新命令绑定原激活凭据、短时独立批准和服务端当前凭据版本，使用固定回环 mTLS 和专用的新 SQLite 验证一次心跳。每次验收最多一次凭据查询和一次心跳 POST，持久化未确认尝试以拒绝重送。[实际 Agent TLS #51736650549](https://github.com/kunlong-luo/lanveriq/actions/runs/51736650549) 与 [Chromium #51736650526](https://github.com/kunlong-luo/lanveriq/actions/runs/51736650526) 实际运行新命令，确认有效凭据版本、SQLite 精确 ACK、PG18 同设备同证书记录、重复拒绝、无资产采集和在线/老化离线，均 PASS。[Server #51736650400](https://github.com/kunlong-luo/lanveriq/actions/runs/51736650400) PASS，Agent 单元 job PASS。统一检查 [#51736650551](https://github.com/kunlong-luo/lanveriq/actions/runs/51736650551) 首轮因运行器非回环监听 FAIL，原 SHA 仅重跑失败 job 后 PASS。Linux 本地 226 PASS / 2 ignored，签发工具 5 PASS，Clippy 和文档快照治理检查通过。真实负载、跨主机入口和 Windows 实机 NOT RUN。复评仍为 83/100，性能 6/10。

**临时 Owner 控制台：** 功能提交 [9c26f651](https://github.com/kunlong-luo/lanveriq/commit/9c26f651060045af57341d16d269357896966854)。显式启用后，回环设备页复用注册面板。Caddy 仅增开授权组查询、一次性凭据发放、公开 CSR 复核和证书登记四条方法匹配。Spring 执行既有认证与权限检查。构建和直连拒绝 [#51738291870](https://github.com/kunlong-luo/lanveriq/actions/runs/51738291870)、Caddy 解析和工具负测 [#51738291902](https://github.com/kunlong-luo/lanveriq/actions/runs/51738291902) PASS。Web 本地 191 PASS，类型与路由检查 PASS，代理工具 25 PASS。 同 SHA [Chromium 注册联合 #51738291820](https://github.com/kunlong-luo/lanveriq/actions/runs/51738291820)、[既有 Owner HTTPS #51738291823](https://github.com/kunlong-luo/lanveriq/actions/runs/51738291823)、[PG18 #51738291932](https://github.com/kunlong-luo/lanveriq/actions/runs/51738291932) PASS。临时入口本轮实测生成页和代理规则，真实现场登录和操作仍 NOT RUN。上一功能 SHA 的 [Batch A #51736650471](https://github.com/kunlong-luo/lanveriq/actions/runs/51736650471) 及 [Agent #51736650566](https://github.com/kunlong-luo/lanveriq/actions/runs/51736650566) 已全部 PASS。复评 83→83、性能 6→6。

**真机当前阻塞：** 维护者已确认本机为唯一试点。现场只读核对为 Pop!_OS 24.04 KDE/X11，Agent 返回 `EXISTING_RUNTIME_PROTECTED`。此前已查明原证书过期，服务端有已接受心跳历史，现有仅限首次使用的续期工具因此拒绝。现仅观察到回环 443，8443 未监听，配对、激活和首次心跳的本机批准材料未发现。需独立批准并验证保留原设备、历史和 SQLite 状态的凭据续期路径，再核对专用 Spring 入口及实际操作授权。现有预检命令见[安装操作卡](../operations/installation.md#so-01-单台-linux-真机准备)。

**真机下一步（2026-12-22 维护者限定批准）：** 仅一台明确授权的 Pop!_OS 24.04 KDE/X11 测试电脑；复用现有开发环境，保护数据库、原设备身份和三处凭据。先只读核对源码/监听器、目标设备及操作者授权、独立 Linux CA 保管、现有私有试点入口、组 Owner、可验证试点软件来源与回退条件。具体签发、安装、注册的授权与信任条件未核实前不得执行；实际健康心跳、目录在线、停止后自然离线及清理均 NOT RUN。禁止屏幕、录像、活动采集、远控、生产部署及自动恢复；Windows NOT RUN。工程评分 83/100、性能6/10不变，G-05 FROZEN、A1/A3 BLOCKED、RD-2 OFF，全部正式发行 Gate OPEN。PR-01 PAUSED，V39 4ad0622e 已验，未完成事务与负测见 [固定原账本](https://github.com/kunlong-luo/lanveriq/blob/2e71e5e7bd85772b07ade8829ca9f7f49dfa196c/docs/planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)。

### 正式发行工作（暂缓，不豁免）

G-05 恢复须重新获得独立图形 VM 范围与信任交接、真实产品逐次 Polkit 授权、完整锁内事务和生命周期验收；正式发行还需独立 signer/见证/可信时间/撤销/高水位、COSMIC L3 与 G-01～10 全部适用 Gate 的独立批准。G-02/G-08 外部 WORM/物理 DR 等真实验收不因调整优先级而取消。不得用产品功能 DONE 替代任一发行门禁。旧优先级及完整证据见 [冻结前固定路线](https://github.com/kunlong-luo/lanveriq/blob/9cfc139c31a773ff600238cf6de76ef17ed484f6/docs/planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)。

## 开发/文档治理

- 每阶段先核对同一功能 SHA、准确 GitHub Actions job 状态与原生负测，再更新 [专项验收报告](../development/)、[当前状态](../CURRENT_STATUS.md) 和 [Gate 清单](release-gap-register.md)；历史失败不能改写为从未失败。
- 旧 [2026-11-24 路线图长版](https://github.com/kunlong-luo/lanveriq/blob/80a743739b32333881b926c0f63e953299ad1ba7/docs/planning/linux-v01-reuse-first-delivery-path-2026-11-24.md) 的 L2B-1～26 行动细节通过 Git 历史与每项专题继续可追溯；本文删除重复段落不是删除功能或验收证据。
- 真实上线需满足 [L1/L2/L3 验收矩阵](../testing/linux-desktop-installer-acceptance.md)；禁止将 L1 设计、L2 受控运行或自评分替代 L3/法务/独立发行批准。

**v0.1 NOT RELEASE READY。真实联网、采集、远控、自动恢复、CA 签发 OFF。**

历史 PF/EQ/PR 检查点、原指标、失败、取消、NOT RUN 和旧批准范围完整保存在[固定原账本](https://github.com/kunlong-luo/lanveriq/blob/2e71e5e7bd85772b07ade8829ca9f7f49dfa196c/docs/planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)；不作为当前开发指令。
