# Lanveriq 当前状态 / Current status

**LIVE-FACT · 2026-12-03 · `main` · v0.1 NOT RELEASE READY。** 本页只保留**目前有效的项目事实与下一步决策**；每次 CI 的详细失败、修复、确切命令留在[有日期的验收报告](README.md)和 [GitHub Actions](https://github.com/kunlong-luo/lanveriq/actions)，不在此反复追加整段历史。

> **未获批准的生产能力全部关闭：** 生产联网、设备/员工采集、自动恢复、远控、官方 FIDO 来源提升信任和 CA 证书签发均为 **OFF**。目前无正式签名的一键 Agent 安装包、有效的用户端 root 安装 broker、获许可 Pop!_OS 24.04 COSMIC 实机 L3、管理员 WebAuthn MFA、生产 CA、独立外部 WORM/可信时间与法务/SRE 签收。**G-01–G-10 OPEN。**

## 唯一实际应用和技术栈

| 目录 | 现行实现 | 真正可运行的边界 |
| --- | --- | --- |
| [`apps/web`](../apps/web/README.md) | **唯一 Web Console**：Next.js 16.4.5、React 19、Tailwind 4、Base UI | [Pages](https://kunlong-luo.github.io/lanveriq/) 是断开业务的演示；真实接口仅临时本机授权验收或隔离 CI L2 |
| [`apps/server`](../apps/server/README.md) | Java 25、Spring Boot 4.2.0、Gradle、JPA/Hibernate、Flyway、PostgreSQL 18.7 | mTLS/PG18 合成事务；真实 CA、正式管理员登录/MFA 仍锁定 |
| [`apps/agent`](../apps/agent/README.md) | Rust 1.100、SQLx SQLite、rustls mTLS | 手动 once/send 已合 main；用户提供 Pop!_OS once/SQLite 日志，send 本机 HTTP200/精确 ACK PASS（维护者日志）；生产默认 OFF |
| [`apps/desktop`](../apps/desktop/README.md) | GPUI Kit 0.11.0 / GPUI 0.3.14 / Rust 1.100 | 本机单次 mTLS 已验；**无实际 GUI 安装/服务启动/生产联网** |
| [`deploy`](../deploy/caddy/Caddyfile.reference) | Caddy mTLS、LAN/WAN 负测、RustDesk 隔离候选 | 无公网生产路由、远控 RD-2 保持 OFF |

不存在 `apps/web-next`、第二套 Vite Web 或 Maven 后端。目录责任和裁剪依据以 [README 结构地图](../README.zh.md)、[目录治理审计](governance/repository-layout-audit-2026-11-24.md) 为准。

## 本机 MVP（个人开发环境，非生产 L3）

**MVP-01～16 DONE（16/16，限定本机）。** GPUI 唯一桌面；MVP-08 KDE/X11 12/12；MVP-09 GUI mTLS/隔离断开/超时/收尾 PASS，共享后端停机/GUI 负例 NOT RUN；MVP-10 方案 A 合成 CSR、PG18 负测及原生/本机分层 PASS，真实注册 NOT RUN；G-08 两次恢复 FAIL 保留。MVP-11 方案 A 隔离签名 APT/授权/systemd PASS，实机安装及正式 broker NOT RUN。完整 SHA、CI 与限制见[任务账本](planning/local-mvp-tasks.md)。

## 关键验收与独立门禁

- [源码预览候选](operations/source-preview-v0.1.0-dev.1.md) NOT PUBLISHED；[合成业务 L2 与 G-05/G-08 历史证据](planning/linux-v01-reuse-first-delivery-path-2026-11-24.md) 保留实际成功与失败。真实设备身份、生产业务和正式签名安装仍未批准。
- [Linux 断网、ACK 与 WAL 业务证据](planning/release-gap-register.md)：G-06 OPEN；[跨 runner PG18 恢复](development/linux-pg18-cross-runner-artifact-restore-l2-2026-11-26.md) 仍为同 GitHub 管理域，独立 WORM/KMS、真实跨物理机恢复、SRE 签收 NOT RUN。[G-08 执行卡](operations/g08-physical-dr-operator-card-2026-11-26.md) 保留，G-02/G-08 OPEN。
- [上一版完整关键验收记录](https://github.com/kunlong-luo/lanveriq/blob/ee6422db14545d78369fb3240863789de2d3a22b/docs/CURRENT_STATUS.md) 为固定历史，不另行重复 CI 日志。

## 下一项退出目标（不等于批准上线）

**MVP-01～16 与 WEB-UI-01 限定结项**，完整功能 SHA、CI、所有人观察、历史失败及 NOT RUN 见[任务账本](planning/local-mvp-tasks.md)。实际宿主安装、新注册、连续流程及独立 L3 未验。G-01～10 OPEN；71/100，NO-GO。

**2026-12-01 维护者批准：G-05 专项 FROZEN、发行 Gate OPEN；A-03 BLOCKED。** [冻结点与证据](product/linux-desktop-installer-v01.md)：功能 99d67a6a 八项 CI SUCCESS，原生 APT 锁内 OCI、GPUI 构建通过；具名图形 VM、真实管理员授权/完整系统锁/GPUI 生命周期 NOT RUN。**当前唯一任务 PF-01 安全设备注册开发闭环（BLOCKED，部分源码提交，尚未结项）**，见[现行产品任务账本](planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)。PF 0/8；仅隔离开发，不授权真实注册或发行。71/100、Gate 0/10。

**2026-12-03 维护者批准 PF-01 产品优先/分层结项及本机普通交互观察。** 停止逐轮像素调试；4316010b 普通重启、分页/登出 PASS，旧 ordinary import joint FAIL 保留。c52437d3 Agent #46996648796 105 核心单测/实际导入负测 SUCCESS，core #46996648711 job 143877910502 独立 history 材料交付、撤回短期批准后历史核验/错绑拒绝/实际激活/登出 PASS，browser #46996648677 job 143877906810 SUCCESS；b776b3f5 boundary #46997004689 job 143879021199 19 mutation/9 fixture/51 Rust/2 timeout SUCCESS，native candidate #46997004144 最终四 jobs SUCCESS（含合成 X11/Wayland，非完整普通注册）。所有人截图确认普通窗口、注册页，回报新版任务栏图标 PASS（127ac362 10/10 CI SUCCESS）；只读身份核验已执行但未确认，控件后续交互未验。190fe6d8 固定脱敏阻塞原因 15/15 CI SUCCESS（boundary #47100287222：53 Rust+2 timeout；core #47100287180；native #47100287308 四 jobs）。native milestone #47122079391 FAIL（真实 Chromium 登录/配对/CSR/公有交付 PASS，普通导入同意后等待超时，后续激活 NOT RUN，清理步骤 SUCCESS）；导入聚焦及精确回读夹具 ac8829c7 core/browser/server SUCCESS、三项 guard FAIL（断言异常）、APT CANCELLED；修正 dc36e6d5 10/10 CI SUCCESS（boundary #47125222576、native #47125222737 四 jobs），待一次 native milestone 复验，不重复窗口验收。真实注册/宿主信任变更未授权，普通连续业务仍未验。PF-01 BLOCKED，71/100、Gate 0/10；本机操作卡、准确证据及历史失败见 ACTIVE PLAN。

**2026-12-03 工程配置维护：** dev/test/prod 三种普通环境（prod 拒绝启动），专项 mTLS 已收敛到 application-mtls.yml（显式 test,mtls / dev,mtls 或隔离 CI mtls）；数据库角色仍用进程内参数；Boot 4.2 forwarded 属性与两 ingress guard 修复（40f2f4ee）8/8 隔离 CI SUCCESS，含 unit #47029722244、PF-01 TLS/browser #47029722235/#47029722324、Caddy/PG18 #47029722264、docs #47029722251。原 TLS/断链失败保留；Gradle 缓存、Actuator、HikariCP 安全基线、查询预算、饱和与事务局部回滚的完整 SHA/CI 见[工程标准](development/standards.md)与其固定历史原文；依赖校验仍未审信、未证生产容量。新增配置元数据自动检查 45853ec2 经同源码 b00450ce 单元 #47030501060 SUCCESS，原单元取消保留。这不是 PF-01 结项或生产许可。

**工程目录与配置治理：** 本轮基础范围验收通过，四应用 tools/单库/Redis/日志/Gradle/Next/Orval/私有 health 收敛；15c0289b 三项 CI SUCCESS（health 10/10），全仓 1046 文件/113 目录/208 工具及测试，无相同工具 blob。收尾 bd44396 四项 CI SUCCESS；真实部署/共享实例/日志与独立审信 NOT RUN，71/100、生产 OFF。回归唯一 PF-01，29b5f375 TLS #47085142655、709a77b0 browser #47075247772 SUCCESS；详见[目录审计](governance/repository-layout-audit-2026-11-24.md)。

## 证据、历史及维护

FIDO D4-C10、早期 NXT-28、旧合成测试 `2368163e588e6e94f74a748bdc6e162b9c4c6b9a` 与首轮失败，均保存在 [历史完整账本](planning/release-readiness-2026-11-13.md)、日期报告、[CHANGELOG](../CHANGELOG.md) 及 GitHub Actions；**它们不是当前生产批准**。技术决议按 [文档生命周期](governance/document-lifecycle.md) 维护，新功能必须先有真实**功能 SHA + run ID + PASS** 才更新本页；未执行标 **NOT RUN**。

**v0.1 NOT RELEASE READY · main · 生产联网/采集/远控/自动恢复/CA 签发 OFF。**
