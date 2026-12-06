# Lanveriq v0.1 发布门禁（唯一 LIVE-GAP）

**LIVE-GAP · 2026-12-01 · main · v0.1 NOT RELEASE READY。** 所有责任方是**尚待指定并独立签字的角色**，不是已经取得的发布批准。Gate 不能通过开发评分、CI 合成测试或界面勾选自动关闭。

[当前真实能力](../CURRENT_STATUS.md) · [工程路线](linux-v01-reuse-first-delivery-path-2026-11-24.md) · [验收等级](../testing/strategy.md) · [历史完整报告](release-readiness-2026-11-13.md)

## G-01–G-10：发布所需的真实退出证据

| Gate | 已有的非生产证据 | 必须补齐、由独立主体验收 | 责任类型 | 状态 |
| --- | --- | --- | --- | --- |
| **G-01 FIDO 官方来源** | D4-C9～C16 合成签名与 PG18 拒绝 | 官方 MDS BLOB 来源/证书链/撤销/可信时间/独立高水位 | PKI/安全 | **OPEN** |
| **G-02 独立 WORM** | PG18/离线对象锁证据 | 脱离业务及存储 root 的真实不可删、KMS/高水位、删除权攻击实测 | 安全/SRE/法务 | **OPEN** |
| **G-03 管理员 WebAuthn 双审** | 未可信凭据候选与反例 | 不同真人管理员的合法 RP/Origin/硬件 MFA、撤销/审计与拒绝自审 | 身份安全 | **OPEN** |
| **G-04 生产设备 CA** | 隔离 CSR/PKIX/TLS1.3 mTLS | 正式 CA/HSM/KMS、根托管、身份、签发/撤销/轮换和恢复 | PKI/安全 | **OPEN** |
| **G-05 签名 Agent 与 GUI 安装** | 2026-12-01 专项 FROZEN，A-03 BLOCKED（图形 VM NOT RUN）；[现行专项及证据](../product/linux-desktop-installer-v01.md)：同仓双签名、真实不同 ELF 产品单账本及保留树 OCI、GPUI CI PASS | 独立发行/见证/可信时间/撤销/高水位、产品 broker 与逐次授权、真实 systemd/完整锁边界及 Pop!_OS L3 | 发行/安全/产品 | **OPEN** |
| **G-06 正式业务端到端** | [首次同源 Linux runner 只读库存全链 #45365942781](https://github.com/kunlong-luo/lanveriq/actions/runs/45365942781)；[2026-11-25 断网保留→恢复精确 ACK→PG18 revision 2→授权 Next.js 手动刷新 #45554279736 SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/45554279736)（[L2 报告](../development/linux-inventory-reconnect-exact-ack-nextjs-l2-2026-11-25.md)） | 合法真实设备、生产 CA/MFA、真实用户登录/RBAC 与隐私/网络/业务全链授权 | 全栈/安全 | **OPEN** |
| **G-07 法务/隐私/许可证** | 隐私设计和第三方素材审查 | 终端与员工明确告知/授权、数据保留删除、RustDesk AGPL/Pro、产品权属及发行依赖书面批准 | 法务/隐私 | **OPEN** |
| **G-08 生产 SRE/灾备** | 隔离 PG18/Caddy/备份验证 | 独立密钥、运维、真实升级回滚、监控、灾备恢复、应急签收 | SRE/安全 | **OPEN** |
| **G-09 真实 UX/Pop!_OS L3** | GPUI 唯一桌面、KDE/X11 限定本机 MVP [证据](local-mvp-tasks.md) | 独立许可 COSMIC/Wayland 实机 GUI、权限、键盘/无障碍、取消/升级/卸载与后台可发现性 | UX/设备所有人 | **OPEN** |
| **G-10 Windows/RustDesk 范围** | Windows CI、RustDesk 合成协议 RD-2 默认拒绝 | 独立许可证/用户许可/L3，或书面批准 v0.1 OUT OF SCOPE | 产品/法务 | **OPEN / OUT OF SCOPE 待决定** |

**G-06：** [恢复后重送/乱序仍保持 PG18 当前行](../development/linux-inventory-post-reconnect-idempotency-l2-2026-11-25.md) `9ba85399` / [#45571463449 SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/45571463449)；生产身份/授权 **OPEN**。

**G-06/G-08 补充证据：** [ACK 未送达 Rust、PG18 已提交的原请求重送](../development/linux-inventory-ack-withheld-replay-l2-2026-11-25.md) 功能 f83aeab6 / [Linux #45581861955 两 jobs SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/45581861955)；[PG18 SIGKILL/WAL 恢复后重送](../development/linux-inventory-pg18-crash-wal-replay-l2-2026-11-25.md) 功能 3e5b7009 / [Linux #45583968475](https://github.com/kunlong-luo/lanveriq/actions/runs/45583968475) **两 jobs SUCCESS**。没有真实跨机备份、法务许可、真实设备 CA/MFA、L3 或 RPO/RTO，两个 Gate 均 OPEN。

**G-08：** [PG18 跨 runner L2 #45742025955 PASS](../development/linux-pg18-cross-runner-artifact-restore-l2-2026-11-26.md)；[实体机 DR 执行卡](../operations/g08-physical-dr-operator-card-2026-11-26.md)已备（工具 L1）。真实物理机、独立 WORM/KMS/高水位、SRE/RPO/RTO **NOT RUN；OPEN**。

**预览发布 ≠ 正式 Agent 发行：** `v0.1.0-dev.1` [源码预览候选](../operations/source-preview-v0.1.0-dev.1.md) 的 [L1 #45557337790 SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/45557337790) 只证明本地合约拒绝虚假批准和安装包附件，**未创建 Release/tag，不能视为 G-05/G-07 或任何 Gate 签收。**

**2026-12-06 PF-01 开发/独立安全分层（维护者批准）：** 开发限定结项以 [ACTIVE PLAN](linux-v01-reuse-first-delivery-path-2026-11-24.md) 最新退出为准，尚未通过完整合成native复验（#47607368206 FAIL，6d964ffa 修复待复验）。以下集中安全缺口保留 NOT RUN：G-03 实际独立保管者、逐动作批准发布/撤回与拒绝自审；G-04 独立测试PKI、受保护edge/transport及签发/撤回；G-06 实际具名OS/DB/HBA/ACL/RLS、完整普通独立四端六动作/关闭及负测；G-08 持久权属/ACL/未来身份、原服务恢复和信任/权限撤回、数据保护；G-09 实际独立普通GPUI与恢复。复用本机或已批专项边界，仍须真实分离、精确批准、无原身份/信任覆盖及安全收尾。不是新增Gate/任务，未通过不得开放真实独立信任使用或生产/发行；G-05仍FROZEN，全部Gate OPEN，任何合成CI或限定DONE不替代独立签收。

## 最近实测 ≠ Gate 放行

| 截止阶段 | 功能 SHA / 实际原生 CI | 仅证明 |
| --- | --- | --- |
| **L2B-32/33** | [双 CI signer/gpgv 17/17](https://github.com/kunlong-luo/lanveriq/actions/runs/45566961126) · [空缓存双回放/分离 RO 锚点 20/20](https://github.com/kunlong-luo/lanveriq/actions/runs/45569177575) | APT 确实采用旧不同 Packages，同序列旧 witness 真签名也有效，分离 CI 批准摘要拒绝双回放与缺锚点。**非独立托管高水位**。[报告](../development/desktop-tauri-l2b33-cold-cache-double-replay-anchored-oci-2026-11-25.md) |

早期 [L2B-22](../development/desktop-tauri-l2b22-polkit-inert-action-review-2026-11-24.md)、[L2B-24](../development/desktop-tauri-l2b24-native-polkitd-rust-subject-authorization-l2-2026-11-24.md)、NXT/D4/FIDO/WORM 以及所有 CI **FAIL→修复**链保留在原 dated reports、[GitHub Actions](https://github.com/kunlong-luo/lanveriq/actions) 和 [历史验收账本](release-readiness-2026-11-13.md)；不能当成今天的生产许可。

## 正式发行门禁退出顺序（非当前开发顺序；[现行工程评分（独立 V2）、0/10 发布门禁](project-scorecard.md) · NO-GO）

2026-12-01 维护者批准先执行 [PF-01～08 产品任务](linux-v01-reuse-first-delivery-path-2026-11-24.md)，G-05 专项 FROZEN；以下为恢复发行专项后仍须满足的独立门禁退出条件，并非当前开发指令。PF 开发结项不关闭 Gate，不提前执行 G-05/G-09。

1. **G-05/G-09**：依[安装器规范](../product/linux-desktop-installer-v01.md)复用已验产品单账本 OCI，完成独立信任、真实执行端、授权和 GPUI 端到端。
2. **G-05/G-09 L3**：具名设备/操作者书面许可，真实 Pop!_OS 24.04 COSMIC / Polkit 对话框/升级回滚/卸载和合法独立无托盘 Agent 生命周期。
3. **G-01～04/G-07～08/G-06**：官方可信源、独立 WORM、CA/MFA、法务/SRE 与真实业务全链签收；G-10 另定首发范围。只有真实责任人、对应**功能 SHA+CI+L3 证据**、拒绝负测和回滚均齐全才可改变状态。

**全部 Gate 保持 OPEN；v0.1 NOT RELEASE READY；生产联网、采集、远控、自动恢复、CA 签发 OFF。**
