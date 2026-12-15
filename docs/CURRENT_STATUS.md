# Lanveriq 当前状态 / Current status

**LIVE-FACT · 2026-12-14 · `main` · v0.1 NOT RELEASE READY。** 本页只保留**目前有效的项目事实与下一步决策**；每次 CI 的详细失败、修复、确切命令留在[有日期的验收报告](README.md)和 [GitHub Actions](https://github.com/kunlong-luo/lanveriq/actions)，不在此反复追加整段历史。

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

**G-05 FROZEN、A-03 BLOCKED；PF-01～08 限定 DONE，PF 8/8。** [安装器证据](product/linux-desktop-installer-v01.md) 与 [ACTIVE PLAN](planning/linux-v01-reuse-first-delivery-path-2026-11-24.md) 保存完整分层记录。PF-01 原生联合 #47611656722 SUCCESS；PF-02 最终 1c7b7768、联合 #47628437515 SUCCESS。独立保管、真实宿主安装/生产联网 NOT RUN，不重开 PF-01～04。

**PF-03～05 限定 DONE：** 资产、背压/ACK/恢复、授权REST/WSS及分页已验；真实采集、独立L3/DR/容量未验，详见ACTIVE PLAN。

**PF-06 限定 DONE（2026-12-08，方案 B）：** 2023f0ef 8/8，Batch A #48018731715 3/3；三项授权缺口（新建组/Owner绑定、成员加入、跨组迁移）保留，不批准迁移。

**PF-07 限定 DONE（2026-12-11，方案B）：** 38e8b767 9/9、[Batch A #48791270307](https://github.com/kunlong-luo/lanveriq/actions/runs/48791270307) 3/3、所有人四项4/4；本机HEAD 8910b7a7仅文档后续，未独立检查工作树。既有三入口及配置/性能成果见[固定前版](https://github.com/kunlong-luo/lanveriq/blob/a4a369ee3a0b252bdd4799fff75a57cd5bdfc626/docs/CURRENT_STATUS.md)；GPUI RSS221.96MB、真实在线/独立L3及PF06三项授权缺口保留。PF-07写入停止。

**PF-08 DONE（2026-12-12，限定开发）：** 647531cb最终9/9、#48955585783 3/3；1f2a7128最终3/3、[Batch A #48957100266](https://github.com/kunlong-luo/lanveriq/actions/runs/48957100266) 三jobs SUCCESS，固定指标mTLS/HTTPS/健康DOM/撤权重读、事件负测、库存/Flyway跨runner恢复及清理PASS。[13项FR](product/functional-closure.md)与[ACTIVE PLAN](planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)已复评；真实采集/活动资源、独立L3及可选关联保留。默认target34不变，不开启Loop B/C，无本机迁移/采集授权。

**EQ-01～06 限定 DONE（EQ-06 维护者批准方案 A，2026-12-14 本地 / 2026-12-15 UTC；结项文档CI待核实）。** EQ02心跳未达标/独立注册未验/队列首轮根因未知；EQ03 RSS221.05MB未达100MB，合成947.822ms，冷缓存/物理GPU未验。[授权矩阵](security/authorization-matrix.md)：A2三方HTTPS、A3交付/SQLite通过；A1/A3权源、三项缺口及未验保留。EQ05 77a9299a 15/15、Batch A3/3、e068bae3结项4/4；EQ06 [74025d56](https://github.com/kunlong-luo/lanveriq/commit/74025d5692a336dd94c344e36e77bf50f96b2f0b)复评文档4/4 SUCCESS，A～D复核PASS、13 FR/10 Gate差距保留，E 83分复评按方案A限定退出；原FAIL/取消/ignored/NOT RUN及未达目标保留。停止新增实施，仅核实结项文档CI后释放唯一写入权；无下一阶段授权。见[ACTIVE PLAN](planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)。

**工程评分（2026-12-05 维护者批准）：** [V2.1 八维评分](planning/project-scorecard.md) 83/100（性能6/10），EQ05 81→83（质量+1、UI+1）；V1 71/100、V2.0 70/100 固定留档。PF 8/8（PF-01～08 限定 DONE）；质量13/15、性能6达标；总85、架构14、UI9未达，RSS220.87MB>100MB。Gate 0/10，NO-GO。评分不改变开发范围或发行许可。

**工程配置维护（2026-12-03）：** dev/test/prod（prod 拒绝启动）、显式 mTLS profile；40f2f4ee 8/8 CI SUCCESS，45853ec2 配置元数据检查经同源码 b00450ce 单元 #47030501060 SUCCESS。Gradle、Actuator、HikariCP、查询预算及历史失败见[工程标准](development/standards.md)；生产容量/依赖独立审信未验。

**目录与配置治理：** 四端工具、单库/Redis/日志、私有health基础PASS；真实部署/独立审信未验。[目录审计](governance/repository-layout-audit-2026-11-24.md)保留证据。

## 证据、历史及维护

FIDO D4-C10、早期 NXT-28、旧合成测试 `2368163e588e6e94f74a748bdc6e162b9c4c6b9a` 与首轮失败，均保存在 [历史完整账本](planning/release-readiness-2026-11-13.md)、日期报告、[CHANGELOG](../CHANGELOG.md) 及 GitHub Actions；**它们不是当前生产批准**。技术决议按 [文档生命周期](governance/document-lifecycle.md) 维护，新功能必须先有真实**功能 SHA + run ID + PASS** 才更新本页；未执行标 **NOT RUN**。

**v0.1 NOT RELEASE READY · main · 生产联网/采集/远控/自动恢复/CA 签发 OFF。**
