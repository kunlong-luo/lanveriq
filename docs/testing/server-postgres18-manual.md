# Manual PostgreSQL 18 and Spring Boot smoke verification

**2026-11-12 CURRENT LINUX-FIRST EVIDENCE — EIGHT-SUITE TESTCONTAINERS GATE PASSED:** [Linux Rust CSR → live Caddy/Tomcat mTLS + PG18, CI #43186315505 — SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/43186315505) at exact main source [`5444eec68db6c2b4b460d15c61a44717bf5d9cf6`](https://github.com/kunlong-luo/lanveriq/commit/5444eec68db6c2b4b460d15c61a44717bf5d9cf6). With Java 25/Gradle and disposable PostgreSQL 18.6 on Ubuntu 24.04, `./gradlew --no-build-cache --rerun-tasks integrationTest` completed SUCCESS; the updated strict JUnit evidence checker accepted **8 exact Testcontainers suites / ≥60 executed tests / zero failures, errors or skips**, including the new `PostgreSqlConsoleSecurityWiringIT` actual component-scan and two-group MockMvc/PG18 isolation negatives. The evidence-gate's own **12 synthetic unit tests** passed before the run. The original [#43184891373](https://github.com/kunlong-luo/lanveriq/actions/runs/43184891373) built/ran the DB tests successfully but correctly failed its outdated seven-suite report allowlist; this was expanded rather than accepting unknown reports. The final combined run also passed the separate live Caddy→Tomcat TLS1.3→PG18 health integration and actual **Linux Rust CSR-backed** disposable client leaf. **Still NOT proven:** one single approved certificate registration→activation→heartbeat/ACK through live ingress; database test fixtures independently create pending credentials. Prior seven-suite 58-test entries below are historical, not the current acceptance threshold.


**2026-11-04 ADDITIONAL NONEMPTY TWO-GROUP SERVLET RBAC INTEGRATION TEST PASSED (not browser UI auth):** In the [manual Console HTTPS / Chromium / Next.js workflow #41801084682](https://github.com/kunlong-luo/lanveriq/actions/runs/41801084682), exact Git SHA `dd5d3bd2a86188829dd877701d3092ae65f8007e`, Gradle executed `./gradlew integrationTest --tests 'com.lanveriq.server.security.PostgreSqlConsoleSecurityWiringIT'` on disposable Testcontainers PostgreSQL 18.6 with `BUILD SUCCESSFUL in 43s`. The real component-scanned Spring Security servlet application now tests **nonempty two-group** synthetic principals/devices against real JPA/PG18: scoped list/detail 200/404, group-specific monitoring totals, multiple-role deduplication, invalid Origin rejection, live grant removal, and disabled-account denial. The same run's separate real Chromium and inert Next.js same-origin checks also passed, but **those browser steps do not mount Next.js login or read actual two-admin device data**. This targeted single-class is additional evidence; it does not replace the prior seven-class ≥58/58 PostgreSQL suite, real-device Agent/OS acceptance, or approval for live data collection. Browser credential-bearing RBAC/cache isolation and human UI review remain open.


**PostgreSQL 18.6 database integration gate: PASSED (2026-11-01).** [PostgreSQL 18.6 manual run #41290838250](https://github.com/kunlong-luo/lanveriq/actions/runs/41290838250) ran the *actual* seven-class Testcontainers `integrationTest` suite on Git SHA `9b78641965a6599a8267649756b974afa9003e9f`. Gradle passed, and the mandatory JUnit evidence checker accepted **58 passing tests, zero failures/errors/skips**, including the five previously failing cases, Flyway V1–V8, database locking, event immutability, inventory rollback, certificate revocation and administrator audit atomicity. Captured PostgreSQL image digest: `sha256:3a4264520e121176619f54ff867d12774bc81e95e7b84db58d63bccdb6144b81`; JUnit archive `srv03-pg18-synthetic-junit` (artifact ID `13076977475`, archive SHA-256 `sha256:0ba4dc9ad78b217a5b764112ba7224179029e76894b547d29c908e051dd57909`, short retention through 2026-11-08). **This is not a Caddy TLS, browser Cookie/CSRF/RBAC, actual Agent REST/ACK, LAN or production approval.**

**Historical notes below are retained as the failure/fix timeline and are superseded for the seven-class Testcontainers acceptance result by the successful run above.** Local Spring startup smoke and interactive bootstrap are separate gates.

**Local developer startup evidence (2026-11-01, 14:45 +08:00):** The operator supplied a genuine Spring Boot startup log on Java 25.0.4 and PostgreSQL **18.6**. Hikari obtained a PostgreSQL connection to `jdbc:postgresql://127.0.0.1:5432/lanveriq`; Flyway validated **eight** migrations, confirmed public schema V8 and no pending changes; Hibernate JPA initialized and Tomcat started on **port 8080**. This closes only the **local startup/Flyway validation** subcheck, not unauthenticated endpoint probing, Caddy/TLS, real administrator browser sessions, or the **seven-class ≥58/58 Testcontainers transaction test**. An earlier isolated run had **53 passing / five failing**; the subsequent reviewed post-fix run #41290838250 passed all 58. The local operator may verify the no-write health/deny HTTP gate with `bash apps/server/tools/verify-local-server.sh 8080` from the repository root, while their IDE process is running. It cannot substitute for the independent full PG18 acceptance.

**Historical first run: FAILED on 2026-11-01 (later superseded by the successful third run #41290838250).** The [first explicitly dispatched PG18 run #41270220767](https://github.com/kunlong-luo/lanveriq/actions/runs/41270220767) on SHA `ff9fefe35e44715be04cccb518c96be1ea1de655` reached Java 25 / Gradle compilation and a live Docker/Testcontainers test task, but **all 58 tests failed during Spring context initialization** with `AopConfigException` / CGLIB `IllegalArgumentException`; the tests did **not** verify database transaction behavior. Spring `@Repository` implementation classes were `final`, preventing required class-based proxies. Source fix `f67518f28ef98e87811cf2d91b3fb817cdd7fb2d` removes `final` from 13 Spring JPA repository beans and adds a unit regression test that attempts CGLIB proxies. This is a **candidate fix, not executed PG18 acceptance evidence**. Re-run the manual workflow on the reviewed latest `main` SHA, examine Gradle JUnit XML and require all seven suites / >=58 passing cases with no failures/skips before closing the gate.
**Second observed manual run (2026-11-01):** [PostgreSQL 18 integration #41272601418](https://github.com/kunlong-luo/lanveriq/actions/runs/41272601418) on SHA `8251059944a1ab409768f49eae07f331a9015522` successfully initialized the Testcontainers PostgreSQL 18.6 Spring contexts and executed **58 tests: 53 passed, 5 failed** (JUnit artifacts retained). This demonstrates the CGLIB repository-class fix was effective but **does not satisfy the full PG18 gate**. The five concrete defects were: one invalid *synthetic expired-CSR fixture* violating the retained Flyway V3 `csr_pending_expiration_after_request` constraint, and four assertions that expected an unwrapped Java `IllegalStateException` even though Spring `@Repository` exception translation correctly presented an `InvalidDataAccessApiUsageException` with the exact original `IllegalStateException` cause. The next commit `2d9d1d96ad51ccce9019cbc9c1fd940adaf696a7` updates only the two integration test source files: keeps expiry greater than requested_at while expired relative to database time, and verifies both the translated Spring exception and its original message while retaining every rollback/no-write assertion. **The third manual PostgreSQL integration run #41290838250 subsequently confirmed the corrected cases.** No tests have been skipped, disabled, relaxed to catch any throwable, or removed.

This is a strictly **manual, synthetic-only local check** for SRV-01/SRV-02/SRV-03 schema checks, including V7 latest heartbeat state and V8 current inventory schema. The automatic GitHub Actions workflow runs unit tests, compiles opt-in database integration-test sources and packages the Boot JAR, but does **not execute** PostgreSQL containers; no privileged employee data is used. A separate manual Testcontainers workflow can execute PostgreSQL 18 integration tests.

Requirements: JDK 25, Docker engine with a daemon you control, two available loopback host ports (default 55432 for the temporary database and 18080 for Spring), curl, openssl, Bash and permission to pull the official PostgreSQL `postgres:18.6` Docker tag. Set `LANVERIQ_SMOKE_DB_PORT` and `LANVERIQ_SMOKE_HTTP_PORT` to override the smoke ports; for an existing `spark-db` with InfluxDB Explorer on 18080 use `LANVERIQ_SMOKE_HTTP_PORT=18082 bash apps/server/tools/verify-postgres18.sh` from the repository root. The smoke script **creates and destroys only its own temporary PostgreSQL container** and never connects to the shared `spark-postgres` or `iot_farm` database. The official current supported 18.x minor is 18.6 as of 2026-10-30; a production image must be independently reviewed and **pinned by digest** before deployment.

**New staged SRV-02-REV suite:** `PostgreSqlDeviceRevocationIT` now additionally exercises the **default-OFF** group-scoped JPA device/credential revoke and allowed audit atomically, disabled/wrong-group denial, idempotency and deliberate PostgreSQL audit-trigger failure rollback. It is part of the **manually dispatched** `integrationTest` source, **not actual executed PostgreSQL evidence**, and does not add an HTTP revocation path. See [manual device revocation gate](server-device-revocation-manual.md).

**Preflight fixture correction (2026-10-31, source-only):** The activation and certificate registration Testcontainers classes previously recreated a fixed `csr_spki_digest` on every test method even though Flyway V3 enforces `UNIQUE (csr_spki_digest)` across all pending device CSRs. Their synthetic `@BeforeEach` data now uses fresh, same-device-consistent 64-hex SPKI digests. Certificate-registration fixtures also use relative validity times. This removes a predictable setup failure on the second method while preserving real PostgreSQL uniqueness enforcement. **The second manual PostgreSQL run has exercised these fixtures and passed all other activation/registration cases; the separate expired-CSR fixture is corrected above and still requires a third run.**

**WEB-01-READ opt-in scope/projection suite (source-only):** `PostgreSqlDeviceDirectoryIT` adds synthetic group-isolation, stale disabled-admin, multi-role non-duplication, keyset pagination and null-safe health evidence. The manual JUnit evidence gate now requires this **sixth** class and at least **47 passing cases**; normal CI only compiles the database tests. No live HTTP directory query is enabled.

**Opt-in REST contract status (2026-10-31):** Source now contains read-only, triple-flag-conditional console device-list/detail controllers and a distinct Spring Security chain plus Boot 4 sliced MVC tests. These do **not** exercise actual HTTPS, Caddy, a persistent browser cookie or PostgreSQL; all corresponding manual gates remain open. API docs/Swagger remain disabled by default. No live data collection or frontend is enabled.

**MON-01-OVERVIEW addition:** `PostgreSqlDeviceDirectoryIT` now contains opt-in tests for real PostgreSQL count isolation, multiple-role de-duplication, online/stale/offline vs pending/revoked/retired, and immediate role-grant deletion effects. The manual JUnit gate demands four passing cases in that class (at least 49 across six classes). These are **new test sources only**, not an observed database execution. Current automatic Java CI compiles this suite without launching Docker.

**SRV-02-REG-ATOMIC source-only hardening:** The certificate registration repository now locks the pending device and *then* obtains a fresh current administrator/group scope snapshot with PostgreSQL `FOR SHARE OF u,s`. Certificate review, credential and allowed audit remain one transaction and registration rejects a suppressed 0-row audit. `PostgreSqlCertificateRegistrationIT` has two new synthetic cases for an observed device-row lock wait plus admin disable, and a deliberately suppressed audit trigger with rollback/retry. The manual evidence checker now demands all **six** Testcontainers classes, five certificate-registration cases and **>=51 passing JUnit cases total**. Actual PostgreSQL 18 execution is still **NOT OBSERVED**.

## AUTH-01 administrator mutation audit atomicity — manual PG acceptance PENDING

The internal `JpaAdminSessionRevocationRepository` now requires exactly one
`admin.sessions.revoke` audit row after incrementing `users.session_version`.
The offline `JpaFirstAdminBootstrapRepository` similarly requires exactly
one group-scoped owner grant and exactly one `administrator.bootstrap`
audit row. A PostgreSQL `BEFORE INSERT` trigger can silently suppress a
row by returning `NULL`; each zero-row outcome must throw within the
calling Spring `@Transactional` boundary so no mutation can commit
unaccounted for. Mockito unit negatives cover the zero-row branches, but
**these are not evidence of actual PostgreSQL rollback**.

The opt-in `PostgreSqlAdminAuditAtomicityIT` now stages this verification
as a **seventh** Testcontainers class. Its source has been added, but no real
PostgreSQL container run is yet observed. The tests must demonstrate:

1. On a disposable empty V1–V8 database, suppress the first administrator
   `user_role_scopes` insert and confirm the bootstrap transaction rolls
   back the newly inserted user and device group, with no allowed audit.
2. Independently suppress the `administrator.bootstrap` audit row; verify
   that the administrator, role scope and group all roll back together.
3. With a synthetic scoped owner and target account, suppress
   `admin.sessions.revoke` in `admin_access_log`; verify that the target's
   `session_version` remains unchanged and no allowed audit is committed.
4. Remove each synthetic trigger and retry on a fresh disposable fixture;
   verify exactly one grant/audit and one monotonic session version increment
   on a successful operation. Also verify wrong-group/disabled issuer denial.
5. Reject a second first-admin bootstrap after a successful initial creation,
   and verify no implicit `internal_operational` grant is inserted.
6. Keep all these as **independent pending gates** until executed against
   real PostgreSQL 18.6 and bound to a tested Git SHA/JUnit evidence.

No real administrator password, organization database, LAN endpoint, or
real employee data may be used for these checks.

**AUTH-01 session-revocation race hardening (source-only):** To prevent an
administrator's revoked grant from authorizing a session reset after a user-row
lock wait, the repository now locks issuer and target users in stable UUID
order, then makes a fresh PostgreSQL READ COMMITTED statement to check both
current group memberships, retaining `FOR SHARE` on the exact grant rows.
A new `PostgreSqlAdminAuditAtomicityIT` negative case observes an actual
`pg_stat_activity` user-lock wait, removes the issuer's owner grant before
release, and requires denial with **no session version increment or audit**.
The manual evidence gate now requires **seven Testcontainers classes and at
least 58 passing cases**. The new concurrency case has not been run against
PostgreSQL; unit tests and integration source compilation alone cannot
validate its lock semantics.

**Source compilation checkpoint (2026-11-01):** [Server unit CI #41268054649](https://github.com/kunlong-luo/lanveriq/actions/runs/41268054649)
completed successfully on commit `234fe37b1306c093ec5324d419d5523e23287dc8`.
It includes Java unit tests, compilation of **all seven** opt-in PostgreSQL
integration suites, the synthetic-XML JUnit evidence checker tests, Boot JAR
packaging, and Orval/TypeScript validation. It starts **no PostgreSQL
container**, so neither the 57-case database gate nor administrator
transaction rollback acceptance has passed. Manual workflow dispatch and
its real JUnit results remain required.

## Manual JUnit evidence gate — mandatory, not a database substitute

The [manually dispatched workflow](../../.github/workflows/server-postgres18-integration.yml) now runs a **fail-closed post-test evidence check** using `apps/server/tools/assert-postgres18-junit.py`. It reads Gradle's generated `build/test-results/integrationTest/TEST-*.xml`, and **fails the manual run** unless all seven Testcontainers suites (event/heartbeat, activation, inventory, certificate registration, revocation, scoped device directory/monitoring, and administrator audit atomicity) report **at least 58 successful tests in total**, with explicit mandatory checks for PostgreSQL 18.6/Flyway V1–V8, two-key event conflict rollback, immutable event trigger, cross-device identity isolation, certificate revocation/race, audited registration/activation, inventory child-table rollback and post-lock admin revocation, suppressed first-admin role/audit inserts and suppressed session-revocation audit, and observed post-lock session-grant denial. Every failed, errored or skipped JUnit case blocks acceptance; absent, corrupted and duplicate reports are rejected. The Git commit, image ID/digests and JUnit artifacts continue to be captured by the existing manual workflow.

**Strict XML provenance check (source-only, 2026-11-01):** The manual
gate now requires each Gradle `TEST-*.xml` filename, JUnit suite name
and testcase `classname` to match the exact package of one of the seven
reviewed Java integration test classes. Unknown reports, mismatched
testcase identities and inconsistent/nonzero aggregate failure, error or
skip metadata fail closed. The standard counts and mandatory methods
remain **seven classes / 58 executed passing cases**. A passing synthetic
XML checker in the normal CI is not proof that Docker or PostgreSQL was run.

The evidence checker itself is unit-tested using **invented XML only** in automatic Java CI; it runs **no Docker container or database** there. To verify an explicitly run local integration suite, use:

```sh
cd apps/server
./gradlew --no-build-cache --rerun-tasks integrationTest
python3 tools/assert-postgres18-junit.py build/test-results/integrationTest
```

The GitHub manual workflow also uses `--no-build-cache --rerun-tasks`
so its JUnit report cannot be satisfied by cached Gradle test outputs;
the Docker-backed suite must execute in that specific Actions run.

**Historical failed runs are superseded for these 58 database tests by successful manual run #41290838250 on 2026-11-01.** A passing XML evidence checker on invented fixtures proves only that the gate logic is functional; actual PostgreSQL test acceptance requires a successful explicitly dispatched manual run on the reviewed SHA.

## Preferred real SQL and transaction verification (separate from the smoke script)

The V8 `PostgreSqlDeviceInventoryIT` suite now additionally injects PostgreSQL trigger failures separately in NIC, address and volume inserts, asserting all current/child rows roll back to the previous committed snapshot before a normal retry, and races higher/lower revisions to prove the higher snapshot wins. These cases are **source-only until the Docker-backed suite actually executes**. The [SRV-03 Testcontainers suite](server-event-ingestion-manual.md), [HB-01 heartbeat suite](server-heartbeat-manual.md), [SRV-02 activation suite](server-cert-activation-manual.md) and [INV-02 latest inventory suite](server-inventory-manual.md) are staged to exercise PostgreSQL 18 with Flyway/JPA, including event dedup, latest heartbeat, certificate activation and monotonic multi-NIC inventory replacement. It is **not** part of the default `test` task. Run `cd apps/server && ./gradlew integrationTest` with JDK 25 and Docker, or manually dispatch **Actions → PostgreSQL 18 integration (manual, synthetic-only)** on `main`. Keep the gate open until an actual successful run is recorded, regardless of successful source compilation.

From the project root, on a local workstation with these tools:

```bash
bash apps/server/tools/verify-postgres18.sh
```

The script:
1. Generates a temporary synthetic PostgreSQL password under a private temporary directory; does not commit the secret.
2. Starts a disposable PostgreSQL 18.6 container reachable **only at host 127.0.0.1:55432**, not the LAN.
3. Builds the real executable Boot JAR via `./gradlew bootJar` and starts Spring via `./gradlew bootRun` with Flyway and `ddl-auto: validate`.
4. Waits for **health UP**, checks successful Flyway versions V1/V2/V3/V4/V5/V6/V7/V8 and DB-generated UUIDv7, verifies **no seeded administrator account, authentication-audit row, endpoint event or raw-network-access grant**, plus both canonical-event uniqueness constraints and immutability trigger, and asserts an anonymous business GET receives HTTP 403.
5. Removes the container, app process and temporary files on exit. Its test SQL rolls back the synthetic device-group insertion.

## Isolated Spring/Tomcat mTLS smoke (manual and not run)

The new [Spring Tomcat upstream-mTLS workflow](../../.github/workflows/spring-upstream-mtls-synthetic.yml) / `bash apps/server/tools/verify-agent-upstream-tls.sh` starts a **separate disposable PG18.6 Docker container**, real Spring Boot JAR, and one-time synthetic server/client trust stores. It probes actual Java TLSv1.3 client-certificate enforcement and confirms a valid upstream proxy identity still cannot access disabled Agent business APIs. This is not a substitute for `./gradlew integrationTest`: it exercises real Flyway/startup and TLS handshake, but does **not run** all JPA concurrency, activation, inventory, or event integration cases. Nor does it run actual Caddy; both manual gates remain independent.

## Combined Caddy-to-real-Tomcat upstream bridge (manual, not run)

The [separately dispatched combined bridge workflow](../../.github/workflows/caddy-spring-postgres18-bridge.yml) adds live Caddy 2.11.7 in front of the **real Spring/Tomcat** TLSv1.3 connector and disposable PostgreSQL 18.6 via `LANVERIQ_SYNTHETIC_CADDY_BRIDGE=1 bash apps/server/tools/verify-agent-upstream-tls.sh`. Unlike the standalone Python backend probe, it checks the real proxy-to-Tomcat handshake with both trust sides, wrong-CA upstream client rejection and wrong backend CA rejection. A successful authorized transport receives HTTP 403 due to intentionally disabled Agent routes. This is **not a functional Agent HTTP test**, nor evidence that the Testcontainers JPA integration suite has run; all these gates remain separately open without an observed manual success.

## Separate manual first-admin bootstrap check (NOT RUN)

The basic smoke script above **deletes its disposable PostgreSQL container at exit**. For the following additional acceptance steps, prepare a **separate isolated, persistent-for-test-only PostgreSQL 18** database with Flyway V1–V8. Do not bootstrap an organization's real database until security and organizational authorization are approved.

1. Verify `SELECT count(*) FROM users` is zero and `SELECT count(*) FROM user_data_grants` is zero. Keep this test DB loopback-only.
2. With the same DB connection variables configured, launch from a genuine **local interactive terminal**, outside an IDE/CI pipe (a Java Console must exist):

   ```sh
   cd apps/server
   ./gradlew bootJar
   java -jar build/libs/lanveriq-server-0.1.0-SNAPSHOT.jar \
     --spring.main.web-application-type=none \
     --lanveriq.bootstrap.enabled=true \
     --lanveriq.bootstrap.login=sec.owner \
     --lanveriq.bootstrap.group=Engineering
   ```

   Type a newly chosen 16–128-character synthetic passphrase **only into the hidden terminal prompts**. Do not use `--password`, a password environment variable or stdin redirection; `System.console()` deliberately refuses non-interactive launch. No HTTP service must listen during the bootstrap process.
3. Check exactly one user, one correctly scoped owner/security-admin role, one `administrator.bootstrap` allowed audit row, and **zero** `internal_operational` grants. The original test DB must retain no plaintext password.
4. Try an identical second interactive bootstrap (with any valid password) against the same test DB; it **must fail without adding any rows**. Concurrent fresh-database attempts must also leave precisely one administrator and one group; verify separately with real PostgreSQL and a controlled two-terminal exercise.
5. Verify the normal server startup without the opt-in flags still has **no public login endpoint**, and unauthenticated business routes remain denied. Restore only the synthetic test DB snapshot; do not export passwords or live credentials.

Additional acceptance for V5 (not yet run): verify `users.session_version` starts at zero, that `admin_auth_log` has no seed rows and does not contain raw usernames, passwords, cookies, CSRF tokens or IP addresses. Rotate a **synthetic** account with the internal `AdminSessionRevocationService` (future verified console entrypoint) and confirm the target's `session_version` increments once and only when both issuer and target share the specified group and the issuer has an active `owner_security_admin` grant. Wrong-group and disabled issuer must not change the version or produce an allowed audit row. Verify audit `admin.sessions.revoke` commits in the same transaction. Test two concurrent revocations, error rollback and account-disable session denial separately in the actual PG18 environment.

SRV-03 real-PostgreSQL acceptance remains open: with synthetic activated devices and distinct reviewed certificate fingerprints, verify actual JSONB insertion, `FOR UPDATE` concurrency, identical retries, two-key conflict rollback, revoked-device denial and complete post-commit ACK. [SRV-03 runbook](server-event-ingestion-manual.md). The smoke script never invokes event ingestion.

The Java 25 unit tests cover first-run validation, SQL operation order, existence denial and secret-array wiping; **they do not prove real database locks, Flyway compatibility, Argon2 resource sizing on the target machine or live session behavior**. Record dated output, PostgreSQL version and image digest if manually exercised.

Retain dated local execution evidence and the tested Docker image digest in the [documentation gate](../governance/documentation-gate.md). A successful run validates startup/migrations/guard rails but **not** JPA token issuance, conditional token consume or pending-device/CSR INSERT under concurrency, JPA administrator authentication, group-scoped grants, client certificate issuance, admin sessions, actual endpoint telemetry or operating-system compatibility. Those need later independent acceptance. If the script fails, capture the redacted error and leave the corresponding gate unchecked; do not disable Flyway, CSRF or security to make the smoke pass.

No real employee information or real certificate secrets belong in test fixtures, CI logs or public GitHub issues.


## PG18 regression gate review — 2026-11-01 (rerun passed)

The earlier failed Docker-backed PostgreSQL 18.6
integration run was
[Actions #41272601418](https://github.com/kunlong-luo/lanveriq/actions/runs/41272601418):
**58 executed, five failures**. They were:

- `PostgreSqlDeviceActivationIT.expiredPendingEnrollmentAndRevokedCertificateRemainDenied`:
  the old fixture put `pending_expires_at` before `requested_at`,
  violating the V3 DB CHECK constraint rather than testing an expired
  but valid pending CSR. The current fixture backdates *both* fields
  and explicitly asserts their SQL ordering and expiry.
- `PostgreSqlAdminAuditAtomicityIT.suppressedBootstrapGrantRollsBackUserAndGroupWithoutAudit`
- `PostgreSqlAdminAuditAtomicityIT.suppressedBootstrapAuditRollsBackUserGroupAndGrant`
- `PostgreSqlAdminAuditAtomicityIT.successfulBootstrapHasOneScopedOwnerAndNoImplicitDataGrant`
- `PostgreSqlAdminAuditAtomicityIT.suppressedSessionAuditRollsBackVersionAndAllowsRetry`:
  Spring's `@Repository` exception translation wraps the original
  `IllegalStateException` in `InvalidDataAccessApiUsageException`;
  current assertions verify **both** the translated wrapper and
  the exact original invariant reason, not just any thrown exception.

The source fixes were committed after the failed manual run and are
unit/compile checked; **the third manual PG18 gate passed as recorded at the top of this file**.
The JUnit evidence checker now individually requires *all five*
previously failed methods. Its synthetic unit test demonstrates each
omission is rejected. This does not attest that any SQL operation has
executed successfully against PostgreSQL.

The successful third real acceptance dispatched
[`server-postgres18-integration.yml`](../../.github/workflows/server-postgres18-integration.yml)
on the reviewed SHA shown above, rather than rerunning the old failed SHA. It confirmed
58 cases without failures/skips, all seven exact JUnit class identities and mandatory cases,
plus the recorded `postgres:18.6` image provenance. Keep HTTPS/browser/session
and Rust Agent gates independent regardless of the outcome.


**2026-12-03 integration suite extension:** `RedisSharedAclIT` adds a disposable Redis 8.2.11 Alpine container to the existing opt-in integration suite, independently of all eleven PG18 classes. JUnit evidence requires the exact ACL/TTL/cross-key/authentication refusal case; no real shared Redis endpoint or credentials. CI captures Redis image provenance. A successful run does not prove production ACL or authentication; ordinary unit tests remain container-free.
