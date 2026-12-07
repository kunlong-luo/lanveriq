> **2026-11-22 ACTIVE RULE LINKS:** [Engineering playbook](../governance/engineering-playbook.md), [DoD](../planning/definition-of-done.md), [CURRENT_STATUS](../CURRENT_STATUS.md) and [release-gap register](../planning/release-gap-register.md). CI L1/L2/L3 are distinct; no synthetic PASS is release approval. v0.1 NOT RELEASE READY.

# Testing strategy — L1 fast checks, L2 batch integration, L3 milestone acceptance

**Approved 2026-11-08:** develop the complete v0.1 P0 business loop in coherent batches. Do **not** rerun the entire Caddy/Tomcat/PG18/Chromium stack on each CSS/service method/DAO commit. Equally, do **not** defer the first security or database test until every feature is built. The previous unit-only CI policy was an earlier preimplementation snapshot and is superseded by the [approved batched delivery plan](https://github.com/kunlong-luo/lanveriq/blob/cea6cfd4c9ff1e1734c47efa418208c97baba752/docs/planning/v0.1-batched-delivery-plan-2026-11-08.md).

| Level | When | Scope | Blocks |
| --- | --- | --- | --- |
| **L1 rapid / every relevant push or PR** | Each source change, only matching paths | Rust `cargo test --locked`/Clippy, Java Gradle JUnit + build/type checks, Next.js Vitest/typecheck/route isolation. For affected auth/credential/permission/PKI/DB migrations/ACK, write and run **targeted fail-closed negative unit tests immediately** | Merge of broken source / invalid contract |
| **L2 batch integration** | At a cohesive business-batch boundary, via explicit synthetic `workflow_dispatch` | Real disposable PostgreSQL 18 Testcontainers, Agent SQLite and HTTPS handshake, Caddy/Tomcat mTLS, scoped multi-admin authorization, selected integration cases. Iterate with targeted retry before one clean batch full rerun | Completion of A/B/C/D business batch |
| **L3 milestone safety/release** | On an intentionally created `acceptance/v0.1-*` tag or explicit dispatch | 11-route Chromium/keyboard/15 responsive screenshot suite, complete Caddy/Spring/PG18/RBAC/HTML/RSC, Windows/Linux real-device checks (separate authorized lab), failover, restore drill, privacy/license/operations review | Milestone signoff and pilot/production approval |

**Important:** passing a synthetic network/DB test in GitHub Actions is **not** permission to enable default-OFF paths, real employee telemetry, production Agent, real admin login, or capture. Actual managed-device tests and privacy approval require separate authorization and evidence. The full PostgreSQL manual workflow, Agent PKI/mTLS isolated tests and browser workflows remain available; nothing in this plan weakens authentication/authorization or failure-mode expectations.

## PF-01 product-first milestone adjustment (2026-12-03 maintainer approved)

For PF-01 ordinary enrollment interaction, keep path-filtered L1 source, process, and component state tests, actual core TLS/PG18/Agent and browser security evidence, and native compile checks. The expensive native same-device visual joint is retained as an explicit workflow_dispatch milestone, not a per-push gate. Do not treat unstable pixel/focus heuristics as product security evidence or relabel a failed test as passing. At functional convergence run the relevant exact-SHA security integration and a consolidated ordinary workflow check; one separately approved owner observation in disposable development scope may supplement visual interaction evidence, with separate business, rejection and cleanup results. No approval to run real enrollment or change host trust/CA, no substitution for independent L3 or release. Reuse unchanged evidence only with exact scope and SHA. See [ACTIVE PLAN](../planning/linux-v01-reuse-first-delivery-path-2026-11-24.md).

## Unified execution and developer workflow (2026-11-29)

Daily development: launch IDEA's dedicated local Web backend, `pnpm dev` in apps/web (alias `dev:local`), and the existing native desktop Cargo Run. First-time connection and explicit persistent loopback edge `pnpm dev:setup` are in the [local owner Web card](../operations/mvp13-local-owner-web.md). Native Next.js dev reads the actual source; Ctrl+C does not edit Caddy. Stop the dedicated IDEA backend when idle. Close the persistent developer edge using `pnpm dev:off` before formal acceptance. The disconnected preview is `pnpm dev:preview`; normal build/export refuses local opt-in. No mandatory repeat of already verified same-source CI. If troubleshooting, `python3 tools/check.py status` is a read-only loopback-listener report (443/8443/3100); missing listeners and desktop observation remain NOT_RUN. It does not start services, verify their identity, authenticate, test the database, or prove a window. A non-loopback listener fails this local check.

[Unified runner](../../tools/check.py) invokes fixed core L1 commands inside the existing four path-filtered GitHub Actions jobs: `unit web`, `unit server`, `unit agent`, `unit desktop`. It requires a non-root GitHub Actions environment and exact checked-out CI SHA; no user-supplied shell/commands. Each native command retains its logs and exit code; the structured v1 report contains source SHA, kind, component scope, individual PASS/FAIL/NOT_RUN and production_approval=false. The first failed step makes the job fail and later core steps NOT_RUN. The core report is not the entire job: all existing specialized tests, route guards, bootJar, smoke, packaging/GUI audits and L2/L3 gates remain in their original workflows. Do not copy a core PASS to an unexecuted test. Native developer commands remain available for targeted debugging.

Formal acceptance collects a single redacted task report using the applicable owner tool (Web `pnpm accept:local`); only genuinely host-dependent observations and verified cleanup need owner participation. No real credentials, private keys, raw device records or production authorization in reports.

## CI selection and reporting

- The path-filtered `server-unit.yml`, `agent-unit.yml`, `web-unit.yml` continue on source changes. **Portable Agent L1 uses Linux** to avoid the ~5-minute native Windows rebuild on each transport edit; **`agent-windows-targeted.yml`** still runs Windows-native unit/Clippy/fmt on SCM/config/lifecycle/dependency changes and every explicit `acceptance/v0.1-*` milestone tag or dispatch. Keep unit evidence real (not echo-only), Java 25, Gradle, pinned Rust dependencies, frozen pnpm.
- Move `console-https-synthetic.yml` and `nextjs-browser-preview-synthetic.yml` away from automatic main push. Trigger large suites **only on milestone tags or explicit dispatch**; tag runs use the full set of synthetic probes (not the old dispatch defaults that silently skipped the browser).
- `pages-static-preview.yml` publishes the **disconnected showcase only** on explicit dispatch or milestone; ordinary backend and UI commits should not redeploy the public site repeatedly.
- For changes to certificates, session/RBAC, PKI, schema or digest/ACK logic, always run their **focused L1 negative suite** immediately. If the change crosses a trust boundary, complete the appropriate **L2 targeted** test before the batch is accepted. Never remove negative checks solely to speed up execution.
- Report results by **SHA, command, actual run ID, and scope**. Clearly separate compiled tests from executed database tests, isolated synthetic results from real-device results, and tested source from authorized production.

## Unit test priorities
1. Credential/token expiry, replay and authorization deny decisions.
2. SQLite transaction atomicity and single ordered writer.
3. Entire-batch transaction + sequence/event-ID conflicts, deduplication, explicit per-sequence acknowledgment and new-enrollment identity.
4. Backoff, queue quota and explicit collection_gap behavior.
5. Retention predicate and policy scope.
6. Recording permission state machine and segment manifest validation (v0.3).
7. UI view models, handling missing unsupported capabilities and stale/offline states.
8. WebSocket handshake/Origin/session authorization, group scope, notification-after-commit, bounded queue, client reconnect + REST resync. See [test matrix](test-matrix.md).

## Real-device/manual smoke checks (separate from CI)
Run manual WSS scenarios MAN-WS-01 through MAN-WS-09 from [test matrix](test-matrix.md) on actual LAN browsers; these are **not automated browser E2E** and are not GitHub CI jobs.
After v0.1 locally: deploy one server and enroll one Windows + one Linux test endpoint; confirm TLS, last-seen, reboot, network disconnect and replay. Record cases MAN-001 through MAN-013 from [manual acceptance](manual-acceptance.md) and mark unexecuted tests clearly. For v0.2 manually verify cross-role API denial, limited audit sources and retention on test data. For v0.3 verify OS permission dialogs, capture status, denial fail-closed, logout/lock gaps, storage quota and approved playback. Log date/OS/version/operator/outcome in acceptance notes; **manual checks are not CI jobs**.

## Security constraints
Do not conflate unit CI green with end-to-end, platform or security certification. Before production deployment add contract/integration tests, cross-platform install tests, actual capture UX checks, vulnerability checks and eventually E2E; do not silently weaken requirements to maintain speed.

## Performance

**2026-12-05 V2.1 performance engineering rubric (maintainer-approved).** This replaces only the 10-point performance subitems; other seven dimensions and 100-point total unchanged. V2.0 2/10 (overall 70/100) remains the pinned historical baseline; V2.1 3/10 (overall 71/100) is a rubric recalculation, not a benchmark gain. Fixed evidence baseline 6faf6d6a; no new performance run.

| Subitem | Max | Baseline | Evidence and full-credit boundary |
| --- | ---: | ---: | --- |
| Algorithms/data structures | 1.5 | 1 | Actual [inventory scheduling](../../apps/agent/src/inventory_schedule.rs): bounded exponential retry/jitter, debounce, persisted identity; [batch conflict handling](../../apps/server/src/main/java/com/lanveriq/server/events/JpaEventIngestionRepository.java) and [reconnect exact ACK L2 #45554279736](https://github.com/kunlong-luo/lanveriq/actions/runs/45554279736) SUCCESS. Remaining 0.5 requires representative cardinality, worst-case complexity and bounded queue/replay behavior measurements. |
| Concurrency/async scheduling | 1.5 | 1 | Actual [Tokio runtime](../../apps/agent/src/heartbeat_runtime.rs), cancellable delay, persisted schedule and existing Agent [unit #47238841940](https://github.com/kunlong-luo/lanveriq/actions/runs/47238841940) SUCCESS; actual reconnect L2 above. Remaining 0.5 requires representative burst/backpressure/concurrency/cancellation evidence. |
| Query/storage efficiency | 2 | 1 | [PG18 query and pool #47025500392](https://github.com/kunlong-luo/lanveriq/actions/runs/47025500392) SUCCESS; scoped projection query budget and bounded pool observation, not full HTTP latency. Remaining 1 requires representative query plans/cardinality, write/queue/storage and pool saturation recovery evidence at comparable scales. |
| CPU/memory resources | 2 | 0 | Agent and GPUI release process CPU/RSS/PSS/peak targets below: one point for each component with reproducible agreed measurements; no credit for language choice alone. |
| API latency/throughput | 2 | 0 | One point for authorized API/heartbeat P95 targets; one for representative sustained load/reconnect throughput with error/p99 and bounded storage/queue evidence; no comparable run established. |
| Desktop/Web rendering | 1 | 0 | 0.5 each for repeatable GPUI interactive readiness and actual Web LCP/INP target evidence; first pixel/CI build alone insufficient. |

The first two subitems credit implemented efficiency-oriented behavior, not measured speed; the other four require scoped quantitative evidence. Score 0 where evidence absent, partial credit only for the explicit boundary reached, full credit only on all stated criteria. Do not count query or queue evidence as API throughput, or asynchronous implementation as CPU/RSS proof. Record exact functional SHA, environment, workload, all attempts, variability, old/new result, and remaining limitation. Subsequent comparable evidence updates use the fixed V2.1 rubric; no extra PF, dependencies or release gates. [Standards](../development/standards.md) governs design choices.

**2026-12-02 maintainer-approved initial optimization targets. NOT RUN / not established benchmarks.** Keep the security, authorization, lossless-with-explicit-gap and transactional correctness requirements unchanged. Do not use a faster unsafe configuration as a comparison baseline.

| Metric | Proposed initial target | Measurement scope |
| --- | ---: | --- |
| Agent idle RSS | ≤ 30 MB (30,000,000 bytes) | Release service, steady idle, record PSS and process tree separately |
| Agent idle average CPU | ≤ 0.5% of one logical CPU | At least 5 min steady idle, including normal authorized scheduling |
| GPUI cold launch | ≤ 1 s | Release build, spawn-to-interactive; first positive pixel proxy separately labeled |
| GPUI idle RSS | ≤ 100 MB (100,000,000 bytes) | Stable open configuration window; record PSS and peak separately |
| Main authorized Web API P95 | ≤ 200 ms | Same endpoint/data size, concurrent users and TLS/DB config |
| Heartbeat API P95 | ≤ 100 ms | Real authorized synthetic mTLS/PG18 transaction including ACK; separate warm/reconnect results |
| Web LCP / INP | ≤ 2.5 s / ≤ 200 ms | Actual browser journey and reproducible interactions; not just static showcase or Lighthouse lab proxy |
| Offline queue | bounded, durable, no silent loss | Assert exact ACK, dedupe/replay, quota/backpressure and explicit gap under outage/recovery |

Measurement protocol: fix source SHA, release compiler/build flags, OS/CPU/GPU/RAM, renderer (X11 vs Wayland; software vs hardware), database cardinality/indexes, cache state, concurrent clients, payloads, connection settings, sample interval/duration and tool versions. Repeat comparable runs (at least 3; record all attempts, median and variability), record p50/p95/p99 where applicable, errors/timeouts, CPU/RSS/PSS/peak, disk/WAL growth, queue depth and DB pool/lock wait. Include warm-up, cold/warm distinction, sustained load, controlled reconnect burst and cleanup. Use synthetic data and explicitly authorized isolated endpoints only. [Existing GPUI performance baseline](../../apps/desktop/tools/performance_baseline.py) measures spawn-to-first-nonuniform-pixel and RSS/PSS at a fixed delay, **not** interactive readiness, peak, real COSMIC GPU or process-tree memory; extend/reuse rather than invent a second baseline tool.

PF-03 bounded PG18 query baseline candidate (2026-12-07, NOT RUN at submission): reuse PostgreSqlDeviceDirectoryIT and existing JUnit XML evidence, with 100/1000/10000 visible synthetic devices, one maximum current inventory (64 volumes, 32 NICs, 512 addresses), 5 warm-up calls per operation per size, 3 repetitions of 30 samples for actual list100/detail/audited network service methods. Emit only fixed numeric p50/p95/p99/min/max in microseconds and whole inventory-table bytes; nearest rank p99 is maximum at n=30. Assert one SQL per operation, exact audit count and scope. Hosted single-thread warm service/JPA latency with Hibernate statistics enabled, not HTTP/TLS, concurrency, representative all-device child storage, comparative speedup or production capacity. No timing threshold on shared CI. Existing workflow retains JUnit XML; exact-SHA results, environment and limitations must be read before any score. No new benchmark infrastructure.

Capacity example (not capacity claim): N devices, heartbeat period T seconds; mean requests/s = N/T, per day = N×86400/T. For 10,000 devices at 60 s: ~166.7/s and 14.4 million/day; initial 3× mean stress scenario 500/s for 60 min after warm-up, in a disposable environment. Separately test representative 100/1,000/10,000-device dataset sizes and, only if justified by product demand, 100,000. Include inventory, admin reads and controlled reconnection separately and together; distinguish request volume from database row growth/retention. Record errors and p99 before claiming capacity; no load against unapproved hosts.

Use profiling before changing architecture: existing system perf/JFR, query plans, actual browser and [approved tool candidates](../development/technology.md). Prefer focused L1 measurement sanity checks, reproducible L2 benchmark reports, then authorized hardware L3 for desktop/Agent targets. Collect baseline first; only after repeatability and observed variance are established, adopt relative regression thresholds with documented tolerance and owner review. No new mandatory performance gate, service or dependency is installed by this document. Preserve correctness/security negative cases and mark unrun/unstable measurements explicitly. CI build duration, cache hits, queue/cancel rate and duplicated work should likewise be measured before consolidation; see [engineering playbook](../governance/engineering-playbook.md). Performance scores are distinct from [engineering maturity](../planning/project-scorecard.md).

**数据库查询预算（2026-12-03，新增源码待 CI）**：在既有隔离 PG18 集成套件测量单个 service 调用的 Hibernate prepareStatementCount 增量；对设备目录 32 个合成可见设备与外组隔离，1/10/100 页大小及允许/拒绝详情各限定一条 SQL。统计仅在独立测试内开启并恢复，禁止在默认配置开启或把此预算外推至完整 HTTP 认证/会话链路。现有 PG18 JUnit gate 要求查询预算、池安全配置、Actuator 发现测试实际通过，并仅输出一条校验过的数字池样本。单次连接获取不是吞吐/尾延迟基线，负载、饱和及真实运行调参仍遵守上述重复测量协议。详细 SHA/CI 见[工程标准](../development/standards.md)。

**连接池饱和回归（2026-12-03）**：既有 PG18 查询预算与池基线 `b5d3cb83` #47025500392 SUCCESS。新增 `b0edbe95` 独立临时两连接池三轮超时/归还/恢复；1000ms 获取超时，接受 900–3500ms 实测区间，实际 SQLTransientConnectionException 及零活跃/等待连接断言；通过 JUnit gate 校验三条数字样本，普通应用池参数保持不变。此为有界行为回归，不代表生产 P95、吞吐或推荐池容量。CI 待复核；负载测试仍按可重复同配置实验与原安全边界进行，见[工程标准](../development/standards.md)。

**事务局部超时（2026-12-03）**：前轮 `b0edbe95` PG18 #47026680444 三轮池饱和超时与恢复 SUCCESS（1002/1000/1000ms）。新增 `5d3ec798` 在真实隔离 PG18 事务中验证 SET LOCAL statement_timeout=500ms、SQLSTATE 57014、前序合成写入回滚及下一事务原设置/连接恢复；与 Hikari 获取连接超时、Spring 事务 timeout、HTTP/Caddy deadline 分别记录，不混称。新增真实 Hibernate 分页保护与 SQL init 配置断言。新 CI 待复核，不设置全局运行时 timeout 或生产容量阈值。参见[工程标准](../development/standards.md)。

**2026-12-06 GPUI 初步基线（维护者批准贯穿 PF 优化）：** 功能 350113f4，[native CI #47626348049](https://github.com/kunlong-luo/lanveriq/actions/runs/47626348049) candidate job 146008566769 SUCCESS；现有 performance_baseline.py，同 hosted runner、X11 软件渲染、未控暖缓存，debug/release 各3次交替运行；首个非均匀像素后1s采集单进程 smaps_rollup。原始日志样本（ms/KiB，非交互/稳定/峰值/进程树）：

| Profile | 首帧 ms（3次） | RSS KiB（3次） | PSS KiB（3次） |
| --- | --- | --- | --- |
| Debug | 965.053 / 949.783 / 950.057 | 310044 / 308536 / 308512 | 285635 / 284153 / 284074 |
| Release | 503.227 / 508.367 / 502.888 | 208836 / 208400 / 208760 | 184548 / 184034 / 184353 |

中位 debug 950.057ms / 308536KiB / 284153KiB；release 503.227ms / 208760KiB / 184353KiB。Release 首帧比 debug 低47.0%，RSS 约213.8MB，高于100MB目标；不同构建 profile 对比不是源码优化收益。缺 agreed stable/peak/process tree、可交互、实际 COSMIC/GPU、Agent CPU/RSS、API P95/吞吐、Web LCP/INP；不计新增性能分，3/10。后续复用既有 baseline/PG18 harness、固定 SHA/环境并重复测量，先定位 Agent 调度/SQLite、GPUI 内存/渲染、PG 查询/池，再优化 Spring/Web；关联 PF 内实施，不建重复工具或账本。目标6/10（总分85），不改 V2.1 权重或降低安全/验收标准。
