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
| PF-01 | 安全设备注册工作流：Web 管理员发起、GPUI 配对/CSR、服务端审核/激活状态 | MVP-10/13/16 | 复用 PendingEnrollmentService、ReviewedDeviceCertificateRegistrationService、DeviceActivationService、原生 CSR；隔离一次性 token→CSR→测试签名→pending→activation；过期、重放、跨组、错证书/设备拒绝；无生产 CA、真实注册或宿主安装 | BLOCKED（部分源码已提交，联合验收未完成；仍为唯一下一项） |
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

### 当前交接（覆盖更新，不累积日志）

- 2026-12-02 PF-01：基线 [2113fb66](https://github.com/kunlong-luo/lanveriq/commit/2113fb66818d50645134fa2777c133e60e7a5be1) docs #46790122267、Next #46790122263、RD-2 #46790122251、preview #46790122366 全 SUCCESS；[19aa1aec](https://github.com/kunlong-luo/lanveriq/commit/19aa1aec8a4b163295930fb4ea5fb415c0e1d3a6) 12 项 CI 全 SUCCESS。实际 [browser #46789938849](https://github.com/kunlong-luo/lanveriq/actions/runs/46789938849) job 143149495653（Chromium 登录、真实 UI 签发/审核/登记、同 Rust UUID 激活、logout）；[native #46789938765](https://github.com/kunlong-luo/lanveriq/actions/runs/46789938765) job 143149516530（实际 GPUI 明确同意→一次 Rust TLS、登记/验证叶/激活）；core #46789938903 SUCCESS。两者分别验收，不是同一次浏览器+GPUI。Linux #46789938797 三 jobs SUCCESS（143149624040、143149624341、143151954090），旧 #46787376619 cross-runner FAIL 保留；新隔离恢复 PASS 不关闭 G-08。e837fecb 假回复 X11 #46788180849 上次查询仍 IN PROGRESS。[固定上一版交接](https://github.com/kunlong-luo/lanveriq/blob/2113fb66818d50645134fa2777c133e60e7a5be1/docs/planning/linux-v01-reuse-first-delivery-path-2026-11-24.md) 保存证据与历史失败。
- [4ac07eb6](https://github.com/kunlong-luo/lanveriq/commit/4ac07eb6746e828ac952c1f58fb241983930f4a4) 实现可复用 Rust Linux pending custody：首次 CSR 创建完成同步原密钥、CSR、bundle/parent；pending-device.json 采用严格嵌套 receipt+CSR SHA256（合成旧格式无迁移；普通运行从未开放）；owner/mode/非 symlink/单硬链接/尺寸及 OpenSSL 原 CSR/本地私钥公钥匹配；独占 staging→hard-link 无覆盖→删除 staging→目录 fsync。中断残留、缺失/坏回执、错密钥不重试/重建；reopen 仅历史 pending 观察（不是远端当前状态或激活授权），不联网。CI example --inspect 独立进程重开并比较原 key/receipt 内容；增加错密钥、重复保存、残留和 symlink 负测。仅隔离 owner-private 文件边界，不防同 UID 攻击，不是硬件密钥或完整崩溃恢复/已激活身份仓库。
- [b796b63a](https://github.com/kunlong-luo/lanveriq/commit/b796b63a9e54b4a2accbc3277fcccad91fc36cb1) 将原 native workflow 升级为同一隔离 runner 的真实 Chromium+GPUI：复用两条已验路径、两个独立显式开关，Web 签发/清除凭据→原生明确同意→真实 Rust→独立进程重开→Web 审核登记→本地验证公有叶→同 UUID mTLS 激活→登出，必须出现 combined PASS marker；没有新增普通路由/宿主授权。首轮 Agent #46793873153 与 Polkit #46793873348 FAIL 均停在 rustfmt（未执行后续业务测试），[f7ebe3ee](https://github.com/kunlong-luo/lanveriq/commit/f7ebe3ee94501bd7a937c62641ed9d0d398a7580) 应用 CI 十二段格式 diff；RD-2 #46794021543 SUCCESS；最新 [Agent #46794021704](https://github.com/kunlong-luo/lanveriq/actions/runs/46794021704)、[core #46794021546](https://github.com/kunlong-luo/lanveriq/actions/runs/46794021546)、[browser #46794021525](https://github.com/kunlong-luo/lanveriq/actions/runs/46794021525)、[combined #46794021508](https://github.com/kunlong-luo/lanveriq/actions/runs/46794021508)、Polkit #46794021556、Linux #46794021557、CSR #46794021805、custody #46794021580、GPUI boundary #46794021947、APT #46794021663 尚待确认；格式修复后 Agent #46794021704 FAIL（81 PASS / 1 FAIL；新增 pending custody 保存有效 CSR/key 时 UnsafeBundle，job 143163466574）。[cf6db54a](https://github.com/kunlong-luo/lanveriq/commit/cf6db54a2240df1558bdb0dd29c6fc58eb36d99d) 将 OpenSSL CSR 验证与公钥提取分开，避免诊断混入比较；根因推断与修复尚待 CI 确认。修复后 Agent [#46794280784](https://github.com/kunlong-luo/lanveriq/actions/runs/46794280784)、core #46794280773、combined #46794280963、RD-2 #46794280860 等待验；不把启动/取消/格式修复当功能通过。
- **PF-01 BLOCKED，下一步**：核实新 Rust custody 与 combined CI，修复真实失败；完成普通 GPUI 安全输入、可复用证书导入/已激活身份持久化及不确定事务协调（不能直接复制 Python fixture 到宿主），补双组、过期、错 issuer/leaf、CSR notice/expiry、OpenAPI/分页。普通产品真实注册、完整本机流程及独立 L3 NOT RUN；只在图形闭环、CI、独立环境及批准齐备后一次集中本机观察。无本机操作，不进入 PF-02。
- 71/100，PF 0/8，MVP 16/16（限定），Gate 0/10；G-05 FROZEN/A-03 BLOCKED、G-01～10 OPEN，生产及正式发行 OFF。前一文档提交 c508346b docs #46794177086、Next #46794177191、RD-2 #46794177270、preview #46794177266 SUCCESS；本次文档提交自身 CI 未核实。

### 正式发行工作（暂缓，不豁免）

G-05 恢复须重新获得独立图形 VM 范围与信任交接、真实产品逐次 Polkit 授权、完整锁内事务和生命周期验收；正式发行还需独立 signer/见证/可信时间/撤销/高水位、COSMIC L3 与 G-01～10 全部适用 Gate 的独立批准。G-02/G-08 外部 WORM/物理 DR 等真实验收不因调整优先级而取消。不得用产品功能 DONE 替代任一发行门禁。旧优先级及完整证据见 [冻结前固定路线](https://github.com/kunlong-luo/lanveriq/blob/9cfc139c31a773ff600238cf6de76ef17ed484f6/docs/planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)。

## 开发/文档治理

- 每阶段先核对同一功能 SHA、准确 GitHub Actions job 状态与原生负测，再更新 [专项验收报告](../development/)、[当前状态](../CURRENT_STATUS.md) 和 [Gate 清单](release-gap-register.md)；历史失败不能改写为从未失败。
- 旧 [2026-11-24 路线图长版](https://github.com/kunlong-luo/lanveriq/blob/80a743739b32333881b926c0f63e953299ad1ba7/docs/planning/linux-v01-reuse-first-delivery-path-2026-11-24.md) 的 L2B-1～26 行动细节通过 Git 历史与每项专题继续可追溯；本文删除重复段落不是删除功能或验收证据。
- 真实上线需满足 [L1/L2/L3 验收矩阵](../testing/linux-desktop-installer-acceptance.md)；禁止将 L1 设计、L2 受控运行或自评分替代 L3/法务/独立发行批准。

**v0.1 NOT RELEASE READY。真实联网、采集、远控、自动恢复、CA 签发 OFF。**
