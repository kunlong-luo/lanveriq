# Lanveriq 当前状态 / Current status

**LIVE-FACT · 2026-12-06 · `main` · v0.1 NOT RELEASE READY。** 本页只保留**目前有效的项目事实与下一步决策**；每次 CI 的详细失败、修复、确切命令留在[有日期的验收报告](README.md)和 [GitHub Actions](https://github.com/kunlong-luo/lanveriq/actions)，不在此反复追加整段历史。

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

**MVP-01～16 与 WEB-UI-01 限定结项**，完整功能 SHA、CI、所有人观察、历史失败及 NOT RUN 见[任务账本](planning/local-mvp-tasks.md)。实际宿主安装、新注册、连续流程及独立 L3 未验。G-01～10 OPEN；NO-GO。

**2026-12-01 维护者批准：G-05 专项 FROZEN、发行 Gate OPEN；A-03 BLOCKED。** [冻结点与证据](product/linux-desktop-installer-v01.md)：功能 99d67a6a 八项 CI SUCCESS，原生 APT 锁内 OCI、GPUI 构建通过；具名图形 VM、真实管理员授权/完整系统锁/GPUI 生命周期 NOT RUN。**当前唯一任务 PF-01 安全设备注册开发闭环（BLOCKED，部分源码提交，尚未结项）**，见[现行产品任务账本](planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)。PF 0/8；仅隔离开发，不授权真实注册或发行。Gate 0/10。

**PF-01 当前交接（2026-12-06）：** 检查点1 0e3c4c75 6/6、a168ccbe 6/6（受限认证/六动作L2）。维护者d04dcb50本机V35迁移PASS（非独立L3），保留原DB/Redis/Agent/PKI，不重跑。本机优先验收恢复，部分Server账号此前锁定未用；[固定历史](https://github.com/kunlong-luo/lanveriq/blob/a06fe511cc7854e4c364974f6d054b5102cc7e10/docs/CURRENT_STATUS.md)。Web 7e04ebb6 8/8 SUCCESS（[Next](https://github.com/kunlong-luo/lanveriq/actions/runs/47529125921)、[browser TLS](https://github.com/kunlong-luo/lanveriq/actions/runs/47529125757)），独立登记前单叶材料校验；非独立四端联合。GPUI c30aa29f 13/13（[原生](https://github.com/kunlong-luo/lanveriq/actions/runs/47598160122)）；Server be2f4b91 9/9（[TLS](https://github.com/kunlong-luo/lanveriq/actions/runs/47598777353)）；cab54425 5/5（[PG18/JUnit](https://github.com/kunlong-luo/lanveriq/actions/runs/47599169342)）。维护者最新批准直接本机验收及必要容器正常停止，专项隔离仅备用；[860d52da](https://github.com/kunlong-luo/lanveriq/commit/860d52da9910bd5309670756b305244b9b151677) 4/4。6eb7e006 4/4；维护者再次执行固定N2，sudo/静态初筛PASS，LOCAL_REVIEW_NOT_CONFIRMED安全退出（未停容器/改UID/HBA）。不重复N2/V35。0550ea78 4/4；[原生联合 #47607368206](https://github.com/kunlong-luo/lanveriq/actions/runs/47607368206) FAIL（离线导入复制确认超时），前段签发/配对/登记及清理PASS；修正禁用控件Tab路径候选待CI。独立审批/OS/transport/四端/关闭仍NOT RUN。[现行交接](planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)，PF-01 BLOCKED、生产/发行OFF。

**工程评分（2026-12-05 维护者批准）：** [V2.1 八维评分](planning/project-scorecard.md) 71/100（性能 3/10）；V1 71/100、V2.0 70/100 固定留档，跨版本差值非工程增减。PF 0/8（PF-01 检查点 1 PASS、2 实施中）；Gate 0/10，NO-GO。评分不改变开发范围或发行许可。

**工程配置维护（2026-12-03）：** dev/test/prod（prod 拒绝启动）、显式 mTLS profile；40f2f4ee 8/8 CI SUCCESS，45853ec2 配置元数据检查经同源码 b00450ce 单元 #47030501060 SUCCESS。Gradle、Actuator、HikariCP、查询预算及历史失败见[工程标准](development/standards.md)；生产容量/依赖独立审信未验。

**工程目录与配置治理：** 四应用 tools、单库/Redis/日志、Gradle/Next/Orval、私有 health 基础范围 PASS（15c0289b、bd44396）；真实部署/共享实例/日志独立审信 NOT RUN。[目录审计](governance/repository-layout-audit-2026-11-24.md) 与 [固定前版状态](https://github.com/kunlong-luo/lanveriq/blob/f6bf5a1fc3854fb44c260c0ad2399171ae6ee157/docs/CURRENT_STATUS.md) 保留完整证据。

## 证据、历史及维护

FIDO D4-C10、早期 NXT-28、旧合成测试 `2368163e588e6e94f74a748bdc6e162b9c4c6b9a` 与首轮失败，均保存在 [历史完整账本](planning/release-readiness-2026-11-13.md)、日期报告、[CHANGELOG](../CHANGELOG.md) 及 GitHub Actions；**它们不是当前生产批准**。技术决议按 [文档生命周期](governance/document-lifecycle.md) 维护，新功能必须先有真实**功能 SHA + run ID + PASS** 才更新本页；未执行标 **NOT RUN**。

**v0.1 NOT RELEASE READY · main · 生产联网/采集/远控/自动恢复/CA 签发 OFF。**
