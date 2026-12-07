# Endpoint health, data completeness and incident semantics

**Status:** PF-04 limited-development DONE (isolated synthetic joint acceptance; not full source coverage). Do not equate a connected Agent with healthy collectors or uninterrupted recording.

## Implemented latest-report projection (PF-04)
The authorized existing device list/detail query derives `data_gap_status` from the same latest heartbeat row: `unknown` without a receipt; `reported_risk` when integrity degradation, positive reported dropped count or a collection error is present; otherwise `none_reported`. The last value never proves complete coverage. Web shows reported queue and gap risk separately, with the server receipt time; zero queue does not erase a reported risk. No client clock or arbitrary raw error text is used to infer coverage. Agent synthetic outbox rejects quota overflow without advancing its cursor; capped rejection records are a lower bound, not lost-event counts. The dd430017 isolated heartbeat/queue-restart proof passed. Candidate 71cc96df/90553586 extends the already explicitly authorized local Agent/GPUI heartbeat session with a fixed bounded QUEUE_V1 preflight frame: local synthetic event count, payload bytes and none-recorded/risk/saturated marker, never an ACK. Before consent or on an absent observation, status is unknown; the local preflight snapshot is not a server receipt or an all-source coverage claim. Owner binding and the idle-only heartbeat guard remain independent; a nonempty queue is still refused for POST. Final 1a16f8ee [Batch A #47789444195](https://github.com/kunlong-luo/lanveriq/actions/runs/47789444195) SUCCESS confirms same owner-bound SQLite pressure, exact server receipt, native GPUI refusal with no ACK/state change, authorized list/detail and real Chromium risk DOM. No ordinary non-idle sender or actual collector enabled; see [ACTIVE PLAN](../planning/linux-v01-reuse-first-delivery-path-2026-11-24.md).

## Independent states
- **Connectivity:** online, stale, offline, revoked; derived from latest authenticated **server received** heartbeat (not endpoint wall clock).
- **Collection by source:** supported, permission_required, collecting, paused_by_policy, permission_denied, degraded, unsupported.
- **Transport:** healthy, backlog, backoff, rejected, quota_exceeded, database_corrupt.
- **Recording (later):** disabled, awaiting_permission, recording, stopping, finalizing, uploading, paused, failed, unsupported.
- **Coverage:** complete_for_supported_source, partially_observed, gap_detected, unknown. Never label entire day "complete" because heartbeats exist.

## Initial heartbeat SLA (design defaults)
Heartbeat every 30 s. `online` if last receipt <=90 s; `stale` if >90 and <=300 s; `offline` if >300 s, unless device revoked. Server timestamps determine state. Separate last event ingestion timestamp and last successful recording upload timestamp. Clock drift warning: event times more than five minutes ahead/behind server time (pilot threshold only) marked suspect rather than silently adjusted.

## Gap origins
| Cause | Visible status |
|---|---|
| Service stopped/crash | connectivity stale/offline; server observed gap |
| User session unavailable | recording paused/gap while service may stay online |
| Wayland portal permission withdrawn | recording permission_denied; collection continues independently |
| Event source unsupported | unsupported, not zero usage |
| SQLite full or corruption | transport degraded and explicit collection gap as possible |
| OS suspend/restart | coverage unknown or gap with inferred range |
| Credentials revoked | revoked / upload rejected |
| Capped audit collector/permission denied | degraded source with reason |

## Chronology
Every event carries occurred_at (endpoint clock) and received_at (server clock). Display local timezone and source. An operator can see later arrivals, duplicate retries, source uncertainty and device clock offset. Gaps carry detected range, source and reason, including when only inferred by server.

## UI treatment
Use neutral labels and clear uncertainty: "No observations recorded" rather than "No activity"; "Screen recording unavailable" rather than "User idle"; never infer intent/productivity from absence of records. Exports include source, UTC offset, filter and coverage warnings.

## Tests
Use fake clock for heartbeat thresholds, crash/outage/recovery transitions, source state isolation and retention. Manual: lock screen, disconnect network, stop agent, deny portal and full disk; verify displayed status and audit trail.
