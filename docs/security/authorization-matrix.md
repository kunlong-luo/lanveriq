# Server-side permission matrix

**Status:** v0.x design. Authorization is enforced on every API request, never by menu visibility, client-supplied role or LAN IP. Device group and purpose/time-window restrictions further limit any role.

Legend: V=view, M=manage, E=export, C=case-required view, —=deny. An authenticated user's role does not imply unrestricted device access.

| Resource / action | Owner/security admin | IT operator | Security auditor | Recording reviewer | Device user |
|---|---|---|---|---|---|
| Device health and **non-sensitive hardware summary** (assigned group) | V | V | V within scope | V within scope | own local status |
| Full network inventory (MAC, private IP, interface list, asset tag) | **V only with explicit `internal_operational` grant** | **V only with assigned group + `internal_operational` grant** | — unless separately granted | — | only policy-approved own local view |
| Create/revoke pairing and device keys | M | M if delegated | — | — | — |
| Inspect detailed audit/activity | V with logged reason | — by default | V with scope/reason | — | — |
| Change collection policy | M + organizational approval | — | — | — | — |
| Manage roles/device groups | M | — | — | — | — |
| Query collection gaps | V | V (health only) | V | V for approved case | own capture status |
| Request recording access case | request | — | request | request | — |
| Approve recording access case | M **only for an independent authorized approver** | — | — | — | — |
| Play/download recording | **C, not automatically** | — | — unless explicitly granted | C | — |
| Export event evidence | E with recorded purpose | — | E if separately authorized | — | — |
| Read admin access audit | V | — | V if independently authorized | — | — |
| Delete/retention policy | M with audit | — | — | — | — |

## D-17/D-18/D-20 V0.1 selected technical authorization baseline

**Collection eligibility:** Only explicitly enrolled, managed, previously notified organization endpoints. V0.1 permits device identity, declared OS/CPU/RAM/volume capacity, Agent health, bounded network interface/IP/MAC diagnostics **only where the organization's approved notice and purpose allow them**. Never collect OS user identities, browser history, screen contents, serial/TPM identifiers, keystrokes or unapproved application/audit sources. Missing permission means `not_collected` with honest capability state, not a workaround or fabricated data.

**Proposed V0.1 read policy, independently enforced per REST request and WSS dispatch:**

| Data/action | Required authorization | Payload policy |
|---|---|---|
| Assigned-device online/stale/offline + Agent/backlog + OS/CPU/RAM summary | authenticated admin/IT role **and** server-verified device-group membership | summary only; no raw IP/MAC, asset tag, account name or cross-group counts |
| Full IP/MAC/NIC/address inventory, asset tag and server-observed remote IP | permitted operator/security role **and** assigned group **and** explicit `internal_operational` grant | bounded detailed REST response only; audited access and export; **never raw network addresses in WSS** |
| Device enrollment, revocation, role/group changes | security admin or explicitly delegated IT operation | state-changing CSRF-protected REST; audited; no write over WSS |
| V0.1 operational `collection_gap` health summary | assigned IT operator group | no detailed sensitive audit-event payload |
| V0.2 audit/activity event payload, any recording/playback | explicitly **not available** in V0.1 | server denies, even if endpoint sends unsupported fields or frontend draws a hidden route |

**D0 design assumptions, NOT an approved real-data retention policy (D-18):** current device inventory until replaced/retired under approved asset policy; up to **7 days** of *justified* network/IP/MAC diagnostic changes (do not create that history if not approved); heartbeat + host samples proposed 7 days; collection-gap and security-access log retention follow [retention table](../security/data-retention.md). Require explicit legal/organizational authorization before actual employee data, plus protected backups, expiry and restore-time purge enforcement. These values are candidates, not law, consent or production defaults.

**Privacy/authorization negative cases:** wrong group must not see device existence, counts or network details; health-only role cannot read MAC/IP via pagination/filter/export, error bodies or WSS; revoked sessions must stop receiving hints; device-issued client credentials cannot use browser admin APIs; previously approved operator loses sensitive access promptly upon group/grant revocation. Data classification (`internal_operational`) is a **server-enforced predicate**, not a React visibility flag.

Technical baseline recorded in [D-17/D-18/D-20](../governance/open-decisions.md) and [D0 gate](../governance/documentation-gate.md). V0.1 implementation is allowed after recorded D0 approval, **but no real employee-data collection may start** until the independent organizational/legal notice, purposes, retention and access-grant checks are accepted. Production privacy defaults must be approved separately.

## V0.1 baseline authorization
**Before any V0.1 dashboard release**, authenticate administrator sessions and enforce assigned device-group scope on REST inventories, monitoring counts, device details and WSS subscriptions. Role-scope checks cannot be deferred to the V0.2 detailed-audit phase. Private IP/MAC details require an additional `internal_operational` permission rather than mere heartbeat/overview visibility. Do not send raw NIC/IP/MAC through WSS. See [device inventory](../architecture/device-inventory.md).

## Authorization predicate
For sensitive actions: authenticate principal -> check role permission -> check active device group scope -> check data category -> check time range -> check policy/approval/reason -> audit decision -> return minimal data. An owner cannot silently bypass an organizational recording approval requirement. For V0.3 review cases, `approved_by` must identify an authorized person **other than the requester**, and the server must reject self-approval regardless of role.

## Required control behavior
- For an identified device outside a principal's assigned scope, return the same non-enumerating `404 not_found` as for a nonexistent device; use `403 forbidden` when a principal is authenticated and entitled to the device but lacks the separate requested sensitive-data permission. Apply consistently to REST, detail views, cursor pages, error envelopes and summary counts. Audit the real denial reason server-side without exposing hidden identities.
- Cursor-based pagination also filters by scope before rows are returned; no cross-group total counts or raw media paths.
- Video access uses server-mediated, expiring authorization, verifies **approved UTC case time → allowable media frames/segments**, and checks each requested byte range. **An HTTP Range by itself cannot authorize frames outside the approved time window.** Every access/download is recorded; no direct anonymous NAS link.
- Session cookies HttpOnly/Secure/SameSite; CSRF defenses on state-changing browser requests, and no tokens in localStorage.
- Role/group changes invalidate or re-evaluate existing access grants promptly. Revoke credentials closes ongoing session/stream where feasible.
- Administrative decisions and denied access must be in append-only audit records with protected retention.

## Test matrix
Anonymous read denied; wrong-group device read denied; operator event export denied; auditor playback denied; reviewer without case denied; expired case denied; owner without recording approval denied; requester attempting to approve own review case denied; device credential cannot call admin API; old/revoked credential denied; modified cursor cannot access another group.


**PF-06 ordinary management implementation candidate (2026-12-07; default OFF; CI pending):** Only a current same-group owner may list managed groups and members, adjust the existing non-owner members' `it_operator` / `security_auditor` roles, and read explicit group-scoped management transaction metadata. No self-grant, owner change, cross-group onboarding, final-role removal, data-category grant, or protected development pairing scope mutation. Recheck the actor epoch and live grant under ordered user/group locks; role mutation and success audit are atomic. Audit read requires explicit management header and commit of its own audit before returning. This narrower implemented candidate does not activate the broader delegated/auditor policies above, any real grant, or activity/recording access. Group create/rename/move and complete membership lifecycle remain open in ACTIVE PLAN.

PF-06 group rename candidate: existing ordinary group only, current same-group owner and locked live epoch, explicit expected-name digest and confirmation, successful change atomically audited; protected development and reserved local acceptance groups cannot be renamed. No creation or cross-group transfer authority is implied.

PF-06 explicit session revocation HTTP candidate: current same-group owner only, target account confined to that group, issuer session epoch rechecked under lock; atomic account-wide rotation/audit, no automatic retry, no protected development mutation or new grant. Default OFF.

PF-06 group-local offboarding candidate: only current same-group owner may remove an existing non-self member whose group roles are exclusively it_operator/security_auditor, with explicit confirmation. Active independent data grants deny (must be separately revoked); other groups, account and epoch unchanged; exact role deletions and audit atomic. No new group/ownership/member provisioning, no protected PF01 scope change, default OFF. Existing REST/WSS live scope predicates remain authoritative; candidate CI pending.

PF-06 offboarding verified on b9dd1583 (#48017360172/#48017360192): existing limited group role removal, exact audit and preserved account/epoch/other group. New group creation/Owner binding, new membership provisioning and device reassignment with historical data remain blocked pending explicit authorization design. No ordinary self-expansion, global user enumeration, revived grant or direct group_id transfer is implied by existing owner scope.

PF-06 limited development DONE (2026-12-08, maintainer explicitly approved option B). Existing scoped management, offboarding and audit verified on b9dd1583; final functional 2023f0ef 8/8, Batch A 3/3. Existing operations remain default-off. New group/initial Owner binding, new membership and cross-group device transfer/history visibility remain unimplemented authorization gaps; no create/join/move routes. Limited exit is not authorization to implement or grant them. Actual grants, registration, PKI, migration and production remain separately controlled. See ACTIVE PLAN.


## EQ-04 候选授权决策矩阵（未批准、未实现）

2026-12-14，独立启动仅授权设计、受限源码及隔离合成验证。以下为检查点 A 的候选决策，不是权限、API、迁移或实际业务批准。当前默认拒绝三项新增动作；未批准前不实现。参见唯一 [ACTIVE PLAN](../planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)。

**现有源码约束（f5db35a6）：** AdminAction.MANAGE_GROUP 仅 owner_security_admin 且必须有现存组范围；AdminScopeService/JpaAdminScopeRepository 实时查询角色/组及独立 internal_operational grant。AdminManagementService.changeRole/removeMember/renameGroup 不允许新成员、Owner 或新组；现有用户→组锁和精确审计不能自行扩大授权。V2 role scopes 主键(user,role,group)，V4 独立数据授权；目录及 MonitoringSocketAuthorization 通过 devices.group_id 判断实时可见性，直接迁组可能把历史数据暴露给新组。JpaDeviceRevocationRepository 将旧 device ID 撤销设为终止状态并原子审计；JpaActiveDeviceCredentialGuard 锁设备/凭据。V35 pf01_authority 为受保护开发谱系，不能直接作为普通管理的信任或审批权限；仅复用已验证的精确绑定、单次消费、撤回、审计及事务模式。

| 候选动作 | 请求者及作用域 | 独立批准和目标确认 | 原子结果与默认拒绝 |
|---|---|---|---|
| A1 新建设备组/初始Owner | 候选：由另行指定的组织级创建授权主体提出精确新组ID/规范化名称/目标现有账号；不从任何组Owner推导创建权 | 独立创建批准者与请求者及目标账号不同；目标账号主动确认接受Owner；批准绑定准确目标、操作、epoch、期限 | 插入组、唯一初始Owner角色绑定、消费批准及成功审计同事务；无额外data grant；任何失败全回滚；普通组角色、无已定义创建权、重复组、错误目标、禁用账号均拒绝 |
| A2 成员加入 | 当前普通目标组Owner发起邀请；仅 it_operator 或 security_auditor，一个明确目标现有账号及一项角色 | 同组另一名当前Owner独立批准；目标以自己的有效会话确认同一请求；邀请能力只绑定目标，不提供全局账号枚举 | 用户/组锁下重新校验全部身份及epoch、成员不存在、批准有效且无冲突独立data grant；仅插入所批准角色，绝不更新/复活旧data grant；旧授权冲突拒绝；原账号/其他组不变；缺少第二Owner时拒绝，不自动降级 |
| A3 跨组设备迁移 | 当前普通源组Owner提出精确设备/源组/目标组；当前目标组Owner独立确认接收；两人不同，不能以双组角色自批 | 候选采用保守的身份隔离：源设备终止撤销，源历史仍属源组；目标仅通过另行批准的注册流程建立新ID/新凭据；无真实CA签发或实际迁移授权 | 原子消费双向批准、撤销旧设备/凭据、登记迁移关系及双组最小审计；不直接更新旧group_id、不复制源历史、不在目标隐式恢复身份；保护保留的源SQLite和未确认队列；目标新身份独立注册成功前明确未完成接入；旧凭据及越权REST/WSS拒绝。受保护谱系、同组迁移、非active源、旧批准/凭据状态变化均拒绝 |

### 共同事务与安全测试边界（候选）

- 所有批准精确绑定不可混用的 action、request ID、请求者、批准者、目标账号/设备、源/目标组、角色/名称、所需会话epoch和当前状态、期限及版本；使用DB时间，锁下校验撤回/过期，唯一消费，不接受客户端角色或审批结论。批准被拒绝或撤回不能消费；重放不产生第二次业务写入。
- 复用现有服务与数据库事务，逐项核对既有用户、组、设备、凭据、scope及审批锁序，特别是普通设备撤销设备→用户与管理用户→组的交互。未证明兼容前不确定新锁序、不实施迁移。有限事务/锁等待，失败不自动重试不确定写入。业务、消费、双组最小审计原子提交，审计缺失/抑制、唯一冲突、超时全部回滚；历史审计不改写。拒绝日志单独安全记录，不泄露跨组存在性。
- Web复用管理中心、设计系统、Orval；服务器权威，默认OFF、无权控件不可操作、明确显示待确认/待批准/过期/撤回/已提交/接入未完成。CSRF/Origin、当前会话、精确目标确认及受限错误语义；不自动重放写请求。
- A3 候选旧ID只保留源组既有合法读权限；旧实时设备流/凭据终止，WSS需提交后通知及发送前实时复查（必须实测提交竞态）；目标不能借迁移关系读源历史，不能继承独立类别授权。并发上报须证明设备/凭据锁与撤销串行，提交前已接受批次仍归源ID，提交后旧凭据拒绝，原精确ACK不得清除其他身份/epoch记录。ACK丢失保留源队列，不转换为目标身份或自动补发；目标新ID仅在另行授权注册成功后接入。源、目标审计投影不得泄漏对方未授权详情。未批准历史保留/新身份语义，不写迁移代码。
- L1/L2 必测：三个合法路径及错actor/target/role/group、缺失/过期/撤回/重复批准、禁用/epoch变更、CSRF/Origin、未知目标非枚举、旧grant不复活、并发消费/撤回/角色撤销、审计写失败回滚、源目标隔离、迁移前后历史/旧订阅/凭据/在途ACK与队列完整性。可销毁PG18、HTTPS/Chromium、必要WSS/Agent定向回归；不重复已验PF/EQ、不触宿主或真实PKI。

**待维护者独立决策：** A1 是否批准组织级精确创建权与独立批准主体的定义（不得自动成为全局Owner，具体主体的授权来源须明确）；A2 是否批准第二同组Owner+目标确认的三方模型（单Owner时默认阻塞）；A3 是否批准旧ID终止、历史源组保留、目标新身份独立注册的双组方案，而不是沿用旧凭据/ID或转移历史。若需保持原ID连续性，必须另行定义历史分段、凭据epoch与ACK切换原子性。上述为历史候选；后续独立决策见下方，不得由文档推导实际权限。

### 2026-12-14 独立决策与 A2 源码候选

维护者明确批准 A1 候选（创建权限来源仍须核实）、A2 三方模型及 A3 历史留源组、旧身份终止、目标新身份。A1 现有 JpaFirstAdminBootstrapRepository 仅允许 users 为空的首次 bootstrap，AdminPrincipal 没有全局角色，AdminScope 仅现有组，V35 仅受保护开发谱系；不存在已核实的一般组织创建/独立审批授权来源，故不得实现 A1 写入。A3 已批准方向，具体锁序、凭据、双向审计、历史和ACK/WSS回归尚未实现。

A2 后端候选：AdminMemberAdmissionService 复用 AdminManagementService 的当前Owner、普通组、组锁、审计及认证判断。仅显式开启 lanveriq.admin-management.member-admission-enabled 才有服务；无 HTTP/UI 路由，无默认配置开启，V37 只增加邀请账本、唯一活动邀请及不可变绑定/终态约束，不改变默认Flyway target34。请求不查目标账号存在性，只查已授权组内现有成员；目标ID必须由目标通过可信途径提供，不提供账号枚举接口。请求者、批准者、目标必须互异，批准者为当前同组Owner；精确邀请tuple，数据库10分钟有效期（候选工程预算），请求者/批准者的已存epoch在确认时复验，目标确认时校验自己的当前会话epoch。记录先于角色绑定；消费、角色写入、目标确认审计与批准/请求历史同一关联；失败回滚，不自动重试。单组单目标最多一个未终止邀请；过期邀请须显式撤回才可重新请求，不自动替换。现有成员不得发起重复加入，活跃独立data grant拒绝，已撤回grant保持原状。批准/撤回/确认锁住同一邀请，用户按UUID顺序锁定、随后锁组，既有组成员操作不访问邀请账本；仍待PG18并发及受影响回归实证。暂无 HTTP、Orval、Web 或实际授权；拒绝审计、完整浏览器CSRF/Origin、可用邀请交付UX、更多并发场景及 A3 均待后续检查点。所有实际权限/数据/PKI门禁不变。

### EQ-04 B 第二候选：A2 加固与 A3 源端安全退休

fa849627 的实际 PG18 #49418310757（job152111679946）证据门 13类至少174 PASS、零失败/跳过；仅A2后端初验。新增 A2 精确绑定及参与者过滤行锁、撤回/消费竞态、历史不可改写负测；源/目标共享有序用户/组锁。A3 后端新增独立默认OFF AdminDeviceTransferService 与 V38 账本，来源Owner请求（不探测目标组）、不同目标Owner主动批准、原来源Owner确认消费，绑定源设备ID/来源组/目标组/唯一当前有效credential_epoch_id、请求者/批准者及实时会话epoch、DB十分钟有效期。事务候选 receipt→device→按UUID排序用户→组→credential；重用 DeviceRevocationService，源端撤销、审批终态 source_revoked、源/目标最小审计同事务，任何失败回滚，不自动重试。目标审计仅自身批准身份及receipt ID，不显示旧设备ID或源账号；旧group_id/历史保持原样，不复制数据、不创建目标身份/CA。WSS在transfer开关启用的V38候选中对已退休源ID拒绝订阅/发送前授权，原普通撤销语义不变；仍需真实WSS提交竞态及ACK/SQLite隔离验证。目标身份尚无独立注册接入实现，source_revoked不是迁移完成。A2/A3 HTTP/Web/Orval均未开放；新增PG18测试及证据门待实际CI，不主张完成三项缺口；A1创建权来源仍未定义。

### EQ-04 B 第三候选：并发重复请求与事件身份隔离

fa4f4b1e 的 PG18 #49419335243（job152115283465）实际证据门14类至少179 PASS、零失败/跳过，A2七项和A3三项初验通过；不等于迁移/成员加入产品交付。本轮在组/设备父锁内先用非锁定查询拒绝已存在活动申请，避免正常重复请求等待与相反锁序竞争；唯一约束仍为最终防线，不重试不确定写入。新增两项持申请行锁重复请求拒绝验证，A3历史目录源组可见/目标不可见，及真实PG18 Server事件服务的旧凭据重放、目标伪装拒绝和退休提交前真实行锁等待/提交后无ACK验证。测试独立目标身份只为隔离对照，不是已注册迁移目标。未验证旧Agent SQLite队列及真实WSS竞态；功能关闭后持久实时撤权仍需解决。现有普通注册没有迁移receipt绑定的独立授权证据，禁止将迁移同意当作签发/注册授权，不关联任意已存在设备。A1权源、A2/A3 HTTP/Web、完整目标注册、拒绝审计均保留。无实际授权、迁移或新依赖；本轮CI待验。

### EQ-04 B 第四候选：A2 HTTP命令与持久WSS撤权

6dd2a6fa 实际 PG18 #49421405093 job152122492786 的15类至少183 PASS，含重复请求锁等待拒绝、Server ACK/旧凭据重放隔离和历史目录范围，不代表真实Agent SQLite或WSS验收。新增 AdminMemberAdmissionRestController：仅独立 member-admission-enabled 和 member-admission-http-enabled 同时开启且普通管理链/非prod才可访问四个精确POST；现有Origin/CSRF/会话过滤及独立PF01禁止；1KiB严格JSON、明确动作确认、绑定由事务复核、不暴露账号目录。HTTP候选仅隔离MockMvc测试开关，未启用实际路由、未扩充默认OpenAPI契约，邀请交付/发现UI、请求预算、拒绝审计、Orval/Web及真实HTTPS验收待完成。WSS已退休ID隔离改由V38账本存在性决定而非写入开关；非空范围增加有界schema探测，若写开关开启但表缺失则拒绝。默认34仍不引用不存在的表；关闭开关模拟、实际重启/发送竞态及性能待验，不支持在线迁移。A1和A3目标独立注册权链未解决，门禁不变。本轮CI待验。

### EQ-04 B 第五候选：精确邀请交付与有界访问

b8ed97e7 Server Unit #49422084568 job152124849136 实际失败（439 tests、1 failed、4 skipped），原WSS测试将schema探测及授权结果共用mock。分离两类查询结果及验证调用次数，新增写开关关闭时持久fence和开关开启缺表拒绝用例，不修改持久撤权源码，不把失败记通过。6dd2a6fa BatchA取消无job，保留未验。A2 新增 POST inspect 仅精确receipt UUID，不枚举；目标本人或符合当前同组Owner和邀请关系（待审批Owner或已记录请求/批准者）可读，当前epoch、组保护、成功读取审计同事务；仅返回binding、approver、state（过期投影），不返回epoch/账号目录，不作为授权票据。其他命令仍复核三方。采用独立邀请限流预算60/min全局、12/min账号，复用现有有界本机缓存，429/no-store，无自动重试，不作为权限缓存；多节点限流和拒绝审计未完成。新增PG18必测两项，待实际CI。仍无正式OpenAPI/Orval/Web，真实浏览器、目标账号ID与交付渠道、A3新注册链及Agent/WSS联合验收保留；无实际授权或门禁变化。

### EQ-04 B 第六候选：最小契约与隔离Web邀请流程

0bf08a46 实际 PG18 #49422552774 job152126453928（15类至少187 PASS、零失败/跳过），Server #49422552861 修复通过；此前失败及取消保留。A2 新增精确POST self仅返回当前已认证账号UUID，无请求体/URL查询、独立开关、CSRF/Origin/HTTPS/会话和既有限流，不提供他人查询或权限。六条命令契约来自真实控制器注解，经现有Springdoc/Python/Orval构建期严格校验，Web继续复用现有运行时同源客户端（非生成客户端执行）。隔离管理面板明确读取本人ID/手动可信渠道交付、发起/读取/审批/确认/撤回，明确确认且无自动重试/持久化；客户端检查只是UX，服务端授权仍为唯一依据。新增PG18自身ID负测及Web传输负测，待实际CI。没有验证真实浏览器三方流程、可信交付通道、拒绝审计、目标存在性初始绑定及A3目标注册/Agent SQLite/真实WSS竞态；不据此关闭缺口，所有实际操作保持OFF。

### EQ-04 B 第七候选：后建账号隔离与拒绝审计

871281b5 的实际跨端契约 #49425189502 job152135588066 日志11 GET/15 POST、Orval 8生成及typecheck通过；PG18 #49425189368 job152135588519 实际15类至少188 PASS，self强制用例通过；既有HTTPS/Chromium和Web构建通过并非真实三方浏览器验收。目标仍由本人通过可信途径提供UUID，请求和审批不查询任意目标账户；目标本人读取、接受或撤回时仅允许数据库创建时间不晚于不可变请求时间的账号，锁下复验当前会话与创建时间，后建账号不得继承邀请。该约束不等于初始target epoch绑定，后者与可信交付仍待复核。Controller业务403拒绝在原命令事务退出后用独立事务写现有admin_access_log，仅已认证且当前有效actor、固定命令、denied，resource_id/device_group_id均NULL；不记录目标/原因/输入，不影响组内审计投影。审计故障固定告警仍拒绝，不声称全部拒绝已记录；安全过滤器/400/429及跨节点证据未覆盖。两项新增PG18强制负测待实际CI，无实际授权/迁移，门禁不变。

### EQ-04 B 第八候选：A2 三方真实 HTTPS 浏览器验收

871281b5最终14 PASS/1 CANCELLED（BatchA未验），证据文档46d16ea4 2/2。复用现有 native Owner HTTPS CI 的隔离 PG18/Caddy/Next/Spring/Chromium，不新建工具。独立EQ04合成flag仅托管Linux非root、既有native PF06安全前置满足时允许临时Server target37及A2两开关，默认34/正式配置不变。合成账号、组、设备仅测试fixture；四个独立浏览器会话，真实管理中心操作本人ID、取消、发起、审批、接受，真实同源负测与PG18最终角色、允许/拒绝最小审计、登出清理。未执行前记NOT RUN，不视为真实账号/可信交付、初始epoch、生产/发行证明。A1/A3未解边界及全部缺口保留。

**第八候选回归修复：** 923ea88a PG18 #49425633960 job152137148192 实际249 tests/1 failed：旧过期测试人工回填邀请至11分钟前但目标刚创建，撤回被新时间边界拒绝。仅将该合成fixture目标创建时间设为12分钟前以保持原测试前提；后建账号拒绝负测及授权实现均不变。真实UI标题补heading语义。修复后结果未取得，失败和BatchA取消保留。

### EQ-04 B 第九候选：目标端最小交付与独立队列隔离

4b8ee764实际HTTPS #49426278598 archive PASS/native FAIL（job152139359885 PF06管理/退组PASS后owner_web_runtime_eq04_admission，具体异常未知）；6eb8d67a修复待验。浏览器仅新增固定阶段标签诊断，不记录真实异常/UUID/密码。A3新增内部inspectTarget/approveTarget，精确receipt ID和目标组、当前Owner/epoch及原双Owner批准事务，目标投影只含id/targetGroup/state，已退休不产生注册/CA权限，无HTTP/UI。普通注册未绑定迁移receipt，独立PF01要求独占组及无既有设备，禁止复用其授权记录或退回普通token绕过逐次授权；A3新身份独立注册仍BLOCKED，须确定精确新CSR/授权来源及一次性绑定。Agent两独立临时SQLite的相同事件/序列、不同device/epoch/batch交叉ACK/重绑/持久halt负测待CI；仅模拟身份拒绝，不是实际mTLS或迁移。无实际授权、宿主写入、默认开关或发行变化。

**第九候选补证：** 6eb8d67a PG18 #49426412436 job152139827104 实际15类至少190 PASS、零失败/错误/跳过。8e6fec23 Agent unit #49427017650、Polkit #49427017485 实际cargo fmt失败，未执行新增Rust测试主体；仅修复格式，待CI，不将其视为Agent验收。

**第九候选第二次回归修复：** 6eb8d67a 最终11 PASS/1 FAIL/1 CANCELLED，A2 HTTPS #49426412490 native job152141024627仍失败；PF01 browser通过。ed8fbbe0 Agent unit #49427157045 job152142426795 cargo fmt仍失败，unit/clippy未执行。按实际末段差异修复；测试中的 halted operational queue 必须拒绝 public pending_batch()，改为断言拒绝并仅使用测试私有只读SQL核实源事件完整保留。不改运行时授权、队列API或恢复规则。本次修复待验。

**第九候选第三次验收收敛：** 8e6fec23 PG18 #49427017613 job152141924381 实际15类至少191 PASS、零失败/错误/跳过，目标最小交付/精确审批、来源隐藏、epoch拒绝及不签发令牌负测通过。HTTPS #49427017588 archive PASS/native FAIL（job152142509293，eq04_runtime_request_ui）；本人ID之前阶段通过，具体异常未披露。取消断言DO单$分隔符明确无效，修复具名$eq04_cancel$块；角色select显式可访问名称、精确combobox，取消限制确认区域、细化固定阶段诊断。不是已确认唯一失败根因，须实际浏览器复验；不放宽测试、未操作真实权限或数据库。a0a740e4 Agent测试仍在途，不计PASS；A1/A3授权来源仍待独立决策。

**第九候选第四次验收收敛：** a0a740e4最终8 PASS/1 CANCELLED；Agent #49427540626 job152143763497实际跨身份SQLite测试ok、核心129 PASS/0 FAIL/1 ignored，Windows/Polkit/APT均PASS；BatchA取消。405c8b89 HTTPS #49428007579 archive PASS/native FAIL（job152145413483，eq04_runtime_approve_ui），此前发起/取消/负测阶段通过，具体失败未确定。细分审批读取及响应诊断，204以HTTP无体语义、长度/finished、真实Fetch空文本校验、UI成功及PG18状态复核替代DevTools body资源依赖；已有PG18/前端测试补显式pending null与精确审批断言，保留全部安全约束。待CI，不认为已完成三方浏览器。SQLite仅隔离本地模拟，真实mTLS迁移/独立新身份仍未验。

**当前收敛证据（2026-12-15 UTC）：** 4b788041 HTTPS #49429239147 native job152149720412 实际日志00:29:58Z EQ-04 A2 SYNTHETIC BROWSER PASS（四会话、显式取消、三方真实UI、跨组/CSRF/重放拒绝、PG18精确角色与最小审计、登出），archive尚在途；PG18 #49429239140 job152149719897 15类至少191 PASS、零失败/错误/跳过。8e6fec23 BatchA #49427017677三jobs152142222965/152142223695/152150691818最终SUCCESS，既有真实Rust/双mTLS/Chromium、PG18事务及第二隔离runner恢复；非A3新身份迁移或独立DR。A2合成三方流程通过，仍保留初始target epoch/可信渠道、全部拒绝审计和分布式限制缺口；A3独立注册/新CSR与receipt绑定、实际WSS发送竞态/旧outbox网络未验；A1权源未定。停止新增局部候选，核实在途CI及实际缺陷，等待维护者独立授权或明确限定退出，不自行扩权/关闭缺口/结项，默认及发行门禁不变。

### EQ-04 方案 A 限定结项（维护者批准，2026-12-15 UTC）

4b788041 最终14/14 SUCCESS；Batch A #49429239193 三jobs152150879733/152150880157/152159390258全部SUCCESS。A2 #49429239147 双jobs通过，native实际三方HTTPS、PG18角色/最小审计、登出PASS；PG18 #49429239140 至少191 PASS；Agent a0a740e4 #49427540626 跨身份SQLite PASS；前8e6fec23 Batch A #49427017677 三jobs PASS。A1权源BLOCKED；A2仅合成完整，初始target epoch、可信交付、全部拒绝审计、分布式限流及实际授权未验；A3仅源退休/最小交付/历史/Server ACK/持久scope fence/SQLite分层通过，目标独立注册/新CSR/receipt绑定权源BLOCKED，完整HTTP/Web、实际WSS发送竞态/真实旧outbox mTLS/迁移NOT RUN。三项PF06缺口仍保留，不改变实际权限或发行Gate。V2.1 81/100、6/10；停止EQ04，不启动EQ05。结项文档修复d05e875f 3/3（docs #49430802518实际29 PASS）、08661be7回归4/4、9da976b1 2/2；最终BatchA实际PG18/双mTLS/Chromium及第二隔离runner恢复PASS，非真实迁移/独立DR；完整证据、历史失败、取消与未验见[唯一账本](../planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)。

### PR-01 权源决策检查点（2026-12-16本地 / 2026-12-17 UTC，独立任务授权；后续维护者部分批准）

基线ce3bb24f，功能77a9299a；既有EQ04三方合成与源退休证据不重复。任务授权不等于权限、身份、签发或注册批准。

| 决策 | 已核实边界 | 待维护者批准的最小候选（非实现授权） |
| --- | --- | --- |
| A1 | AdminPrincipal无全局authority，MANAGE_GROUP限已有组，首次bootstrap非一般权源，V35仅保护开发 | 独立组织治理主体签收精确、可撤销、有期限的组织创建权及独立批准权；请求者/批准者/目标Owner互异。明确授予者、保管/撤销、组织边界及首批主体来源；不从组Owner、首次bootstrap、配置/客户端或PF01推导。无具体权源则BLOCKED。 |
| A2 | request/approve不查目标，accept核当前epoch和created_at而非初始epoch；业务403最小审计，过滤器/400/429及跨节点未覆盖 | 建议目标本人当前会话主动生成短时一次性邀请意向，精确绑定目标/组/角色/epoch及期限，经另批可信渠道交付；Owner不得探测任意账号或取得账号存在性/epoch。会话变化、过期、撤回、重放拒绝；分别确定安全过滤器/400/429最小审计和跨节点限流权威/预算，禁止敏感日志和自动重试。绑定时点、交付、审计范围及跨节点依赖待决，不擅改协议。 |
| A3 | TargetHandoff非注册权；组内token及CSR/SPKI审核不绑定退休receipt；PF01保护谱系不可作为普通授权 | 独立目标注册审批和签发权源待明确；候选将退休receipt、目标组、全新device ID、CSR摘要/SPKI、批准者/epoch、期限/版本/一次性消费绑定。独立注册逐次审核，签发仍另行授权；旧身份/历史/队列留源，不自动迁移，不将receipt作为bearer注册权限。权源及失败恢复未定则BLOCKED。 |

后续必要验证（NOT RUN）：A1三方互异、伪造/越界/撤销/过期/并发唯一消费、审计失败全回滚；A2非枚举、旧epoch/后建目标/重放/撤权拒绝、原角色及其他grant不变、审计/限流负测；A3错receipt/CSR/SPKI/组/新旧ID、过期/并发、历史隔离、WSS发送前复查、旧outbox真实隔离mTLS与精确ACK。仅批准变更触发现有PG18/HTTPS/Agent定向回归；不新增实际角色、迁移、签发、注册、宿主或生产操作。A1/A3候选认可、具体权源BLOCKED；A2本人主动意向及初始epoch绑定获批，审计/限流待细化；无新增功能/CI，不关闭PF06三项差距。
