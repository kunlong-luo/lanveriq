# Backend OpenAPI → Orval contract smoke (NOT a frontend application)

Only the **real Springdoc-generated** `../build/contracts/openapi.json` is accepted
as input. Run the Java 25 / Gradle `test` task first, then from this
directory use the same locked pnpm 12.23.0 as the canonical Web package and
run `pnpm install --frozen-lockfile` against the committed
`pnpm-lock.yaml`, followed by `pnpm verify`.

This temporary build-only harness uses the mature Orval 8 Fetch + TanStack
Query generator and TypeScript; it does not include React pages, live login,
Caddy TLS, PostgreSQL sessions or production permission. Generated output
is ignored, and the CI artifact is **not deployed**. The existing milestone
workflow also runs on main changes to the contract verification harness;
no acceptance tag or release is required. It checks the four PF-01 routes,
optional pagination header markers (Orval `output.headers: true`) and
required nested enrollment models
against the canonical Next.js dependency graph. The source OpenAPI validator
checks header placement/optionality and rejects URL query parameters.

A valid result means only that Orval can generate and compile a **candidate**
typed client from the backend contract. It is not a UI or API acceptance.
