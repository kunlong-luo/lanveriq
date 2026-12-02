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

### 产品任务账本（一次一个任务，后续会话以本节为准）

| ID | 完整用户功能 / 复用优先 | 依赖 | 开发退出标准（合成或获批本机，非 L3） | 状态 |
| --- | --- | --- | --- | --- |
| PF-01 | 安全设备注册工作流：Web 管理员发起、GPUI 配对/CSR、服务端审核/激活状态 | MVP-10/13/16 | 复用 PendingEnrollmentService、ReviewedDeviceCertificateRegistrationService、DeviceActivationService、原生 CSR；隔离一次性 token→CSR→测试签名→pending→activation；过期、重放、跨组、错证书/设备拒绝；无生产 CA、真实注册或宿主安装 | BLOCKED（同身份单窗口/重启联合、PG18 双组与过期撤权 PASS；原生输入/期限短值联合 PASS；普通可信入口未实现，仍为唯一下一项） |
| PF-02 | Agent 可控运行与健康心跳：配置、状态、显式开始/停止 | PF-01、MVP-15 | 复用 runtime、heartbeat_runtime/schedule、SQLite 与 epoch；隔离受控连续运行、重启、取消、过期/吊销 fail-closed；GUI 状态真实；安装与启动/自启/联网授权仍分离 | TODO |
| PF-03 | 完整资产清单：OS/CPU/RAM/磁盘/网卡、时间与来源覆盖 | PF-02、MVP-14 | 逐字段比对 PRD 与实际支持，复用 inventory_platform/store/transport 与 JPA；合成字段采集/上传/详情、未知/不支持/拒绝态、修订去重；敏感标识默认关闭，不新开真实采集 | TODO |
| PF-04 | 队列、断网、恢复及明确数据缺口 | PF-02/03 | 复用 durable outbox、严格 ACK、已有 WAL/断网 L2；隔离有界队列、重复/迟到/冲突、背压与明确 gap 展示；禁止开启产品默认自动恢复 | TODO |
| PF-05 | Monitoring Center 和设备详情完整业务体验 | PF-02～04 | 复用 MonitoringOverview/Directory service、Web 设计系统；真实隔离 REST/WSS 授权、断开重连 REST 重同步、在线/过期/离线、队列和覆盖；跨组订阅/详情拒绝；不伪造推送或监控数据 | TODO |
| PF-06 | 管理员日常设备管理、组/权限、撤销、诊断与审计 | PF-01/05 | 复用 AdminScope、DeviceRevocationService、session/audit；核对现有 UI/API 缺口，隔离有权操作、越权/CSRF/Origin/撤销后接入拒绝及事务审计；不赋生产 MFA/管理员权限 | TODO |
| PF-07 | 本机统一操作与故障可见性 | PF-01～06 | 复用 IDEA/Web/GPUI 三入口，提供首次连接→状态→管理→诊断的完整引导；取消/失败可恢复且不覆盖数据；同源合成链与必要的一次性获批本机观察，安装器禁用状态诚实展示 | TODO |
| PF-08 | v0.1 Loop A 联合开发验收与差距复核 | PF-01～07 | 隔离真实 Rust/SQLite→Caddy mTLS→Spring/PG18→Chromium 联合流程、负测、清理及逐项 FR 证据；更新评分和 G-01～10 差距；没有独立许可不转正式发行 | TODO |

### 单任务协议与范围

- 每次先读 AGENTS、CURRENT_STATUS、本 ACTIVE PLAN、本机历史账本、相关源码/锁/ADR/PRD 和 release-gap；按依赖选一个 PF ID，优先复用实际已有实现，不重复构建已经通过的同范围证据。具体实现以现有接口和负测为准；未实现与未验收分别记载。
- 状态 TODO / BLOCKED / DONE（限定开发）；记录精确功能 SHA、run ID、L1/L2/必要获批本机观察及 NOT RUN、失败与清理。任务完成更新本节行和当前交接、相关 SPEC/CURRENT_STATUS；不自动进入下一项。无真实权限时使用独立可销毁合成环境；未授权操作保留 NOT RUN，不能用文档或 mock 冒充真实联合验收。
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

工程优化不替代当前任务业务 DoD，也不因新增工具而加分；实际测量及验收归确切功能 SHA，未运行标 NOT RUN。目标 90/100 是长期规划，当前评分、Gate 及授权不变。

### 当前交接（覆盖更新，不累积日志）

- 2026-12-02 PF-01：[固定交接 7462085a](https://github.com/kunlong-luo/lanveriq/blob/7462085a04f90564857475df85466aac21ed561f/docs/planning/linux-v01-reuse-first-delivery-path-2026-11-24.md) 保留原始 L1/L2、失败、取消及 NOT RUN。3aff72a8 joint #46837824824 SUCCESS，真实原生输入/审核/激活/重启；26c0ff78 core #46838493318 SUCCESS（intent-only 与记录完整性），Agent rustfmt FAIL 保留；0ace43e3 Agent #46838860448 SUCCESS。
- [0ace43e3 joint #46838860751](https://github.com/kunlong-luo/lanveriq/actions/runs/46838860751) SUCCESS（期限候选/短值拒绝的联合正链）；core #46838860708、CSR #46838861220、custody #46838860444、Batch A #46838860470、Polkit #46838861174、APT #46838861213 SUCCESS；browser #46838860610 CANCELLED；独立 native build #46838861364 RUNNING。不能据正链推定实际 120s/45s 到期已验。
- abd0566f core #46839339289、Server #46839339192、docs #46839339279、Next #46839339223、RD-2 #46839339218、preview #46839343073 SUCCESS；实际 GPUI 回传 token 执行的 joint #46839339224、browser #46839339271、native build #46839339183 RUNNING。7462085a docs #46839801217、Next #46839801184、RD-2 #46839801314、preview #46839801292 SUCCESS；独立实际取消/120s/45s late reply 负测 #46839801286 RUNNING。
- 本轮修复跨层格式契约：Java EnrollmentTokenCodec 已严格校验 32 字节规范无填充 base64url，Rust transport/GPUI 原先仅检查 43 ASCII 字符，可能先准备私钥再被服务端拒绝。新增最后一字符零 pad bits 校验，复用同一 Agent parser、提交前 GPUI 校验；不新增密码学依赖。双方单测覆盖全部 64 个尾字符，执行前拒绝非规范帧且无 bundle/PG18 consumption；真实 TLS 对同一已使用 token 的替代非规范表示要求 HTTP400（不是未使用过期 token 证据）。ReviewOperation 仅接收 JSON object，拒绝 serde 位置数组，包括空 recovery 数组。待本轮 CI。无生产授权或真实凭据操作。
- 12988956 [Agent #46840253094](https://github.com/kunlong-luo/lanveriq/actions/runs/46840253094) job 143318752916、Polkit #46840252983 job 143318753007 FAIL（两条新增数组断言 rustfmt，未到单测），docs #46840253265、boundary #46840252680、Next #46840253131、RD-2 #46840253280、preview #46840253327 等八项 SUCCESS；core #46840252717/browser #46840253251 RUNNING、joint #46840252714 PENDING。abd0566f browser #46839339271 SUCCESS；actual returned joint 与 7462085a deadline native 仍 RUNNING。按原始格式差异修复。
- 本轮实际 Agent Linux CLI 新增显式只读 `enrollment-status`，不接受 path/config/issuer/fingerprint 参数；按 XDG_DATA_HOME（空/未设使用 HOME/.local/share）固定 `lanveriq/enrollment/agent`，拒绝相对路径，复用原私有目录/原身份与无 trust 状态投影。仅 NOT_PREPARED/AWAITING_REVIEW/RECONCILIATION_REQUIRED，未独立审核叶、root、未知父目录、别名/中断一律核对；不创建/迁移/删除目录，不联网、不启动服务。布局选择为开发候选，不替代原历史真实设备材料；没有将 GUI 对接未受信可执行文件。新增实际二进制集成测试，合成 pending 及只读前后、路径/config 拒绝、symlink；L1/CLI 待验。普通可信写入、审核材料交付及受信可执行文件仍未实现。
- 395becd7 Agent #46840647732 job 143320084562、Polkit #46840647888 job 143320085102、Windows #46840647726 job 143320085149 FAIL（同一 XDG 断言 Rustfmt，未到功能测试）；docs #46840647761、Next #46840647933、RD-2 #46840647463、preview #46840647637 SUCCESS；core/browser/APT/custody RUNNING、joint PENDING。12988956 core #46840252717 SUCCESS，joint/browser/APT CANCELLED 保留；abd0566f actual returned joint #46839339224、7462085a native #46839801286 RUNNING。修复原始格式差异。
- 本轮普通 GPUI 注册页在明确同意后复用现有 bounded_query 执行实际 Agent 只读状态，固定 /usr/bin/lanveriq-agent，要求独立 root 管理 /etc/lanveriq-agent/enrollment-status.sha256 精确 64 lowerhex+LF、root-owned 无组/其他写权限规范目录链、非链接非 setid 文件及 sha256sum 精确比对；缺失/不匹配不执行、不回退 legacy/PATH。只传绝对 XDG_DATA_HOME，清除环境，3s+1s 限期，严格三种本地状态，不信任历史激活/在线声明，取消/离页忽略结果。新增解析/源边界负测；候选 pin 路径由本轮选择，尚未获独立部署批准、未创建文件或实际安装；信任已批准本机 root 的供应/更新，不是签名发布证明，也不覆盖恶意 root/并行 root 替换。未在真实宿主执行；新 CI 待验。没有注册写入、CA、自启或权限扩大。
- 3b9ad170 [Agent #46841203749](https://github.com/kunlong-luo/lanveriq/actions/runs/46841203749) job 143321977405 FAIL（已过 Rustfmt，外部 CLI integration test 引用 crate-private parse_pairing_receipt，E0603；未到完整测试/Clippy）。boundary #46841203778、docs #46841203814、Next #46841203598、RD-2 #46841203790、preview #46841204217 等 SUCCESS；native #46841203908/core #46841203633/Polkit #46841203861 RUNNING，joint #46841203742 PENDING。395becd7 core #46840647503、custody #46840647820 SUCCESS，browser/joint/APT CANCELLED 保留。abd0566f native build #46839339183 SUCCESS；actual returned joint #46839339224、7462085a deadline native #46839801286 RUNNING。
- 本轮修复外部 CLI 测试，仅用公开 PendingPairingReceipt Deserialize 构造隔离合成 wire，调用既有 save_pending_receipt（内部仍调用严格私有 parser），不改变产品 API/可见性或信任边界。新增错误 schema 不发布回执、实际 CLI 拒绝 staging/不安全目录、HOME fallback 与空/相对 XDG、原文件不变测试；只改 tests/enrollment_status_cli.rs 与权威文档，不触发 joint 的路径，避免替换其 pending。新 L1 待验。普通 GPUI/真实 CLI 安全连接仍需同一构建的独立隔离执行证据；不得为完成测试让维护者自签/生成摘要或安装未批准产品。维护者明确如需人工验收应通知；当前无需本机操作，后续仅在自动 L1/L2 确认并有独立批准的范围内提供一次合并的本机验收和安全收尾。
- **PF-01 BLOCKED，下一步：** 核实已运行的 actual returned credential/真实期限负测和本轮 L1/L2；核实实际 Agent CLI、GPUI 摘要校验只读入口和真实负向联合；普通写入的 executable/peer、独立 trust/审核交付与进程期限清理是未解决边界，不能将环境变量、匿名管道形状或同 UID 升格为产品授权。再补真实 TLS 双组/未消费过期、CSR notice/expiry、OpenAPI/分页；本机无需操作，不开真实注册或生产权限。
- 71/100，PF 0/8，MVP 16/16（限定），Gate 0/10；G-05 FROZEN/A-03 BLOCKED、G-01～10 OPEN，生产及正式发行 OFF。不进入 PF-02。

### 正式发行工作（暂缓，不豁免）

G-05 恢复须重新获得独立图形 VM 范围与信任交接、真实产品逐次 Polkit 授权、完整锁内事务和生命周期验收；正式发行还需独立 signer/见证/可信时间/撤销/高水位、COSMIC L3 与 G-01～10 全部适用 Gate 的独立批准。G-02/G-08 外部 WORM/物理 DR 等真实验收不因调整优先级而取消。不得用产品功能 DONE 替代任一发行门禁。旧优先级及完整证据见 [冻结前固定路线](https://github.com/kunlong-luo/lanveriq/blob/9cfc139c31a773ff600238cf6de76ef17ed484f6/docs/planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)。

## 开发/文档治理

- 每阶段先核对同一功能 SHA、准确 GitHub Actions job 状态与原生负测，再更新 [专项验收报告](../development/)、[当前状态](../CURRENT_STATUS.md) 和 [Gate 清单](release-gap-register.md)；历史失败不能改写为从未失败。
- 旧 [2026-11-24 路线图长版](https://github.com/kunlong-luo/lanveriq/blob/80a743739b32333881b926c0f63e953299ad1ba7/docs/planning/linux-v01-reuse-first-delivery-path-2026-11-24.md) 的 L2B-1～26 行动细节通过 Git 历史与每项专题继续可追溯；本文删除重复段落不是删除功能或验收证据。
- 真实上线需满足 [L1/L2/L3 验收矩阵](../testing/linux-desktop-installer-acceptance.md)；禁止将 L1 设计、L2 受控运行或自评分替代 L3/法务/独立发行批准。

**v0.1 NOT RELEASE READY。真实联网、采集、远控、自动恢复、CA 签发 OFF。**
