# Lanveriq Definition of Done — 现行交付验收

**ACTIVE · 2026-11-22 · v0.1 NOT RELEASE READY.** D0 technical sign-off authorizes source development, NOT production. Old unit-only CI rules have been superseded by [L1/L2/L3](../testing/strategy.md).

## 任务级完成与停止条件（2026-12-07 维护者批准）

- 当前 ACTIVE PLAN 的唯一任务 ID、依赖、冻结范围、非目标、有限检查点及验收标准明确；同一任务可以跨会话续作，不能为局部检查点新增编号或重复验收。
- 正式产品源码、相关配置、契约及必要测试完整交付；普通失败在范围内修复，必须安全负测和真实 L1/L2 通过；必要本机观察、独立 L3 和生产授权按既有独立边界执行。
- 性能记录真实基线/测量、不可比项和 NOT RUN；无测量不加分，未满足必需退出项不得结项。
- 核实最终功能 SHA 和所有必要工作流结论、保留失败/取消/未运行，完成 Git 可回滚提交、相关 SPEC、任务账本、CURRENT_STATUS、评分与必要 Gate 更新。docs-only SHA 不替代功能 CI。
- 仅满足已批准开发退出才标限定 DONE 后停止；未满足则 IN PROGRESS 或具体 BLOCKED，不自动开始下一 PF。单写入者交接必须记录最新 SHA、未提交工作归属、待验 CI 和下一动作。

## 每次功能提交
- [ ] 查看真实 `main` SHA、代码与锁文件、相关 ADR/需求、[CURRENT_STATUS](../CURRENT_STATUS.md) 和 [release-gap register](release-gap-register.md)。
- [ ] 明确功能范围、边界、不授权行为、完整性/认证/重放/回滚风险；优先成熟平台/SDK/库，禁止不必要自研。
- [ ] 目标安全/数据库/ACK/证书变更有**实际执行**的负向测试和 L1，证明拒绝伪造、越权、过期、吊销、重复或审计缺失。
- [ ] 涉及 Flyway/JPA/PKIX/TLS/SQLite/角色/事务则有相应 **L2 真 PostgreSQL18 Testcontainers、真实 TLS/Reqwest 或 Chromium 合成链路**；不能只编译或伪造 XML。
- [ ] L1/L2 结果归属于**确切功能 SHA**；每项 run ID/URL、实际环境和 PASS/FAIL/PENDING/NOT RUN 都有记录，旧失败 SHA 不得删改。
- [ ] 新 DB 迁移检查 Flyway 版本、旧 Vxx 升级、历史不可变、角色分离、审计与事务并发；正式生产开关保持 OFF。
- [ ] 改动 SPEC/API/测试文档及 CURRENT_STATUS，如变更 Gate 则同步 [release-gap register](release-gap-register.md)。区分 docs SHA 与 feature SHA，更新 ADR 的取代关系。
- [ ] 只在 main 可回滚提交，没有强推；交接说明做了什么、无法证明什么、下一项有何可验收退出标准。

## 性能与工程优化的验收约束（2026-12-02）

- 按当前 PF 任务的[优化范围](linux-v01-reuse-first-delivery-path-2026-11-24.md)说明是否涉及性能热点、运行时/fixture 分离、CI 或接口契约；有相关变化时记录可比较基线、功能 SHA、测量环境/方法、前后结果和未执行项。[性能指标及口径](../testing/strategy.md#performance)为唯一规范。
- 优先小步可回退变更、受影响组件的 fmt/lint/typecheck/test 与必要 L2；不为缩短时间跳过独立负测、安全检查或授权。无足够基线时标 NOT RUN/待建立，不能写成已达到目标；不新增独立发行门禁，也不提前实施后续 PF。
- 保留旧失败和取消记录。配置、权限、身份、审计/ACK、默认 OFF 和实际功能验收优先于任何吞吐或评分提升。

## 额外 Gate
UI 要满足唯一 Next.js `apps/web`、Base UI/Tailwind 设计 tokens、断开/未知/拒绝态和键盘/触控/滚动/窄屏/无障碍验收，不得伪造设备在线数。原生桌面 UI 遵循[桌面设计系统](../development/desktop-design-system.md)，实际检查导航、状态、手动数据、窄窗、主题、键盘与禁用边界。本机 MVP 的首要桌面为维护者实际 Pop!_OS 24.04 KDE/X11，其他桌面分开验收，不强制切换；本机观察不得替代发行 L3。2026-11-28 维护者批准本机开发结项与商业发行分离：MVP-08 保留锁/许可工程证据、原生/只读等价、实机及迁移验收；权属、第三方正式许可与发行批准独立归 G-05/G-07/G-09，不阻塞通过本机验收后的非发行源码迁移；不授权违反许可、分发或安装。OS 真实支持必须有 Pop!_OS24 systemd 非 root/会话/密钥/断网恢复/安装升级 L3 证据。正式发布还必须有官方 FIDO/CRL、外部 WORM/可信时间、真实 WebAuthn MFA、CA/HSM、隐私许可、备份恢复和组织正式审批；合成 CI 不能关闭。

**2026-11-29 MVP-10 方案 A（维护者明确批准）**：限定本机离线注册准备，采用 Rust CSR/状态模型、隔离 PG18 真实签名叶事务、原生全量基线及实际新增负测步骤、维护者正向与取消终端的分层证据结项；其余物理观察及真实注册保留 NOT RUN，新原生剩余 CI 保留 PENDING。真实注册/CA/管理员/身份写入独立授权，所有正式发行 Gate 不变；（MVP-11 后续方案 A 见下）不是普遍放宽验收标准。详见[任务账本](local-mvp-tasks.md)。

**2026-11-29 MVP-11 方案 A（维护者明确批准）**：本机结项限定一次性隔离环境的测试签名原生包、固定动作逐次授权、拒绝/取消/篡改/回放与真实 systemd idle 生命周期（安装不启动/自启、独立启动、停止、自启/禁用及卸载保留数据）。可分层验证，须记录实际功能 SHA 和各项证据；不以静态检查或无 systemd 的 OCI 代替实际服务。独立发行根/高水位/可信时间、产品 broker、真实宿主机安装、COSMIC L3 仍归正式 G-05/G-09，未批准；ReviewLab 永久拒绝、不部署。缺本机限定验收则 BLOCKED，生产 OFF。

**2026-11-30 MVP-16 方案 A（维护者明确批准）**：本机退出限定既有 MVP-01～15 结项及分层实际证据复核、统一操作入口、联合业务链（真实隔离 Rust/SQLite/双 mTLS/PG18/Spring/Chromium、授权/断网/精确 ACK/拒绝）与发布差距、工程评分、交接复核。隔离签名 APT/Polkit/systemd、离线 CSR、原生窗口、本机 Web/心跳及安全收尾分别保留实际证据级别；不要求重复已有所有人观察或已验 CI。真实新身份注册/CA 签发、产品安装 broker、宿主安装/升级/停止卸载完整连续流程、独立 L3 和组织签收保留 NOT RUN/独立授权；不把分层证据冒充连续实机或发行验收。只复用现有入口和测试，不新增运行时或为结项打开门禁。详见[任务账本](local-mvp-tasks.md)与[统一操作入口](../operations/installation.md)。本次范围仅适用于 MVP-16，不关闭 G-01～10。

## 交付记录格式
`task ID, feature SHA, docs SHA, modified files, actual workflow/run links, L1/L2/L3 + environment, negative tests, PASS/FAIL/PENDING/NOT RUN, remaining blockers, next exit criterion`.

[Engineering playbook](../governance/engineering-playbook.md) · [Doc authority](../governance/document-lifecycle.md) · [Current status](../CURRENT_STATUS.md).
