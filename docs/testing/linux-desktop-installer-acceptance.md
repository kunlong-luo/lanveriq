# G-05 / G-07 / G-08 / G-09 — Pop!_OS 24.04 desktop installer acceptance

**TEST PLAN · 2026-12-01 · GPUI / GPUI Kit · G-05 OPEN · independent L3 NOT RUN · v0.1 NOT RELEASE READY.**

Current product scope: [ADR-0013](../architecture/adrs/0013-tauri-desktop-installer-idle-agent.md) security/lifecycle requirements; [ADR-0014](../architecture/adrs/0014-gpui-desktop-candidate.md) sole native GPUI architecture; [installer specification and exact functional evidence](../product/linux-desktop-installer-v01.md). The former Tauri/WebKitGTK build, ABI and L2B-1–27 evidence is preserved in the [immutable historical matrix](https://github.com/kunlong-luo/lanveriq/blob/4b8210c8a3403c0b91576b0d85c0a202aa5c1108/docs/testing/linux-desktop-installer-acceptance.md); it is not an active GPUI prerequisite. All historical failures and NOT RUN remain available there.

### Current reusable evidence

| Layer | Verified scope | Limits |
| --- | --- | --- |
| GPUI | [3d47a722 / #46565339518](https://github.com/kunlong-luo/lanveriq/actions/runs/46565339518) SUCCESS; native source build, tests and dependency/license checks | Not signed GUI distribution or privileged interaction |
| Native product lifecycle | [c2685ffa / #46569358065](https://github.com/kunlong-luo/lanveriq/actions/runs/46569358065) SUCCESS; same InRelease/Packages, real current/prior ELF, direct native APT install/upgrade/remove, retained tree and lock/reopen | Disposable networkless OCI, no systemd or actual logind consent |
| Durable transaction | [fa024bab / #46570672078](https://github.com/kunlong-luo/lanveriq/actions/runs/46570672078) SUCCESS; SQLite file custody, pre-consent readiness, atomic reserve, replay refusal | Not externally anchored rollback protection |
| Broker review | [4b8210c8 / #46575001443](https://github.com/kunlong-luo/lanveriq/actions/runs/46575001443) SUCCESS; core 11/11, SQLite 21/21, IPC 24/24, native system-bus refusal; embedded native audit test | Unapproved backend, no approved policy, package mutation endpoint or real active graphical consent |
| Fixed root-side ledger | [ac094c01 / #46574663413](https://github.com/kunlong-luo/lanveriq/actions/runs/46574663413) SUCCESS; actual fixed path/custody through OCI lifecycle and reopen | No host provisioning or independent anti-rollback approval |
| Self-contained joint audit | [4b8210c8 / #46575001260](https://github.com/kunlong-luo/lanveriq/actions/runs/46575001260) SUCCESS; actual product archive and lifecycle with fixed root ledger | Disposable OCI only |

**One handoff, no repeated setup:** see the specification's existing external approval checklist. Before any authorized nonproduction host installation, independently record actual publisher/witness public fingerprints and custody domains, reviewed release and time/revocation/high-water sources, named device/operator, allowed operations and cleanup. No private key transfer or ordinary chat approval substitutes for independent review. If missing, continue default refusal; do not ask the owner to repeat proven CI or switch their normal KDE/X11 development session. COSMIC/Wayland is a separate independent release target. No commands are authorized by this matrix.

**Scope A approved by maintainer (2026-12-01):** [product specification](../product/linux-desktop-installer-v01.md). Develop the full GPUI install/consent/upgrade/remove flow for a separately scoped disposable graphical VM. Before real execution identify and verify the VM, snapshot, isolated network, synthetic identities, operator and scope. Actual VM joint acceptance NOT RUN. No formal L3/release gate closes, no real host installation or product authorization bypass. The first GPUI nonexecuting plan preflight/automatic cancellation integration is CI PENDING; all actual package buttons remain disabled.

## L1 — source and negative tests (partial evidence PASS; full installer NOT RUN)

- [ ] Desktop UI can compile offline from a locked toolchain and render welcome, consent, preflight, install, progress, paused/disabled, active, failed, update and uninstall states; no false healthy/network status.
- [ ] Consent required and unticked by default; cancellation or denied PolicyKit/polkit authorization cannot install, configure, start or enable the service.
- [ ] Fixed paths/arguments in native bridge; deny arbitrary binary, shell, filesystem path, symlink, package version, unit override and privileged action not allowlisted.
- [ ] Reject invalid signature, package identity, hash, OS/architecture, downgrade, expired/revoked release, unsigned config, unaudited drop-in and legacy manually installed /usr/local binary conflict.
- [ ] A non-root GUI cannot access protected keys or use the Agent's privileged identity. Diagnostics redact secrets and never display private SQLite state or user identifiers by default.
- [ ] GUI closure does not trigger service control. Desktop application has no tray/login-autostart resident component.
- [ ] Existing Agent production network/collection/remote/auto-recovery/CA flags remain default-OFF; RD-2 negative gate included.

## L2 — disposable environment (product package lifecycle PASS; actual authorized GUI/broker NOT RUN)

- [x] **原生 root-side D-Bus 同行核验拒绝子项仅限 OCI L2**：真实 root-side system D-Bus ReviewLab 读取系统总线提供的 Unix UID/PID、核对内核 /proc，再运行 Polkit 共 8 次拒绝，跨进程 nonce 重放及恶意 argv/环境/类型拒绝；9/9 服务端单测模拟 Polkit `yes` 仍不可安装。[#45382618806 SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/45382618806)。**不能认作可执行 Agent 安装事务的 root broker**。
- [x] **真实本机 Polkit 规则覆盖负测仅限 OCI L2**：测试规则让真正 polkitd 对 nobody/install 返回 YES，但 root ReviewLab 必须因无独立签名/发行批准返回 NOT_APPROVED；D-Bus 名称冒充、nonce 重放和其它身份动作继续拒绝。**这不是成功授权安装**。[#45385719766 SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/45385719766)。
- [x] **原生 Polkit 拒绝子项仅限 OCI L2**：真实 polkitd/DBus + Ubuntu24 `pkaction/pkcheck` + Rust 固定动作自身 PID/start-time/UID 绑定；三动作 × 两非 root 系统账号 **6/6 确切拒绝**、5 类参数/环境伪造拒绝；没有管理员交互、root broker、成功 APT 授权或真实 COSMIC 会话。[#45379398181 SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/45379398181)。
- [x] **APT 技术子项仅限 OCI L2**：使用当前编译真实 Agent .deb + CI 临时 signer 的唯一 Signed-By file: repository，经系统 APT 实际 install、同版 reinstall、remove，八类不可信签名/索引/包篡改拒绝；**不含 GUI/Polkit/官方签名**。[#45376989866 9/9 SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/45376989866)。
- [ ] Build the sole GPUI/GPUI Kit native desktop distribution candidate with locked Rust dependencies, audited actual runtime/ABI closure, approved signed package verification, cryptographic provenance and exact reviewed version. Source/GUI-only build is not this check.
- [x] Product package lifecycle technical subcheck: actual lanveriq-agent current/prior distinct ELF, same signed repository, install/upgrade/remove, full fixed retained tree, lock failure and durable reopen ([#46570672078](https://github.com/kunlong-luo/lanveriq/actions/runs/46570672078) SUCCESS). CI-only signer/process authorization; not actual product GUI or service state.
- [ ] With isolated disposable Ubuntu24 VM and snapshot: install GPUI manager and separately approved broker bootstrap; neither implicitly installs or starts an unapproved Agent or accesses employee data.
- [ ] Using a **separately authorized** lab test policy: approved helper grants only requested package/config/service operations. Test denied/revoked/unprivileged users.
- [ ] Install Agent package, inspect dpkg ownership, systemctl cat/show effective properties, ensure no unknown drop-in, prove no network permissions or collection.
- [ ] Simulate safe service start/stop where separately approved; GUI exit and logout do not kill independent service. No tray/Dock icon appears while the system unit remains discoverable.
- [ ] Upgrade/reinstall interrupted and rolled back; dry-run removal retains operator config and local persistent state; purge gated separately.
- [ ] Reboot after explicit approval; confirm boot-autostart state matches separately recorded choice (never inferred from installation).
- [ ] Save exact source SHA, actual CI run IDs, artifacts, test logs, negative outcomes and rollback steps; skipped jobs remain NOT RUN.

## L3 — authorized real Pop!_OS 24.04 / COSMIC (NOT RUN)

- [ ] Host OS/architecture/kernel/COSMIC and hardware inventory captured without employee identifiers; owner/operator written consent to install/inspect/reboot.
- [ ] First-launch GUI with system fonts, display scaling, keyboard/screen-reader, no native surprise scrollbars, permission prompts and admin denial verified on the actual target.
- [ ] Signed installer authenticity and repeatable package install/upgrade/rollback tested with real polkit and dpkg; no unrelated files or existing custom user state overwritten.
- [ ] Real effective unit/daemon state, non-root DynamicUser, owner-managed config, private key directory protection, OS and Caddy connectivity OFF and fail-closed drop-ins validated by independent operator.
- [ ] Explicit start/boot opt-in separately approved where permitted; GUI closes; logged-in COSMIC session ends; service can remain running independently without persistent tray/taskbar/Dock icon. App remains discoverable by user and administrator; normal uninstall/stop controls present.
- [ ] Actual stop/disable/uninstall and retention/revocation completed with organizational record; no covert installation, no forced persistence, no anti-uninstall.
- [ ] Security/privacy/legal, installation/OS maintenance, accessible UX and SRE reviewers sign-off; G-02 independent WORM and G-01/G-03/G-04 admin/PKI gates remain separate.

**Acceptance tiers:** source design = no execution; L1 pass ≠ L2; L2 Ubuntu synthetic pass ≠ actual Pop!_OS L3; GUI installation pass ≠ production Agent fleet authorization. Any test failure is recorded before remediation. G-05/G-07/G-08/G-09 remain OPEN, and **v0.1 NOT RELEASE READY**.
