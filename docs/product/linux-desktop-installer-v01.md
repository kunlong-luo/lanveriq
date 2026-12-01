# Lanveriq Desktop — Pop!_OS 24.04 installer and local manager (v0.1)

**PRODUCT DESIGN BASELINE · 2026-11-27 · offline source preview / real device deployment NOT APPROVED**

**2026-12-01 维护者决定：G-05 开发专项 FROZEN；发行门禁 OPEN，A-03 BLOCKED。** 冻结基线 [9cfc139c](https://github.com/kunlong-luo/lanveriq/commit/9cfc139c31a773ff600238cf6de76ef17ed484f6)，保留末尾 99d67a6a 八项 CI 成果与全部历史失败、原生锁内 OCI scope。真实图形 VM、逐次管理员认证、完整系统事务锁、联合 GPUI install/upgrade/remove、独立 L3 NOT RUN。暂停新增安装器正向集成及重复 LAB；不得启用 broker、安装动作、生产或发行。恢复条件仍为末尾具名 VM/隔离网络/快照/实验签名/操作者/授权范围交接及原全部退出要求，须另获批准。当前开发顺序改为[产品 PF-01～08](../planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)，本规范后续历史“下一步”均非当前任务。

**2026-11-28 技术调整：** [ADR-0014](../architecture/adrs/0014-gpui-desktop-candidate.md) GPUI 原生只读功能及 KDE/X11 12/12 所有人验收已通过；源码切换至唯一 apps/desktop，迁移后 CI PASS，本机 MVP-08 DONE。旧 Tauri 描述仅为历史；安装权限不变。

**MVP-08 Tauri 历史尝试（前端 L1 PASS，原生 APT 审计 FAIL，本机未验）：** 客户端优先，七入口工作区（概览、安装向导、服务器与配置、设备注册、Agent 服务、安全与诊断、关于），复用原只读检查、草稿、安装审核与诊断；无真实连接、凭据导入、注册、安装、启停。未核验显示未知，敏感动作禁用，紧凑窗保留可见导航。现有 [任务账本](../planning/local-mvp-tasks.md) 管理 MVP-08～16、前置条件、CI/本机退出验收。

> **2026-11-23 源码进度（L1 构建已通过，安装功能仍不存在）：** 已在 apps/desktop 新增 React/Tauri 2 预览向导和只读本机检查，但图形化真实安装、签名包、polkit broker、更新/卸载仍没有实现。不要把源码预览等同可下载的桌面客户端；详见 [首个功能阶段](../development/desktop-tauri-first-source-2026-11-23.md)。

## Goal

Ordinary users receive a **single verified desktop installation experience** with no requirement to install Rust, Node, Cargo or Gradle, edit TOML, execute manual shell commands, or understand systemd. Installation and configuration happen through a user-facing GPUI native desktop application; the compiled Rust Agent runs separately as a **systemd system service** when and only when authorized. Closing the desktop GUI leaves an already authorized Agent service running. There is **no permanent GUI, Dock/taskbar icon, tray icon or desktop-session background process** after the installer closes; the app remains discoverable in the applications menu or an administrative system-management entry and can be reopened deliberately. No secret/silent installation, concealed system process or anti-uninstall behavior.

Current state: a GPUI desktop **noninstalling preview** exists; a verified installer bundle, privileged service-install bridge and production signing do **NOT** exist in this repository. The existing unsigned, nonactivating offline Agent .deb is **not** a product installer and must not be distributed or installed as a released application.

## Deliverable boundaries

| Part | Intended responsibility | Must not do |
| --- | --- | --- |
| GPUI desktop manager (planned) | First-run welcome, signed package identity, privacy notice, host compatibility, administrator consent, installation/configuration progress, status, diagnostics, update/uninstall screens | Root GUI, systemd daemon, persistent tray process, unattended service start, collection, remote desktop |
| Audited OS authorization bridge (planned) | Narrow fixed PolicyKit/polkit-mediated package/config/systemd operations after explicit consent, verify fixed paths/versions and signature | Arbitrary shell/argv, generic root IPC, hidden privilege elevation, executable packages from arbitrary URLs |
| Rust Agent (existing idle-only code) | Independent system-level systemd service; offline safe idle lifecycle, logs, OS-protected local state | Depend on the GUI being open, auto-enroll, auto-upload, collect, issue certificates, control remote sessions |
| Next.js web console (existing disconnected preview) | Future central administrator management, access control and device fleet reporting after separate approvals | Replace the local privileged installer or be bundled as desktop privileged service |

Implementation layout **proposal only**: apps/desktop for the GPUI native Rust GUI; apps/agent remains independent; a narrowly scoped install broker should be packaged and audited separately only if genuinely necessary. Do not create a competing apps/web-next or reuse obsolete web Vite runtime.

## User journeys and screen states

1. **Obtain:** authorized distribution presents signed version/hash, supported amd64 Pop!_OS 24.04 and local package source. If signature/version/OS/architecture is unrecognized, block with an actionable error; no silent download or insecure fallback.
2. **Welcome and permissions:** explain what the Agent will do **now** (idle/offline only) and what is explicitly not enabled (real enrollment, capture, networking, remote control). Link notice, data-retention options, administrator authorization and support information. Consent checkbox is off by default, and denial ends without install/start.
3. **Preflight:** read-only checks of OS/architecture, conflicts with old /usr/local/manual install, existing package/service/drop-ins, disk space, already-held configuration, and relevant systemd/PolicyKit support. If unexpected state, stop and explain rather than overwrite or remove.
4. **Install and configure:** after explicit authorized action, a limited broker validates the exact signed package and approved package owner, installs in package-managed paths, atomically writes only non-secret whitelisted settings, and respects retained state. No plain-text private key import into GUI; OS custody separate.
5. **Service choice:** show **not started** as the safe default while gates are open. In a **future separately approved build**, present distinct opt-ins for initial service start and startup on boot. Neither action can be inferred from general installation consent. The systemd service remains independent of the desktop GUI.
6. **Finish:** close the window. No tray/taskbar/Dock residency or login autostart. Manual reopen shows package version, installed/stopped/running/failed/permission-required state, last local check, clearly disconnected/not-approved features, and approved actions. No invented successful connection or active device count.
7. **Maintain:** provide on-demand diagnostics with redacted journals, explicitly authorized update/rollback, and uninstall with stop/disable, audit, revocation and separate retention choices. Default uninstall retains sensitive local data for operator/legal review; destructive purge requires its own recorded authorization.

## Failure and adversarial states

- Cancel consent, reject admin auth, missing polkit, unsupported host, invalid signature/hash, modified .deb, wrong package owner, path/symlink/drop-in substitution, untrusted source, stale service manager, existing /usr/local legacy binary or version downgrade: **no enable/start and no partial trusted state claim**.
- Service failed/inactive/disabled must be accurately displayed. Do not equate package presence, systemctl "loaded", and running healthy Agent; no fictitious connection to server.
- Installation interruption/failed update must return to inspectable state; never delete SQLite WAL, local certificates or operator-owned configuration by cleanup scripts. Recovery paths need explicit authorization and tests.
- Restricted privilege operations must have allowlisted actions/paths, deny arbitrary arguments, have scope/time-bound polkit approval and record audit metadata without secrets. A normal user must not acquire root operations via a GUI IPC layer.
- Notifications and accessibility: user can review effective permissions and uninstall at any time; keyboard navigation, screen-reader labels, COSMIC focus behavior, 100–200% scaling, 1366×768 and mobile-size/window overflow acceptance. No hidden-only settings.

## Packaging and lifecycle design

- Candidate shipping outcome: **one double-clickable, signed package** installs the desktop manager and delivers/references the audited Agent package. Exact subpackage dependency, PackageKit/polkit integration and final update format are pending prototype + target-OS acceptance; do not claim the current .deb already implements this.
- Use native dpkg/systemd rather than writing a daemon manager. The Agent executable uses package-managed /usr/bin; unit uses /usr/lib/systemd/system. Installation alone must not enable or start it before release gates. No maintainer hooks that silently auto-enable.
- Long-running Agent should be resilient to COSMIC logout and GUI closure, but systemd restart/automatic recovery policies are separately gated; existing idle unit's Restart=on-failure is a controlled template, **not** authorization for production self-recovery.
- Configuration is schema-versioned, safe-by-default, bounded, nonsecret; privileged state belongs to OS-protected paths and existing custody strategy.

## G-05 专项：普通用户一键安装（2026-11-30，设计与源码研发范围）

维护者已授权独立推进 G-05，不改变 MVP-01～16 的限定结项，也不授予正式发行、真实宿主安装或生产运行权限。本节细化 ADR-0013/0014 的产品目标；实现决策需接受安全审查，发行门禁以 [LIVE-GAP](../planning/release-gap-register.md) 为准。

### 用户路径与可信首次引导

拟采用 **GPUI 管理器 + 独立 Rust Agent + 固定动作系统 broker + 原生签名 APT 仓库**，不引入第二套 GUI、包管理器或后台运行时。用户只需从已批准可信入口获取管理器，打开安装向导、阅读一页明确告知、选择安装并完成系统原生管理员认证。安装后显示真实版本、已安装/未启动及后续配置入口；不需要 Rust/Cargo/Node、终端、手填包路径或手改配置。不把系统权限对话框或必要的首次可信来源建立伪装成无交互安装。

- **首次引导是独立边界**：发行者身份、接收端预置或经独立批准渠道取得的专用 Signed-By keyring、撤销/可信时间及防回退高水位须先被验证。不得由未知来源的 GUI/.deb 自行注册信任根后认证自身，不以 HTTPS 下载、同源摘要、dpkg 安装成功或 Polkit YES 代替发行许可。候选交付采用获批 OS 软件中心/原生包管理器的认证入口；具体接收端预置和发行托管方式尚待独立批准。普通双击裸 .deb 不自动验证 APT 仓库签名，不能当成完整安全引导。
- **管理器引导与 Agent 安装分离**：管理员通过获批原生软件安装入口建立最小管理器/broker 安装信任；随后普通权限 GPUI 向导通过固定系统 D-Bus 接口请求 Agent 安装。管理器包不得依赖 Agent 导致未经其单独确认就安装；broker 不具备自动启动/启用 Agent 的安装副作用。实际包名、依赖、签名根和发布仓库待审；现有 preview 包名/锁和测试政策不重命名、不发布。
- **一次事务，一次授权**：明确安装目标及版本，系统认证成功后才提交经重新核验的固定事务，结果必须由实际包状态和签名来源复核；认证取消不安装。进入安装后不能假定取消会原子撤销 dpkg；以真实状态显示进行中/待恢复/完成，任何不确定状态拒绝继续修改。结束后独立选择配置、启动与开机自启；默认全部未授权。

### Broker 开发合同（拟议，非可部署政策）

| 边界 | 约束 |
| --- | --- |
| GUI | 仅普通权限、现有安装向导与服务/诊断页；显示固定操作、来源、版本、权限、数据保留及事务状态，不接受任意命令、路径、URL、环境或管理员密码。 |
| OS 调用主体 | 系统 D-Bus 真实 sender 及内核 UID/PID、进程生存期、活跃 logind 会话；root 侧验证，拒绝非活动会话、主体消失/变化、跨主体复用；逐动作 Polkit 认证，无保留授权/隐含授权。 |
| 发行权威 | 发行信任和独立高水位/可信时间先于事务并在授权后再次核验；APT 原生验签及版本比较、固定仓库/包身份和精确工件；缺失、撤销、过期、降级或源/工件变化拒绝。Polkit YES 不能覆盖该边界。 |
| 最小权限 | install、upgrade、remove 分离；另行审查恢复、配置及固定 Agent systemd 生命周期操作；只使用受审 OS 包管理/服务 API，不暴露 shell、任意 argv、任意包名或通用 root IPC；不复制现有 OCI ReviewLab、恶意规则、测试锚点或 test-only broker 到宿主。 |
| 事务和审计 | 单事务锁、一次性请求绑定动作/主体/目标/证据；持久化未决记录和重放拒绝；认证与执行之间复核、仅在可取消边界取消、失败或重启后先检查真实 dpkg/systemd 状态；禁止自动清除未决事务、未知配置或既有密钥/SQLite。审计只保留必要动作、版本、结果和关联标识，不记密钥/口令。 |
| 数据及生命周期 | Agent 独立 DynamicUser/systemd；安装结束未启动且未启用；明确告知，启动/自启另行授权。默认卸载留存配置和数据，安全停止/禁用须核验，清除数据独立授权，禁止任意版本回滚；获批恢复仍满足独立高水位，不以降级绕过。 |

### 实施顺序与实际退出证据

1. **G-05.1**：核实既有源码/CI、明确首次引导、实际签名/时间/高水位托管责任和最小 broker 契约；本次文档启动。获批外部发行信任尚未建立。
2. **G-05.2**：复用当前 GPUI archive audit、Agent 非激活原生包和 apt-secure，开发受审候选交付链及产品 broker 源码；测试与正式信任分离，优先使用现有隔离 OCI 和固定动作 CI。真实产品 broker、双版本事务、断电/中断恢复、签名来源与高水位负测均需新增实际联合证据，当前 NOT RUN。
3. **G-05.3**：GPUI 向导接入固定接口，仅在受审隔离环境走安装→真实包状态→升级/恢复→卸载保留数据；用原生系统权限对话框验证拒绝、取消、伪造主体、重复请求和签名/版本替换。没有产品 broker 时不打开安装按钮；不重复已有分层 PASS 冒充本轮联合验收。
4. **G-05.4**：独立批准真实签名/托管、设备与操作者范围后，进行具名 Pop!_OS 24.04 实机流程及 COSMIC/Wayland 发行 L3；KDE/X11 是既有本机开发主会话，不能替代 COSMIC L3。单次 GUI 验收汇总为脱敏报告，不要求普通用户编译/逐条命令。真实宿主安装、发布、生产权限均未批准，G-05/G-09 OPEN。

### G-05.2 实施记录（2026-11-30，隔离源码，待 CI）

- 基线 [48263283](https://github.com/kunlong-luo/lanveriq/commit/48263283c97988668344e8774ea5be1977f44bcf) 的源码预览 #46399584913、RD-2 #46399584889 SUCCESS；[docs #46399584850](https://github.com/kunlong-luo/lanveriq/actions/runs/46399584850) FAIL，实际日志为 CURRENT_STATUS 超过 LIVE 预算；[Next #46399584919](https://github.com/kunlong-luo/lanveriq/actions/runs/46399584919) FAIL 于文档检查步骤（原日志读取失败）。缩短 LIVE 状态，保留原失败，不修改验证上限。
- 既有 [固定动作签名 APT OCI #46229663324](https://github.com/kunlong-luo/lanveriq/actions/runs/46229663324)、[systemd #46228305005](https://github.com/kunlong-luo/lanveriq/actions/runs/46228305005)、[GPUI #46238570026](https://github.com/kunlong-luo/lanveriq/actions/runs/46238570026) 已复核 SUCCESS（历史分层）。本轮直接扩展既有 networkless OCI package transaction：固定 dev0→dev1 签名 APT 升级、独立升级 grant、实际 dpkg 版本和固定 ELF/unit 摘要、留存数据、拒绝同版重复升级；复用既有 prior repack（同 ELF，不是不同源码版本）。未新增产品 Polkit policy、root 运行入口、GUI 权限或正式包。
- 修复既有 OCI 事务对包操作异常直接记 failed 的不安全语义：APT update 明确失败时尚未调用安装；实际 APT mutation 或最终状态未知时保留持久 executing 预约，拒绝同/新请求。新增真实 dpkg frontend lock 导致的 APT 安装失败、服务重启后新请求阻断测试，不宣称真实 dpkg 中途崩溃或可恢复。所有新测试 PENDING，尚无 PASS；独立发行根、高水位、可信时间、正式产品 broker、授权宿主 L3 仍 NOT RUN，G-05/G-09 OPEN。

### G-05.2 产品事务核心（源码候选，2026-11-30）

新增 [Rust transaction coordinator](../../apps/desktop/broker/transaction.rs)，与现有 OCI Python fixture 分离，不复制或部署 ReviewLab、不引入第三方依赖。仅内部固定 Install/Upgrade/Remove；由未来受审服务端 adapter 获取真实 D-Bus sender、活跃 logind、已独立验证的发行证据、原生版本/包状态、数据留存摘要。核心绑定计划 ID/动作/主体/发行与实际状态；授权前、授权后和持久预约后复核，调用原生事务前必须预约，核验实际安装状态及保留数据后才能 commit；任一不确定结果保持未决。平台 port 明确要求原生锁/防替换、持久原子预约和独立信任，不以结构体或 mock 当成真实认证。当前无 adapter、D-Bus 服务、政策、包、GUI 接线或生产调用方；六组 fake L1 测试与独立编译 CI 已通过（下方精确 SHA/run），产品核心真实 adapter 联合 L2/host L3 NOT RUN。新增 [source-only CI](../../.github/workflows/desktop-broker-core.yml) 避免仅改此核心就重跑已有大型 GPUI/OCI jobs，不取代联合 L2。

基线 f8d8624c 的 [RD-2 #46400443621](https://github.com/kunlong-luo/lanveriq/actions/runs/46400443621) SUCCESS；文档修复 db9c05d4 的 docs #46400379915、Next #46400379979、RD-2 #46400379867、源码预览 #46400379929 SUCCESS。精确功能 [f8d8624c](https://github.com/kunlong-luo/lanveriq/commit/f8d8624c334664ebd717a1399f9127dcc204937e) [Polkit/APT #46400443615](https://github.com/kunlong-luo/lanveriq/actions/runs/46400443615) SUCCESS：job 141785371487 原始日志确认真实签名 install/remove、取消、留存、错签/篡改拒绝、dev0→dev1 同 ELF 升级及真实 dpkg frontend lock 失败，重启后拒绝未决与新 grant。非中途断电/实际恢复或不同源码升级。GPUI #46400443741 依赖审计、供应链 jobs SUCCESS，candidate job 仍进行中。前次 febc53da docs #46400334899/Next #46400335236 FAIL 保留，修复后 CI SUCCESS。新增产品核心精确功能 [e1981410](https://github.com/kunlong-luo/lanveriq/commit/e198141081ffcb1278f7d8f219834859ef461eb8) [broker L1 #46401066711](https://github.com/kunlong-luo/lanveriq/actions/runs/46401066711) SUCCESS，job 141787365837 的 rustc library 与 tests 均通过，原始日志 6 passed/0 failed/0 ignored；同 SHA docs #46401066707、Next #46401066654、源码预览 #46401066589、RD-2 #46401066650 全部 SUCCESS。无产品 runtime/签名或真实宿主验收，不加分。下一步优先受审的真实 OS/发行验证 adapter 与持久事务存储接线，而非再造密码学或安装器。

### G-05.2 产品持久事务接线（2026-11-30，源码候选）

将核心分为 SystemOperations / Ledger 两个端口；[SQLite ledger](../../apps/desktop/broker/ledger.rs) 经 Journaled 真实接入既有 coordinator，不允许 OS adapter 替换其预约与提交。复用 Agent 已锁 SQLx/SQLite/serde_json/Tokio，独立 broker DB，现有 Agent 业务 DB、Cargo.lock、GPUI 依赖不变。非特权 [integration harness](../../apps/agent/tests/broker_ledger_sqlite.rs) 仅借现有 Cargo graph 编译，不进入 Agent 运行时。固定 application_id/schema、WAL/FULL/quick_check、精确 schema、单条原子 INSERT + partial unique index、完整计划等值 commit、未决永久阻断；缺失/不安全模式/错误 schema 拒绝，无自动创建/迁移/清理。未来独立 bootstrap 负责真实 root custody、祖先目录/sidecar 和防替换审核；本源码无宿主机入口、无独立防数据库回退或真实中断恢复。待 CI：真实 SQLite 重开、双连接、计划错配、未决、拒绝不安全路径；OS/Polkit/发行 adapter 仍未接入，产品联合 L2/host L3 NOT RUN。

前一证据提交 [7f651326](https://github.com/kunlong-luo/lanveriq/commit/7f65132631a4b67a99776bc93f0a2e4a7d4f1f59) docs #46401231542、Next #46401231365、RD-2 #46401231315、源码预览 #46401231389 SUCCESS。GPUI #46400443741 四 jobs SUCCESS。6204188d 的 Agent #46402322368 FAIL 于 rustfmt（实际格式差异）；按原检查器输出修复格式，不放宽标准，功能验收待复核。Broker #46402322188 旧核心 6/6 通过，但 SQLx 0.9 拒绝测试初始化的动态 PRAGMA SQL（E0277），真实 SQLite 测试未执行；改为固定 SQL literal，不使用 AssertSqlSafe 绕过。评分 71/100 不变。

### G-05.2 系统身份与授权适配（2026-11-30，源码候选）

持久层验收：功能 [87a627d8](https://github.com/kunlong-luo/lanveriq/commit/87a627d8c4b73dd6659ea1ea10c2e5b3393c2455) [Broker #46402549846](https://github.com/kunlong-luo/lanveriq/actions/runs/46402549846) SUCCESS，job 141792460320 真实 SQLite 集成日志 10/10（6 原核心 + 4 新增），独立核心 6/6；Agent #46402549842、docs #46402549853、RD-2 #46402549857 SUCCESS。先前格式及 SQLx 编译 FAIL 留证。GPUI #46400443741 四 jobs SUCCESS。未证明外部防回退、root 目录托管或宿主安装。

新增 [Linux OS peer adapter](../../apps/desktop/broker/os_peer.rs)，接入 Rust 核心模块；复用系统 busctl/pkcheck、内核 proc 与 logind，不改变 Agent/Cargo.lock/GPUI 依赖。只接受未来服务端真实 unique sender（不是客户端声明），固定原生查询 UID/PID/start ticks、活动本地图形会话、UID 匹配、重复核验；无会话/远程/非活动/root/异常拒绝。固定三个产品动作的非交互 Polkit 观察，YES 仅 OsYesNotApproved，绝不生成 Granted；尚未接入 SystemOperations 的真实发行/包执行，未导出 D-Bus 服务、交互认证或安装权限。四组新增源码/真实 proc 测试 PENDING；实际 system D-Bus/logind 联合、交互 Polkit 与发行 adapter NOT RUN。需在后续隔离原生环境验证 busctl 精确输出和 GPUI 进程实际 logind 会话映射；不能通过环境或猜测会话降级。保持所有生产权限关闭。

### G-05.2 产品固定 D-Bus 协议（2026-11-30，源码候选）

系统身份适配功能 [50c7851f](https://github.com/kunlong-luo/lanveriq/commit/50c7851ff8768dc6b1223b9ec11fbeea8034c55e) [Broker #46403777775](https://github.com/kunlong-luo/lanveriq/actions/runs/46403777775) SUCCESS，job 141796691742 日志独立 10/10、SQLite 集成 14/14（含 4 新身份测试）；docs #46403777671、Next #46403777714、RD-2 #46403777733、源码预览 #46403777683 SUCCESS。实际活动 logind 和交互 Polkit NOT RUN。

新增独立 [Rust zbus 接口库](../../apps/desktop/broker/ipc/src/lib.rs)，复用 GPUI 已锁 zbus 5.19.0，不改变 GUI Cargo.toml/lock 或 Agent graph。候选协议 org.lanveriq.Agent.Package1 固定对象路径、GetCapabilities、PrepareInstall/Upgrade/Remove（均无 caller 参数）；状态明示 release 未批准、不发计划、无 Execute/Cancel/Start/Enable/Purge/通用命令。zbus 直接提取真实消息 header；当前仅验证 sender 存在，不将私有总线 sender 误用于 system bus 查询、不声称身份认证。使用真实 dbus-run-session CI 验证调用/错误参数/不存在方法/introspection；独立候选 lock 先由现有桌面 lock seed 解析且全部 registry 身份与 checksum 必须为其子集，待 CI 后固化精确 lock。没有生产 daemon、激活文件或授权政策；未连接真实 OS adapter/SQLite 执行，保持产品交付门禁。新协议编译/私有总线验收 PENDING；system bus 交互及发行信任 NOT RUN。

### G-05.2 IPC 与准备事务接线（2026-11-30，源码候选）

前轮精确功能 [2ac55f1c](https://github.com/kunlong-luo/lanveriq/commit/2ac55f1c1d81306e59412f99389f27841c93b843) [Broker #46404446778](https://github.com/kunlong-luo/lanveriq/actions/runs/46404446778) SUCCESS，job 141799013130 原始日志固定私有总线测试 1/1 PASS，registry checksum 子集 PASS；docs #46404446544、Next #46404446549、RD-2 #46404446608、源码预览 #46404446604 SUCCESS。将该 CI 输出的 86 包精确 Cargo.lock 固化，仅将已经在其中的 getrandom 0.4.3 加为直接依赖；新 CI 用 --locked，不再自动 seed。未声称产品系统总线或授权已通过。

本轮将固定 D-Bus Prepare 方法接入既有 Rust coordinator 的纯准备阶段，准备仅需 SystemOperations 观察、不需要 Ledger 写入；OS 随机 128-bit ID、单个内存未执行计划、60s TTL、真实消息 sender 绑定、CancelPrepared 仅丢弃所属的未执行计划、过期/错 token/跨 sender 拒绝。默认 backend 仍永久 release-denied，不能构造可执行计划；正向非执行准备只存在 cfg(test) 合成 provider，不接触系统总线/Polkit/真实包或生产数据。真实 private bus 双连接测试计划生成、互斥、取消、重放、Execute 不存在；另测 TTL。无 Execute、daemon、激活政策、root 授权、实际包事务或持久恢复；本轮 CI PENDING。下一步系统总线真实身份/交互认证候选与独立发行信任接线，随后才接 GPUI。

### G-05.2 同连接身份与系统总线 review（2026-11-30，源码候选）

前轮 [79d4dcf7](https://github.com/kunlong-luo/lanveriq/commit/79d4dcf7aed5aaf449050d14a8e6b4643ba1855a) [Broker #46405137133](https://github.com/kunlong-luo/lanveriq/actions/runs/46405137133) SUCCESS，job 141801436956 核心 10/10、SQLite 14/14、IPC 13/13（含 3 IPC 测试），固定 lock 子集 PASS；docs #46405137316、Next #46405137372、RD-2 #46405137186、源码预览 #46405137268 SUCCESS。

本轮 [native zbus adapter](../../apps/desktop/broker/ipc/src/native.rs) 使用实际收到 header 的同一 D-Bus 连接查询 UID/PID，复用内核四 UID/start ticks 检查并再次确认；准备计划必须匹配观察主体。固定 system socket review 注册（不接受 ambient address），typed logind 查询活动本地 x11/wayland 会话和 UID，禁用属性缓存，重复核验；私有总线不会被当作系统会话。唯一产品 backend 仍 Unapproved，真实会话也不能发计划/执行/调用交互 Polkit。新增隔离 OCI 真实系统总线测试，复用既有 Ubuntu 镜像，root/无 logind 的非 root 请求拒绝；测试政策只存在临时容器，无宿主 socket/安装/激活文件。此轮 CI PENDING；实际活动 logind、交互授权、独立发行、产品执行仍 NOT RUN。源码库提供 review 注册但无可部署 daemon，不开放任何生产门禁。

### G-05.2 原生 Polkit 确认候选（2026-11-30）

前轮 [298b9dff](https://github.com/kunlong-luo/lanveriq/commit/298b9dffb1f5244623567e818c0bb956df077023) [Broker #46406008237](https://github.com/kunlong-luo/lanveriq/actions/runs/46406008237) SUCCESS：job 141804405880 核心/SQLite/私有总线/隔离真实系统总线拒绝步骤全部 SUCCESS；docs #46406008223、Next #46406008331、RD-2 #46406008290、源码预览 #46406008302 SUCCESS。无真实活动 logind。

本轮 [typed Polkit](../../apps/desktop/broker/ipc/src/policy.rs) 复用 zbus 同连接 CheckAuthorization，system-bus-name 主体、固定 action，区分拒绝/challenge/dismissed/OS YES 未批准；保留或临时授权结果拒绝。ConfirmPrepared 消费所属未执行计划（跨 sender/重放拒绝），私有 bus 不发 prompt；system review 前后核验完整 Peer，默认 Unapproved 无计划，因此真实用户不会被提示、不会执行安装。新增真实隔离 polkitd 原生非交互拒绝验收，沿用 inert policy，测试专属接口仅 cfg(test)，不部署。CI PENDING；实际认证 agent 对话框、超时/取消交互授权、独立发行根及 APT 执行 adapter NOT RUN。独立信任仍无批准，不能将 OS YES 转为 Granted 或开放 Execute。下一阶段优先完成独立发行证据接线与受限真实 APT 产品执行，再联合 GPUI；不再将单个 review 扩展计作完整安装。

### G-05.2 原生发行双签名证据候选（2026-11-30）

前轮 [228e66d3](https://github.com/kunlong-luo/lanveriq/commit/228e66d3950a4a346b7e450e3dd3160494190797) docs #46406697631、Next #46406697469、RD-2 #46406697400、源码预览 #46406697364 SUCCESS；[Broker #46406697470](https://github.com/kunlong-luo/lanveriq/actions/runs/46406697470) 已核实核心/SQLite/私有总线步骤 SUCCESS，隔离 Polkit 步骤 FAIL：job 141806798012 原始日志容器构建成功，test-system-review.sh 未闭合单引号（exit 2），原生 Polkit probe NOT RUN；修复正则行和重复尾部，新增 bash -n 前置检查，不放宽任何拒绝条件。

新增 [release evidence adapter](../../apps/desktop/broker/ipc/src/release.rs)，复用 gpgv/sha256sum 与已有锁 hex/tempfile。固定候选 package=lanveriq-agent（正式包身份仍待批）、独立 publisher/witness keyring SHA 和精确 signing fingerprint、原生 InRelease/独立 detached 签名、独立 witness digest 精确高水位及有效期、archive digest 与预期 payload 绑定；私有 byte snapshot、拒绝错误签名、同序列不同见证、低序列、过期/未来和不匹配 archive。原生 GPG 合成测试只生成一次性 CI 密钥，使用非可安装字节及合成时间；不是 APT 原生 closure、真实可信时钟/外部托管/撤销在线验证，不转换为 transaction::Release 或 Granted。产品 Unapproved 仍保持，无安装执行或发行信任；CI PENDING。下一步需真实 APT index→archive→ELF/unit 闭环及独立信任 provider 接线；不可用本地候选 anchor 代替外部权威。

### G-05.2 签名索引及原生包审计接线（2026-11-30）

前轮 [ced8a073](https://github.com/kunlong-luo/lanveriq/commit/ced8a073ccd276032bda936409d3c88794b7f52a) docs #46407410050、Next #46407410015、RD-2 #46407410043、源码预览 #46407410033 SUCCESS；[Broker #46407410008](https://github.com/kunlong-luo/lanveriq/actions/runs/46407410008) 核心、SQLite、私有总线含双签名测试步骤 SUCCESS，最终 OCI Polkit 待复核。

在既有 release adapter 上新增 verify_package_candidate：gpgv 验证后输出签名 Release 明文，唯一 SHA256+size 的固定未压缩 main/binary-amd64/Packages 索引，唯一准确包名/版本/架构与 deb SHA256+size。复用 [既有 Agent 原生归档审计](../../apps/agent/tools/linux/verify-offline-agent-deb.py) 的严格 tar 成员/权限/无维护脚本、原生 dpkg-deb 私有提取和精确 unit 验证，候选分支固定 lanveriq-agent、严格 control allowlist、ELF SHA 匹配见证、unit SHA 记录；旧 preview 默认审计及测试不改变。Rust 源码候选仅通过编译期 repo 路径调用既有 Python 审计，非已审核宿主运行依赖。CI 使用真正的 dpkg-deb 生成归档（/usr/bin/true 测试 ELF，不是 Agent 业务程序），原生双签名及索引/ELF/unit 绑定、索引篡改和大小负测。无安装或执行、不验证真实 apt-get resolver/完整依赖或可信时间、撤销/独立托管，不将候选证据转为批准 Release。CI PENDING；下一步应连接已验的实际 Agent 隔离 APT 事务和持久核心，而不是继续重复单层签名测试。

### G-05.3 Rust coordinator + 真实隔离 APT 联合候选（2026-11-30）

[ced8a073 / #46407410008](https://github.com/kunlong-luo/lanveriq/actions/runs/46407410008) SUCCESS，job 141809229297 原始日志核心 10/10、SQLite 14/14、IPC 15/15、原生双签名以及实际 OCI D-Bus/Polkit DENIED 1/1；脚本首轮 FAIL 已保留。索引/归档功能 [71f9ab9e / #46408089110](https://github.com/kunlong-luo/lanveriq/actions/runs/46408089110) SUCCESS；job 141811543500 原始日志核心 10/10、SQLite 14/14、IPC 15/15（含真实签名索引和归档链），OCI D-Bus/Polkit DENIED 1/1。

新增 [Rust OCI adapter test](../../apps/agent/tests/support/broker_apt_oci.rs)，复用原生签名 APT 真实 Agent preview 包、原有 D-Bus/Polkit CI grant fixture 与 SQLx Ledger/transaction core，不新增安装命令或依赖。旧四 case 保留，新增第五个干净 networkless OCI 容器只挂已编译 test binary 与 RO 合成签名/anchor；Rust prepare→reserve→实际 fixture D-Bus→真实 APT→post→commit，真实 dev0→dev1（同 ELF）、remove、保留状态、原生 dpkg lock 失败、Rust ledger 重开阻止旧/新 ID。Rust 侧 peer/授权/见证是合成 CI 适配，实际 OS grant 由下游 fixture 验证，两个 ledger 独立；不等于产品独立信任/真实活动 logind/GPUI/单一生产 broker 联合，未调用新 release::verify_package_candidate，也无实际中途崩溃恢复。CI PENDING；所有产品门禁保持 OFF，G-05 仍 OPEN。

### G-05.3 联合验收回归及下一退出条件（2026-11-30）

[e4e7131e / Broker #46408823030](https://github.com/kunlong-luo/lanveriq/actions/runs/46408823030) SUCCESS；RD-2 #46408823084 SUCCESS。Agent #46408823052 FAIL：job 141814059219 原始 rustfmt diff 涉及 os_peer.rs 和 broker_apt_oci.rs，unit/clippy NOT RUN。按该 CI 精确差异修复 [b2afdbc0](https://github.com/kunlong-luo/lanveriq/commit/b2afdbc094fd0a74c6e5d38e2398dd0596b777c2)，不跳过检查。旧隔离安装 #46408823040 在 package lifecycle 步骤因并发取消（CANCELLED，非 PASS/FAIL），最新精确修复 SHA 的 [Agent #46409282818](https://github.com/kunlong-luo/lanveriq/actions/runs/46409282818)、[Broker #46409282736](https://github.com/kunlong-luo/lanveriq/actions/runs/46409282736)、[隔离真实安装 #46409282796](https://github.com/kunlong-luo/lanveriq/actions/runs/46409282796) 待最终结果。禁止用 docs-only head 代替功能 SHA。

退出条件：先完成上述联合真实安装、升级、卸载及锁冲突，核对 Rust/下游账本和保留数据，Agent 全回归；如果失败按原始日志修复，不增加重复单层实验。GPUI 当前源码 guard 明确禁止 zbus、通用命令及特权操作，不能直接绕过。后续 GPUI 仅接固定非特权 client 协议，按现有安装向导复用布局：能力读取/阻断原因→明确所选动作及影响→准备→确认→单一事务状态→实际结果/需恢复；未知、超时、取消不标成功，不自动重试、不暴露 token/密钥、不附带启用或注册。必须单独审查 GUI 依赖与 guard 最小变更、验证真实 system bus/独立批准与完整产品 broker；在此之前不开放按钮、不交付新安装器。当前无可执行宿主安装或正式发行授权，评分及 Gate 不变。

### G-05.3 联合实际安装 PASS 与只读客户端候选（2026-11-30）

[b2afdbc0 / 隔离安装 #46409282796](https://github.com/kunlong-luo/lanveriq/actions/runs/46409282796) SUCCESS，job 141815774387 原始日志真实 Rust coordinator + SQLx + APT install/upgrade/remove 三次 PACKAGE_COMMITTED，真实 dpkg lock 后 RECOVERY_REQUIRED，账本重开及旧/新 ID 拒绝、下游 grant count 和 retained 检查 PASS，1/1；旧四个 case 同时 PASS。Broker #46409282736、RD-2 #46409282689 SUCCESS；Agent #46409282818 FAIL：format/unit/connection/enrollment PASS，Clippy 12 个 dead_code（job 141815628654）。docs-only 4f5ca919 的 docs #46409474013、Next #46409474025、RD-2 #46409474054、preview #46409473906 SUCCESS。CI grant/peer/witness 合成、同 ELF 升级、双账本，不等于产品完整授权。

本轮删除已被 typed zbus 替代的旧 busctl/pkcheck adapter（仅保留实际复用的 /proc 校验及其测试），不屏蔽 Clippy；将 session path 约束迁到 typed adapter。新增 [只读 client candidate](../../apps/desktop/broker/ipc/src/client.rs)：固定系统 socket、GetNameOwner 后 pin unique owner/UID 0，前后重核，3s 单方法超时，GetCapabilities 唯一调用；未知/权限 true/协议不符拒绝，不激活服务、不执行 Prepare/Confirm 或包操作。私有 D-Bus 真实协议+全部 capability 组合测试；不等于系统 root 服务实测、签名服务证明或 GUI 接入，连接建立需另行整体限时。当前 GPUI guard、依赖及按钮不变，下一步经回归后将只读能力查询作为后台任务接入 GPUI，独立审批后再推进真实操作。新 CI PENDING；71/100，G-05 OPEN，全部生产门禁 OFF。

### G-05.3 GPUI 只读能力查询接入（2026-11-30）

前轮 [45455b71 / Broker #46410132990](https://github.com/kunlong-luo/lanveriq/actions/runs/46410132990) SUCCESS，docs #46410133069、Next #46410133097、RD-2 #46410132981、preview #46410133070 SUCCESS；该 SHA 未触发 Agent unit，补齐跨目录 broker core 触发规则，不以 Broker CI 冒充 Agent Clippy。

本轮共享 [broker_client.rs](../../apps/desktop/src/broker_client.rs)，IPC crate 复用同一源文件；GPUI 安装页进入自动读固定系统 socket 的 root-owned unique service GetCapabilities，手动刷新复用后台任务，页面离开/旧 generation 结果丢弃，6s 展示截止、单 worker 约束，连接阻塞仍可能持续但不累积新 worker。仅显示拒绝/未核验/超时状态；无 Prepare/Confirm/执行/激活或权限 prompt。精确新增 zbus 5.19.0 直接依赖（已有 lock registry entry），更新 lock digest，静态 guard 仅允许精确共享 client SHA256，其他文件仍禁止 zbus；加入篡改和绕过负测。全部受限按钮保持禁用。依赖 graph/GUI 构建/真实宿主状态未验，CI PENDING；不算安装器交付，不开放生产、独立发行或宿主安装。下一步核实新 GUI/Agent CI，完成只读窗口实测与真正产品执行 provider 边界。

### G-05.3 GPUI 接线首轮回归修复（2026-11-30）

[3dfb2463](https://github.com/kunlong-luo/lanveriq/commit/3dfb2463db99ff2c37a1bca260b8b11b5f8fd2cf) docs #46411005972、RD-2 #46411006122、Next #46411006260、preview #46411006057、离线 release-denial #46411006135 SUCCESS。源 guard 与 12 个负测 PASS（#46411006010 job 141821582465 原始日志），但该 run 的直接 rustc 纯模型编译 E0433 FAIL：错误把 zbus 客户端挂到 lib.rs。Broker #46411005984 job 141821582168 在共享 client test 的 PATH 常量 E0425 FAIL，新增测试未执行；原有 core/SQLite 步骤 PASS。修复：保持原纯模型 lib 无外部依赖，固定只读模块移至 GPUI binary main.rs；IPC 测试引用 crate::OBJECT_PATH；补齐 query-boundary 触发路径，不删旧测试或降低 guard。原共享 client 字节与锁不变，未开放任何按钮。Agent/GPUI 构建及完整 OCI 回归待复核；本次修复 SHA CI PENDING。G-05 OPEN，71/100。

### G-05.3 实际桌面 capability 查询及动作范围（2026-11-30）

[3dfb2463 / Agent #46411006181](https://github.com/kunlong-luo/lanveriq/actions/runs/46411006181) SUCCESS（含 Clippy）；[1ebce927 / Broker #46411382104](https://github.com/kunlong-luo/lanveriq/actions/runs/46411382104)、[GPUI query #46411382114](https://github.com/kunlong-luo/lanveriq/actions/runs/46411382114)、docs #46411382324、Next #46411382198、RD-2 #46411382501、preview #46411382129 SUCCESS。GPUI 完整构建及 OCI 重验当时仍 RUNNING。

在现有系统总线 OCI 验收中复用真实 GPUI shared client，以 nobody 进程独立调用固定系统 socket，核对 root-owned 未批准服务、服务未注册/退出后 unavailable；子进程必须真正执行 1 test 且返回精确状态。无新服务激活、宿主 policy 或 package operation。GUI 增加纯模型 PackageReview 三种说明、影响与前置条件（默认保留数据、默认停止、联网注册独立），切换时清除旧 notice、离页重置；不创建真实计划，不请求 Polkit，不伪造事务进度，原实际按钮仍禁用。增加纯模型回归，复用现有 GPUI Kit 组件。CI PENDING；真实窗口、认证对话框、单一产品执行 provider、独立信任托管与发行仍待验收。保持 G-05 OPEN，71/100。

### G-05.3 确认互斥与认证异常收尾（2026-11-30）

[e2b83c1d / Broker #46412144931](https://github.com/kunlong-luo/lanveriq/actions/runs/46412144931) SUCCESS，job 141825522602 原始日志 core 8/8、SQLite 12/12（另 1 ignored）、IPC 14/14（另 2 ignored）、真实系统总线 1/1，nonroot shared client 真实 absent→ReleaseNotApproved→absent 3/3、原生 Polkit DENIED PASS；GPUI query #46412144909、docs #46412145066、RD-2 #46412144998、Next #46412144836、preview #46412145771 SUCCESS。完整 GPUI/OCI 回归当时仍 RUNNING。

修复确认期间可准备第二个计划的空窗：begin_confirmation 原子消费所属 token、再次核对完整 snapshot、进入单一 in-flight 槽；其他 sender/重放/取消/TTL 均不能释放正在确认的槽；明确 review 结果才释放，错误/丢弃 future 保持本进程阻断并返回 REVIEW_UNRESOLVED。系统 review 固定 zbus connection method_timeout 60s，交互 CheckAuthorization 错误时同连接发送 CancelCheckAuthorization，取消响应不是授权或终止证明；单方法超时并非整个认证总时限，真实交互超时/取消 NOT RUN。无实际 package mutation、无可用 provider、无正式授权；内存槽不替代 SQLite 持久预约，真实执行必须由同一可信 provider 使用 transaction::execute。新增状态负测复用现有私有总线 harness，CI PENDING。下一退出仍须完成独立信任/产品执行 provider 与 GUI 联合，不能把 review 当实际安装。G-05 OPEN，71/100。

### G-05.3 单一 Rust 账本直接 APT 隔离候选（2026-11-30）

前轮 [e2b83c1d / OCI #46412145167](https://github.com/kunlong-luo/lanveriq/actions/runs/46412145167) SUCCESS，原生签名 APT #46412144965 SUCCESS；[2acd8fc7 / Broker #46412919480](https://github.com/kunlong-luo/lanveriq/actions/runs/46412919480) 待复核。保留原五个容器用例，新增第六个同一真实 Agent preview 签名仓库的干净 networkless OCI：test-only Rust adapter 直接调用固定 apt-get（原生 Signed-By、精确版本、先 native simulation 核查 Inst/Conf/Remv，不允许其他包或 purge），不启动 Python package 服务，不创建下游 grant journal。实际 Rust prepare/reserve/apply/post/commit + SQLx，核查 3 committed/1 executing、锁冲突、重开后拒绝及数据保留。原生 Polkit 检查 nobody 的真实进程 UID/PID/start 和 CI-only rule，非产品 D-Bus sender/logind/真实同意；保留此前真实 D-Bus 用例。入口只在 ignored test，固定 OCI 标记、无 systemd、RO artifact/anchor/source/binary mounts，无宿主运行入口。Simulation 不是原生锁或最终闭包证明；尚未统一正式 release provider、真实会话、独立批准、生产 broker、真实中途崩溃恢复或 GPUI 执行。CI PENDING，不提高评分或开放权限。

### G-05.3 GPUI 完整回归与直接 APT 格式修复（2026-11-30）

[e2b83c1d / GPUI #46412145169](https://github.com/kunlong-luo/lanveriq/actions/runs/46412145169) SUCCESS（依赖审计、供应链、候选 debug/Release 构建及窗口 CI），不是所有人新版实际 COSMIC/KDE 窗口或宿主安装授权。[2acd8fc7 / Broker #46412919480](https://github.com/kunlong-luo/lanveriq/actions/runs/46412919480) SUCCESS。ce21c1cd 的 docs #46413608076、Next #46413608142、RD-2 #46413607982、preview #46413608043 SUCCESS；[Agent #46413608061](https://github.com/kunlong-luo/lanveriq/actions/runs/46413608061) FAIL（job 141830566058，rustfmt 3 个 hunk，unit/clippy NOT RUN）。按原始日志精确应用三个格式差异，不修改测试逻辑或验收标准。#46413608114 单账本实际 OCI、#46413607976 Broker 当时 RUNNING；本修复提交触发复验，不提前记 PASS。仍需真实独立发行信任、产品 root broker、真实会话逐次授权、完整运行时约束和 GPUI 联合安装；CI 合成授权不可用于宿主。G-05 OPEN，71/100。

### G-05.3 收敛验收及产品执行端准入（2026-11-30）

ce21c1cd 的 [Broker #46413607976](https://github.com/kunlong-luo/lanveriq/actions/runs/46413607976) SUCCESS，直接 APT OCI #46413608114 CANCELLED（新功能提交触发同组取消，不能当 PASS）。格式修复功能 SHA [3f9ec586](https://github.com/kunlong-luo/lanveriq/commit/3f9ec586704878c351d7c9842620d2670b5cd9e8) 的 docs #46414001465、RD-2 #46414001364、Next #46414001406、preview #46414001355 SUCCESS；[实际 OCI #46414001396](https://github.com/kunlong-luo/lanveriq/actions/runs/46414001396)、[Agent #46414001377](https://github.com/kunlong-luo/lanveriq/actions/runs/46414001377)、[Broker #46414001446](https://github.com/kunlong-luo/lanveriq/actions/runs/46414001446) 仍待完成。此处仅更新规范，不触发/取消正在执行的功能验收。

**严格按下列顺序收口，不再新增同类孤立 LAB（当前状态复核：2026-12-01；下方有日期段落均为当时的历史快照）：**

| 顺序 | 单一交付和退出条件 | 当前阻塞 |
| --- | --- | --- |
| 1 | 固定当前功能 SHA，完成直接 APT 单账本 OCI，原始日志确认 3 committed / 1 executing、真实 lock、retained、重开拒绝，Agent fmt/unit/clippy 与 Broker 回归全过；若失败只修原始错误 | **PASS（隔离子项）**：3f9ec586 #46414001396；真实不同 ELF 产品 f079bea6 #46564558122；同仓双签名 3d47a722 #46565339596。非宿主或发行批准。 |
| 2 | 从已验 direct adapter 提取一个受审产品执行候选，固定包身份及根侧路径；真实 native apt resolver/锁内变更边界、全依赖闭包、已装包/ELF/unit/所有启停与遗留状态、完整保留目录、异常后的核验；不得把 test-only OCI marker、nobody process grant 或 preview 包名作为运行时许可 | **部分 PASS**：固定产品名与同仓不同 ELF 单账本已验；共享保留树接线 c2685ffa #46569358065 SUCCESS。实际生产 worker、真实 systemd 正向、锁内依赖闭包/写入者排他、固定根侧 SQLite custody/sidecar 已验隔离，外部防回退仍未完成；不能以 OCI marker 代替 |
| 3 | 独立审批并配置实际 publisher + witness 身份及专用 Signed-By 根，可信时间、有效撤销与外部不可回退高水位；明确签名轮换、过期/失联拒绝、证据来源与保管责任、签名版本/摘要以及独立签收；不得将本仓库、同一 GitHub 管理域、候选时间或 GUI 输入视为独立信任 | 需外部独立审批；CandidateAnchor 是不受信任候选，不能转换为获批 Release |
| 4 | 同一受审 root broker：实际 D-Bus peer/session + 已批准 release provider + 每操作独立 Polkit 同意 + 持久 SQLx ledger + 受限原生执行；单一确认入口使用实际 coordinator；崩溃/断连/失配保留 unresolved，独立人工恢复，不自动重试；root-owned 完整路径及 SQLite sidecar/防回退检查 | PackageApi 默认 Unapproved；当前 ConfirmPrepared 只做 review，SQLite 尚未连接该系统 endpoint；无正式可部署 policy/daemon |
| 5 | 同一候选包/同一运行实例从 GPUI 完成 install→明确已安装且停止→不同实际 ELF 版本 upgrade→remove（保留数据）及取消/拒绝/崩溃/恢复验收；真实窗口、系统认证、服务状态及数据前后对照。先独立批准非生产设备 L3 范围，最终另行正式发行批准 | 现有 GPUI 只读/操作说明；真实活动 logind、认证对话框、宿主和独立 COSMIC L3 均 NOT RUN |

**外部审批交接只需一次完整书面记录：** 发布责任方、独立见证/安全责任方及各自实际公钥指纹和保管域（不得交付私钥）、受审发行源/包名/版本/工件摘要、可信时间/撤销/高水位来源及失联行为、具名验收设备与操作者、允许操作范围及退出/收尾条件。任何缺项继续拒绝；这份清单本身不是审批，也不要求现在生成密钥、安装或配置宿主。该外部批准不能用额外 CI 次数替代。只按现有 G-05/G-09 门禁验收，不新设并行权威或自动加分；71/100，G-01～10 OPEN，v0.1 NOT RELEASE READY。

### G-05.3 单账本实证 PASS 与共享固定操作规划（2026-11-30）

功能 SHA [3f9ec586](https://github.com/kunlong-luo/lanveriq/commit/3f9ec586704878c351d7c9842620d2670b5cd9e8) [单账本 OCI #46414001396](https://github.com/kunlong-luo/lanveriq/actions/runs/46414001396) SUCCESS（job 141832013100 原始日志：真实 Inst/Conf dev0、dev1、Remv dev1、dpkg frontend lock 错误、Rust 直接 APT 1/1；断言 3 committed/1 executing、retained、重开拒绝及无 Python grant DB）；[Agent #46414001377](https://github.com/kunlong-luo/lanveriq/actions/runs/46414001377) SUCCESS（job 141831917445 含 format/unit/Clippy）；[Broker #46414001446](https://github.com/kunlong-luo/lanveriq/actions/runs/46414001446) SUCCESS（job 141831916814 core 8/8、SQLite 13/13、IPC 15/15、系统总线 1/1）。此阶段固定 SHA 验收结束，不再重跑同一实验作为新增证据。

按收口顺序 2 提取 [apt_plan.rs](../../apps/desktop/broker/apt_plan.rs) 纯固定操作计划；产品候选 lanveriq-agent 与隔离 preview 身份使用同一 enum，release.rs 和实际隔离 adapter 复用，固定版本/动作/状态约束和实际 amd64 simulation Inst→Conf、旧版本匹配、精确 Remv，拒绝额外包、purge、错架构、错序列、非法版本。旧 preview dev0/dev1 约束保留；测试移至共享模块覆盖两身份，不新增执行入口或产品批准；实际 native APT 仍仅限 OCI test。源级计划不证明锁内闭包、正式身份批准、可信时间、完整宿主保留目录或授权。新功能 SHA CI PENDING；继续完成产品根侧状态及信任 provider 后才可真实 GUI 安装。评分 71/100，G-05 OPEN。

### G-05.3 共享规划回归与 CI 收敛（2026-11-30）

[5bf8c850](https://github.com/kunlong-luo/lanveriq/commit/5bf8c8506a62e532577b1f12f7f5cf6aba67cc6b) [Broker #46415099628](https://github.com/kunlong-luo/lanveriq/actions/runs/46415099628)、docs #46415099669、Next #46415099541、RD-2 #46415099599、preview #46415099687 SUCCESS；[Agent #46415099683](https://github.com/kunlong-luo/lanveriq/actions/runs/46415099683) FAIL（job 141835666650，apt_plan.rs 和 broker_apt_oci.rs 的 4 个 rustfmt hunk，unit/clippy NOT RUN）。按原始日志精确应用四处格式修复，保留测试与授权边界不变；[直接 APT OCI #46415099612](https://github.com/kunlong-luo/lanveriq/actions/runs/46415099612) 仍 RUNNING，不能据 Broker PASS 替代。为避免同分支后续提交取消耗时实际安装证据，OCI workflow 改为不取消已运行 job，排队的新 SHA 仍需独立核验；容器构建前使用已有 Rust 1.100 fmt 检查，格式错误提前退出，保留所有原有 OCI 验收及 40 分钟上限。该工程调度变更不授予任何权限。当前修复 SHA CI PENDING；产品完整宿主状态、独立发行信任与实际授权仍未完成。评分与 Gate 不变。

### G-05.3 产品根侧只读运行状态候选（2026-11-30）

[a26f0713](https://github.com/kunlong-luo/lanveriq/commit/a26f07137d53ee8bb2f4a2387536f9f509245562) [Agent #46415717333](https://github.com/kunlong-luo/lanveriq/actions/runs/46415717333)、[Broker #46415717386](https://github.com/kunlong-luo/lanveriq/actions/runs/46415717386)、[实际 OCI #46415717119](https://github.com/kunlong-luo/lanveriq/actions/runs/46415717119)、docs #46415717194、Next #46415717265、RD-2 #46415717143、preview #46415717302 SUCCESS。前轮 5bf8c850 #46415099612 亦 SUCCESS（job 141835665781，真实单账本及锁拒绝 1/1）。

新增 [host_state.rs](../../apps/desktop/broker/ipc/src/host_state.rs) root-side 只读候选，复用固定 PackageIdentity、独立 root worker 四 UID 校验、原生 dpkg-query/systemctl 和现有 SHA256 验证器。严格包名/amd64/installed 状态及精确版本，明确原生缺包诊断；拒绝 preview 冲突、未知/半装包、遗留/覆盖路径；当前候选 ELF/unit 按 dpkg 文件归属、root-owned 目录与文件、mode、单硬链接、签名候选摘要核验；systemd 严格读取 Id/LoadState/ActiveState/SubState/UnitFileState/FragmentPath/DropInPaths/NeedDaemonReload/MainPID/ControlPID/Job，要求完整且无重复、inactive/dead/disabled/no job/no PID。缺 systemd/不确定拒绝，不做 daemon-reload、start/stop 或安装。已有 OCI 重用真实 dpkg 缺包+无 systemd 拒绝；纯解析负测。未接到 PackageApi、不能转换成获批 Snapshot；实际 installed/systemd positive、完整 retained 树、历史版本及原生 Debian compare、TOCTOU/锁内闭包、其他 unit alias/drop-in/服务状态与独立可信发行仍待完成。系统输出上限仅在收集后检查；不能称为完整宿主安全证明。新 CI PENDING，所有门禁不变，71/100。

补充源码复核：原 os_peer::verify_kernel 明确拒绝 uid 0（非特权 D-Bus peer），不可复用于 root worker 自身；在后续提交中改为有界 /proc/self/status 四 UID 全 0、拒绝重复/缺失/混合 UID，原 peer 校验不变。OCI 需验证实际 root worker 身份，仍不是正式授权。前一实现 SHA 3e304884 为未验候选，不能据其宣称根侧状态检查可用。

### G-05.3 固定保留目录只读证据候选（2026-11-30）

[3e304884 / Broker #46416662439](https://github.com/kunlong-luo/lanveriq/actions/runs/46416662439) SUCCESS（初版 root worker 调用逻辑缺陷已明确修复）；[97c0137c / Broker #46416770455](https://github.com/kunlong-luo/lanveriq/actions/runs/46416770455)、docs #46416770230、RD-2 #46416770239 SUCCESS。

新增 [retained.rs](../../apps/desktop/broker/ipc/src/retained.rs)：仅观察固定 /etc/lanveriq-agent、/var/lib/private/lanveriq-agent 与受限 DynamicUser alias，不跟随目录内链接、不输出文件内容；Linux amd64 固定 open flags 与 pinned /proc/self/fd 目录子项，无新依赖，使用原生 sha256sum 对已打开 FD 求摘要；记录内容、存在性、UID/GID/mode/inode/时间戳，拒绝混合权限、硬链接、特殊文件、跨设备子项、变化或超限（512 项、256 MiB、12 层、20s 扫描期限及单 hash 5s）。临时匿名 manifest 仅包含摘要与相对名；HostEvidence 接入 retained_digest、前后复核包和 unit、运行目录存在则拒绝。纯临时目录负测和既有 OCI 的两次稳定缺省观察待 CI；不创建、删除、修复或备份任何真实数据。尚未证明原子一致性、同设备 bind mount/ACL/xattr、完整配置中引用的外部凭据路径、真实 DynamicUser 数据树、宿主 writer 排他或持久事务接线；期限为逐步检查，不是整个工作硬超时。候选证据不构成独立授权，G-05 OPEN，71/100。

### G-05.3 原生 Debian 版本与历史包候选证据（2026-11-30）

[3b48f87b / Broker #46417565727](https://github.com/kunlong-luo/lanveriq/actions/runs/46417565727) SUCCESS（job 141844051995 core 9/9、SQLite 13/13、IPC 18/18，retained 内容/权限/链接负测 PASS，系统总线 OCI 真实缺包、稳定 retained、无 systemd 拒绝 PASS）；docs #46417565666、Next #46417565780、RD-2 #46417565964、preview #46417565599 SUCCESS。非真实宿主完整数据保护。

本轮 host_state.rs 增加 inspect_with_history；原 inspect_candidate 仍默认无历史证据。native dpkg --validate-version 与 --compare-versions lt（无输出、固定退出码、C locale、固定选项）检查 Debian epoch/tilde/数字语义，拒绝语义同版本、逆向与非法版本。历史候选必须低于当前 sequence、archive digest 不同、所有摘要非零、payload 绑定一致；精确匹配已安装版本才可核对该历史 ELF/unit 的 root custody、dpkg 归属和摘要，并复查 retained 与 stopped/disabled 观察。未知版本、preview 冲突、downgrade、错历史摘要拒绝；不加入新依赖。新增 native dpkg 单测和复用已有无 systemd OCI 的真实版本比较；CI PENDING。这里的 ArchiveEvidence 仍是不受信任的候选值，未实现独立历史发行保管、原始历史签名有效期/撤销/历史高水位政策、真实旧 ELF 安装或真实 systemd 正向验收；不得把低 sequence 当作当前可安装发行或把历史证据转换为批准。无实际 APT 调用、无 GUI 入口、无 host 安装授权。G-05 OPEN，71/100。

### G-05.3 统一候选证据入口（2026-11-30）

[6923ade1 / Broker #46418346132](https://github.com/kunlong-luo/lanveriq/actions/runs/46418346132) SUCCESS，job 141846739258 core 9/9、SQLite 13/13（1 ignored）、IPC 19/19、真实系统总线 OCI PASS（实际 dpkg ordering，无降级授权）；docs #46418346198、Next #46418346347、RD-2 #46418346131、preview #46418346139 SUCCESS。

新增 [review.rs](../../apps/desktop/broker/ipc/src/review.rs)：单一 root-side 只读候选入口，先验证当前和可选历史原生签名、索引、归档，再用既有历史版本比较和 host_state / retained 检查；返回不可直接构造的 ReviewEvidence，仅只读访问。ArchiveEvidence 字段限制 crate 内，外部不能直接构造或修改归档回执。历史候选同 publisher/witness keyring、fingerprint、候选时钟且独立不同 witness 与低 sequence；保守拒绝轮换或历史过期（尚无批准策略），不等于正式信任批准。复用已有原生 GPG/dpkg 夹具测试组合签名链、篡改索引、重复历史；增加兼容性负测。新 CI PENDING。真实 root/systemd 正向组合、独立批准来源及历史策略、持久 ledger + 原生执行接线仍未完成；PackageApi 默认 Unapproved，无授权转换、无宿主执行或生产门禁变化。71/100，G-05 OPEN。

### G-05.3 认证后复核与持久预约边界（2026-12-01）

[f0562612 / Broker #46424011748](https://github.com/kunlong-luo/lanveriq/actions/runs/46424011748) attempt 1 FAIL（job 141866210890）：core 9/9、SQLite 13/13、IPC 20/20 与统一真实签名链 PASS；最后 Docker build 因 archive.ubuntu.com/security.ubuntu.com HTTP 80 timeout，apt 缺包 exit100，实际系统总线 NOT RUN。docs #46424011803、Next #46424011870、RD-2 #46424011747、preview #46424011840 SUCCESS。已通过 GitHub 触发原 SHA failed-job attempt 2；当时 RUNNING，不能预记 PASS。OCI build 仅增加原生 APT Acquire::Retries=3、HTTP(S) timeout=15、update Error-Mode=any；保持 base digest、包名、签名检查、networkless runtime 与验收断言，不引入镜像/信任替换或降级。Broker workflow 新增 Dockerfile 路径触发。

确认消费令牌后，原生 Polkit review 返回明确结果仍须重读完整 snapshot（包括 peer/release/installed/retained）；状态变化拒绝，观察异常保留进程级确认互斥并返回 REVIEW_UNRESOLVED。私有总线 synthetic 负测覆盖变更和未知。真实 SQLite 复用既有 coordinator，新增 DENIED/CANCELLED/授权中状态变化后的同 ID 重开并提交测试，证明拒绝前不得留下持久预约。SQLite 同步 worker 自有 Tokio runtime，禁止嵌套于异步 D-Bus runtime；未引入 raw YES→Granted、可用产品授权 provider 或新的 OS 执行入口。下一步必须独立审批信任来源，再以同一受审 worker 完成真正 async native auth 与持久执行接线；当前只是已有组件的接缝负测，不是完整产品事务。新 CI PENDING；G-05 OPEN，71/100，Gate 0/10。

### G-05.3 真实 Agent 产品身份候选与签名链接合（2026-12-01）

[c1ccd310 / Broker #46556961972](https://github.com/kunlong-luo/lanveriq/actions/runs/46556961972)、[Agent #46556961765](https://github.com/kunlong-luo/lanveriq/actions/runs/46556961765)、[APT OCI #46556961735](https://github.com/kunlong-luo/lanveriq/actions/runs/46556961735)、docs #46556961783、Next #46556961802、RD-2 #46556961778、preview #46556961664 SUCCESS；原 f0562612 / #46424011748 attempt 2 SUCCESS（首次网络故障保留）。GPUI #46556961722 当时 RUNNING。

修复工件身份断层：复用已有严格 build-offline-agent-deb.sh，显式 --broker-candidate 仅构建固定 lanveriq-agent_0.1.0~dev1_amd64.deb；默认 preview 名/流程不变；必须使用仓库真实 locked Cargo release Agent ELF、相同 exact idle unit、无维护脚本/依赖/配置/启动。复用已有 broker archive audit 与 release.rs native 双签名回归，在原真实 APT CI 同一临时目录生成产品身份候选，核对 ELF 摘要等于真实 release build，再把原样 .deb（核对归档 SHA）送入现有 native GPG publisher/witness、signed index、archive/ELF/unit 与篡改负测。普通 CI 仍保留 harmless ELF regression；不发布、不上传工件、不安装产品包或修改宿主。原 preview 真 APT 单账本仍执行。新功能 SHA CI PENDING；本次签名仍为短期 CI fixture keys，不是独立发行授权；产品身份尚需正式审批，真实不同 ELF 版本升级、真实 systemd/Polkit L3、外部信任托管、正式 broker/GUI 执行仍未完成。G-05 OPEN，71/100。

### G-05.3 发布差距权威同步及下一轮准入（2026-12-01）

[c1ccd310 / GPUI #46556961722](https://github.com/kunlong-luo/lanveriq/actions/runs/46556961722) SUCCESS（完整 workflow，包括 release-license-association；仍为非发行候选）。[fca28bde](https://github.com/kunlong-luo/lanveriq/commit/fca28bde805773fecc304e4af4090f2ed639fbae) docs #46558290309、Next #46558290679、RD-2 #46558290440、preview #46558290335 SUCCESS；[产品工件联合 #46558290429](https://github.com/kunlong-luo/lanveriq/actions/runs/46558290429)、[Broker #46558290526](https://github.com/kunlong-luo/lanveriq/actions/runs/46558290526)、[Agent #46558290323](https://github.com/kunlong-luo/lanveriq/actions/runs/46558290323)、[APT #46558290470](https://github.com/kunlong-luo/lanveriq/actions/runs/46558290470)、[Linux custody #46558290457](https://github.com/kunlong-luo/lanveriq/actions/runs/46558290457) 当时 RUNNING，不预记通过。此轮只更新文档，不打断当前功能验收。

同步唯一 [LIVE-GAP](../planning/release-gap-register.md) 的 G-05/G-09 及下一项退出顺序，旧 Tauri 证据保留历史定位，不再作为现行 GUI。后续 product identity 联合验收须复用同一通过 native GPG/索引/归档审计的真实 .deb 与既有 Rust/SQLx/APT 机制，先只在 disposable networkless OCI 内；不得将 preview 包重命名或用同一 ELF 仅修改版本冒充真实升级。若测试历史/目标实际 ELF 不同，必须各自可追溯源码 SHA/锁定依赖/审计/工件摘要；保留原 preview regression；实际安装、无启动、保留目录、异常锁/恢复证据独立记录。当前产品工件 CI 尚未完成，不实施该功能切换。独立批准条件继续沿用本规范已有一次书面交接清单：真正不同的发行及见证责任域、实际公钥/可信时间/撤销/外部高水位、具名设备及范围；仓库提交、CI 临时 key、聊天“继续”均不是批准。未批准则产品授权入口保持 Unapproved。没有修改源码、评分、Gate 状态或宿主，71/100、0/10、NO-GO。

### G-05.3 同一真实产品工件 + 不同历史 ELF 单账本候选（2026-12-01）

[fca28bde / #46558290429](https://github.com/kunlong-luo/lanveriq/actions/runs/46558290429) SUCCESS（job 142338847522：真实产品包 SHA256 1ed50ac2ef45479093e7aca6b40842bbdc0c9050e94d09210d0a5eb471d74dd4，native publisher/witness/index/archive PASS，preview 单账本实际锁冲突 PASS）。Agent #46558290323、Broker #46558290526、APT #46558290470、custody #46558290457、docs #46558290309、Next #46558290679、RD-2 #46558290440、preview #46558290335 SUCCESS。APT 20 项已有固定历史 cd031894 不同 ELF 的 preview 原生证据；此前缺的是产品身份与单账本联合。2df51421 docs #46558580432、Next #46558580486 FAIL（LIVE-GAP 篇幅超限），RD-2 #46558580430、preview #46558580607 SUCCESS；压缩 LIVE-GAP 只保留状态/退出条件，详细证据留此，不放宽治理检查。

复用既有 pinned 历史 checkout 与 locked Cargo、原生 archive 构建/审计、APT fixture、Rust AptPlan、SQLx 单账本及现有 CI-only native Polkit。原四 + 两个 preview OCI 不变；新增 product direct OCI 仅固定 lanveriq-agent，当前 .deb 原样沿用本 job 已通过双签名验证的工件；历史 dev0 用 pinned cd031894 真实不同 ELF、当前 idle unit 和严格归档审计构造（非历史正式发行包）。RO repo/anchor 中旧/新 ELF 分别绑定，要求不同摘要；实际安装/升级/卸载及真实锁、保留文件与重开拒绝仍执行同一个原有测试。新 APT repository 是另一次临时 CI publisher 签名（同一 archive bytes，非同一 InRelease/witness），产品信任未批准；不是实际产品 D-Bus/GUI/真实 systemd 正向或完整 retained tree 验收。无宿主安装或生产许可。新 SHA CI PENDING；71/100、G-05 OPEN。

### G-05.3 产品联合验收格式修复（2026-12-01）

[bd96ae70](https://github.com/kunlong-luo/lanveriq/commit/bd96ae70274bc58294b08971db0b735fa55083a6) GPUI #46559638723、APT #46559638785、Broker #46559638741、docs #46559638814、Next #46559638713、RD-2 #46559638832、preview #46559638921 SUCCESS。[Agent #46559638856](https://github.com/kunlong-luo/lanveriq/actions/runs/46559638856) job 142343487577 与 [Polkit/产品 APT #46559638735](https://github.com/kunlong-luo/lanveriq/actions/runs/46559638735) job 142343487249 FAIL：均为 broker_apt_oci.rs:393/463 两处 rustfmt，Agent unit/Clippy、产品真实不同 ELF 单账本 OCI NOT RUN；不把其他 APT SUCCESS 算作产品联合通过。严格按原始 rustfmt 输出修复两处格式，无行为变更、无依赖/权限变更；新 SHA 必须完整 CI 复验。已修复上一轮 LIVE-GAP 篇幅问题（docs、Next SUCCESS）。当前仍需实际产品生命周期 PASS 才进入同一 InRelease/witness 证据绑定；不引入额外实验或开放权限。71/100，G-05 OPEN。

### G-05.3 产品不同 ELF 单账本 PASS 与同一签名仓库绑定（2026-12-01）

[f079bea6](https://github.com/kunlong-luo/lanveriq/commit/f079bea6055b7a18057d6938590c6076ace4f4d3) Agent #46564558045、Broker #46564558008、docs #46564558024、Next #46564558047、RD-2 #46564558036、preview #46564558048 SUCCESS；[产品单账本 #46564558122](https://github.com/kunlong-luo/lanveriq/actions/runs/46564558122) SUCCESS（job 142360144872：真实产品归档 SHA256 f650e017b46242210b419a164deb53f0ca5c26d41afdb6d91b39abb36db4d131；当前 ELF c93a683bd714ca23e29a999feb78d09522c5aea081d0a9bf51ecbc5cc753fd40、历史 ELF 7ae5f126457ae4a05aba1a370bd9cf414e39863760da9f2f910c7fb041888511；实际产品 install/upgrade/remove、真实锁冲突、单账本 3 committed/1 executing、保留测试文件及重开拒绝）。真实不同 ELF 的产品隔离生命周期子项 PASS，尚非实际产品授权。

下一步复用真实 APT product repository 本身：CI publisher 同一 InRelease 和 Packages 含历史/当前工件；临时 witness 使用现有 product schema 分别签名 dev0/dev1（序列 1/2、相同候选时钟），独立 RO anchor 固定 keyring、fingerprint、InRelease、Packages、归档、ELF、unit、manifest、signature 摘要；原生 Rust verify_set 在启动 OCI 前真实检查两份归档、双签名、历史绑定，并拒绝错配签名。现有单账本 adapter 在每次观察时重新核验 RO repo 的 index、keyring、manifest、sig，绑定相应 witness 摘要；原 preview 不变，原签名负测仍保留。此为同一仓库字节的 CI 验证候选，不是独立发行保管/可信时钟或实际产品 D-Bus 授权；历史序列 1 的安装仅限既有 disposable 测试，不是允许正式降级。新功能 SHA CI PENDING，正式执行端及实机仍未批准。G-05 OPEN，71/100。

### G-05.3 同仓签名联合 PASS 与真实产品保留树接线（2026-12-01）

[3d47a722](https://github.com/kunlong-luo/lanveriq/commit/3d47a722693b1d8845868a2154edd69d78ed5549) [产品联合 #46565339596](https://github.com/kunlong-luo/lanveriq/actions/runs/46565339596) SUCCESS（job 142362730412：原始日志确认 exact product APT repository and both archives verified by native dual signatures；当前 archive SHA256 3641bf98c9a6ee60af41c38508827736a581d733ec7efb2fed3f85302d90d93f；当前/历史 ELF c93a683bd714ca23e29a999feb78d09522c5aea081d0a9bf51ecbc5cc753fd40 / 7ae5f126457ae4a05aba1a370bd9cf414e39863760da9f2f910c7fb041888511；真实单账本、锁拒绝、数据保留 PASS）；Agent #46565339520、Broker #46565339362、GPUI #46565339518、docs #46565339439、Next #46565339615、RD-2 #46565339332、preview #46565339358 SUCCESS。同仓产品生命周期隔离技术证据成立，不是实际产品授权。

收口顺序 2 的实际差距：旧产品 OCI adapter 只核对 CFG 与 DATA 两个文件，本轮复用同一个 root-side retained.rs（Agent test crate 通过 path 引用；不编入 Agent runtime），产品 direct OCI 每次 observe/verify_post 使用固定 /etc/lanveriq-agent、/var/lib/private/lanveriq-agent 与受限 alias 完整有界目录摘要，新增嵌套合成配置/凭据占位及 outbox 占位、内部非法链接拒绝；升级/卸载/真实锁失败与账本重开均比较同一树摘要。preview 原行为不变。Agent CI 增加共享 retained 触发；对原 scanner 做格式整理，不改变其权限/摘要策略。新 SHA CI PENDING，仍无真实 systemd positive、外部凭据路径/写入者排他及原子锁内状态保证；不把测试数据或 CI root/Polkit grant 当作产品批准。

后续收口重点不是继续制造同类 LAB：根侧产品 worker 与真实 logind/Polkit/独立信任源必须共同接线；PackageApi 仍 Unapproved、GPUI 按钮保持禁用。独立批准资料尚未取得，依本规范既有一次书面交接清单办理；无宿主操作、无正式发行，71/100、G-05 OPEN。

### G-05.3 共享保留树联合验收格式修复（2026-12-01）

[7eebf46d](https://github.com/kunlong-luo/lanveriq/commit/7eebf46d5c3d78b9aecc7f36fdbbb64756a28cea) Broker #46568327570、docs #46568327586、Next #46568327574、RD-2 #46568327605、preview #46568327566 SUCCESS；[Agent #46568327535](https://github.com/kunlong-luo/lanveriq/actions/runs/46568327535) job 142372843472 与 [产品联合 #46568327520](https://github.com/kunlong-luo/lanveriq/actions/runs/46568327520) job 142372844623 FAIL：共同阻塞为 retained.rs:188/217/235 与 broker_apt_oci.rs:470/541 五处 rustfmt。Agent unit/Clippy、完整保留树实际产品 OCI NOT RUN。严格应用原始格式差异，不修改摘要、文件权限、操作范围或授权；新 SHA 完整复验 PENDING。前一 3d47a722 的同仓不同 ELF 单账本 PASS 保留，不代表此次完整保留树验收。完成新 CI 后以实际结果收口，独立发行批准和真实 root broker/GPUI 执行端仍为必要退出条件。无宿主安装/发行；71/100、G-05 OPEN。

### G-05.3 当前收口与交接（2026-12-01）

[c2685ffa](https://github.com/kunlong-luo/lanveriq/commit/c2685ffa2fee9852594e4133662467e701ed302c) [Agent #46569358064](https://github.com/kunlong-luo/lanveriq/actions/runs/46569358064) SUCCESS、[Broker #46569357967](https://github.com/kunlong-luo/lanveriq/actions/runs/46569357967) SUCCESS、docs #46569357982、Next #46569357987、RD-2 #46569358054、preview #46569358289 SUCCESS；[共享完整保留树产品联合 #46569358065](https://github.com/kunlong-luo/lanveriq/actions/runs/46569358065) job 142376313867 当时 RUNNING，不预记 PASS。保留上一轮格式 FAIL→修复证据。不创建新功能 SHA 或重复实验阻塞该验收。

**当前真正未交付**：不是缺少另一套签名/SQLite/预览 APT LAB，而是缺少独立批准的真实 trust provider、可部署并受审的 root-side worker（固定 native executor、锁内变更边界、根侧/账本 custody、真实 systemd 与会话状态）、同一 broker 的异步 Polkit 与持久事务接线，以及 GPUI 的实际确认和反馈。开发可审代码与独立授予运行权限必须分离；现有拒绝式接口不应被包装成可用安装器。完整保留树 CI 结束后只处理真实失败，不因重复通过已有 L2 增加评分。

**一次交接的审批边界**：继续沿用上方外部审批清单。需由维护者明确安排独立发行者、见证/安全审核者、实际密钥保管域、独立可信时间/撤销/高水位及验收设备的范围与责任；候选技术选型可复用 GPGv、Signed-By、Polkit、systemd、SQLx，但不得自签自审、以 CI 临时 key 代替实际信任、自动部署、自动启动或以普通“继续”当授权。先确定非生产实机验收的书面边界，按同一执行端从 GUI 到系统事务联合验收，另行正式发行审核。当前不要求维护者执行命令、提交私钥或开启宿主服务。此为收口文档，不是批准；G-05 OPEN、71/100、Gate 0/10、v0.1 NOT RELEASE READY。

### G-05.3 完整保留树 PASS 与 SQLite 文件保护（2026-12-01）

[c2685ffa](https://github.com/kunlong-luo/lanveriq/commit/c2685ffa2fee9852594e4133662467e701ed302c) [真实产品联合 #46569358065](https://github.com/kunlong-luo/lanveriq/actions/runs/46569358065) SUCCESS（job 142376313867 原始日志：同仓双签名、archive SHA256 08a6ae7abf5475d1d71a02f37700dac35cb64ff9e8bf0c8c8b3fe593aa697b55、不同真实 ELF、3 committed / 1 executing、实际 lock、重开拒绝、shared fixed retained tree evidence unchanged across product lifecycle）。Agent #46569358064、Broker #46569357967 SUCCESS；文档提交 92226906 docs #46569760138、Next #46569760134、RD-2 #46569760160、preview #46569760097 SUCCESS。完整固定保留树在同仓真实产品 OCI 联合子项 PASS；不等同真实宿主排他、systemd 或独立批准。

本轮针对现有产品账本执行端真实差距，复用 ledger.rs / SQLx：记录目录与 DB 的 dev/ino、UID/GID；拒绝路径别名、错误模式、硬链接、不同设备、已存在的不安全 WAL/SHM 与异常 rollback journal；SQLite open/schema 检查后、reserve/commit 前后、Journaled.apply/verify_post 前及后置检查再次验证 custody。真实 SQLite 回归覆盖打开前恶意 sidecar、运行中替换同内容 DB、预约/执行/提交拒绝；不创建第二套账本、无新依赖/自动修复或部署。此为普通文件观察加固，未解决原子 VFS 路径竞态、完整 root ancestor custody、外部防回退、宿主系统锁或独立授权；若提交后复核异常仍返回不确定，不保证已提交行回退。新 SHA CI PENDING。实际产品 PackageApi 仍 Unapproved，独立信任、真实 worker/Polkit/GUI 及 L3 未完成。71/100，G-05 OPEN。

### G-05.3 持久拒绝前移至管理员授权前（2026-12-01）

[5419720c](https://github.com/kunlong-luo/lanveriq/commit/5419720cdc563cb0e331512d6f7c6b1970b9327d) [Broker #46570311302](https://github.com/kunlong-luo/lanveriq/actions/runs/46570311302) SUCCESS；docs #46570311221、Next #46570311343、RD-2 #46570311157、preview #46570311255 SUCCESS；[Agent #46570311329](https://github.com/kunlong-luo/lanveriq/actions/runs/46570311329)、[产品联合 #46570311218](https://github.com/kunlong-luo/lanveriq/actions/runs/46570311218) 当时 RUNNING。保留精确 SHA 验收，不预记完整通过。

复用已有事务协调器和实际 SQLx 账本，新增 Ledger::readiness 只读查询（单 SQLite 读快照，文件 custody 前后核验）：已存在 ID 优先 Replay、其他 unresolved 返回 RecoveryRequired、读失败拒绝；必须在 OS 授权前检查，避免不必要的管理员确认。Available 绝不是许可，授权后完整 snapshot 复核、原子 reserve 及后置核验保持不变。新增实际 SQLite 双连接/重开及 core 调用顺序负测（并发先读 Available 后仍必须由原子预约拒绝）；既有产品 OCI 继续调用同一 coordinator。无新依赖、无新服务、无 raw Polkit YES 转换、无实际 GUI 安装。新 SHA CI PENDING。

此项仅解决已明确的事务交互缺口，不改变独立发行信任审批、真实 root worker 与 native Polkit/GPUI 接线的阻塞；不得继续用独立小实验代替这些退出条件。G-05 OPEN，71/100、Gate 0/10。

### G-05.3 两轮完整回归 PASS 与固定根侧产品账本（2026-12-01）

[5419720c](https://github.com/kunlong-luo/lanveriq/commit/5419720cdc563cb0e331512d6f7c6b1970b9327d) Agent #46570311329、Broker #46570311302、产品联合 #46570311218、docs #46570311221、Next #46570311343、RD-2 #46570311157、preview #46570311255 SUCCESS；[fa024bab](https://github.com/kunlong-luo/lanveriq/commit/fa024bab02ea1d903f4d6a9ecec761166d39be98) Agent #46570672099、Broker #46570672299、[产品联合 #46570672078](https://github.com/kunlong-luo/lanveriq/actions/runs/46570672078) SUCCESS（job 142382233466 原始日志确认同仓双签名、不同 ELF、固定保留树及单账本生命周期），docs #46570672131、Next #46570672200、RD-2 #46570672075、preview #46570672067 SUCCESS。账本 custody 与授权前 readiness 回归通过，仍是隔离证据。

补齐产品 worker 固定账本接缝：候选路径 /var/lib/lanveriq-broker/transactions.sqlite，独立于 Agent DB/保留树；open_product_existing 无外部路径参数、要求共享 native 四 UID root 检查、root:root 全祖先目录且拒绝 group/other write、原有 0700/0600、WAL/SHM 与 dev/ino 约束持续复核。普通 open_existing 不接受该固定路径。复用同一 product OCI 生命周期，在隔离容器内 test-only provision 固定路径并验证缺目录/不安全模式拒绝，后续实际单账本安装/升级/卸载/重开都使用此入口；preview 原行为不变。root 身份核验与 host_state 共用，nonroot peer 验证不变，无新依赖或第二套账本。新 CI PENDING；无正式宿主 DB 初始化、daemon、policy 或执行授权；仍非原子 VFS、外部防回退或真实 root 服务授权。G-05 OPEN。

**下一次推进应以独立信任与真实 worker 接线为主**：在实际独立发行/见证责任域及设备验收范围未明确批准前，不部署该固定路径、不接受 CI 签名或 raw Polkit YES 为产品授权。剩余真实 systemd 正向、native 锁内闭包、产品 D-Bus/GUI 安装及 L3 不得由更多同类 OCI 重复通过代替。71/100、Gate 0/10 不变。

### G-05.3 产品包审计自包含接线（2026-12-01）

[ac094c01](https://github.com/kunlong-luo/lanveriq/commit/ac094c019b2f704f9a137ed8c5ff1c724865ba93) Agent #46574663421、docs #46574663463、Next #46574663384、RD-2 #46574663371、preview #46574663400 SUCCESS；[Broker #46574663380](https://github.com/kunlong-luo/lanveriq/actions/runs/46574663380) 与 [固定根侧产品账本 OCI #46574663413](https://github.com/kunlong-luo/lanveriq/actions/runs/46574663413) 当时 RUNNING；不预记通过。

发现实际部署接缝：release.rs 原使用 CARGO_MANIFEST_DIR 定位运行时源码目录里的 Python audit；产品 root worker 不应执行可变开发检出目录或依赖其存在。本轮复用现有 verify-offline-agent-deb.py、verify-systemd-popos24.py 和 exact idle unit，通过 include_bytes! 在构建时嵌入；已存在的私有 tempfile 目录重建固定相对审计布局，原生 Python -I -B（包括嵌套 unit check），清除环境、固定 PATH 和 cwd；保留 native dpkg-deb、签名/索引/归档严格审计，无第二套解析器。新增 staged exact bytes 与实际 native unit checker 测试，复用真实 product archive/同仓双签名回归；路径过滤包含嵌入源依赖。新 SHA CI PENDING。不涉及正式签名、真实独立 trust provider、系统 Python/原生工具供应链独立审核、宿主安装或授权；私有临时目录不是对恶意 root 的保护。

此项解决不依赖源码目录的产品化前置，不是可部署 broker 或正式执行闭环。固定账本 CI 仍须核实；独立发行/见证/时间/撤销/高水位资料仍未取得，真实 root worker、native 锁内闭包、实际 Polkit 与 GPUI、L3 仍是退出条件。无权限/评分变化，G-05 OPEN，71/100，Gate 0/10。

### G-05.3 现行 GPUI 验收矩阵与一次交接（2026-12-01）

[4b8210c8](https://github.com/kunlong-luo/lanveriq/commit/4b8210c8a3403c0b91576b0d85c0a202aa5c1108) [Broker #46575001443](https://github.com/kunlong-luo/lanveriq/actions/runs/46575001443) SUCCESS（job 142395173940：core 11/11、SQLite 21/21、IPC 24/24；staged_audit_is_self_contained_and_exact PASS；真实系统总线拒绝 PASS），Agent #46575001212、docs #46575001309、Next #46575001248、RD-2 #46575001389、preview #46575001269 SUCCESS。[ac094c01 固定根侧账本产品联合 #46574663413](https://github.com/kunlong-luo/lanveriq/actions/runs/46574663413) 当时 RUNNING；#46575001260 PENDING、签名 APT #46575001430 与 Linux custody #46575001226 RUNNING。不得预记通过。

同步[现行验收矩阵](../testing/linux-desktop-installer-acceptance.md)与[安装入口](../operations/installation.md)：Tauri/WebKitGTK 的历史记录和全部失败/NOT RUN 保留在固定 4b8210c8 Git 文件中；现行矩阵唯一 GPUI，复用真实不同 ELF/同仓/完整保留树/持久账本/自包含审计的确切 PASS 子项，不把 L1/L2 当正式 GUI 或 L3。保留全部未完成的正式签名/真实系统授权/安装/启动/升级/恢复/卸载/重启/独立审核条目。当前不再新增同类 LAB，也不部署未审批的 worker；交接仅沿用本规范一次外部独立审批清单，缺项即拒绝。下一次须核实尚未完成的功能 CI 并处理真实失败，随后基于独立审批的实际责任域与信任来源完成受审 root worker、native 锁边界与 GPUI 端到端；无凭据收集、宿主配置、发行或评分变更。G-05 OPEN，71/100，Gate 0/10。

### G-05.3 收口决策：完整用户流程与正式发行分离（2026-12-01）

[ac094c01 固定根侧账本产品联合 #46574663413](https://github.com/kunlong-luo/lanveriq/actions/runs/46574663413) SUCCESS（job 142394034744 原始日志：fixed root-owned product ledger through lifecycle and reopen、shared fixed retained tree evidence unchanged）。[4b8210c8](https://github.com/kunlong-luo/lanveriq/commit/4b8210c8a3403c0b91576b0d85c0a202aa5c1108) 原生 APT #46575001430、Linux custody #46575001226 SUCCESS；[自包含审计联合 #46575001260](https://github.com/kunlong-luo/lanveriq/actions/runs/46575001260) job 142396185935 当时 RUNNING，不能预记通过。文档 SHA 36fd1622 docs #46575445305、Next #46575445310、RD-2 #46575445368、preview #46575445330 SUCCESS，仅文档证据。

**当前需要维护者一次明确选择；以下为提案而非已批准范围。**

- **方案 A（推荐）：** 单独批准 G-05 开发集成的下一轮范围为无生产网络、可销毁、有快照的独立 Pop!_OS/Ubuntu 图形虚拟机，专用合成身份/临时签名源、隔离数据、非生产策略，且不触及维护者日常宿主。先完成受审固定产品操作执行端、实际图形登录会话/逐次原生管理员授权、同一 SQLite 账本与 GPUI 的安装→已停止且未启用→不同真实 ELF 升级→卸载保留数据；真实取消/拒绝、锁冲突、断连与不确定状态禁止自动重试；记录相同工件与运行实例及销毁/收尾。只在该隔离域使用经本轮另行审查的实验身份和授权；不得让默认 PackageApi、正式发行代码或普通宿主接受 CI/实验信任、不得安装或修改日常宿主策略。先完成源码与隔离验收方案审查，再在明确批准的具名虚拟机内实际执行；无 VM 或无明确授权则 NOT RUN。此为开发联合验收子项，不是独立发行信任、真实物理 COSMIC L3、生产或 G-05 结项；原正式退出条件一项不减。
- **方案 B：** 不调整开发验收范围；先依既有外部审批清单取得真实独立 publisher/witness 保管域、实际公钥指纹、审核源/工件、可信时间/撤销/外部高水位及具名验收范围，完成真正产品 trust provider 与 root worker 后再联合验收。缺资料时保持 Unapproved，不自签自审。

两方案均需独立正式发行审核，71/100、G-05 OPEN、Gate 0/10 不变。当前普通“继续”不视作对 A 的范围调整或 B 的外部批准。禁止通过环境变量/命令行/GUI 参数引入产品绕过；不新增平行运行时、不自动部署/联网/启动、不改变所有生产安全门禁。此轮仅收口验收与记录，未新增功能；在维护者明确选择前停止增加同类 LAB。正在执行的既有 CI 可正常结束，只修真实失败。实际授权后的下一交付目标是完整用户安装链，不再拆成无穷独立实验。

### G-05 方案 A 已批准：图形 VM 完整业务集成（2026-12-01）

维护者明确同意方案 A：调整 G-05 开发集成验收范围，在独立隔离图形虚拟机中优先实现完整 GPUI 安装、授权、升级及卸载闭环，更新项目文档，正式发行及生产门禁保持关闭。此记录取代此前待选状态，不等同指定 VM 的实际部署许可或独立发行批准。具名 VM、快照/网络隔离、合成身份、操作者和实际操作范围须在执行前核验；无环境不预记 PASS。不得改日常宿主、默认 PackageApi 或产品发行信任。

[4b8210c8 / 产品联合 #46575001260](https://github.com/kunlong-luo/lanveriq/actions/runs/46575001260) SUCCESS（job 142396185935：真实归档双签名、自包含审计、同仓不同 ELF、完整保留树、固定 root 账本生命周期；目标 archive ed5048d1bc59e46fde9c4b0e3fc69d94888038f6b46965428bcafa9ecbf28ac0）。该功能 SHA 九项 CI 全过；8dec73e6 docs #46575975691、Next #46575975634、RD-2 #46575975705、preview #46575975667 SUCCESS。复用原分层证据，不重做。

首个集成提交：GPUI 安装页在说明全部阅读后可主动“检查安装计划”，复用同一固定 system bus、root unique owner、现有 PrepareInstall/Upgrade/Remove 与 CancelPrepared；仅接受精确拒绝或非执行计划，正向非执行计划必须在同一连接取消，不调用 ConfirmPrepared/Polkit/Execute。实际失败/不确定按类型显示，超时不当取消或成功，不确定时当前客户端禁止重复，页面/动作切换不复用旧结果。共享 worker 单并发、固定截止，原 capability 保持拒绝，真正安装/升级/卸载仍禁用。IPC 真实私有总线负测覆盖共享客户端三动作；静态 guard 更新精确源码 digest e1074a5f8151ff60236ec0b95d488900bff83e6cf086b8d6c02b9b737b354a2b，无新依赖。CI PENDING。这是完整用户流程的第一处实际 GUI→Broker 接线，不是已实现真正安装/授权。

后续同一集成链：隔离构建受审 VM worker 与独立于正式信任的专用实验身份/固定来源（不得通过普通产品开关激活）→ 实际图形会话及逐次 native Polkit 与既有 coordinator/单账本 → GPUI 同连接确认/取消、执行及结果反馈 → 真实不同 ELF 安装升级卸载、拒绝/断连/锁异常及快照收尾；不得把实验签名或 OS YES 变成正式产品批准。当前无可访问具名 VM，VM/物理 L3 NOT RUN，71/100、G-05 OPEN、Gate 0/10。

### 方案 A-03：统一 IPC/SQLx 执行端依赖接缝（2026-12-01）

[0cb2d5cd](https://github.com/kunlong-luo/lanveriq/commit/0cb2d5cd2415b6b9c96465c06ef893378e0b3642) [Broker #46576745056](https://github.com/kunlong-luo/lanveriq/actions/runs/46576745056)、[产品联合 #46576745139](https://github.com/kunlong-luo/lanveriq/actions/runs/46576745139)、[原生 APT #46576745458](https://github.com/kunlong-luo/lanveriq/actions/runs/46576745458)、docs #46576745245、Next #46576745115、RD-2 #46576745260、preview #46576745222 及 GPUI query/owner/icon/intent/Ed25519/release-denial 子项 SUCCESS；[GPUI #46576745097](https://github.com/kunlong-luo/lanveriq/actions/runs/46576745097) 当时 RUNNING。真正窗口及完整构建最终结果未预记。方案 A-02 非执行准备/取消仍不请求 Polkit。

实际 A-03 接缝：IPC 独立锁与 Agent SQLx 锁有重叠但不同的 registry 版本，禁止手工拼锁或未审查更新。新增现有 broker 下 **仅 integration test 目标**（autobins/autolib=false、publish=false，无 daemon/运行时、无产品 API）：同一 Rust 进程使用现有 IPC crate 的 transaction 类型，path 复用 ledger.rs；固定 zbus 5.19.0、SQLx 0.9.0、bundled libsqlite3-sys 0.37.0、Tokio 1.54.1、serde_json 1.0.154、tempfile 3.27.0，均来自两份已有锁。原有 Broker CI 增加候选 graph job，从 Agent 锁临时 seed 原生 Cargo metadata，先以 desktop+Agent 已审 registry identities/checksums 并集严格拒绝新条目，再 locked 编译；输出仅候选 lock（不是发行工件，不改现有锁）。真实 private D-Bus 默认拒绝 + 同一 transaction::execute / SqliteLedger 非特权集成：实际拒绝无 durable reservation、重开仍 Available；合成 snapshot 绝非 logind 或发行授权。CI PENDING，候选锁须经真实结果复核后才能提交锁及后续 worker 接线；未验证 graph 不能用于实际 VM。

这不是另一个独立签名/安装 LAB，而是将现有系统总线/Polkit 与持久 coordinator 放入同一个可编译边界的前置。尚无实际 GUI 授权、受限执行端、正向真实 systemd 或具名 VM；下一交付以同一图形 VM 专用受审 worker（无正式信任绕过）为目标。保持生产/发行门禁关闭，71/100、G-05 OPEN、Gate 0/10。

### 方案 A-03：统一依赖锁实证与固定（2026-12-01）

[13a39455](https://github.com/kunlong-luo/lanveriq/commit/13a394550cf3c4ab21dbac1dc11108ef51400b16) [Broker #46577535634](https://github.com/kunlong-luo/lanveriq/actions/runs/46577535634) integration-graph job 142403672361 SUCCESS：Cargo 真实生成 171 个锁条目，已审 Desktop/Agent registry identity/checksum 并集检查 PASS，existing_ipc_and_sqlite_share_one_denied_transaction 1/1 PASS；真实私有总线拒绝，无预约，重开仍 Available。原始完整锁从该成功 job 的 Candidate lock 日志逐行提取，另复核 registry identities/checksums 均来自既有两锁（2 个本地包），不是手工拼接；提交原样 lock。CI 改为先核对已提交锁及并集，再 metadata/test --locked，不再每轮重新求解。该功能 SHA 的 broker-core 及实际产品 OCI #46577535640 当时 RUNNING；docs #46577535676、Next #46577535667、RD-2 #46577535738、preview #46577535616 SUCCESS。GPUI #46576745097 当时已进入 release build，整个 run 尚未完成。新 SHA CI PENDING。

此锁及同进程拒绝集成仅关闭 A-03 的依赖前置，未提供真实 VM 执行端/逐次授权或完成 A-03。下一目标：复用同一 coordinator、固定账本、审计与 APT，在具名隔离 VM 的受审专用执行端完成实际授权闭环；不增加正式信任旁路。尚无具名可用图形 VM，实际 VM/L3 NOT RUN。71/100、G-05 OPEN、Gate 0/10。

### 方案 A-03：共享真实 native APT 执行端（2026-12-01）

[0cb2d5cd GPUI #46576745097](https://github.com/kunlong-luo/lanveriq/actions/runs/46576745097) SUCCESS（原生构建、窗口、依赖与 release-profile 非发行证据），同 SHA 14 项 CI 全过；[2cb615dd / Broker #46577848299](https://github.com/kunlong-luo/lanveriq/actions/runs/46577848299) SUCCESS（已提交 171 项锁、同进程 IPC+SQLx 回归）；docs #46577848371、Next #46577848327、RD-2 #46577848255、preview #46577848339 SUCCESS。A-02 非执行 GPUI 计划检查现有 CI PASS（真实图形 VM 尚未验）；A-03 固定依赖前置 PASS。[13a39455 产品联合 #46577535640](https://github.com/kunlong-luo/lanveriq/actions/runs/46577535640) 当时 RUNNING，不预记。

从已验真实产品 OCI fixture 原样提取现有固定 native APT 执行到 apps/desktop/broker/apt_executor.rs：同一 AptPlan、固定已签名仓库、native update/simulate/实际 install/upgrade/remove、原有精确 dev0→dev1、BOOT 缺失检查和 45s 命令界限；复用已有 verify_root_worker 四 UID 验证（替代较弱的测试 UID 字符串匹配）。保留 root/无 systemd/四处 RO mount/原有 disposable-only 边界；共享模块仅被两个非发行 test targets 引用，产品/Agent runtime 不编入。已有七个 OCI 场景改用该模块；统一 IPC/SQLx integration 目标也编译同一执行端并验证普通非 root runner 在任何命令前拒绝。无新依赖/新仓库、无新 daemon/命令入口或授权旁路；Agent 与产品 CI 路径过滤同步。新 SHA CI PENDING。

这是完整用户操作所需的 native executor 复用，不是 VM 执行许可。仍须在明确具名 VM 范围及独立于正式信任的专用实验身份下实现实际 scope、真实 systemd 状态/daemon-reload 的受审必要步骤（不启动/不启用 Agent）、native 锁内闭包、逐次同连接 Polkit 与 durable coordinator、GPUI 确认/结果；APT simulation 不能证明锁内依赖不变，不能直接将 OCI scope 改为普通宿主开关。当前无实际 VM 证据；71/100、G-05 OPEN、Gate 0/10。

### 方案 A-03：共享执行端 CI 复核与格式修复（2026-12-01）

功能 [34a4fb7e](https://github.com/kunlong-luo/lanveriq/commit/34a4fb7e265850e99e1d2bbcad14cc8c9811107f) 共七项 workflow，五项 SUCCESS：[Broker #46578739453](https://github.com/kunlong-luo/lanveriq/actions/runs/46578739453) 两 jobs（integration-graph / broker-core）均 SUCCESS，docs #46578739345、Next #46578739269、RD-2 #46578739316、preview #46578739257 SUCCESS。[Agent #46578739317](https://github.com/kunlong-luo/lanveriq/actions/runs/46578739317) job 142407667675 与 [Native Polkit OCI #46578739255](https://github.com/kunlong-luo/lanveriq/actions/runs/46578739255) job 142407668054 FAIL，原始日志均为 rustfmt（共享执行端末尾多余空行、OCI support import 顺序）；该 SHA 的 Agent unit/Clippy 及原生 APT 实际事务未执行，不预记通过。本次仅按日志修复两处格式，保留失败历史和既有门槛，修复 SHA CI PENDING。

源码复核：policy.rs 的原生授权结果仍为 OsYesNotApproved，ConfirmPrepared 只完成非执行 review；默认 Unapproved 不生成计划，统一 integration bridge 仍仅测试真实拒绝与无预约。不得直接将 OS YES 映射为产品 grant 或放宽 apt_executor OCI scope。下一实际集成仍需经审查的具名隔离 VM 专用执行端，同一 D-Bus sender/活跃 logind 与逐次 Polkit、独立实验发行身份、SQLite durable reservation、原生包管理锁内复核及执行/真实 post-state；APT simulation 和独立账本锁均不能证明完整系统锁。VM/真实图形管理员授权/联合事务 NOT RUN，A-03 未结项；无可访问具名 VM，不要求维护者日常宿主操作。71/100、G-05 OPEN、Gate 0/10，生产及正式发行门禁不变。

### 方案 A-03：逐次原生授权前置约束（2026-12-01）

[49187786](https://github.com/kunlong-luo/lanveriq/commit/49187786ed374e8a0fd1a3250d415f7ab858a984) 的 [Agent #46583048515](https://github.com/kunlong-luo/lanveriq/actions/runs/46583048515) 与 [Broker #46583048597](https://github.com/kunlong-luo/lanveriq/actions/runs/46583048597) SUCCESS；RD-2 #46583048672、preview #46583048963 SUCCESS。[Native Polkit OCI #46583048540](https://github.com/kunlong-luo/lanveriq/actions/runs/46583048540) 复核时 RUNNING。[docs #46583048528](https://github.com/kunlong-luo/lanveriq/actions/runs/46583048528) job 142422106816 和 [Next #46583048471](https://github.com/kunlong-luo/lanveriq/actions/runs/46583048471) job 142422107149 原始日志均为 LIVE 文档超预算，精简 CURRENT_STATUS 并保留本规范证据，不放宽守卫。

复用现有 policy.rs：同一固定 system bus 上解析 Polkit authority unique owner，前置无交互检查必须是 Challenge 才请求交互，明确 Denied 不弹窗，已授权/取消/缓存或矛盾结果拒绝；前后重新核对 native sender/logind 与同一 authority owner，查询及超时取消固定到该 owner，变化视为不确定。新增前置分类负测；原 OsYesNotApproved、Unapproved、默认 capability 和 OCI scope 不变，无授权授予、无系统事务调用。此为原生逐次授权接线的前置加固而非真正执行端；无具名图形 VM，实际 prompt、正向执行、完整 APT 锁与 GPUI 安装闭环 NOT RUN。新功能 CI PENDING；A-03 未结项，71/100，G-05 OPEN，Gate 0/10。

### 方案 A-03：原生授权与持久事务 worker 接缝（2026-12-01）

[052cb9fa](https://github.com/kunlong-luo/lanveriq/commit/052cb9fab11b50ed4a1125d2b3847d377b129849) 六项 CI SUCCESS：Broker #46583483309、Native Polkit OCI #46583483347、docs #46583483247、Next #46583483326、RD-2 #46583483398、preview #46583483357；49187786 原生 OCI #46583048540 SUCCESS，13a39455 产品联合 #46577535640 SUCCESS。此前文档失败原样保留。

在现有 IPC review 增加仅非发行的原生授权 port，复用同连接 policy::review_plan 及固定动作，root 检查、计划 ID 派生取消标识；OS YES 仍映射 Denied，取消独立，未决 challenge/错误不作为普通拒绝。同步 coordinator 区分 AuthorizationUnresolved；Journaled 同一 worker 锁住后续授权/预约/执行（未发生包事务，SQLite 不写预约；不是跨重启 prompt 防护）。现有 integration bridge 在同步 worker 内只对授权 future 使用现有 Tokio runtime，避免在 SQLite runtime 内嵌套；新增 nonroot 原生 port 拒绝及未决不写账本负测，复用现有 Agent SQLite tests，无新依赖、无新的可部署服务、默认 PackageApi 不变、无实际正向授权。新 SHA CI PENDING；尚不能证明同一具名 VM 图形会话内执行、跨重启 prompt 收尾或 native APT 完整锁。A-03 未结项，71/100，G-05 OPEN，Gate 0/10；正式发行及生产仍 OFF。

### 方案 A-03：APT 原生锁内操作清单复核（2026-12-01）

[96b15a66](https://github.com/kunlong-luo/lanveriq/commit/96b15a6676a961ade18e0c26ce7d410bf5f5479f) Broker #46584693526（含 integration-graph）、Agent #46584693525、docs #46584693514、Next #46584693485、RD-2 #46584693488、preview #46584693512 SUCCESS；Native Polkit OCI #46584693746 复核时 RUNNING。

本轮直接扩展现有 OCI APT 执行端：保留全部原 scope 与前置 simulation，实际 mutation 增加固定 APT DPkg::Pre-Install-Pkgs v3 原生 hook（[Ubuntu 24.04 APT 手册](https://manpages.ubuntu.com/manpages/noble/man5/apt.conf.5.html)；[APT 2.7.14 实现](https://github.com/Debian/apt/blob/2.7.14/apt-pkg/deb/dpkgpm.cc)）。只在原 RO tools mount 调用 Python 标准库只读检查，不安装 host policy/新服务；检查 APT hook fd、frontend lock 标志及 /proc/locks 中同一 apt-get 祖先进程实际 POSIX 锁，精确单包旧/新版本/amd64/unpack/configure 或 remove 清单，实际 archive SHA256，拒绝额外操作、错误版本、缺锁/归档/未知协议；实际命令固定禁用 purge/autoremove/NoLocking，缺 hook PASS 标识保留未决。现有 OCI lifecycle 使用同一模块；workflow 增加协议正负测试。新 SHA CI PENDING。该原生 hook 只验证 dpkg 调用前检查点，不能保证整个系统事务锁、所有 triggers/maintainer hooks、外部 root 或 GUI/VM 状态，不是正式 host 执行端。无具名 VM、真实逐次认证/安装/升级/卸载联合验收 NOT RUN。A-03 未结项，71/100，G-05 OPEN，Gate 0/10。

### 方案 A-03：联合验收收口与明确阻塞（2026-12-01）

功能 [96b15a66](https://github.com/kunlong-luo/lanveriq/commit/96b15a6676a961ade18e0c26ce7d410bf5f5479f) 七项 CI 全部 SUCCESS，最后 [Native Polkit OCI #46584693746](https://github.com/kunlong-luo/lanveriq/actions/runs/46584693746) job 142427592252 SUCCESS。功能 [99d67a6a](https://github.com/kunlong-luo/lanveriq/commit/99d67a6a1333cb18757e035daf5732a7d2a934b0) [Broker #46585292527](https://github.com/kunlong-luo/lanveriq/actions/runs/46585292527) jobs 142429574230/142429574716、[Agent #46585292540](https://github.com/kunlong-luo/lanveriq/actions/runs/46585292540)、docs #46585292468、Next #46585292455、RD-2 #46585292464、preview #46585292536 SUCCESS。[Native Polkit OCI #46585292563](https://github.com/kunlong-luo/lanveriq/actions/runs/46585292563) job 142429647353 尚执行真实签名 APT lifecycle；[GPUI #46585292497](https://github.com/kunlong-luo/lanveriq/actions/runs/46585292497) supply-chain-evidence SUCCESS，candidate/dependency-audit RUNNING。锁内 hook 实际执行结果不得由 Broker/Agent PASS 推定。

**A-03 当前正向集成 BLOCKED（不改变 Gate 状态）**：先核实上述两项完整 CI，若失败仅处理真实失败；不再无条件新增分层 LAB 或继续堆叠尚未有联合证据的正向执行路径。当前无可访问具名图形 VM，也无该 VM 的经审查实验身份/信任和执行范围。批准方案 A 不等于批准任意机器。下一轮按本规范已有方案 A 范围一次核验环境：独立可销毁 Ubuntu/Pop!_OS 图形 VM 标识、快照/销毁责任、无生产网络及数据、非生产签名源/固定工件、实际操作者和允许 install→upgrade→remove 范围。无需提供密码、私钥或修改日常宿主；不以 OCI/Xvfb 冒充真实 logind/systemd 图形 VM。环境可用且前置 CI 通过后才接正向原生 Polkit→单账本→锁内复核→真实 post-state→GPUI 反馈。系统事务完整边界、真实 prompt、正向 VM 生命周期、物理 L3 NOT RUN。此提交仅复核证据和收口交接，不新增功能、无运行时修改；评分 71/100，G-05 OPEN，Gate 0/10，生产与正式发行 OFF。

### 方案 A-03：锁内 OCI 与 GPUI 前置验收完成（2026-12-01）

功能 [99d67a6a](https://github.com/kunlong-luo/lanveriq/commit/99d67a6a1333cb18757e035daf5732a7d2a934b0) 八项 workflow 全部 SUCCESS。补齐 [Native Polkit OCI #46585292563](https://github.com/kunlong-luo/lanveriq/actions/runs/46585292563) job 142429647353 原始日志：协议自测 PASS；直接 Rust preview/product 两个 OCI 各三次真实 native APT locked operation reviewed，共六次，实际 install/upgrade/remove 成功；真实 lock-frontend 冲突明确拒绝，重开同账本阻断重放与新事务，产品不同 ELF、完整保留树及固定 root SQLite 账本 PASS。该证据仅覆盖原 OCI scope、CI 合成授权和实际 dpkg 前检查点，不证明所有系统锁、trigger/维护脚本、真实 logind/systemd 图形授权。[GPUI #46585292497](https://github.com/kunlong-luo/lanveriq/actions/runs/46585292497) 四 jobs（dependency-audit 142429573911、candidate 142429574297、supply-chain-evidence 142429574325、release-license-association 142434436450）SUCCESS，非发行构建。文档 [b6da88f6](https://github.com/kunlong-luo/lanveriq/commit/b6da88f63ba5ad83a3e67a424b9e2dae420f5aeb) docs #46585769558、Next #46585769668、RD-2 #46585769592、preview #46585769604 SUCCESS。

**下一执行条件只剩环境及正向集成设计/实施，A-03 仍 BLOCKED。** 当前仓库未提供可用的具名图形 VM，当前连接也无 VM 执行能力。先取得一次明确环境交接（VM 标识/访问方式、Ubuntu 24.04 或 Pop!_OS 24.04 图形会话、可销毁快照、隔离网络/合成数据、实验签名及固定工件、操作者和批准的生命周期范围），再完成受审 VM 专用执行端、逐次真实认证与 GPUI 结果；不得把默认 Unapproved、CI 授权或现有 OCI scope 放宽到真实宿主，不收集密码/私钥，不在日常开发机部署。无该环境不再新增重复 LAB 或宣称正向执行已具备。真正图形管理员授权、完整系统事务边界、GPUI 联合生命周期及物理 L3 NOT RUN。此次仅证据收口、无运行时代码修改；71/100、G-05 OPEN、Gate 0/10，正式发行及生产 OFF。

## Definition of done and status

**Planned implementation, not current capability.** The v0.1 desktop milestone requires: source app + reviewed native package; reproducible signed release proof; synthetic negative tests for privilege/input/installer failures; disposable Ubuntu24 package lifecycle; authorized Pop!_OS24 actual GUI/polkit/dpkg/systemd reinstall/upgrade/reboot/rollback/uninstall/COSMIC tests; privacy/accessibility sign-off; G-05/G-07/G-08/G-09 approvals. Detailed matrix: [L3 acceptance](../testing/linux-desktop-installer-acceptance.md). No completed milestone is implied by this design document.

Unrelated capture, screen recording, stealth behavior, user activity analysis and RustDesk remote control are **not v0.1 installer scope**. v0.1 is still **NOT RELEASE READY**, and existing production-disabled guards remain enforced.

[Decision](../architecture/adrs/0013-tauri-desktop-installer-idle-agent.md) · [Installation entry](../operations/installation.md) · [Linux Agent L3](../testing/linux-popos24-agent-acceptance.md).
