# Nonfunctional targets

**Design targets, not actual measured performance.** Pilot scope: 1–10 endpoints and one LAN host.

| Quality | Initial target | Verification |
|---|---|---|
| Agent overhead | idle <150 MiB RAM and <2% of one CPU core, excludes video/GUI | 60-min manual benchmark |
| Heartbeat | every 30 s; stale after 90 s; offline after 300 s | unit clock tests |
| Dashboard live status | WSS notification target <2 s after committed transition on healthy LAN; REST resync after reconnect | UI/Java unit tests and manual LAN timing; target not yet benchmarked |
| WS resource bounds | bounded 64 KiB frames, <=5 connections per admin, bounded outbound queue (draft) | unit floods/slow-client logic; manual connection checks |
| LAN event latency | p95 <15 s when connected | targeted manual sampling |
| Transport durability | no silent loss of committed events through restart | unit fault/replay + manual reboot |
| Endpoint event storage | bounded by configurable bytes and age; report gaps | unit quota tests |
| Disk | provide free-space warning, no unbounded recordings | manual disk pressure |
| Network | never require external SaaS to run | offline LAN validation |
| RBAC | authorize each endpoint and data category server-side | unit negative tests |
| Recovery | pilot RPO 24 h, RTO 4 h | manual database restore drill |
| Upgrades | migrations with backup, compatible API contract | unit migration tests |
| UX | keyboard-accessible management; clear error/empty states | manual review |

## M2/M3 design goals (not measured or approved for implementation)

| Metric | Initial engineering target |
| --- | --- |
| Agent idle CPU | ≤1% of one core; retain stricter existing EQ budgets independently |
| Agent base memory | ≤100 MB excluding media encoding; retain stricter existing EQ budgets independently |
| Viewing/recording CPU | average ≤5%, hardware-tier measurements |
| Viewing frame rate | 5 FPS default, configurable 1–15 |
| Recording | 720p default; prefer hardware encoding |
| LAN viewing latency | P95 ≤2 seconds |
| Retention | configurable 7/30/90 days |
| Capacity and bandwidth | configurable quotas, bounded offline cache, lower FPS/bitrate or stop capture when exceeding budget |

Media files are stored separately from PostgreSQL business data/indexes. Decimal estimate: GB = devices × Mbps × hours/day × 3600 × days ÷ 8000. For 20 devices, 0.5 Mbps, 8 hours/day, 30 days: 1,080 GB raw, 1,296 GB (+20%); simultaneous ingress 10 Mbps. Excludes backups, audio and indexes; no throughput or performance result is implied.

**Sizing example:** at an average 2 Mbit/s, uninterrupted 24-h recording creates about 21.6 GB per device/day. Ten devices for fourteen days need roughly 3.0 TB raw, excluding replicas, logs and capacity headroom. Actual capacity depends on frame rate, encoder, actual hours and screen content.

**Status:** All latency/performance values are **targets, not measurements**. OS session recording reliability, Wayland support and specific Linux distributions are unverified; the MVP must expose capability flags instead of promising universal coverage.
