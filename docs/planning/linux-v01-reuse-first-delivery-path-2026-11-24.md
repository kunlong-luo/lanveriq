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

- 2026-12-02 PF-01：[上一版固定交接 82735f1e](https://github.com/kunlong-luo/lanveriq/blob/82735f1ef771f78f5b35b88ee94eec2670b80846/docs/planning/linux-v01-reuse-first-delivery-path-2026-11-24.md) 保留全部历史 SHA、失败、取消与 NOT RUN；3aff72a8/0ace43e3 native joint、26c0ff78 intent-only core、12988956 canonical token core、395becd7 core/custody SUCCESS。旧 Rustfmt、E0603、取消及 Polkit FAIL 不抹除。
- [abd0566f actual returned joint #46839339224](https://github.com/kunlong-luo/lanveriq/actions/runs/46839339224) job 143317378765 SUCCESS，原日志核实实际 Chromium 登录、GPUI 连续三次显式动作、Rust 配对/审核导入/激活、原身份重启、exact ACK、重复拒绝与登出；该 SHA 实际回传字节经父端核验后供应 Rust stdin。browser #46839339271、core #46839339289、native #46839339183、Server/docs/Next/RD-2/preview SUCCESS。不是普通产品入口或 L3。
- [7462085a actual deadline native #46839801286](https://github.com/kunlong-luo/lanveriq/actions/runs/46839801286) 四 jobs SUCCESS；job 143317210669 原日志确认真实 120s 输入期限不发送、45s 响应期限及迟到 fake PENDING 不推进、不重复、Ctrl+Q 正常退出。取消/完整负测 workflow SUCCESS，使用 dummy token 和 X11 像素变化，不证明实际服务端取消或进程全面终止。
- [3b9ad170 native joint #46841203742](https://github.com/kunlong-luo/lanveriq/actions/runs/46841203742) job 143324053169 SUCCESS，原日志复核完整隔离业务链；core #46841203633、browser #46841203530、Polkit #46841203861、APT #46841203501、boundary #46841203778、docs/Next/RD-2/preview 等 SUCCESS；Agent #46841203749 E0603 FAIL 保留，独立 native #46841203908 SUCCESS。
- [82735f1e Agent #46841697719](https://github.com/kunlong-luo/lanveriq/actions/runs/46841697719) job 143323689787 SUCCESS，实际 enrollment_status_cli 两项 PASS（公开保存接口重新校验，私有 parser 未扩大；XDG fallback、错误记录与不变性），Rustfmt/Clippy 随 L1 job 通过；docs #46841697863、Next #46841697689、RD-2 #46841697690、preview #46841697804 SUCCESS。CLI 非远端状态。
- 本轮复用 Agent L1 workflow 现有构建，增加 main hosted-only 无网络 disposable OCI 验收步骤：同 SHA actual Agent + 依赖无关的实际 desktop lib 查询 harness，临时 root-owned binary/合成 SHA-256 pin 仅存在容器；以 UID65534 执行，验证缺 pin、缺父目录、合法空私有父目录、权限错误、错误格式/摘要、symlink、替代 executable（有效外观响应及 marker 的负测）及恢复；无 package manager、service、key 或真实身份变动。新增触发仅相关 connector 源。该测试不执行 GUI 窗口，不证明独立 publisher 或已批准 host pin；无新产品源码、依赖或额外重型 native workflow。本轮 CI 待验，隔离镜像兼容性/权限与实际测试仍需核实。容器 root fixture 仅保留 CHOWN/SETUID/SETGID/DAC_OVERRIDE/FOWNER，以便真实遍历和检查 UID65534 的 0700 目录及改变测试权限；查询进程降权且 no-new-privileges，无 privileged/宿主挂载写入。
- [c0d001d6 Agent #46844973575](https://github.com/kunlong-luo/lanveriq/actions/runs/46844973575) job 143334968014 SUCCESS，原始运行日志明确 ordinary desktop connector invoked exact real non-root Agent、missing/malformed/writable/symlink/wrong pin and substituted executable rejected，未产生身份或服务写入；L1/CLI 通过。docs #46844973615、RD-2 #46844973507 SUCCESS；前一 e662237f Agent #46844912993 CANCELLED 保留。3b9ad170 独立 native #46841203908 SUCCESS。OCI 无实际 GUI/host pin/publisher 或普通写入授权。
- [8a43224e core #46845758375](https://github.com/kunlong-luo/lanveriq/actions/runs/46845758375) job 143337491812 FAIL。原始日志确认 actual TLS unused token rejects wrong notice/CSR without consumption; expired token rejected、two real authenticated owners distinct group identities; cross-group issue/read/register rejected 两个 marker，以及原始 identity activation/recovery；最后撤权后的发放期望 404 实际 429，最终不变性和登出未到完整验收，不把整个 job 当 PASS。Server #46845758426、browser #46845758505、docs #46845758569、Next #46845758463、RD-2 #46845758449、preview #46845758624 SUCCESS；joint #46845758716 SUCCESS。
- 本轮读取实际 ConsoleEnrollmentGuardFilter：每 actor 12/min、global 60/min，包含允许和拒绝请求；保留服务端全部安全策略。仅 core fixture 在下一独立负测阶段前固定等待 61s 自然补充额度，既有两真实会话不重登、不重试429、不改时钟/重置限流。将撤权与过期分离：先证实 CSR 未过期、撤销第二组合成 grant，真实 TLS issue/read/register 404 且仍有效期内；仅隔离 DB 恢复该合成 grant 并确认原审核返回完全一致，再加速 CSR 到期、仍有组授权却拒绝审核及登记；最后移除临时 grant，保留原身份、回执、PG18 与审计不变、登出断权断言。这样过期不会遮蔽撤权，撤权也不会遮蔽过期。无产品代码/生产授权/真实身份操作，本轮 CI 待验。
- 1536105b Server #46847133545、docs #46847133612、Next #46847133537、RD-2 #46847133404、preview #46847133543 SUCCESS；core #46847133504、browser #46847133346、joint #46847133361 SUCCESS。此轮实际 Web 隔离注册面板在确认 server 201 后以原有 Web Crypto SHA-256 比对登记 leaf 的 DER 与 receipt fingerprint，单 PEM、规范 Base64、16KiB 上限；不截断多张链（Agent 目前单叶），不支持时不输出交付材料但保留已登记事实。只读 JSON fingerprint/pem 供独立审核方交付，最多5分钟或证书到期、清除/离页/断网/后续操作取消，不使用存储、自动下载/传送或私钥，不把同一页面提供的 fingerprint 当独立信任。Web token receipt 与 Rust/Java 一致检查末位 canonical pad bits；Vitest 负测、真实 Chromium 确认公有交付内容与清除。仅源码候选，CI 待验，GPUI 未自动消费该材料。
- c807d437 Next #46847853598、Server #46847853533、docs #46847854041、RD-2 #46847853550、isolated local Web #46847854421、owner synthetic build #46847853500、disconnected Pages #46847853686 SUCCESS；公有交付 browser #46847853600/joint #46847853495 查询时 RUNNING。此轮实际 Agent 新增显式 enrollment-import-reviewed-leaf --confirm，仅 Linux 非 root、非 TTY 输入，固定 XDG bundle 与 /etc/lanveriq-agent/enrollment-review.json（root-owned、单链接、0444/0644、非可写目录链；schema1、UID、设备 v7、独立 leaf DER 摘要及 issuer PEM 文件摘要、最长剩余24h）。不接受 UI 提供的 issuer/信任路径或独立批准字段；先核验批准、原 pending、独立固定私有 reviewed-client-ca.pem 摘要，再读既有有界 JSON，指纹必须匹配批准，复用现有 issuer/设备 SAN/原 key 校验与独占原子发布。不覆盖、不创建身份、不联网、不激活、不启动 Agent；拒绝同一页面自证信任、错误 UID/设备/expiry/issuer/leaf、重复导入。批准记录和 CA 布局为本轮候选，不部署、不自动创建、不提供真实批准；独占同 UID 假设及外部 stdin EOF/期限仍需受信 GPUI 连接解决。新增隔离合成公有叶单测/实际 CLI 拒绝测试，未运行本地，CI 待验。
- 8aa16121 [Agent #46848754475](https://github.com/kunlong-luo/lanveriq/actions/runs/46848754475) job 143347681220、Polkit #46848754683 job 143347682098、Windows #46848754557 job 143347681937 FAIL（同一八处 Rustfmt 差异，未到功能单测）；docs #46848754524、Next #46848754526、RD-2 #46848754607、preview #46848754576 SUCCESS；core #46848754532/CSR/custody/APT/Batch A/browser RUNNING、joint #46848754544 PENDING。c807d437 browser #46847853600 CANCELLED，joint #46847853495 RUNNING，不当 PASS。按 Agent 原日志八个 hunk 精确应用格式修正。
- 本轮收紧离线独立批准生命周期：读取有界 handoff 后重新读取固定 root approval 且字节必须等于先前独立批准，仍未过期，再检查私有 issuer 摘要，才调用既有 import_leaf；审批丢失/替换/过期 fail-closed，无写入；合成测试增加读入前后批准撤回和时钟跨期，保留原 identity/no activation 检查。仅阻止等待输入期间已发生的变动，不声称与并行 root 更新、系统时钟或最终原子发布之间有事务级锁；同 UID 独占与外部进程 EOF/deadline 仍是边界。未新增真实批准、宿主部署、生产授权或依赖；CI 待验。
- [c807d437 joint #46847853495](https://github.com/kunlong-luo/lanveriq/actions/runs/46847853495) job 143346164673 SUCCESS，原日志核实 browser displayed exact registered public leaf handoff and cleared it、三次原生显式操作/原始身份激活与重启；单独 browser #46847853600 CANCELLED 保留。8aa16121 core/browser/joint CANCELLED；ee03158f core #46849200880、CSR #46849200862、custody #46849200861、APT #46849200800、docs #46849200799、Next #46849201137、RD-2 #46849200909 SUCCESS；joint #46849200749/browser #46849200930/Batch A RUNNING。Agent #46849201044 job 143349198344、Polkit #46849200852 job 143349195308 FAIL，六处新增断言 Rustfmt，未到单测。此次直接按原日志六个 hunk 修复，不改变产品逻辑。
- 复用 Agent L1 同 SHA actual binary，新增 hosted-only 一次性无网络 OCI 离线导入步骤；基于已用 Ubuntu digest 构建临时测试镜像（仅镜像构建期间 apt openssl/python3，运行期 network none；无产品依赖变化）。只在容器生成合成 key/CSR/公有叶和手工 synthetic historical pending record，不作为真实 TLS 回执证据；root fixture 独立提供 UID65534/设备/leaf/issuer/expiry 批准，实际非 root CLI 验证无批准、未确认、错 UID/device/fingerprint/issuer/expiry、可写/链接批准及畸形 JSON 拒绝，正确导入只产生 mode0600 leaf，重复拒绝、原 key/CSR/pending/issuer 不变、无 activation 或服务。状态无独立 trust 仍 reconcile。新 OCI 待验；镜像包取得及运行环境兼容性尚未验证。无真实宿主配置或批准，未实现 GUI 正常写入连接。
- 2531cff5 docs #46850454316、Next #46850454107、RD-2 #46850454092、preview #46850454479 SUCCESS；Agent #46850454120/Polkit #46850454113/APT #46850454442 RUNNING；ee03158f joint #46849200749/browser #46849200930 RUNNING。避免改 Agent/desktop 待验路径。本轮补 PF-01 console API contract：实际四个默认关闭的 MVC 路由注解唯一 operation id、session/POST Origin+CSRF、200/201、空错误及严格 DTO required fields；现有隔离 Springdoc test 增加 controller/mock services/既有 security chain，不启用生产 docs；原 JSON validator 扩展精确四路由、schema、字段、拒绝错误及 URL query，synthetic drift tests 与现有 server L1 读取实际生成 JSON；Orval/Next type-only milestone 扩展生成字段检查，未触发发行 tag。无运行时业务行为/开关、依赖或 schema 迁移。本轮 CI 待验；分页仍保留原 100 条截断且无 query 参数，NOT RUN，不宣称接口已分页。
- [2531cff5 Agent #46850454120](https://github.com/kunlong-luo/lanveriq/actions/runs/46850454120) job 143353507478 SUCCESS：实际 L1 format/unit/examples/Clippy、两项独立批准单测、ordinary query OCI 与 actual non-root offline import requires independent approval and preserves identity; duplicate denied marker 均通过。正向真实 CLI 使用一次性无网络 OCI 中的 synthetic pending 与独立 root fixture，不证明真实宿主批准或普通 GUI 导入。ee03158f joint #46849200749 SUCCESS，browser #46849200930 RUNNING。9902f8fd OpenAPI 源码候选尚无 CI 记录；不计入 PASS。
- 9902f8fd [Server #46851058525](https://github.com/kunlong-luo/lanveriq/actions/runs/46851058525) job 143355571427 SUCCESS，实际生成 Springdoc seven GETs/four POSTs、strict enrollment schemas marker；core #46851058812、browser #46851058580、joint #46851059067、Batch A #46851058810、PG source #46851059064、local Web #46851059065、Next/docs/RD-2/preview 共11 SUCCESS。cfdd3f03 docs #46851162390/Next #46851162400/RD-2 #46851162222/preview #46851162305 SUCCESS；Orval milestone NOT RUN。
- 本轮普通 GPUI 注册页新增显式一次离线公有 JSON 导入：需先取得本地 AwaitingReview，明确 consent，单行 ASCII 32768 bytes 上限，进入页起120s、撤回/取消/离页/提交清除，单次执行、忽略迟到界面结果。复用固定 root-owned binary 校验、独立新增 import executable digest /etc/lanveriq-agent/enrollment-import.sha256（status pin 不授权 import；路径为未部署候选）、有界 timeout 10s+1s kill escalation、清除环境、仅 stdin pipe/EOF 交付、不接受 UI path/issuer/approval。Agent 仍独立验证 UID/device/leaf/issuer/expiry 批准、原身份及原子发布；仅 exact REVIEWED_LEAF+exit0 确认未激活。既有 read-only guard 保留全部限制，只允许经精确源码 SHA256 固定的 runtime_metadata pipe 写入例外，新增负测。复用已验 Agent OCI，正向改为实际同源 desktop bridge→Agent，负测 status pin 不替代 import pin、错误 pin/approval、畸形 JSON 和重复；无 GUI 窗口证据，未运行本地，新 CI 待验。取消只清除结果，不撤销已执行的导入；信任 root/独占同 UID custody，未证明与并行 root 替换或 GUI 退出的原子关系。不自动 provision/安装/注册/激活/联网。
- e1d73bce boundary #46852803575、intent #46852803617、RD-2 #46852803657、preview #46852803556、owner #46852803661、icon #46852803603、GUI-only #46852803586、signature #46852803750、Next #46852803532、docs #46852803372 SUCCESS（查询时）；Agent bridge #46852803592、native #46852803415、joint #46852803589、APT #46852803565、Polkit #46852803815 RUNNING。未改正在验证的 Agent/desktop 源；server/Web 变更可能取消旧 joint，保留状态。
- 本轮实现既有 selection GET 两个独立可选 header UUID keyset 位置 X-Enrollment-Groups-After / X-Enrollment-Pending-After；组页最多100、待审页在当前组页内最多100。先用 PG18/JPA 当前角色 predicate 和组页 IDs 过滤，再 LIMIT101，避免旧全局 pending 截断后丢项；严格 canonical nonnil UUID、拒绝重复/逗号/非本 GET、继续拒绝全部 URL query；header 仅位置不是授权、无跨请求 snapshot 或自动 fetch。Web 显式下一组页/本组页更多/返回首页，每次清除旧选择/审核/交付、复核同 session、验证升序/前进及截断形状；生成 OpenAPI 仅声明两个可选 header。新增 MVC/契约/Vitest/PG18 集成负测及 102组/两组各101待审 fixture；无生产配置/迁移/新依赖，未本地执行，CI 待验。仍需验证实际 PG18 分页、普通原生导入及普通注册/激活；不把集成源码编译当 L2。
- [e1d73bce Agent #46852803592](https://github.com/kunlong-luo/lanveriq/actions/runs/46852803592) job 143361581659 SUCCESS；原始运行日志确认 fixed ordinary desktop import bridge required separate executable pin and independent approval、actual non-root offline import requires independent approval and preserves identity; duplicate denied，普通只读连接也通过。APT #46852803565、Polkit #46852803815 SUCCESS；native #46852803415/joint #46852803589 查询时 RUNNING。该 bridge 是实际同源 library harness→Agent，无实际普通 GPUI 窗口/宿主信任或远程授权。9badc222 分页功能 Server #46853608247、Next #46853608592、PG18 integration #46853608630、core #46853608274、browser #46853608399 等已触发，查询时未完成；保持 NOT RUN/待验。
- **PF-01 BLOCKED，下一步：** bridge OCI 已 PASS，核实普通 GPUI 原生构建与实际窗口交互；普通注册/激活受信端点与授权仍待实现，不能将环境变量、CI pin、同 UID 当产品授权；核实新增分页的 PG18 L2/Web 与 Springdoc、Orval milestone并收敛受信进程清理及必要本机验收。当前无本机操作，不要求手动配置或注册；保持既有冻结范围。
- 71/100，PF 0/8，MVP 16/16（限定），Gate 0/10；G-05 FROZEN/A-03 BLOCKED、G-01～10 OPEN，生产及正式发行 OFF。不进入 PF-02。

### 正式发行工作（暂缓，不豁免）

G-05 恢复须重新获得独立图形 VM 范围与信任交接、真实产品逐次 Polkit 授权、完整锁内事务和生命周期验收；正式发行还需独立 signer/见证/可信时间/撤销/高水位、COSMIC L3 与 G-01～10 全部适用 Gate 的独立批准。G-02/G-08 外部 WORM/物理 DR 等真实验收不因调整优先级而取消。不得用产品功能 DONE 替代任一发行门禁。旧优先级及完整证据见 [冻结前固定路线](https://github.com/kunlong-luo/lanveriq/blob/9cfc139c31a773ff600238cf6de76ef17ed484f6/docs/planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)。

## 开发/文档治理

- 每阶段先核对同一功能 SHA、准确 GitHub Actions job 状态与原生负测，再更新 [专项验收报告](../development/)、[当前状态](../CURRENT_STATUS.md) 和 [Gate 清单](release-gap-register.md)；历史失败不能改写为从未失败。
- 旧 [2026-11-24 路线图长版](https://github.com/kunlong-luo/lanveriq/blob/80a743739b32333881b926c0f63e953299ad1ba7/docs/planning/linux-v01-reuse-first-delivery-path-2026-11-24.md) 的 L2B-1～26 行动细节通过 Git 历史与每项专题继续可追溯；本文删除重复段落不是删除功能或验收证据。
- 真实上线需满足 [L1/L2/L3 验收矩阵](../testing/linux-desktop-installer-acceptance.md)；禁止将 L1 设计、L2 受控运行或自评分替代 L3/法务/独立发行批准。

**v0.1 NOT RELEASE READY。真实联网、采集、远控、自动恢复、CA 签发 OFF。**
