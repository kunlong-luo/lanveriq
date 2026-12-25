> **SO-01 当前证据**。功能提交 `aeaf4744` 在 Chromium 隔离联合验证同一设备的 Owner 注册、离线临时 CA、mTLS 激活及实际 Linux Agent 首次心跳。SQLite 精确 ACK、在线及老化离线 PASS。单台 Linux 测试机条件性准备获批，实际 Linux 与 Windows 实机 NOT RUN。详见 [ACTIVE PLAN](../planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)。

## PF-08 Loop A FR 限定开发结项（2026-12-12）

**隔离开发结项，非真实部署/发行：** PRD [requirements](requirements.md) 的 v0.1 13项（FR01～06/14/16～20/22），功能 SHA 38e8b767，实际 [Batch A #48791270307](https://github.com/kunlong-luo/lanveriq/actions/runs/48791270307) 三 jobs SUCCESS；PG18 job150012885332 的强制JUnit gate 至少163 PASS，Rust/GPUI/Chromium job150012884786，跨runner恢复 job150025716020。至 e78e53fa 仅文档；后续 9a137abb 仅验收工具/测试/CI；d3e21d8c Server新HTTP候选4/4 L1 SUCCESS；57f0cbdb Agent V11/受限gap核心L1 PASS（原Batch A排队取消）；6b7d205b FR06受限联合9/9、Batch A 3/3实际PASS；FR18 796ab73a Agent L1、7e4fef79真实PG18≥165 PASS及Web183/183 PASS；1746fa4e实际生成契约4/4 SUCCESS；647531cb最终9/9及Batch A #48955585783 3/3真实固定指标mTLS/PG18/授权HTTPS及撤权PASS；1f2a7128最终3/3、[Batch A #48957100266](https://github.com/kunlong-luo/lanveriq/actions/runs/48957100266)三jobs SUCCESS（源150579217225、PG150579217479、接收150583758740）；真实固定指标健康DOM/默认拒绝/授权/撤权后重读及清理PASS，PF08限定DONE。复用不重复计分。以下按开发范围与仍欠证据分层，不替代真实许可。

| FR | 已核证的开发证据 | 剩余证据/范围 |
| --- | --- | --- |
| 01 单LAN Server/管理员启动 | 单Spring/PG18、默认回环/default-deny、真实隔离登录/CSRF | 正式管理员bootstrap、真实授权LAN与独立部署未验; 关联G03/G04/G06/G08 |
| 02 一次性注册/撤销 | JUnit六动作/事务审计及PF01 TLS成功；实际凭据过期/吊销拒绝 | 独立审批/信任、真实注册未验; 关联G03/G04/G06 |
| 03 认证心跳/健康 | 同源Rust TLS1.3、精确ACK、GPUI显式运行/停/离页 | 独立宿主、真实在线未验; 关联G04/G06/G08/G09 |
| 04 在线/延迟/离线 | 同设备server time自然跨阈值，scoped REST及DOM | 非生产设备; 关联G06/G09 |
| 05 SQLite有界队列/断网重送 | 实际Caddy outage/SQLite revision retained/恢复ACK、GPUI队列压力/不写入 | 默认自动恢复OFF、真实LAN故障未验; 关联G05/G06/G08 |
| 06 幂等事件批次/ACK | 6b7d205b 9/9，Agent核心126 PASS/1 ignored；Batch A #48913123872/source150434078642真实gap/离线保留/精确ACK/重放/409/403/halt PASS；PG18事务负测复用 | 受限开发L2已验；非POST提交后丢失ACK场景、普通CLI/已安装service/真实采集仍NOT RUN; 关联G06/G08 |
| 14 缺口/不支持 | PF04 同源pressure receipt→JSON→DOM；PF03受限来源证据 | 真实采集与v0.3录制缺口不验; 关联G06/G07/G09 |
| 16 WSS/REST重同步 | 实际订阅/重连、REST、跨组拒绝、撤权1008/清空、logout | 非生产规模; 关联G06/G08 |
| 17 资产CPU/RAM/磁盘/OS/NIC/IP/MAC | 实际Linux OS/CPU/RAM；合成child rows、授权审计及事务回滚 | 磁盘/NIC真实主机采集未验，不宣称全字段实采; 关联G06/G07/G09 |
| 18 库存快照/轻量健康分离 | 796ab73a transport10/10；7e4fef79 PG18限频/单SQL授权≥165 PASS、Web183/183；1746fa4e契约4/4；647531cb 9/9、#48955585783 3/3固定指标前台mTLS/普通心跳保留/授权HTTPS/撤权；1f2a7128 #48957100266 3/3实际健康DOM六标签/时间、默认拒绝/授权/撤权后重读PASS | 真实OS采样、活动资源与指标专项恢复仍NOT RUN；默认关闭、无本机迁移/采集授权，非独立L3; 关联G06/G07/G08 |
| 19 UUIDv7/可选替换关联 | V1 `devices.id DEFAULT uuidv7()`；PG18 native UUIDv7强制用例、服务端分配、同UUID跨端呈现 | 可选 `replaces_device_id` FK/禁止自替换存在；未核实审计授权产品入口及防循环验收，不视为已交付，不擅开管理写权限; 关联G06（可选关联另审） |
| 20 Monitoring Center | 同源scope、queue/gap、三态、WSS/REST及实际分页 | 独立物理设备及生产负载未验; 关联G06/G09 |
| 22 基础登录/RBAC/WSS | Cookie/CSRF、session fixation、跨组404/匿名拒绝、撤权、logout401 | PF06三项授权缺口保留；EQ04限定DONE（A2合成三方HTTPS通过，A1/A3权源阻塞；真实授权/迁移未验）；真实MFA未验; 关联G03/G06 |

**2026-12-15 UTC EQ-06 FR复核：** 对照PRD逐项核对上述13项，追加关联Gate用于追溯，不新增验收门槛或重复计分；实际最终PF02 1c7b7768 5/5、PF03 f0f959be 13/13、PF07 38e8b767 9/9、PF08 6b7d205b/647531cb各9/9、1f2a7128 3/3，六个对应Batch A各3/3重新查询SUCCESS，EQ04 A2 HTTPS双jobs及EQ05最终Batch A 3/3仍SUCCESS。FR19 V1实际UUIDv7、nullable FK/禁止自替换，非可选审计授权/防循环产品验收；EQ01 withheld/replay及EQ04分层退休不能概括覆盖FR06原NOT RUN。真实独立部署及上述缺口均保留；详细SHA/run/jobs、历史失败见[ACTIVE PLAN](../planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)，[门禁权威](../planning/release-gap-register.md)仍0/10关闭。旧版矩阵固定[64c78280](https://github.com/kunlong-luo/lanveriq/blob/64c7828021df02833c1ba7392b74c77dfcdc89b2/docs/product/functional-closure.md)；13项覆盖不等于13项正式验收通过。维护者批准EQ06方案A限定DONE（83/100、性能6/10；74025d56复评文档4/4 SUCCESS，结项文档CI待核实）；所有FR证据等级、授权阻塞和NOT RUN不变，不启动下一阶段。

隔离日志已见GPUI退出、会话撤销、精确fixture grant cleanup、跨runner恢复无宿主端口。9a137abb最终8/8、Batch A #48908841498三jobs SUCCESS；源job150418672988、接收job150424851915实际精确资源清理PASS，10个模拟场景ok；6b7d205b #48913123872源150434078642、接收150439661957实际清理亦PASS；647531cb #48955585783源150574182077及接收150579097291、1f2a7128 #48957100266源150579217225及接收150583758740真实清理PASS。未验证Next子进程完整退出/异常路径实际清理，不将runner自动清理等同产品清理。真实本机操作不重复；已有PF07四项所有人报告非独立L3。所有G门禁OPEN、G05 FROZEN，生产/自动恢复/发行OFF。PF01～08均限定开发DONE；不视为所有FR真实完整交付，不自动进入下一阶段。当前交接见[ACTIVE PLAN](../planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)。

**2026-12-01 当前计划覆盖旧状态叙述：** [CURRENT_STATUS](../CURRENT_STATUS.md) 是唯一现行功能事实，[ACTIVE PLAN PF-01～08](../planning/linux-v01-reuse-first-delivery-path-2026-11-24.md) 是唯一当前任务顺序。MVP-01～16 已限定结项；隔离 Linux 业务 L2 已通过，完整连续宿主流程与独立 L3 未验。G-05 专项 FROZEN、发行 Gate OPEN。先完成 v0.1 Loop A 隔离产品闭环；Loop B/C 及真实采集、远控、录制仍另行授权。下方旧状态矩阵仅历史，不作现状判断。

**2026-12-06 PF-02 现行范围：** 显式批准的回环前台 Agent/GPUI 会话，固定 30s/最多 12 ACK/600s 停止预算；精确 ACK 和 SQLite 持久化后才显示计数，停止/离页不自动恢复，重启遵守既有 cadence。历史 ACK 不等于在线；Web 以 Server receive time 投影健康状态。正式 CLI [53620f4d / #47625540524](https://github.com/kunlong-luo/lanveriq/actions/runs/47625540524) 三 jobs SUCCESS，真实隔离连续、停止、取消重启、恢复、过期/吊销及 scoped Chromium 同设备 PASS；350113f4 16/16 CI SUCCESS，[#47626347985](https://github.com/kunlong-luo/lanveriq/actions/runs/47626347985) 三 jobs SUCCESS，实际 Agent 父进程 GPUI 明确同意/ACK/停止/离页两会话无额外写入 PASS；最终 1c7b7768 5/5、[联合 #47628437515](https://github.com/kunlong-luo/lanveriq/actions/runs/47628437515) 三 jobs SUCCESS：同一真实服务器回执自然跨越90s/300s，授权 list/detail/overview 与 DOM 在线/延迟/离线、退出清除均 PASS，无新增写入或时间改写。PF-02 限定开发 DONE；独立宿主/发行仍 NOT RUN。安装、systemd 启动、自启、生产联网/采集授权继续分离。

> **2026-11-13 当前状态优先说明：** [Linux-first 上线差距与验收账本](../planning/release-readiness-2026-11-13.md) 是最新证据入口。`main` `758f8d9a` 的 Rust→Caddy→Tomcat TLS1.3→PG18 严格 ACK 已通过 [隔离 L2 #43356545857](https://github.com/kunlong-luo/lanveriq/actions/runs/43356545857)，不应再按旧记录认定“完全未运行”。但整批 A/B/C/D/E、正式 Pop!_OS 设备运行、Next.js/WSS/生产部署仍未完成；首发范围收敛到 **Pop!_OS 24 Linux-only**，Windows 11 另行 L3 验收，远控 RD-2 继续 OFF。本文原有时间线保留为历史，任何生产或真实数据启用须单独获批。

# Product functional closure and milestone acceptance

**Status as of 2026-11-08:** **部分源代码与合成验收已实现**：Spring Boot/PostgreSQL、Rust SQLx/Reqwest、Next.js 断开式 B+C 控制台及默认 OFF 心跳入口；**没有一条真实 Agent→Caddy→PG18→授权前端业务链路完全闭环**。D0 技术设计已批准，真实员工数据、证书保管与生产发布仍待独立审批。三个独立业务循环中 **仅 Loop A 是 v0.1 P0**；Loop B/C 不得阻塞首次设备管理上线。见 [v0.1 A–E 交付计划](https://github.com/kunlong-luo/lanveriq/blob/cea6cfd4c9ff1e1734c47efa418208c97baba752/docs/planning/v0.1-batched-delivery-plan-2026-11-08.md)。

## Loop A — Device management and health (v0.1)
`Admin approves policy → pairs device → Agent authenticates → heartbeats/health/SQLite backlog → server stores → WebSocket status hint → Monitoring Center fetches REST → alert or diagnosis → recover/revoke → audit admin action`

**Linux-first closure criteria:** an authorized real Pop!_OS 24.04 device displays its verified identity (Windows requires later independent acceptance) and online/stale/offline state; unsupported/denied collectors are not shown as healthy; a temporary LAN outage triggers a bounded queue and duplicate-safe replay; unauthorized dashboard views/subscriptions are denied. A `Monitoring Center` is a **dedicated v0.1 screen**, not merely the homepage. No realtime screen images in v0.1.

## Loop B — Scoped activity/security audit (v0.2)
`Published allowlist → platform adapter collects approved metadata → local durable outbox → PostgreSQL canonical event → activity/audit projection → auditor searches device/time → sees gaps and source confidence → authorized export/incident case → retention/deletion`

**Closure criteria:** query results with accurate source and UTC/client times, permission checks and admin access audit; no unannounced collection of private content. Missing records do not prove user inactivity.

## Loop C — Disclosed recording and playback (v0.3)
`Published policy/notice → supported user session → OS permission + visible status → segmented local capture → HTTPS upload/checksum → server media index → recording catalog → approved review case → authorized playback/time-range access → view/export audit → retention deletion`

**Closure criteria:** *Recording & Playback Center* lists metadata, shows authorized timeline and gaps, lets a permitted reviewer request access, checks an independent case approval, serves **server-mediated, verified time-bounded media** with byte-range access restricted to the approved window, logs playback and deletes expired media. Denied OS permission or unapproved case **must fail closed**. A recorder that uploads files but cannot securely search, view and delete them is **not** a completed loop.

## Optional Loop D — Live screen viewing (later separate decision)
A live screen-preview/stream is **different** from heartbeat monitoring and different from replaying stored segments. It requires its **own explicit scope/purpose, per-session OS authorization, visible state, platform validation, stream transport and reviewer permissions**. It is **not committed** to v0.1–v0.3 and should not be implied by the name `Monitoring Center`; consider a separate ADR only if a legal/organizational need is confirmed. No covert capture or permission bypass.

## Milestone status matrix
| Capability | Planned in | As of documentation review |
|---|---|---|
| Identity, registration, heartbeat, online/offline, Monitoring Center | v0.1 | **已具内部身份、证书/心跳服务与默认关闭的 heartbeat HTTP 源码；Next.js 有断开式页面；真实设备完整链路未闭环** |
| Offline replay and event ingestion | v0.1 | **Rust SQLx outbox/ACK 和 Java JPA 事件事务已有合成源代码；还未接入实际 Agent service 到服务端 HTTP 入口** |
| Audit sources, timeline, searches and retention | v0.2 | **Designed, not implemented** |
| Recording permission, segmented upload | v0.3 | **Designed, not implemented** |
| Recording catalog, approval, indexed playback, deletion | v0.3 | **Needs center/UI/API contract implementation and real-device manual verification** |
| Live screen streaming | Not scheduled | **Out of current scope; separate authorization design required** |
| Full security/production hardening | v1.0 | **L1/L2/L3 已建立分级验证；合成 CI 与真实 Windows/Linux、PKI/隐私/生产验收仍是不同门槛** |

## Gate against overstated completeness
A `100% connected` KPI cannot replace collector coverage. A successful recording upload cannot replace playback authorization, segment integrity or deletion. Any screenshot in [visual gallery](../visuals/README.md) is a **concept illustration with fictitious data**, not a shipped UI.

See [Monitoring Center specification](../development/monitoring-center.md), [Recording & Playback Center](../development/recording-playback-center.md), [Roadmap](https://github.com/kunlong-luo/lanveriq/blob/cea6cfd4c9ff1e1734c47efa418208c97baba752/docs/planning/roadmap.md) and [manual acceptance](../testing/manual-acceptance.md).
