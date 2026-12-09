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
| Algorithms/data structures | 1.5 | 1.5 | Actual [inventory scheduling](../../apps/agent/src/inventory_schedule.rs): bounded exponential retry/jitter, debounce, persisted identity; [batch conflict handling](../../apps/server/src/main/java/com/lanveriq/server/events/JpaEventIngestionRepository.java) and [reconnect exact ACK L2 #45554279736](https://github.com/kunlong-luo/lanveriq/actions/runs/45554279736) SUCCESS. PF-04 full credit now evidenced below: representative capped depth, explicit O(n) bound and exact replay/ACK and pressure/recovery tests. |
| Concurrency/async scheduling | 1.5 | 1 | Actual [Tokio runtime](../../apps/agent/src/heartbeat_runtime.rs), cancellable delay, persisted schedule and existing Agent [unit #47238841940](https://github.com/kunlong-luo/lanveriq/actions/runs/47238841940) SUCCESS; actual reconnect L2 above. Remaining 0.5 requires representative burst/backpressure/concurrency/cancellation evidence. |
| Query/storage efficiency | 2 | 1 | [PG18 query and pool #47025500392](https://github.com/kunlong-luo/lanveriq/actions/runs/47025500392) SUCCESS; scoped projection query budget and bounded pool observation, not full HTTP latency. Remaining 1 requires representative query plans/cardinality, write/queue/storage and pool saturation recovery evidence at comparable scales. |
| CPU/memory resources | 2 | 0 | Agent and GPUI release process CPU/RSS/PSS/peak targets below: one point for each component with reproducible agreed measurements; no credit for language choice alone. |
| API latency/throughput | 2 | 0.5 | One point for authorized API/heartbeat P95 targets (PF-05 bounded warm authorized API evidence earns partial 0.5, heartbeat P95 and representative load missing); one for representative sustained load/reconnect throughput with error/p99 and bounded storage/queue evidence (not established). |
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

Measurement protocol: fix source SHA, release compiler/build flags, OS/CPU/GPU/RAM, renderer (X11 vs Wayland; software vs hardware), database cardinality/indexes, cache state, concurrent clients, payloads, connection settings, sample interval/duration and tool versions. Repeat comparable runs (at least 3; record all attempts, median and variability), record p50/p95/p99 where applicable, errors/timeouts, CPU/RSS/PSS/peak, disk/WAL growth, queue depth and DB pool/lock wait. Include warm-up, cold/warm distinction, sustained load, controlled reconnect burst and cleanup. Use synthetic data and explicitly authorized isolated endpoints only. [Existing GPUI performance baseline](../../apps/desktop/tools/performance_baseline.py) retains the v1 first-pixel and one-second RSS/PSS metrics. PF-07 v2 candidate adds three configuration-page samples, Linux status RSS categories and pre-exit VmHWM, plus offline draft validation-to-stable-pixel probe. These are single-process synthetic measurements, **not** controlled cold launch, spawn-to-interactive, pure input latency, frame timing, physical GPU or process-tree memory. Reuse the existing tool.

**PF-03 bounded PG18 query baseline — actual PASS (2026-12-07).** Functional SHA `f0f959be8f91d96114b40b12d18048fa20fdf25d`; [Batch A #47743209889](https://github.com/kunlong-luo/lanveriq/actions/runs/47743209889), PG18 job146378990184 SUCCESS, JUnit [artifact 16027121301](https://github.com/kunlong-luo/lanveriq/actions/runs/47743209889/artifacts/16027121301) (A: ubuntu-24.04 image 20261129.29); [PG18 #47743209992](https://github.com/kunlong-luo/lanveriq/actions/runs/47743209992), job146378990315 SUCCESS, [artifact 16027205768](https://github.com/kunlong-luo/lanveriq/actions/runs/47743209992/artifacts/16027205768) (B: ubuntu-26.04 image 20261129.15). Both actual ZIPs inspected: PostgreSqlDeviceDirectoryIT 12 tests, zero skipped/failures/errors, both mandatory restricted-read and baseline tests executed. Java Temurin 25.0.5+2, Gradle 9.9.2, PostgreSQL 18.7 Testcontainers, warm single caller, Hibernate statistics enabled; exact CPU/RAM/clock configuration not recorded. Do not combine or compare across OS runners as a speedup. 100/1000/10000 visible synthetic devices, only one maximum child inventory (64 volumes, 32 NICs, 512 addresses). Each scale has five warm-up calls per operation and three repeats of 30 samples per operation (810 measured service reads per job, 1620 total). One statement per read, exact successful audit count, no cross-group result, no timing assertions. JUnit XML is authoritative.

All reported attempts below, in microseconds. Each cell is min / p50 / p95 / p99 (nearest rank at n=30, p99=max). No pooling of quantiles or outlier deletion.

| Visible devices | Service operation | A1 | A2 | A3 | B1 | B2 | B3 |
| ---: | --- | --- | --- | --- | --- | --- | --- |
| 100 | list100 | 1579/2483/3730/4036 | 1375/1623/2200/2727 | 1204/1425/2008/2038 | 1818/2215/3072/5282 | 1400/1623/3773/12738 | 1280/1517/2027/2182 |
| 100 | detail_max | 2058/2847/4142/5042 | 1725/1983/2925/3130 | 1520/1889/2341/2467 | 1878/2412/3812/3946 | 1593/1952/3921/5132 | 1598/1890/2500/2527 |
| 100 | network_max_audited | 3487/5429/7294/7903 | 3149/3475/5527/10490 | 3008/3341/4012/4555 | 3784/5043/7263/19950 | 3282/3500/5816/5819 | 3191/3366/5208/5323 |
| 1000 | list100 | 1235/1446/1958/2389 | 1084/1268/1716/4254 | 1066/1280/1742/1918 | 1249/1607/2398/4316 | 1264/1426/2161/2297 | 1160/1330/2197/2826 |
| 1000 | detail_max | 1541/1833/2417/2850 | 1374/1647/2808/10100 | 1367/1533/2150/2447 | 1522/1869/3911/4392 | 1452/1625/2490/2506 | 1377/1499/1995/2063 |
| 1000 | network_max_audited | 3160/3355/4629/5242 | 2859/3190/4380/4573 | 2828/3085/4145/4546 | 3085/3499/5811/10732 | 3069/3325/4790/5071 | 3022/3167/3569/4557 |
| 10000 | list100 | 1027/1120/1611/4073 | 1038/1192/1894/8995 | 978/1129/2911/3257 | 1255/1360/1830/1955 | 1145/1341/3136/4394 | 1060/1293/1655/1798 |
| 10000 | detail_max | 1341/1510/1840/2095 | 1400/1565/2174/3326 | 1275/1500/2329/2957 | 1537/1679/2406/3225 | 1421/1598/3379/4124 | 1351/1577/2127/2223 |
| 10000 | network_max_audited | 2974/3160/4139/4217 | 2972/3263/4777/9387 | 2932/3175/5688/15469 | 3428/3615/4925/11696 | 3286/3517/6930/9350 | 3193/3426/3982/5242 |

At 10,000 devices median-of-three p95: A 1894/2174/4777 us and B 1830/2406/4925 us (list/detail/audited). Both runs reported 245760, 450560, 2449408 bytes for whole inventory relations plus indexes at the three scales, not per-device or full database/WAL/audit sizes. Observed bounded reads do not prove comparative improvement, full-device child cardinality, HTTP/TLS latency, sustained throughput, CPU/RSS or production capacity. Query/storage partial baseline remains 1/2 until representative plans and write/queue/pool recovery at comparable scales; no performance score increase. Earlier NOT RUN superseded only for this service baseline. No new infrastructure or release permission.

**2026-12-07 PF-04 queue-read baseline (actual):** f8c2be1b, [Batch A #47786667705](https://github.com/kunlong-luo/lanveriq/actions/runs/47786667705), job 146518511396 SUCCESS; all three jobs SUCCESS. Existing Rust debug SQLite synthetic outbox, GitHub-hosted Linux, single sequential connection, five warmups per round, 60 timed reads, three rounds per depth, 720 samples total. Each cell is per-round p50/p95/p99 in microseconds, not pooled quantiles.

| Rows | Round 1 | Round 2 | Round 3 |
| ---: | --- | --- | --- |
| 0 | 132/153/163 | 152/167/191 | 132/150/165 |
| 100 | 143/162/179 | 148/168/171 | 149/167/178 |
| 1000 | 309/349/356 | 307/319/323 | 303/321/345 |
| 2048 | 494/511/514 | 490/501/533 | 500/538/541 |

The single-statement queue scan is O(n), bounded at 2048 events/16 MiB payload and 256 gap rows; prepared selection bounded at 100, exact ACK membership/replay rejection and byte-backpressure/restart verified by Agent #47786668052 (119 core, 8 outbox) and Batch A. Full-depth observed p99 ≤541us in each round. The remaining 0.5 algorithm/data-structure credit is met for this bounded product scope (representative cardinality including maximum, worst-case complexity and bounded replay/queue evidence), performance 3→3.5; no O(1) counter migration justified by this baseline. Query/storage remains 1/2; no comparative gain, physical DB/WAL bound, concurrent burst, release CPU/RSS, HTTP/throughput or interactive rendering claim. Preserve historical GPUI/PG18 baseline scores as historical; no other point added.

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

**2026-12-07 PF-04 GPUI repeat observation:** f8c2be1b, [GPUI #47786667501](https://github.com/kunlong-luo/lanveriq/actions/runs/47786667501), candidate job 146518465495 SUCCESS, all four jobs SUCCESS; artifact 16044994445. Existing X11 synthetic harness, six clean runs, same per-run metrics as the earlier baseline (milliseconds/KiB).

| Profile | First nonuniform pixel ms | RSS KiB | PSS KiB |
| --- | --- | --- | --- |
| Debug | 1439.463 / 1439.397 / 1442.654 | 316108 / 314220 / 315636 | 291765 / 289799 / 291241 |
| Release | 1018.047 / 1020.777 / 1027.050 | 214916 / 214892 / 213424 | 190661 / 190575 / 189077 |

Medians debug 1439.463ms / 315636KiB / 291241KiB; release 1020.777ms / 214892KiB / 190575KiB (RSS 220.05 MB vs 100 MB target). Release first-pixel proxy also exceeds 1s, not interactive readiness. Compared with 350113f4's earlier separate runner, both medians are higher; not a controlled source regression attribution, and not a cold-launch, stable/peak/process-tree or physical GPU result. No additional CPU/RSS or rendering credit; current performance 3.5/10 from the separate SQLite algorithm evidence. Reuse existing measurement harness for controlled comparison during authorized subsequent optimization, do not expand PF-04 or weaken gates to reach score.


**2026-12-07 PF-04 final repeat (1a16f8ee):** [Batch A #47789444195](https://github.com/kunlong-luo/lanveriq/actions/runs/47789444195), job 146527745176 SUCCESS; all three jobs PASS. Same debug warm method, another 720 samples, 1440 across two runners. Per-round p50/p95/p99 microseconds:

| Rows | Round 1 | Round 2 | Round 3 |
| ---: | --- | --- | --- |
| 0 | 69/128/149 | 82/133/152 | 82/118/215 |
| 100 | 119/151/161 | 111/139/148 | 138/164/168 |
| 1000 | 206/232/245 | 207/234/243 | 222/247/254 |
| 2048 | 309/337/353 | 320/350/402 | 331/372/433 |

Full-depth p99 range across six rounds 353–541us, no controlled improvement attribution. PG18 crash/WAL and cross-runner restoration PASS; dump 0.123s, fresh-restore/restart/verify 2.922s, not production RPO/RTO. [GPUI #47789444079](https://github.com/kunlong-luo/lanveriq/actions/runs/47789444079) candidate 146527743869 SUCCESS, all four jobs PASS. Six native X11 runs:

| Profile | First nonuniform pixel ms | RSS KiB | PSS KiB |
| --- | --- | --- | --- |
| Debug | 923.544 / 938.589 / 921.553 | 309848 / 309560 / 309620 | 285427 / 285144 / 285239 |
| Release | 482.629 / 487.687 / 483.933 | 208428 / 208484 / 208564 | 184038 / 184118 / 184160 |

Release medians 483.933ms / 208484KiB / 184118KiB (RSS 213.49 MB, still above 100 MB target). Cross-runner variance is substantial; neither interactive/cold launch nor stable/peak/process-tree evidence. No further performance points: 3.5/10. PF-04 limited development exit passes, actual Agent CPU/RSS, sustained burst/HTTP/API, Web rendering, physical hardware and independent DR remain unverified; further optimization under relevant authorized task, not a release waiver.

**PF-05 bounded authorized HTTP/UI baseline — actual PASS (2026-12-07).** Functional SHA `c495b69f9445843794b276f39afa9e4f8fb2513c`, [Batch A #47976163007](https://github.com/kunlong-luo/lanveriq/actions/runs/47976163007), actual Rust/Chromium job 147173928368 SUCCESS; all three jobs and 5/5 push workflows passed. `PF05_HTTP_ENV`: GitHub-hosted Linux ubuntu24 image 20261129.29.1, four logical CPUs, kernel 7.0.0-1018-aws, Chromium 156.0.8078.4, PG18, native TLS, 11 visible devices (one existing, ten pending synthetic rows), page size 10, one authenticated browser and one sequential measurement caller, possible background reconciliation. Each round has five warm-ups plus 30 timed requests per endpoint, browser performance.now through JSON decode. All 12 actual log records parsed; 360 timed + 60 warm-ups returned exact authorized responses with zero errors. Raw attempts retained in actual Actions logs; nearest-rank p99=max at n=30. No pooled quantiles or discarded failures.

| Endpoint | Round 1 p50/p95/p99 (ms) | Round 2 | Round 3 |
| --- | ---: | ---: | ---: |
| list_first | 5.2 / 8.7 / 10.0 | 4.9 / 12.0 / 17.0 | 4.5 / 11.3 / 25.4 |
| list_next | 4.7 / 8.2 / 18.2 | 4.5 / 6.6 / 7.2 | 4.2 / 6.6 / 8.0 |
| detail | 4.7 / 6.9 / 8.0 | 5.0 / 7.8 / 8.3 | 4.2 / 5.5 / 6.5 |
| overview | 4.3 / 6.0 / 7.1 | 4.0 / 4.7 / 4.7 | 3.7 / 4.3 / 6.8 |

Median of the three round P95s (not pooled): first 11.3, next 6.6, detail 6.9, overview 4.7 ms. Worst per-round P95 12 ms, worst P99 25.4 ms; observed warm small-scale authorized API reads under 200 ms target. `PF05_PAGE_TRANSITIONS` at 03:21:58Z: next 102.476, previous 103.572, next 106.173, home 107.747, next 105.644 ms; median 105.644, includes click-to-authoritative DOM and reauthorization/subscribe, not paint/LCP/INP. At 03:15:30Z `PF05_COMMIT_TO_DOM_SAMPLE_MS=469`; earlier 570 (19c8169a) and 486 (434782a5) different hosted executions, not controlled improvement, heartbeat API P95 or representative distribution. At 03:22:16Z exact native subscriptions, same-count scope replacement, close 1008/REST rejection and cleanup PASS. No timing threshold was substituted for correctness. V2.1 API/throughput 0→0.5/2 (bounded authorized HTTP portion only; no heartbeat HTTP P95, representative scale/sustained load/error-storage/CPU proof); performance 3.5→4/10. Query/storage and concurrency unchanged: existing scoped query budgets and blocked mock transport do not establish representative real slow-transport/DB load bounds. No rendering points for DOM timing. No performance target aggregate, production capacity, independent L3 or release claim. Further measurement under related authorized PF scope; no new task or tool.

**PF-06 management HTTP baseline candidate (NOT RUN):** reuse native Owner Web HTTPS on GitHub-hosted isolated Linux, actual Chromium/Caddy upstream mTLS/Spring/PG18; after successful management UI actions, measure groups/members/explicit audited read sequentially with limit 50, 3 rounds per endpoint, 5 warmups and 30 timed requests per round (270 measured and 45 warmup total). Browser monotonic elapsed time includes fetch, body and JSON parsing; nearest-rank p50/p95/p99, 10-second per-request timeout, direct 200/no-store/bounded page validation, zero errors required, no retry. Each audited read commits and retains its audit row, so audit cardinality grows; report actual fixture size and round order with results. No production load or comparative speedup, CPU/RSS, SQL plan, heartbeat, sustained concurrency or rendering claim. No new score until actual logs; preserve all security checks.

**2026-12-08 PF-06 actual management HTTP baseline:** beb9eba6, [Owner HTTPS #48014918605](https://github.com/kunlong-luo/lanveriq/actions/runs/48014918605), native job147301521177 SUCCESS. 270 measured +45 warmup, zero errors, sequential Chromium, isolated hosted Linux, existing small fixture (two owner groups; selected management group has owner and one member before offboarding; limit 50, audit grows with each read). Values p50/p95/p99 ms, n=30 per cell:

| Endpoint | Round 1 | Round 2 | Round 3 |
| --- | --- | --- | --- |
| groups | 10.4/11.6/11.7 | 9.1/10.5/26.1 | 8.2/10.1/10.7 |
| members | 10.0/11.1/13.0 | 8.9/10.6/10.9 | 8.1/10.8/11.8 |
| audited read | 13.1/15.4/15.5 | 11.4/12.5/13.1 | 11.8/14.8/16.1 |

Median of per-round P95s 10.5/10.8/14.8ms, worst P95 15.4ms, worst P99 26.1ms; under 200ms bounded warm target, not a controlled comparison, representative concurrent/sustained load, heartbeat, resource or SQL plan result. Existing 0.5/2 API partial credit already covers bounded warm authorized HTTP; no duplicate points. New benchmark runs only when existing affected CI runs; do not re-run completed milestones solely for score.

**2026-12-08 PF-06 second actual HTTP baseline:** b9dd1583, [Owner HTTPS #48017360172](https://github.com/kunlong-luo/lanveriq/actions/runs/48017360172), native job147309575308 SUCCESS. Another 270 measured +45 warmups, zero errors, same small fixture/method on different hosted runner. p50/p95/p99 ms, n=30 per cell:

| Endpoint | Round 1 | Round 2 | Round 3 |
| --- | --- | --- | --- |
| groups | 8.2/10.6/11.1 | 5.8/7.1/7.5 | 5.7/9.6/24.8 |
| members | 6.5/8.1/8.4 | 5.8/7.1/7.6 | 5.2/6.1/7.4 |
| audited read | 9.5/223.5/423.3 | 8.1/10.0/11.9 | 8.1/9.9/10.7 |

Median-of-round-P95 9.6/7.1/10.0ms; audit round 1 exceeds 200ms target. Across two executions 540+90 samples, no errors; retain all tails, no controlled speedup or attribution to DB/lock/runner. Performance score unchanged. Candidate PG18 service query-budget test at limits 1/10/50 (1/1/6 statements, including audit write), same-transaction index experiment for exact audit read substatement, 100 visible and 10000 other-group seed audit rows plus bootstrap/read audit. First/next page, existing vs temporary (device_group_id,id DESC), 3 rounds of 30 timed +5 warmups per case (360+60). EXPLAIN ANALYZE BUFFERS filtered row count/index choice, identical result rows, rollback index DDL and verify absence. NOT RUN; not whole service/HTTP latency, write overhead, concurrent load or production migration proof. Fixed ordering may favor warmed candidate; do not claim causal performance change without repeat/controls. No production index change approved.

**2026-12-08 PF-06 actual scoped query/index experiment (2023f0ef):** [PG18 #48018731680](https://github.com/kunlong-luo/lanveriq/actions/runs/48018731680) job147314174512 and Batch A #48018731715 job147318033528 SUCCESS. Read the actual JUnit XML from artifacts [16149331742](https://github.com/kunlong-luo/lanveriq/actions/runs/48018731680/artifacts/16149331742) (A) and [16149592935](https://github.com/kunlong-luo/lanveriq/actions/runs/48018731715/artifacts/16149592935) (B), `PostgreSqlAdminAuditAtomicityIT` each 15 tests, zero failed/error/skipped. Both logged exact service budgets at limit 1/10/50: groups 1, members 1, audited read 6 statements. Seed 100 visible +10000 other-group audit rows, plus bootstrap/3 read audits. In both runners EXPLAIN ANALYZE reported first page 10000→0 rows removed by filter with candidate selected; next page 0→0, candidate selected. All exact result/order and rollback/index absence assertions passed. Actual per-round p50/p95/p99 in µs, n=30 per cell, no pooled quantiles:

| Runner/variant/page | Round 1 | Round 2 | Round 3 |
| --- | --- | --- | --- |
| A existing first | 1614.625/2671.439/3229.922 | 1518.325/1998.913/2139.716 | 1479.263/2577.704/2600.346 |
| A existing next | 1515.841/1967.905/2102.678 | 1536.440/1574.410/1576.184 | 1538.313/2619.933/2631.696 |
| A candidate first | 1537.111/1686.500/1837.712 | 1504.149/1547.270/1548.482 | 1483.420/1534.436/2552.998 |
| A candidate next | 1541.729/1599.808/1821.131 | 1497.787/1557.820/1558.451 | 1509.930/1561.737/1619.074 |
| B existing first | 1460.374/2143.805/2147.948 | 1395.974/1443.505/1446.708 | 1386.096/1464.792/1552.153 |
| B existing next | 1444.043/2297.287/2359.667 | 1471.654/1794.037/2102.637 | 1515.120/1946.344/2142.196 |
| B candidate first | 1451.600/1537.679/1568.779 | 1449.188/2868.317/2882.186 | 1400.118/1455.554/1475.896 |
| B candidate next | 1441.551/1498.239/1537.819 | 1462.482/1496.477/1509.124 | 1455.725/1496.278/1574.318 |

720 timed +120 warmup across two CI runners. Median-of-round-P95 A first 2577.704→1547.270, next 1967.905→1561.737; B first 1464.792→1537.679 (worse), next 1946.344→1496.477. Reproducible row-filter improvement, not reproducible first-page latency improvement; fixed baseline-before-candidate order, no concurrent writes, no storage/maintenance/commit-cost evaluation. Do not infer cause of HTTP tail or full-service speedup. No index migration, no production DDL. Query/storage remains 1/2, performance 4/10, overall 77.5/100; stop repeating measurements solely for score. PF-06 limited exit approved 2026-12-08 (option B): final functional 2023f0ef 8/8, Batch A 3/3; query/index evidence retained without further score change. New authority gaps remain unimplemented; see ACTIVE PLAN. No more PF-06 benchmark runs solely to increase score.


**PF-07 2026-12-08 baseline (actual, 8192fb42):** [native #48032072900](https://github.com/kunlong-luo/lanveriq/actions/runs/48032072900), job147359351842, same-runner X11 software rendering, three Debug and three Release samples, uncontrolled filesystem cache. Debug pixel ms 686.503/689.120/687.457, RSS KiB 307820/309624/308444, PSS KiB 283442/285179/284004. Release pixel ms 484.767/478.388/478.878, RSS KiB 208520/208440/208676, PSS KiB 184144/184101/184390. Release medians 478.878ms/208520KiB/184144KiB (213.52 MB RSS >100 MB). Comparable profile settings, not controlled cross-runner source improvement; PF-04 median 213.49 MB. No new points. Candidate v2 extends the same six launches with 900x620 configuration page, three RSS/PSS and status samples one second apart, pre-exit VmHWM and offline validation Return-to-stable-pixel probe including capture/polling delay. No new network or secret input, no real probe; raw numeric samples only. V2 actual results below; no target or cold-start claim without corresponding evidence.

**PF-07 v2 actual measurements (f47dbba2, 2026-12-08):** [native #48052869506](https://github.com/kunlong-luo/lanveriq/actions/runs/48052869506), candidate job147430786552, all four jobs and 13/13 push workflows SUCCESS; three parser/summary tests PASS. Same-runner X11 software rendering, three starts/profile, each three stable configuration snapshots. Debug tuples (first pixel ms, initial RSS/PSS KiB, config RSS/PSS KiB, pre-exit VmHWM KiB, validation proxy ms): (690.444,309232,284810,319712,295292,319256,611.595); (685.424,308508,284090,318836,294418,318360,611.058); (688.255,309324,284918,319816,295410,319412,610.446). Release: (481.807,207904,183588,215664,191348,215756,611.811); (480.415,208804,184441,216728,192365,216820,612.127); (478.656,208708,184359,216660,192311,216752,611.770). Release configuration medians RSS216660KiB=221.86MB, PSS192311KiB, status categories file133716/anon64740/shmem18032KiB (independent medians), pre-exit VmHWM216752KiB. Debug VmHWM below some earlier rollup RSS observations: different approximate kernel counters, not exact monotonic peak; retain values, do not infer peak or process tree. Validation proxy includes 350ms fixed delay, capture and polling; not pure latency. All raw snapshots in exact job log. No controlled source gain or target achievement. File-backed RSS largest category (~62%), not yet proof of driver or ELF contribution. V3 candidate adds a bounded single /proc/child/smaps aggregation by exact ELF, graphics library names, fonts, other system libs, other files and anonymous/special; emits fixed category totals only, not paths/addresses, and retains all v2 metrics. It does not establish allocation ownership or physical GPU behavior. V3 results recorded below. Performance remains 4/10.

**PF-07 V3 actual result (2026-12-08 local / 2026-12-09 UTC, 8c9a17f2):** [native #48196498958](https://github.com/kunlong-luo/lanveriq/actions/runs/48196498958), candidate job147937584764, artifact16234822903, 4/4 jobs and 14/14 push SUCCESS. Mapping parser bounded/redaction test PASS. Same method as v2; LIBGL_ALWAYS_SOFTWARE=1, X11 virtual display, no controlled cold cache. Six raw sample tuples (first-pixel ms, initial RSS/PSS KiB, config RSS/PSS KiB, pre-exit VmHWM KiB, validation pixel proxy ms): debug (917.229,310904,286489,319808,295395,319544,613.999); (921.570,309552,285145,318168,293761,317756,613.282); (925.845,311380,287016,319920,295556,319172,610.297). Release (492.837,209900,185607,216756,192463,216760,610.523); (483.937,209456,185191,216228,191963,216236,614.411); (482.803,210148,185796,216788,192436,216796,616.965). All mapping snapshots and attempts preserved in actual job log and artifact; no failures discarded. Release configuration median RSS216756KiB=221.96MB, PSS192436KiB; initial RSS209900KiB=214.94MB. Fixed pathname class medians RSS/PSS KiB: graphics 92568/74078, anonymous/special 50024/50016, exact ELF 32644/32640, other file 18228/18164, fonts 15548/15253, other system libraries 7544/2076. Debug equivalents 92724/74234, 83020/83012, 73824/73816, 18228/18164, 15564/15252, 36272/30722. Independent medians need not sum to rollup. Graphics ~42.7% RSS (94.79MB), largest class, not proof of allocation causality or hardware behavior. Exact release ELF disk bytes 63093840, stripped audit 45541336; strip size is not RSS. V2/V3 independent runner medians 221.86/221.96MB, no controlled source improvement. Even hypothetical removal of all ELF resident mappings alone cannot bridge 121.96MB gap; no evidence-supported safe build/dependency/renderer change identified in frozen scope. Existing navigation no-op optimization is correctness-preserving but its runtime benefit unquantified. No further synthetic measurement solely for score. Physical GPU, cold launch, interactive readiness and representative CPU/process tree remain NOT_RUN. No new dependency, profile, driver, or production change. Maintain 100MB/85/6 targets, performance 4/10; maintainer subsequently approved option B (2026-12-08 local) retaining RSS, physical GPU, actual cold launch and interactive readiness gaps without lowering targets. Necessary one-time owner read-only observation approved but NOT_RUN; no extra synthetic runs solely for scoring, no new production authority or release approval. See ACTIVE PLAN for exit decision and outstanding observation.