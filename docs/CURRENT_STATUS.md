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

**2026-12-03 维护者批准 PF-01 产品优先/分层结项及本机普通交互观察。** 停止逐轮像素调试；4316010b 普通重启、分页/登出 PASS，旧 ordinary import joint FAIL 保留。c52437d3 Agent #46996648796 105 核心单测/实际导入负测 SUCCESS，core #46996648711 job 143877910502 独立 history 材料交付、撤回短期批准后历史核验/错绑拒绝/实际激活/登出 PASS，browser #46996648677 job 143877906810 SUCCESS；b776b3f5 boundary #46997004689 job 143879021199 19 mutation/9 fixture/51 Rust/2 timeout SUCCESS，native candidate #46997004144 仍 RUNNING（依赖/供应链 jobs PASS）。本机先普通无参数启动、只读核验与可用控件同意/撤回观察；真实注册/宿主信任变更未授权，隔离完整业务仍需准备材料及验收，NOT RUN。PF-01 BLOCKED，71/100、Gate 0/10；本机操作卡、准确证据及历史失败见 ACTIVE PLAN。

**2026-12-03 工程配置维护：** 后端集中依赖仓库、Actuator 只读 health 默认授权配置（741336a7）六项隔离 CI SUCCESS；前批 Web/GPUI 构建配置回归已通过。普通 dev/test/prod 配置与环境保护（9d59ad63）server unit/bootJar #47020098503、集成编译 #47020098468、RD-2 #47020098452 SUCCESS；prod 启动拒绝，实际环境启动 NOT RUN。详见[工程标准配置审计](development/standards.md)。这不是 PF-01 结项或生产许可，评分及 Gate 不变。

**工程配置后续：** Gradle 专项审计（28ec5773）#47021148523 两 jobs SUCCESS，编译缓存命中、受测配置缓存严格复用；依赖摘要仅候选，未启用全局缓存或正式依赖验证。HikariCP 安全默认与 Hibernate 基础配置（5c1b1aa0）PG18 #47023595781、Caddy/PG18 #47023595737、PF-01 TLS #47023595736 SUCCESS；性能容量未验。详见[工程标准](development/standards.md)，PF-01 与 release Gate 不变。

**数据库性能证据：** 设备目录 1/10/100 页请求与权限内外详情单语句预算、HikariCP 数字基线（b5d3cb83）真实 PG18 #47025500392 SUCCESS；11 suites、至少 151 passing、无跳过，池容量 10、获取超时 30s、单次热连接 17µs。未证生产并发容量或尾延迟；详见[工程标准](development/standards.md)。

**连接池有界行为：** 独立两连接临时池三轮饱和/超时/归还/恢复（b0edbe95）PG18 #47026680444 SUCCESS，实际 1002/1000/1000ms、全部恢复；应用池及生产参数未变，不是业务负载容量证明。详见[工程标准](development/standards.md)。

**持久化安全：** 5d3ec798 的 Flyway 初始化、Hibernate 分页保护、事务局部超时回滚与原设置恢复，六项隔离 CI SUCCESS（含 PG18 #47027109642）；未设置生产全局超时或声称性能达标。详见[工程标准](development/standards.md)。

## 证据、历史及维护

FIDO D4-C10、早期 NXT-28、旧合成测试 `2368163e588e6e94f74a748bdc6e162b9c4c6b9a` 与首轮失败，均保存在 [历史完整账本](planning/release-readiness-2026-11-13.md)、日期报告、[CHANGELOG](../CHANGELOG.md) 及 GitHub Actions；**它们不是当前生产批准**。技术决议按 [文档生命周期](governance/document-lifecycle.md) 维护，新功能必须先有真实**功能 SHA + run ID + PASS** 才更新本页；未执行标 **NOT RUN**。

**v0.1 NOT RELEASE READY · main · 生产联网/采集/远控/自动恢复/CA 签发 OFF。**
