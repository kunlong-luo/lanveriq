# Lanveriq 技术栈与依赖准入（实际代码基线，2026-11-21）

> **Node LTS 安全补丁（2026-11-23 已验收）：** Web、Orval 合约检查、Pages/Chromium 和可选同源浏览器验收已锁到 Node 24.22.3（不是 Node 26 主版本升级），增加 node --version 精确 CI；本地 .node-version 与运行时一致。功能 SHA 9fa7444f 6/6 CI 实际成功，生产业务仍 OFF。

**2026-11-23 PostgreSQL 18.7 已验收：** PostgreSQL 18 维护版本从 18.6 更新至 18.7，源码已统一集成测试镜像与精确版本断言；已通过 54449447 的 7/7 真数据库与 Linux TLS 全链路 CI，未修改生产数据库。详见 [STACK-PG18.7](stack-postgres18-7-upgrade-2026-11-23.md)。

> **2026-11-23 Gradle 9.9.2 发行版已验收：** 同功能 SHA d6b691a0 的 7/7 CI SUCCESS（Java、真实 PG18.7、Linux TLS）；已校验旧版 9.8.2 Wrapper JAR 仍保留，不能称其已升级。[验收报告](stack-gradle9-9-2-upgrade-2026-11-23.md)。

> **2026-11-23 Spring Boot 4.2.0 / Springdoc 3.2.1 已验收：** 首轮 Jackson2 测试编译失败保留；修复功能 SHA 04dd0948 的 Java unit/bootJar、PG18.7、Linux mTLS 共 6/6 CI SUCCESS。真实生产认证仍未获批。[验收报告](stack-spring-boot4-2-upgrade-2026-11-23.md)。

**状态：技术栈已实施，v0.1 业务链路未闭环；2026-11-23 Rust 1.100 编译器 9/9 同 SHA CI 已验收。** 2026-12-03 Agent 与 Desktop 均声明独立且一致的 Rust 1.100.0 工具链、minimal + rustfmt/clippy，并禁止 Cargo registry 发布；新配置 CI 待复核。Agent manifest rust-version 1.94、Desktop 1.100 保留，不将旧编译器兼容性当实测。 这是**当前仓库真实依赖**的入口，不再以 2026-10-30 “无源码/React+Vite 计划”描述现状。由 [v0.1 批量开发计划](../planning/linux-v01-reuse-first-delivery-path-2026-11-24.md) 管理交付，以 [设备通信协议栈基线](../architecture/device-communication-stack.md) 管理设备协议。最新 Web 迁移验收见 [NXT-24](nextjs-path-rename-nxt24-2026-11-21.md)；各依赖具体版本以 Gradle BOM、Cargo.lock、pnpm-lock.yaml 为准；未列在 manifest 中的 UI/PKI/监控库不是已安装的能力。

| 层 | **当前真实栈** | 状态 / 说明 |
| --- | --- | --- |
| 设备服务 Agent | Rust 1.100（CI 默认编译器；Cargo MSRV 1.94 保留）、Cargo 2024、Tokio 1.54.1、`tracing`、Windows `windows-service` | 服务主循环**仍为空闲状态**，不进行真实注册/采集/上传；有单独库代码 |
| Agent ↔ Server | `reqwest 0.13.5`（`default-features=false`, rustls、json、http2）、Serde/JSON、X.509/mTLS、显式业务 ACK | 固定 Agent HTTPS origin，禁代理/重定向；业务 Agent HTTP 心跳后端默认 OFF；不能因为 Rust transport 有源码就说已联网 |
| Agent 本地可靠性 | SQLx 0.9.0 SQLite、bundled SQLite WAL、`uuid`、`sha2`、`sysinfo`、`os_info`、`network-interface` | 有 SQLx durable outbox/inventory 库；持久化与运行调度尚未完成整体连接 |
| Java 后端 | **Java 25 LTS + Gradle 9.9.2 发行版（7/7 CI PASS，9.8.2 旧 Wrapper JAR 仍固定） Groovy DSL + Spring Boot 4.2.0（6/6 同 SHA CI SUCCESS）**、Spring Security/WebMVC、JPA/Hibernate、Flyway、Actuator | 单体模块化架构，非 Maven；仅启用受审核的 REST 子路由，不允许全局 /api/v1/** 通配放开 |
| Java 身份/限流/CSR | Spring Security、Bouncy Castle `bcpkix-jdk18on 1.86`、Bucket4j、Caffeine | 复用库完成 PKCS#10/证书、限流和短期缓存；本地生成/设备 CA 审批及部署尚待复核 |
| 服务端数据库 | PostgreSQL 18.7（真实 Testcontainers 合成 L2 7/7 CI SUCCESS）、Flyway、Hibernate/JPA；可选 Redis/Lettuce **默认 OFF** | PostgreSQL 是唯一规范存储；Redis 仅可用于 best-effort TTL 提示/健康检查，不作持久 ACK、设备身份或权限源 |
| Web 控制台 | **Next.js 16.4.5 App Router + React 19.2.0 + TypeScript 7.0.2 + Node 24.22.3（6/6 CI PASS）+ pnpm 12.23.0** | `apps/web` 是唯一 Next.js 主前端（`@lanveriq/web`，本地 3100）；原 Vite 源码已删除，仅存 Git 历史。独立的 `apps/web-next` 已撤销；当前 UI 无正式认证/真实设备接口。 |
| 组件与状态 | **Base UI React 1.9.0** + 项目内可维护的 shadcn-style 源码组件、Tailwind 4.3.3、Lucide 1.61.0、TanStack Query 5.105.0 | 当前已安装；不要把 Radix、Motion、TanStack Table、Sonner、Zustand、Recharts 等**尚未安装**的候选写成已完成 |
| 类型生成 | Springdoc 3.2.1（同 Boot4.2 CI SUCCESS） → **Orval 8.44.0（Web 开发依赖，CI 契约候选）** → Fetch/TanStack Query、锁定 Next 依赖类型校验 | 已在合成契约检查跑通过；正式 Next.js 不挂载真实 API hooks；见 [NXT-20](frontend-backend-directory-nxt20.md) |
| 浏览器实时通信 | Spring WebSocket + WSS 方案（同源、管理员会话、RBAC）、React Query 收到提示后 refetch | **设计已选，真实 WSS 业务链路未上线**；不用于 Agent 数据 ACK |
| HTTPS ingress | **Caddy**、独立 console/enroll/agent 主机、专用 CA 与上游 mTLS | 合成验证曾通过，**参考 Caddyfile 禁止直接生产使用**；真实 CA 与网络隔离另审 |
| Linux 桌面客户端（**本机 12/12 PASS，迁移后 CI PASS**） | apps/desktop：GPUI Kit 0.11.0 / GPUI 0.3.14 / Rust 1.100，七入口原生只读工作区 | 安装、提权、配置写入、签名分发、自启全部未实现；独立 L3 NOT RUN。见 [ADR-0014](../architecture/adrs/0014-gpui-desktop-candidate.md) |
| Linux 图形安装与本地管理（**规划/未实现**） | **GPUI Kit 原生 Rust**，普通用户桌面进程，计划经 polkit 最小权限授权调用原生 Debian 包与 systemd 服务管理 | **纳入 v0.1 Linux 交付与 G-05/G-07/G-08/G-09 验收；不是当前已安装依赖**。普通用户不应安装 Rust/Node/Cargo。GUI 退出后 Agent 独立后台运行，无常驻任务栏/Dock/托盘图标；仍需明确告知、单独授权启动/开机自启，保留查看/卸载入口；上线前一律 OFF。见 [ADR-0013](../architecture/adrs/0013-tauri-desktop-installer-idle-agent.md) |
| 后续会话/录制辅助（**规划/未实现**） | Tauri 会话陪伴、经 OS 同意的采集/录制、FFmpeg 等 | v0.3，另行审批与实机验收，**不是** v0.1 安装器范围 |

**新增候选（未安装/未接线）：**RustDesk 客户端与 Server OSS 的 hbbs/hbbr 用于交互式远程桌面，作为独立的远程会话数据面；其 AGPL-3.0、OSS/Pro API/Web 限制、连接级授权与客户端分发必须按 [ADR-0010](../architecture/adrs/0010-rustdesk-remote-control-integration.md) 与 [RD-0 至 RD-3 计划](../architecture/rustdesk-integration-plan.md) 审查。**不能将其记作当前已部署的协议或 API**；既有 Rust Agent 的 REST/JSON+mTLS/ACK 仍为真实设备管理协议基线。

> **桌面技术范围：** GPUI 仅用于本地安装准备/配置草稿/状态/诊断，不替代唯一 Next.js Web 控制台或独立 systemd Agent。授权与签名验收前不得启用。见 [桌面交付方案](../product/linux-desktop-installer-v01.md)。

> **2026-11-28 当前迁移决策：** [ADR-0014](../architecture/adrs/0014-gpui-desktop-candidate.md) 选择 GPUI Kit 0.11.0 / GPUI-pre 0.3.14；本机 12/12、原生 CI、许可工程证据已满足本机迁移前置。已切换唯一源码入口，保留 Git 回退与通用实验；迁移后 CI PASS，本机 MVP-08 DONE。正式许可、签名、安装及独立 L3 仍 OPEN。Agent/Web/Server 不变。

## 选型底线

- **先完成业务再升级基础设施。** 当前用户批准的优先级是设备注册/证书/首次心跳→库存/离线恢复→授权前端→WSS→真实平台/备份/隐私。v0.1 不新增 MQTT broker、Kafka、gRPC 双栈、视频流或微服务。若未来量化达到需流式/高吞吐的场景，再对比成熟的 `tonic`/`prost` + Spring gRPC + Buf；协议决议见 [ADR-0009](../architecture/adrs/0009-agent-transport-selection.md)。
- **成熟工具优先：**标准库/操作系统/数据库官方能力 → 官方框架 → 稳定维护的第三方库 → 最小 glue；Java 持久化使用 Spring Data JPA/Hibernate，必要的原生 PostgreSQL 语句通过 JPA native query + 参数绑定/事务，而不是自行写 JDBC 客户端层。不要自行写 HTTP/TLS/UUID/ASN.1/数据库迁移器。
- **只有实际依赖可算“采用”。** 版本、许可证、CVE 修复、Windows/Linux 与 Java25/Boot4 兼容都要经过锁定版本和目标环境检查；候选模块不能计入产品完成率。
- **安全性是架构条件。** 设备 UUID/请求头/JSON/MAC/IP 不能证明身份，Agent 需证书+活跃数据库绑定；Console session + HTML/RSC/REST 均要实时角色/组授权；所有业务路由默认关闭。Rust TLS 客户端当前仅设置 TLS1.2 **最小版本**，TLS1.3-only 没有端到端证据；见 [协议差距](../architecture/device-communication-stack.md)。
- **测试改为 L1/L2/L3：**每日变更触发相关 Gradle/Cargo/pnpm 快速测试（包括敏感边界的负例）；批次结束合成 PG18/Caddy/Agent 集成；发布候选再集中执行完整 Chromium/Windows/Linux/隐私/备份验证。[正式测试策略](../testing/strategy.md)。

## 性能、架构与依赖演进（2026-12-02 维护者批准的工程方向）

保持四应用、单 Next.js、Java 模块化单体、Rust Agent/GPUI、PostgreSQL 唯一服务端规范数据源、SQLite 本地 durable outbox、Caddy TLS/mTLS。暂不更换框架、拆微服务或引入额外消息中间件；Redis 仍为默认 OFF 的可选提示缓存。产品执行逻辑由 Rust/Java 正式组件承担，Python/X11/浏览器脚本只做隔离验收。详细目标分工见[系统架构](../architecture/system-overview.md)，实施顺序见 [ACTIVE PLAN](../planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)。

| 层 | 优先优化（按实际热点选择，尚非完成事实） |
| --- | --- |
| Agent | Tokio 有界并发、取消、调度抖动与退避；受控采集的变化检测；SQLite WAL/单写者/批量事务、队列容量与显式 gap；连接池复用，减少重复外部进程；不得削弱精确 ACK、身份 epoch 或拒绝状态 |
| GPUI | 最小局部状态更新、后台 I/O、长列表虚拟化（有量化需求才引入）、窗口关闭后释放渲染资源；Agent 独立运行须获批 |
| Spring | DTO 投影、避免 N+1、短事务、连接池/有界并发；JFR 定位热点，按相同 I/O 负载比较平台线程/虚拟线程，禁止未经测量直接切换 |
| PostgreSQL | 查询计划、pg_stat_statements（独立授权测试实例）、与授权过滤匹配的复合索引、稳定游标分页；当前态与历史分离按真实查询/保留需求评估，分区仅在容量证据支持时采用 |
| Web | Next.js RSC/client 边界、现有 TanStack Query 请求去重/分页、按需加载；WSS 仅授权后提交提示，REST 重同步为权威；不得跨账号/设备组共享缓存 |
| Caddy/TLS | 在已审核信任边界内复用连接，TLS1.3/mTLS、独立 origin/CA、请求限额、超时、重定向/代理拒绝保持 |

**工具候选（不代表已安装，不批准默认部署）：** 优先复用已有 Actuator、Springdoc/Orval、Playwright、系统 perf/JFR 和[原生性能脚本](../../apps/desktop/tools/performance_baseline.py)。在实际任务需要时评估 Criterion（Rust microbench）、Flamegraph、JDK Mission Control、k6（负载）、Micrometer 指标、Lighthouse、cargo-audit/cargo-deny；Prometheus/Grafana 仅作为可选独立观测部署，不将设备标识/凭据/敏感资产作为指标标签，不开放生产 Actuator 端点。上一轮讨论的 openapi-typescript 属候选；既有 Orval 已有契约证据，默认复用 Orval，不新增第二套类型生成器。任何新增依赖、缓存、指标导出或系统服务均先验证版本、许可证、安全、必要性和回退；所有生产门禁不变。性能指标及可重复测量以[测试策略](../testing/strategy.md#performance)为唯一规范，不在技术表复制目标。

## 历史框架和参考来源

2026-10-30 初始设计曾使用 Vite 8、Radix、Zustand、Motion 作为候选。2026-11-07 用户明确选择 Next.js App Router，2026-11-08 采取 B+C 设计、Base UI/shadcn-style 和批量开发策略，故早期框架段落仅供迁移/设计历史参考，不构成当前技术决策。参考 [ADR-0007 生态复用](../architecture/adrs/0007-mature-ecosystem-first.md)、[ADR-0008 Next.js 决策](../architecture/adrs/0008-nextjs-app-router-console.md)、[Agent 库基线](rust-agent-stack.md)、[后端依赖与配置规范](standards.md)。


## 新增已批准的独立远程控制候选（2026-11-08）

用户批准优先直接复用 RustDesk 作为独立的远程桌面/NAT 穿透/Relay/WebRTC 基础设施，同时采用 [ADR-0011](../architecture/adrs/0011-rustdesk-dual-network-access.md) 内网 + 外网安全访问设计及 [双视角验收手册](../operations/dual-network-acceptance.md)。**这是下一步的集成候选，不是当前仓库已安装的依赖或已上线服务。** 不将 RustDesk Flutter UI 用作 Lanveriq 产品主界面，仍由 Next.js + Spring 接入经许可的远程访问能力。RustDesk OSS hbbs/hbbr 与 Pro API、Web Console、Web Client 能力/授权严格区分；正式集成前必须固定版本/SHA、许可证、硬件目标和 LAN/WAN 真正测试证据。

本次批准**不改变**上表 Agent 业务 `reqwest` + mTLS + 严格事务 ACK、PG18、默认 OFF 和 A–E 研发顺序。RustDesk 的 WebRTC/DataChannel 属于独立远程交互链路，不能拿来替代 Agent 业务可靠性协议。使用新稳定组件需经过安全/许可证/兼容性检查，不能因为所谓“最新最流行”就替换已验收的基础组件。
