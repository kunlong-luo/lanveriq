# Device inventory test checklist — scoped development evidence

PF-03 (2026-12-06): b1db7497 Server L1, generated contract, Next L1 and Batch A PG18 job146026312197 passed; owner HTTPS #47631935856 failed on the old global unknown-state count. Follow-up candidates: per-field unknown verification, equivalent numeric-IP duplicate rejection before JPA, fixed synthetic complete snapshot revision/child/permission checks in existing Batch A. aca5e5d3 owner HTTPS, Server L1 and Batch A PG18 job146028721635 PASS; Agent #47632699103 Rustfmt FAIL (actual hunk fixed in next candidate). Current internal network candidate adds current role/category scope, metadata-only audit INSERT RETURNING, withheld result on audit suppression and same-session role/grant revocation tests. 596c1079 Agent L1/Server L1/owner HTTPS passed. Batch A #47633502496 failed: invalid dollar quote in suppressed-audit test and mismatched operator scope in browser fixture; full synthetic upload/revision checks logged PASS before failure. Fixed both harness defects and added existing formal owner HTTPS DOM/explicit revoke reread and PG18 actual one-statement budget tests; exact-SHA CI pending. c65389e9 8/8 SUCCESS, Batch A #47637706519 three jobs SUCCESS including PG18 audit suppression/role revocation/one SQL, complete synthetic Rust/SQLite/mTLS/PG18/Chromium same-revision grant/revoke and same-admin restore. Owner HTTPS #47637706447 summary DOM SUCCESS. New existing-route candidate tests explicit header, no-store, denied/cross-group/revoked requests, MAC/IPv4/IPv6 only after explicit action, hide clearing and one metadata-only audit; exact-SHA CI pending. 5e7cd795 Server/generated OpenAPI/Orval/PG18 SUCCESS; Web build failed on missing JSX brace at device-detail-tabs.tsx:128; fixed in next candidate. Added existing real PG18 representative 100/1000/10000 visible-device service baseline (maximum one-device children, repeated quantiles, storage sizes, strict one-statement and audit budget); f0f959be formal native/archive HTTPS #47743209886 both SUCCESS (raw explicit header/no-store/deny/cross-group/exact DOM/hide/revoke/audit). PG18 #47743209992 and Batch A PG18 job146378990184 SUCCESS; both actual JUnit artifacts inspected, 12/12 directory tests each and 810 samples each. See testing strategy for all attempts. Final f0f959be Batch A #47743209889 all three jobs SUCCESS (PG18 146378990184, real chain 146378989861, same-admin restore 146384093438); all 13 workflows SUCCESS. Original logs confirm fixed synthetic full-asset permutation, exact revision/child persistence, duplicate/older/conflict denial, expired/revoked refusal, authorized Chromium summary and same-session revocation, restore content equality. PF-03 limited-development DONE. No HTTP latency or capacity credit from JPA latency. Authorized host inventory, production capacity and physical L3 remain unproven. Existing checklist below remains planned where not explicitly evidenced in the ACTIVE PLAN.

**Unit-only CI in early MVP; manual OS/LAN validation separately.** Synthetic fixtures only.

| ID | Case | Expected result |
|---|---|---|
| INV-01 | Linux and Windows OS inventory | Normalized OS family/version/kernel or build + architecture; unsupported fields null |
| INV-02 | CPU model, physical/logical cores and total RAM | Correct units; no negative values; physical count may be null |
| INV-03 | Device has wired + Wi-Fi + VPN adapters | One `device_id`, many interface/address records; multiple IPv4/IPv6 supported |
| INV-04 | DHCP or MAC randomization changes | Device identity stays the same; inventory changes only |
| INV-05 | Distinct server-observed IP vs Agent-local IP | Both stored with independent source labels; untrusted forwarding ignored |
| INV-06 | Agent off/on and OS upgrade | Existing device ID persists; inventory refreshes |
| INV-07 | Agent credentials + local identity lost | New enrollment and ID, optional audited asset replacement link |
| INV-08 | Duplicate snapshot retry | No duplicate/change-history spam; same payload idempotently accepted |
| INV-09 | Older snapshot after newer accepted | Current snapshot cannot roll back |
| INV-10 | Malformed/oversized snapshot | Whole update rejected; no partial NIC or volume wipe |
| INV-11 | Missing RAM/CPU/volume data | Capability unavailable/unknown, never invented as zero |
| INV-12 | Device group permission boundary | Unauthorized operator cannot retrieve IP/MAC, even by direct ID |
| INV-13 | 30s heartbeat vs 24h inventory refresh | No full hardware upload on each heartbeat |
| INV-14 | 7-day metric and network history cleanup | Configurable deletion/retention and audit without indefinite metadata history |
| INV-15 | Pop!_OS 24.04 KDE/KWin | OS/kernel/CPU/RAM/NIC/disk supported as verified; X11/Wayland unknown until checked |
| INV-16 | Windows 11 x64 | Same common fields, OS build included; synthetic data used |

For manual checks record actual OS build, Agent version, test date, reviewer, supported/unsupported fields and sanitized evidence. No real LAN addresses or hardware serials in public issue logs. See [manual acceptance](manual-acceptance.md) and [cross-platform matrix](test-matrix.md).
