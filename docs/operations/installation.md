# Lanveriq 本地开发环境与未来安装边界 / Local development runbook

**ACTIVE · 2026-12-01 · development-only · v0.1 NOT RELEASE READY。** 本文件保留**实际需要的本地 PostgreSQL/Spring/Agent 隔离开发步骤**，不是可让普通 Pop!_OS 用户复制执行的安装流程，也不是生产授权。请先阅读 [中英根 README](../../README.zh.md)、[当前状态](../CURRENT_STATUS.md)、[发布 Gate](../planning/release-gap-register.md)。

**正式用户的预期体验**是受签名认证、逐次管理员授权的 GPUI 原生 GUI（[ADR-0014](../architecture/adrs/0014-gpui-desktop-candidate.md) 已取代旧 GUI 选型），独立 Rust Agent 将来在**另行批准**后通过 systemd 后台运行、无持久托盘图标但可从应用菜单管理；不需要用户安装 Rust/Node 或手动输入命令。[ADR-0013](../architecture/adrs/0013-tauri-desktop-installer-idle-agent.md) · [用户流程](../product/linux-desktop-installer-v01.md) · [真实 L3 验收](../testing/linux-desktop-installer-acceptance.md)。

**当前工程边界：** [真实产品不同 ELF、同仓双签名、单账本及保留树 OCI #46570672078 SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/46570672078)，[自包含审计 Broker #46575001443 SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/46575001443)；仅为隔离证据。固定根侧账本与自包含审计联合 CI 已通过，实际独立发行者/见证者、可信时间/撤销/高水位、root broker 与具名 Pop!_OS24 L3 均未批准。普通用户安装仍不可用，不执行真实安装命令；生产联网、采集、远控、自动恢复、CA OFF。唯一当前验收范围见[安装器验收矩阵](../testing/linux-desktop-installer-acceptance.md)及[产品规范](../product/linux-desktop-installer-v01.md)。

**Status: development-only.** The repository now contains a runnable default-deny Java Spring Boot process and an idle Rust Agent binary, but **a disconnected public Next.js preview plus separately authorized loopback development login/API, no production-ready Compose stack, no approved signed MSI/DEB installers, and no production Caddy configuration**. This is **not** a supported production monitoring deployment. Legal/privacy notice and real PostgreSQL/TLS/OS acceptance gates remain open.

## 统一操作入口（2026-11-30，MVP-16 方案 A）

本机开发与普通用户发行是两个不同的流程。维护者批准分层证据作为本机退出条件；不授权再次打开已关闭入口，不授权实际安装、新注册、签发或生产。证据与限制以[唯一任务账本](../planning/local-mvp-tasks.md)为准。

| 场景 | 唯一现有入口 | 边界 |
| --- | --- | --- |
| 原生桌面 | apps/desktop 的 Cargo Run，普通用户 | 概览、安装向导、连接配置、设备注册、代理服务、安全诊断、关于软件；只读/草稿与获批演练，不是安装器 |
| 后端 | 既有 IDEA Local Web 专用配置 | 仅获批回环联调；普通配置保持业务门禁 OFF；复用已有 PG18 库和私有密码，不重复初始化 |
| Web | apps/web 的 pnpm dev（既有 profile；首次获批才 pnpm dev:setup） | 仅授权本机 HTTPS；断开式预览用 pnpm dev:preview；不扩大入口 |
| 心跳与故障 | [已结项 MVP-15 操作卡](mvp15-local-owner-heartbeat.md)中的既有 helper | 仅新的明确授权才允许启动；已验收不重跑，不自动续期、重注册、恢复或更改凭据 |
| 停止 | Ctrl+C 停止本任务前台进程，pnpm dev:off 关闭专用 Web 入口，停止专用 IDEA | 仅针对实际已开启的会话；已关闭不重复执行；冲突保留现场，不停止共享 PG/Caddy 或清理未知状态 |

首次准备仅针对尚未配置且已获批的独立开发环境；已有个人环境复用 XDG 私有配置、原 CA pin、设备级 SQLite 和既有服务。需要排障时才使用现成只读检查（根目录 python3 tools/check.py status 仅监听状态，不代表业务或安全验收）；不把重复 UUID、SQL、密码和证书路径输入作为常规操作。发生 STOP 时保留脱敏原因并停止，不自行修复信任或扩大权限。

未来正式用户路径：获取独立批准的签名包 → 阅读告知/逐次授权 → 安装（默认 idle、不启动或自启）→ 配置及明确连接检测 → 独立审核注册/激活 → 单独授权启动并在 Web 查看 → 停止/禁用/卸载及默认保留数据。正式用户不需要 Rust/Node/Gradle，不需要编辑 TOML/SQL/Caddy；**此完整宿主流程尚未实现或验收**。原生 APT/Polkit/systemd 的隔离证据不能授权宿主安装。详见[产品流程](../product/linux-desktop-installer-v01.md)及[发布门禁](../planning/release-gap-register.md)。

以下为首次搭建或隔离开发参考；本机已有环境不得重复初始化。所有真实权限变更须另行批准。G-05 方案 A 已明确批准，见[产品规范](../product/linux-desktop-installer-v01.md)。下一阶段在具名、快照、网络隔离的独立图形 VM 联合验收；尚无 VM 实际执行许可和证据。当前没有新的宿主操作。

For copyable development and synthetic-only commands, begin with the [Chinese README](../../README.zh.md) or [English README](../../README.md). They cover:

1. Reuse the **already running** `spark-db` / `spark-postgres` on `127.0.0.1:5432` only after creating a dedicated database and role. The reviewed one-time, **password-free** [bootstrap SQL](../../apps/server/tools/provision-lanveriq-database.sql) must be run **manually**, against maintenance database `postgres`, only if both `lanveriq` objects do not already exist. It creates a `NOLOGIN` non-superuser owner and independent database, revokes `PUBLIC` database privileges, then requires a separate interactive `psql` `\password` step and explicit `ALTER ROLE lanveriq LOGIN`. The original `iot_farm` database is never migrated or removed.
2. Run `apps/server/./gradlew bootRun` with `LANVERIQ_DB_URL=jdbc:postgresql://127.0.0.1:5432/lanveriq`, `LANVERIQ_DB_USER=lanveriq` and an independently chosen secret, binding local Spring HTTP to `127.0.0.1:18081` (host port `18080` is used by the supplied InfluxDB Explorer).
3. An **optional, independent, temporary** PostgreSQL 18.6 + Boot smoke script: `LANVERIQ_SMOKE_HTTP_PORT=18082 bash apps/server/tools/verify-postgres18.sh`. It cleans up **only its own** synthetic PostgreSQL container; it does not touch `spark-postgres` or `iot_farm`.
4. Run a default-deny Java JAR built by Gradle, or an idle Rust Agent using an absolute non-secret TOML config; neither path is a production rollout.
5. On an **isolated test VM only**, inspect and install the optional Linux Agent systemd unit without enabling it at boot. Stop/uninstall only the reviewed Lanveriq-owned files, and separately approve any deletion of the `lanveriq` database.

**DBeaver script settings:** In Preferences → Editors → SQL Editor → SQL Processing → Scripts, choose **Commit type: After each query (autocommit)**, not **At script end** (which causes SQLSTATE 25001 for `CREATE DATABASE`). Enable error-stop and execute sequentially (Alt+X). The general toolbar's Auto-commit setting is not a substitute for this script commit setting. Inspect any partial provisioning state on a fresh database session before retrying.

**JDBC/IDE-compatible SQL bootstrap:** `apps/server/tools/provision-lanveriq-database.sql` contains only PostgreSQL SQL, no `psql` directives. Open it against the **`postgres`** maintenance database as the authorized administrator, set **Auto-commit** and **Stop on error**, and execute statements in sequence. **Do not** wrap `CREATE DATABASE` in a transaction. If using psql, pass `-v ON_ERROR_STOP=1` on the invocation rather than adding a backslash directive to the SQL file. Passwords are not in source: configure via a GUI credential editor or the interactive psql `\password` command, then separately enable LOGIN. Existence checks are deliberate; inspect partial states rather than rerunning.

## SO-01 单台 Linux 真机准备

范围见 [ACTIVE PLAN](../planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)。先在已核验源码的项目根目录，以普通用户运行 Agent 的只读布局诊断。源码构建产物可直接用相对路径调用。

```sh
(cd apps/agent && cargo +1.100.0 build --locked --bin lanveriq-agent) &&
  ./apps/agent/target/debug/lanveriq-agent enrollment-status --diagnose
```

如显示 `EXISTING_RUNTIME_PROTECTED`，保留既有身份和队列，转入该设备的独立核对。首次注册准备以确认为全新布局的获批测试机为目标。签发人收到控制台导出的公开 CSR 记录后，可以在独立管理电脑先执行以下公开材料检查。变量由签发人从批准的交接记录取得。

```sh
/usr/bin/python3 apps/server/tools/issue-single-owner-leaf.py \
  --check-only --review "${SO01_REVIEW_JSON:?}" --device "${SO01_DEVICE_ID:?}" \
  --ca-cert "${SO01_CA_CERT:?}" --issuer-sha256 "${SO01_ISSUER_SHA256:?}"
```

运行签发、登记和激活前，核对测试机及操作者授权、受信软件来源、独立 CA 保管、组 Owner、可用的私有入口和停止回退条件。常规 Web 构建仍使用断开式预览。受限 Owner 控制台复用现有 Web 连接配置。仅在回环 Caddy 已处于关闭基线、已批准并单独配置的 `singleowner,mtls` Spring 服务已监听、日常 Web 入口已退出时，从项目根目录启动临时会话。

```sh
python3 apps/web/tools/local-owner-web.py serve --single-owner-enrollment
```

通过临时会话的 HTTPS 登录页进入设备页，在已确认会话中载入授权设备组和待审设备。Ctrl+C 结束并核对关闭回执。该开关只开放 Console 的注册 API，后端权限和 Owner 钉扎由 Spring 执行。Agent 的配对、激活和心跳使用各自的已批准入口。首次心跳 CLI 仅走固定回环，要求短时批准绑定实际凭据版本，使用精确 ACK 验证一次收包。隔离验证观察在线与老化离线，真机另需观察停止后的自然离线。正式安装包、长期运行、跨主机 TLS 路径及 Windows 实机仍需各自的证据。

## Linux 用户目录约定

| XDG 根（未设置时的默认值） | Lanveriq 用途 |
| --- | --- |
| `$XDG_CONFIG_HOME`（`$HOME/.config`） | `lanveriq/` 用户配置 |
| `$XDG_DATA_HOME`（`$HOME/.local/share`） | `lanveriq/pki/` 本机测试 CA、`enrollment/` 注册材料、`agent/` 持久化 SQLite |
| `$XDG_STATE_HOME`（`$HOME/.local/state`） | `lanveriq/` 日志和运行状态；`lanveriq/acceptance/` 持久化验收脚本与脱敏摘要 |
| `$XDG_CACHE_HOME`（`$HOME/.cache`） | `lanveriq/` 可清理缓存 |
| `$XDG_RUNTIME_DIR`（由用户会话提供） | `lanveriq/` 临时运行文件，注销/重启可能清除 |

只接受绝对 XDG 根；按职责命名，不再新建阶段编号目录或 `~/lanveriq-dev`。本机验收持久化目录 `acceptance/` 为 0700，脚本 0700、before/after 摘要记录 0600；仅保存必要摘要与脱敏状态，禁止保存数据库明文导出、私钥副本或向 Git/聊天提交私有摘要。已存在基线不得覆盖，旧临时目录不自动迁移或删除。测试 PKI 目录 0700、私钥 0600，系统运行配置仍沿用现有 `/etc/lanveriq`、`/var/lib/lanveriq` 和代理部署路径。已有 `pki` 内部结构保留，勿擅自重排。迁移前检查引用、停止 SQLite 写入者、保留 WAL/SHM 或使用 SQLite 一致性备份、验证内容和权限后才退役旧路径；禁止直接覆盖或删除待发送数据。此为路径规范，不代表历史脚本、安装器或实机数据均已迁移。

## 本机目录与命名规范（2026-11-27，维护者确认）

下表是维护者的 Pop!_OS 开发环境目录映射，使用 `$HOME` 表示当前用户主目录，不硬编码个人用户名。其他开发机按实际 checkout 位置调整；系统级目录是长期命名约定，不代表已批准生产安装。

| 用途 | 目录或文件 | 状态 |
| --- | --- | --- |
| Lanveriq 仓库根目录 | `$HOME/Projects/github/lanveriq/` | 本机已确认 |
| Spring Boot / Gradle | `$HOME/Projects/github/lanveriq/apps/server/` | 源码目录 |
| Rust Agent | `$HOME/Projects/github/lanveriq/apps/agent/` | 源码目录 |
| Next.js Web | `$HOME/Projects/github/lanveriq/apps/web/` | 源码目录 |
| 共享 Spark 基础设施 | `$HOME/Projects/IOT/spark-iot-farm/spark-iot-infra/` | 外部项目，不属于本仓库 |
| 统一代理配置 | 上述基础设施的 `docker/0-proxy/` | `docker-compose.yml`、`Caddyfile`、`nginx.conf`、`.env`、`.env.example` |
| 统一启停脚本 | 上述基础设施的 `scripts/` | `spark-compose.sh`、`deploy-all.sh`、`deploy-app.sh` |
| Caddy 外部 TLS 配置 | `/etc/spark/caddy/tls/` | 项目分目录、只挂载所需运行材料 |
| Caddy 公共根证书 | `/etc/spark/caddy/caddy-root-ca.crt` | 本机开发公共 CA，非正式信任根 |
| Spring TLS | `/etc/lanveriq/server/tls/` | 已创建本机测试 PKCS12；运行用户读取授权仍需验证 |
| Agent TLS | `/etc/lanveriq/agent/tls/` | 本机测试身份材料；负例证书不得用于正式安装 |
| Spring 开发 JAR | `$HOME/.local/share/lanveriq/server/lanveriq-server.jar` | 计划的非 root 开发构建输出，尚未验证 |
| Agent 系统服务持久化 | `/var/lib/lanveriq/` | 长期目标；已有 SQLite pending 不迁移、不覆盖，直到单独验证 |

- 构建从 Lanveriq 根目录进入 `apps/server` 使用 Gradle；代理配置检查在 Spark 的 `docker/0-proxy` 执行；共享代理启停在 Spark 的 `scripts` 执行。Lanveriq 自身的启停不得停止共享代理、PostgreSQL 或其他 Spark 服务。
- 通用 Caddy 使用 `spark-caddy` 容器，复用既有 `spark-iot-net` 与代理 Compose 分组；本机 HTTPS 仅发布回环 TCP 443，不通过 Cloudflare Tunnel 暴露 Agent。Caddy 自动证书和配置数据由 `caddy-data` / `caddy-config` Docker 卷持久化；不得通过删除卷重置信任根。
- 使用官方组件名称、kebab-case 目录/容器名称及 UPPER_SNAKE_CASE 环境变量。长期目录不含 MVP 编号、版本号、临时阶段名。外部证书目录通过 `CADDY_TLS_DIR` 指向系统级 TLS 目录。秘密及个人路径不得写入 Git、CI 或日志；私钥/密码文件应为 owner-only，运行用户权限按最小授权配置，不以 root 启动 Java。
- Caddy 内部 CA 只用于本机 HTTPS 服务端；Agent 客户端和 Caddy 至 Spring 上游客户端信任域保持独立。共享 Bridge 网络不是独立安全域；实际后端连接、证书绑定及负例仍须按 [MVP-03 任务卡](../planning/local-mvp-tasks.md) 验收。不得把本目录约定当成生产配置或发行许可。

## Recommended manual PostgreSQL setup on the Linux development machine

From the repository root, use `bash apps/server/tools/setup-local-postgres.sh` rather than executing `CREATE DATABASE` through a JDBC SQL editor. The helper is manually invoked, requires an interactive terminal, a running existing `spark-postgres`, authorized `root` superuser access and PostgreSQL 18 SCRAM settings. It checks for pre-existing or interrupted `lanveriq` objects, requires exact confirmations, delegates separate statements to the container's `psql`, and uses hidden interactive password prompts. It never creates a new container, changes `iot_farm`, enables monitoring, or runs as part of Spring Boot/Flyway/CI. Existing and newly created local roles must pass restricted cluster privileges and no direct role memberships; an existing LOGIN or a pending new LOGIN must have a SCRAM verifier. Only a boolean is read, never the verifier itself. Failure requires manual review; no automatic membership revocation or existing password reset. No password is stored in source control. The standalone bootstrap SQL remains reviewable at [`apps/server/tools/provision-lanveriq-database.sql`](../../apps/server/tools/provision-lanveriq-database.sql).

## Shared PostgreSQL safety boundary for `spark-db`

The supplied local Compose stack already serves several unrelated applications.
Do **not** fork a second long-lived PostgreSQL container, attach Lanveriq to
`iot_farm`, or create a second Redis/PostgreSQL container. Redis is an **optional** non-authoritative Spring Data Redis/Lettuce transient hint dependency and can reuse the existing `spark-redis` on `127.0.0.1:6379`. No InfluxDB/PostGIS extensions are required.
Use a new database owner and **check actual** `SHOW server_version`: the
`postgis/postgis:18-3.6` tag identifies a PostgreSQL major version but does
not prove the tested `postgres:18.6` patch level. Dedicated manual
Testcontainers PostgreSQL 18.6 acceptance remains independent and must never
run destructive fixture SQL against the shared service.

The existing `postgres-data`, `redis-data`, `influxdb-data` and other
volumes, and the `spark-iot-net`/`spark-iot-internal-net` networks, belong
to the user's existing stack and must **not** be created, removed or renamed
by Lanveriq installers/uninstallers. Uninstalling Lanveriq must not run
`docker compose down`, `docker compose down -v`,
`docker stop spark-postgres` or `docker stop spark-redis`. Never run Redis `FLUSHALL` / `FLUSHDB` on this shared instance.

The provided example uses a local 256 MiB PostgreSQL container memory limit;
review load, error logs and capacity separately before moving past synthetic
development. The existing Kopia/R2 backup plan may dump **only `iot_farm`**;
a newly created `lanveriq` database requires separately verified backup
coverage or its own `pg_dump` and restore drill. Never post database passwords
in the repository or CI.

## Optional shared Redis boundary (default OFF)

The project's Spring Boot BOM manages Spring Data Redis/Lettuce. The
`LANVERIQ_REDIS_ENABLED` flag (default `false`) controls a small
`RedisDeviceRefreshHints` component and Redis health contribution. No
business request, Agent event, user/session/role grant, audit, outbox, device
credential or canonical device status is persisted in Redis. Even when enabled,
the hint bean currently has **no production caller**, so opting in does not
activate any monitoring, background uploads, or device management.

For an explicitly authorized isolated development session, first check
`docker inspect -f '{{.State.Running}}' spark-redis` and
`docker port spark-redis 6379`. The default endpoint is
`127.0.0.1:6379` (the existing Compose mapping). From the same trusted
Bash shell used to start Java, read the configured Redis password into
`LANVERIQ_REDIS_PASSWORD` using `read -rsp` and export it, then set
`LANVERIQ_REDIS_ENABLED=true` before `./gradlew bootRun`. No Redis password
must be committed, echoed in logs, or copied from public examples.
For dev/test, the early Boot configuration guard requires the effective Redis target to be 127.0.0.1:6379/DB0 with ACL username `lanveriq` (default `LANVERIQ_REDIS_USERNAME`), a nonblank independent external password when enabled, no alternative URL/Sentinel/Cluster configuration, repositories disabled and the health gate consistent. This is configuration validation, not proof of actual server authentication or ACL.

**ACL candidate (separate administrator approval required):** the `lanveriq` user may access only `~lanveriq:v0_1:device-refetch:*`, with no Pub/Sub channels and a deny-by-default command set (`GET`, `SET`, `PING`, `HELLO`, `INFO`, `CLIENT SETINFO`, `CLIENT SETNAME` for the reviewed fixture). Never grant `+@all`, key enumeration, database switching, configuration or flush commands. A key prefix alone is not enforcement. Verify exact client/health compatibility and ACL with the existing instance before enabling; do not copy synthetic credentials or change any other user. See [Redis ACL guidance](https://redis.io/docs/latest/operate/oss_and_stack/management/security/acl/).

The shared Redis image is configured with `allkeys-lru`. Cache misses and
loss of hints must always trigger authorized PostgreSQL/REST reconciliation;
Redis is **not** a trustworthy status source, a distributed lock or an
authorization engine. The deployed Redis instance's password, memory budget
(64 MiB in the supplied Compose environment), reachability and restore policy
need separate operational acceptance. With Redis enabled, Actuator health may
report DOWN if it is unavailable; with Redis disabled, it is not required for
the Java health check.

**2026-12-03 unified persistent storage:** the only persistent Lanveriq database is `lanveriq`; the former separate local enrollment database initializer is retired. Existing databases and roles are untouched; never drop/merge them automatically. Synthetic CI still uses disposable PostgreSQL with independent role tests. Reuse one existing private `spark-redis`, logical DB 0 and Lanveriq key namespace; no second Redis, no flush, no shared application credentials. Explicit `LANVERIQ_REDIS_ENABLED` remains OFF by default. Runtime logging defaults to stdout; optional owner-private file uses `LOGGING_FILE_NAME` with 10MB roll, seven daily periods and 100MB archive cap. Runtime/collector retention is separate; do not log raw secrets or device material. See [Server README](../../apps/server/README.md).

## Components and deployment dependency boundary

| Product component | Planned execution site | State |
|---|---|---|
| Next.js App Router admin Web (primary) | `apps/web`, Next.js 16.4.5 standalone localhost preview; separate public disconnected GitHub Pages static export | Main UI and disconnected Pages pass CI; separately authorized loopback session/device reads verified, production access remains OFF. The old Vite app was removed in NXT-23; the current `apps/web` is the relocated Next.js project, not a Vite proxy |
| Java Spring Boot server | Server host, behind accepted HTTPS/TLS ingress | Buildable local development process; privileged business endpoints default OFF |
| Rust endpoint Agent | Native managed Windows/Linux endpoint | Idle binary, manual local inventory/heartbeat evidence and isolated service lifecycle; no approved production enrollment/upload |
| PostgreSQL 18 | Private server network / synthetic Docker on loopback | PG18 isolated integration and owner local reads verified; independent production acceptance pending |
| Caddy | LAN HTTPS entrypoint with distinct console/enroll/agent hosts | Synthetic acceptance reference only; **NOT deployable Caddy production config** |

The three **business components** are Web, Server and Agent; PostgreSQL and Caddy are additional required infrastructure. The Agent should **not** be placed in the central Compose deployment. The selected future **Next.js SSR/RSC** topology requires a **private Node.js runtime behind Caddy** with strict internal-origin isolation and Spring session checks for protected HTML/RSC. GitHub Pages can host only the separately gated **public disconnected static UI**, not the production console. Production deployment is still not approved. See [topology and trust boundaries](../architecture/deployment.md).

## Requirements for a later production deployment

- Dedicated supported Linux server, sized volumes/backups, Docker Engine/Compose and restricted admin SSH.
- Approved internal CA and client CA; correct console/enroll/Agent hostnames, Caddy SNI/Host checks, mutually authenticated Agent TLS and independent pinned Caddy-to-Spring TLS.
- PostgreSQL on a private network with pinned/reviewed image, persistent volume, Flyway versioning, `pg_dump`/restore drill, secret custody and retention controls.
- Completed React app, exact same-origin session/cookie/CSRF/Origin browser acceptance, current group-scoped authorization and audited admin controls.
- Real PostgreSQL 18.6 **seven-suite / >=58 passing test** evidence from the [manual integration workflow](../../.github/workflows/server-postgres18-integration.yml), not just source compilation.
- For Linux-only v0.1, **actual authorized Pop!_OS 24.04** systemd service lifecycle, device identity, non-root certificate custody and rollback testing. Windows native SCM/CNG and installer L3 are required separately before declaring Windows support.
- Prior organization/legal authorization, clear employee notice and explicit allowed fields/collection schedules. V0.2 app/audit and V0.3 recording have separate permission gates.

**No operator should execute `docker compose up -d` against this repository today:** there is no Compose definition in the current tree. Do not substitute the reference `deploy/caddy/Caddyfile.reference` for a production config or open the dev HTTP bind beyond loopback.

## Development stop/uninstall vs. production data deletion

The README's development teardown stops only the foreground Java/Agent processes, and (if explicitly used) the smoke script automatically removes its **own** temporary `--rm` PostgreSQL container. The shared `spark-postgres` is never stopped by Lanveriq teardown. Its Linux systemd snippet removes only the reviewed example unit and binary on an **isolated test VM**. No automatic deletion of `/var/lib`, SQLite WAL, persistent PostgreSQL data, keys, certificates, recordings or audit logs is provided or approved.

Production uninstall must eventually be a reviewed process with explicit organization authorization, backup/restore evidence, record-retention decision, certificate/session revocation, Agent OS service disablement, and audit of what was removed. A generic `docker compose down -v` or recursive filesystem deletion is **not a safe uninstall policy**.

For operational requirements, see [backup/restore](backup.md), [security and notice](../security/privacy-and-consent.md), [manual verification](../testing/server-postgres18-manual.md), and [release readiness](release.md).

**Private health maintenance (2026-12-03):** `bash apps/server/tools/verify-local-server.sh [port]` is only for a deliberately running ordinary local HTTP server; bounded fixed loopback GETs, no curlrc/proxy/redirect, exact HTTP 200 and JSON UP without component details, then anonymous device list HTTP 403. Standard Actuator JSON media types and optional liveness/readiness group names are accepted. No raw response output. It is not a TLS probe, startup script or production readiness gate; use the existing authorized mTLS harness for TLS. See [deployment](../architecture/deployment.md#container-and-private-health-admission-2026-12-03).
