> **2026-12-17 direction:** Core delivery takes priority; SO-01 alone is approved for source and disposable synthetic acceptance. Existing limited PF/EQ results, PR-01 V39 foundation, failures, release gates and authorization blockers are preserved in the [ACTIVE PLAN](../planning/linux-v01-reuse-first-delivery-path-2026-11-24.md). Actual registration, issuance, installation or collection requires separate approval.

# Product requirements document (PRD)

**Status:** D0 approved, source/L2 partial, NOT production-ready | **Product:** Privately deployed Windows/Linux enterprise endpoint management and authorized visual monitoring; Linux is the first actual acceptance platform, Windows remains unverified.

## Problem and outcomes
Small offices need a simple private-server tool to review endpoint availability, declared application activity and selected security events without external clouds, a message broker or a complex distributed deployment. The product favors predictable installation, lightweight agents and recoverable event delivery.

## Product delivery scope
- SO-01: one authorized Owner, real device registration, activation, heartbeat, directory and truthful online state; isolated acceptance before any real device.
- M2: explicitly authorized, disclosed, read-only live screen viewing with visible capture state, scoped access, revocation and audit. No keyboard, mouse, remote execution or RD-2.
- M3: authorized recording and controlled playback; configurable storage, retention and bandwidth, gaps and expiry, PostgreSQL metadata separate from media files.
- M4: minimal necessary app usage, process and authorized file-event audit; never collect passwords, keystrokes, private communications or clipboard content.
- M2–M4 require separate sequential approval. No employee monitoring on the basis of installation notice alone; actual deployment needs appropriate authorization, notice, protection and retention.

## Personas
1. Device user: knows collection scope; sees policy and capture status; can report an issue.
2. IT operator: pairs, revokes, updates and troubleshoots managed endpoints.
3. Security auditor: reviews approved device/time-range security and activity metadata.
4. Recording reviewer (later): accesses approved recorded periods with case reason.
5. Security admin: manages policy, scopes, RBAC, retention and audit logs.

## Functional requirements
| ID | Requirement | Milestone |
| --- | --- | --- |
| FR-01 | Single LAN server, administrator bootstrap, local-only runtime | v0.1 |
| FR-02 | Time-limited, one-use device enrollment and revocation | v0.1 |
| FR-03 | Authenticated heartbeat, OS/capability, health, last seen | v0.1 |
| FR-04 | Server-derived online/stale/offline device inventory | v0.1 |
| FR-05 | Bounded local SQLite outbox with replay after LAN outage | v0.1 |
| FR-06 | Idempotent event-batch ingestion with server acknowledgments | v0.1 |
| FR-07 | Scoped application activity and idle-time metadata | v0.2 |
| FR-08 | Allowlisted Windows Event Log and Linux audit events | v0.2 |
| FR-09 | Device/date event timeline, search, pagination, time zones | v0.2 |
| FR-10 | **Expanded** RBAC, granular activity/media/data-class scopes and sensitive-read/export audit log (baseline access control already in V0.1) | v0.2 |
| FR-11 | Configurable event retention and disk-quota alerts | v0.2 |
| FR-12 | Optional disclosed, OS-authorized recording and indicator | v0.3 |
| FR-13 | Recorded segment integrity, upload, controlled playback | v0.3 |
| FR-14 | Report **collection/transport gaps and unsupported source states from V0.1**, with **recording-specific permission/capture gaps added V0.3** | v0.1 / v0.3 |
| FR-15 | Stable Windows and Linux packages, upgrade/rollback | v1.0 |
| FR-16 | Dashboard authenticated WSS live device state notifications + REST resync | v0.1 |
| FR-17 | Managed device asset inventory: CPU/RAM/disk/OS, multiple NICs with IP/MAC, authorized detail and freshness | v0.1 |
| FR-18 | Separate full inventory snapshot from lightweight host metric/health samples; no full snapshot every heartbeat | v0.1 |
| FR-19 | Stable server-assigned UUIDv7 device identity, optional audited asset replacement linkage | v0.1 |
| FR-20 | Dedicated **Monitoring Center** (/monitoring): scoped device health, source coverage, queue/gaps, live WSS state | v0.1 |
| FR-21 | Dedicated **Recording & Playback Center** (/recordings): catalog, access request, independent approval, gap-aware time-scoped playback and audit | v0.3 |
| FR-22 | **Baseline** administrator login, role/group isolation and WSS subscription authorization | v0.1 |
| FR-23 | Secure reviewed recording case/approval and retention expiry before showing stored media | v0.3 |

**Product center reference:** [Monitoring Center](../development/monitoring-center.md), [Recording & Playback Center](../development/recording-playback-center.md), [Functional closure](functional-closure.md). **Current implemented Monitoring Center means device/collector health, not live-screen streaming.** M2 is the independently approved future expansion, not RD-2. Recording remains a separate notified and OS-authorized V0.3 feature; backend video upload alone does not close the playback loop.

**Inventory reference:** [Hardware/network field inventory](../architecture/device-inventory.md), [device identity](../architecture/device-identity.md), and [inventory tests](../testing/device-inventory-checklist.md). IP/MAC are diagnostic device properties, not immutable identities. Hardware serials and personally revealing identifiers are off by default.

## Non-goals
Covert monitoring, hidden installs, permission bypass, keylogging, password/clipboard/message collection, webcam/microphone, arbitrary remote-shell, AI/LLM, public SaaS, enterprise MDM and high-volume video analytics. Having a company-owned device does not eliminate privacy obligations.

## Acceptance constraints
- SO-01 first authorized physical pilot on one Pop!_OS 24.04 KDE/X11 device; Windows is a formal support target with a separate native L3 gate, currently NOT RUN. All capabilities must report actual state.
- Enroll → heartbeat → disconnect → local queue → reconnect → duplicate-safe server delivery is reproducible.
- Staff receive clear prior notice and can inspect active collection/viewing/recording status; installation notice alone is not authorization for ongoing collection.
- Admin role restrictions protect device-specific queries, video, exports and policy changes.
- No claims of perfect 24-hour visibility during suspend, logout, permissions denial, failures or offline time.
- Follow the current [L1/L2/L3 strategy](../testing/strategy.md): path-filtered checks, actual isolated integration, and separately authorized real-device/security/recovery acceptance before deployment. Historical unit-only rule is superseded, not a waiver of manual checks.
- Dashboard WSS push is scope-filtered and ephemeral; network reconnect must fetch canonical REST state, not invent events or silently retain stale status.

## Traceability
Every FR maps to a milestone item and a unit/manual acceptance method. Unresolved decisions and risks are tracked in [open decisions](../governance/open-decisions.md). No product code until [docs gate](../governance/documentation-gate.md).
