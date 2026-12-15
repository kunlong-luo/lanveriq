# Device identity and replacement policy

> **2026-12-15 UTC EQ-06 当前实现复核：** V1实际 `devices.id UUID PRIMARY KEY DEFAULT uuidv7()`、`replaces_device_id` nullable FK及禁止自替换CHECK；已有PF01六动作与隔离Rust/双mTLS/PG18、同UUID跨端证据，见[FR19](../product/functional-closure.md)、[ACTIVE PLAN](../planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)。原早期状态保留于[固定前版](https://github.com/kunlong-luo/lanveriq/blob/64c7828021df02833c1ba7392b74c77dfcdc89b2/docs/architecture/device-identity.md)。可选替换关联的授权产品入口、审计及防循环验收未核实；EQ04 A3仅源退休/交付分层，目标独立新CSR及注册权源BLOCKED，不允许迁移或复制旧身份。真实注册/CA/宿主保管/L3未验或未授权。


**Status:** v0.1 identity design with scoped implementation and isolated L2 evidence; actual independent enrollment and optional audited replacement remain unverified. **Canonical field:** PostgreSQL `devices.id UUID PRIMARY KEY DEFAULT uuidv7()`. REST/JSON name: `device_id`. The server **allocates** this value when a one-use token is consumed and a `pending_certificate` enrollment is recorded (proposed D-07 flow); the Agent persists the returned value and its own key, and presents it on every authenticated heartbeat/event batch.

PostgreSQL 18 provides `uuidv7()` natively: https://www.postgresql.org/docs/18/functions-uuid.html . RFC 9562 defines UUIDv7: https://www.rfc-editor.org/rfc/rfc9562.html . UUIDv7 is time-sortable but **not** secret, a hardware fingerprint, a proof of possession or an access token. Never authorize a request just because its path contains a known device ID.

## Mature ID generation — no custom generator
PostgreSQL 18's built-in `uuidv7()` is the authoritative generator for `devices.id`; on the Java side use the standard JDK `java.util.UUID` and **verify the JPA mapping of a database-generated UUID** on a real PG18 database before implementation. Agent-generated event/snapshot IDs use the maintained Rust [`uuid` crate](https://docs.rs/uuid/latest/uuid/) (`v7` or `v4` as appropriate), not a homegrown UUID generator. Browser-only transient IDs can use secure-context Web Crypto `crypto.randomUUID()` (v4) rather than another npm package. UUIDs are statistically unique identifiers, not guarantees against collision or cryptographic credentials: maintain PK/UNIQUE, authenticated scope and immutable event-content checks. See [reuse-first policy](../development/reuse-first-policy.md).

## Identity fields
| Field | Scope and invariants |
|---|---|
| `devices.id` / `device_id` | **Server-generated UUIDv7**, primary key, immutable for one enrolled Agent identity. Kept across service restarts and normal software upgrades |
| `devices.hostname` | Human-readable changing hostname, **not** unique |
| `devices.device_label` | Editable display label, **not** unique |
| `devices.asset_tag` | Optional organization asset identifier, validated and unique **within the chosen organizational scope** only when supplied; not an authentication secret |
| `devices.replaces_device_id` | Nullable FK to historic device ID; an **audited administrator-approved** replacement link, not a merge of event histories |
| `device_credentials.public_key_thumbprint` | Device key binding; client-certificate fingerprint/serial and active/revoked lifecycle also tracked after approved CSR signing. No active credential before verified mTLS proof; active credentials cannot be shared across devices |
| `endpoint_events.device_id` | FK to `devices.id`; together with `device_sequence`, unique event delivery key |
| `recording_sessions.device_id` | FK for authorized sessions; retaining recording/permission scope |
| `heartbeats.device_id` | FK for identity-scoped health history |

## Identity lifecycle
1. Authorized installer verifies TLS server certificate and accepted notice; Agent generates host-protected asymmetric key.
2. Server atomically consumes a one-use enrollment token plus validated CSR, inserts `devices.id = uuidv7()` and records group/policy in `pending_certificate`. No credential is active simply because a token was consumed.
3. The approved operator signs the CSR using the dedicated client CA and registers a fingerprint; Agent stores returned `device_id` in SQLite and protects its private key outside SQLite. First successful verified mTLS request to the **dedicated activation endpoint** activates the device; both active credential and matching device ID are required for uploads.
4. OS reboot, agent service restart, IP/DHCP/MAC change, hostname rename and **ordinary version upgrades** keep the same device identity.
5. Key rotation is authorized and audited under the **same device_id** only when the existing identity can be proved/recovered by the defined process.
6. Loss of local key or local SQLite identity is treated as a **new enrollment**, creating a new UUIDv7. The old identity is revoked/retired. An administrator may link the old identity via `replaces_device_id` after checking the asset; never silently stitch events or reuse prior `device_sequence` numbers.
7. Endpoint cloning, VM snapshots, and copying agent state are not supported shortcuts: if the same credential/identity appears from competing endpoints, **quarantine and require re-enrollment**, rather than overwriting logs.

## Inventory is not identity
IP addresses, MAC addresses, CPU, RAM, disks, OS build, GPU, host model and hostname **are recorded as approved IT inventory properties**, not as device keys. Their collection frequency, multi-NIC schema and privacy rules are in [Hardware/Network Inventory](device-inventory.md). Hardware serial/TPM/OS machine identifiers stay **off by default** unless a separate approved asset reconciliation scope requires them.

## Never use as a primary identity
MAC, IP, BIOS/motherboard serial, disk serial, TPM EK, CPU ID, OS machine-id, Windows SID or hostname: not consistently available/unique, may change, may disclose hardware details. If an enterprise truly needs physical-asset reconciliation, use a **separately approved** asset inventory workflow rather than collecting hardware fingerprints by default.

## Database and API rules
- Only the server assigns `devices.id`; every device API path, authenticated credential and body `device_id` must agree.
- Queries always authorize on **role + device group + data category/time**, and UUID knowledge confers no rights.
- `devices.replaces_device_id` must refer to a different historic device, should prevent replacement cycles, and changes are logged in `admin_access_log`.
- Device asset tags and hostnames are metadata; mask/remove sensitive values from public examples.
- Test collision/re-enrollment, key reuse, clone detection, rollback, device revocation and cross-device access denial.

**Canonical refs:** [Inventory](device-inventory.md) · [Enrollment](enrollment-bootstrap.md) · [Data model](data-model.md) · [Event delivery](event-delivery.md) · [RBAC](../security/authorization-matrix.md).
