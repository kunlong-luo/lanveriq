> **NXT-28 compact navigation — 2026-11-21, FOUR SAME-SHA CI SUCCESSES:** The 520px-high desktop sidebar has its own scrolling with native internal bar hidden; the Base UI mobile sheet remains scrollable and focus-trapped, now visually matching the white `#FFFFFF` / ink `#172235` navigation. CSS authority: `apps/web/src/app/console-polish.css`. [functional SHA `e76cd345`](https://github.com/kunlong-luo/lanveriq/commit/e76cd34505dd8e49833ab9c0b61421288c43c353) passed FOUR same-SHA checks: [Next.js L1 #44882686781](https://github.com/kunlong-luo/lanveriq/actions/runs/44882686781), [real Chromium #44882686713](https://github.com/kunlong-luo/lanveriq/actions/runs/44882686713), [disconnected Pages build/deploy #44882686808](https://github.com/kunlong-luo/lanveriq/actions/runs/44882686808), and [RD-2 default-OFF #44882686775](https://github.com/kunlong-luo/lanveriq/actions/runs/44882686775). Chromium screenshot artifact: `nxt18-visual-qa-e76cd34505dd8e49833ab9c0b61421288c43c353` (ID `14698677524`). [NXT-28 contract](frontend-compact-navigation-nxt28-2026-11-21.md). No real business data or production approval.

> **NXT-27 UI primitive (2026-11-21, four exact-SHA CI successes):** `apps/web/src/components/ui/evidence-state.tsx` is the canonical, pure, stateless presentation component for missing evidence in monitoring and device detail. Use `EvidenceNotice` for a distinct *unconnected/restricted/unverified* note, and `EvidenceValue` for a factual unavailable value with contextual accessible label. The authoritative styling lives at the **end** of `console-polish.css`, not in route-specific duplicate blocks. These labels express privacy/data provenance boundaries only; no live auth decision, heartbeat state or device count is inferred. [Implementation and tests](frontend-evidence-state-nxt27-2026-11-21.md).

# Frontend design system — canonical Next.js App Router, live integration pending

**2026-11-21 唯一现行 UI 规范：** `apps/web` 是 Next.js 16.4.5 / React 19 / Tailwind 4 / **Base UI React 1.9.0** + 项目内 shadcn-style 组件（旧 Vite 已删除，`apps/web-next` 目录已改名）。**当前有效的 NXT-20/21 视觉 token 以 `apps/web/src/app/console-polish.css` 为准**：画布 `#F5F7FA`、卡片 `#FFFFFF`、墨色 `#172235`、靛蓝 `#4D5FC9`、浅薄荷 `#CEF4E5`。原 B+C `#F8F8FC` / `#6A5BFF` / 青柠方案与早期 Radix/Vite 提案均为历史，不能作为现行截图/主题验收基准。请参见 [NXT-21 实际视觉规范](../visuals/CONSOLE_CRAFTWORK_DIRECTION.md)、[NXT-24 迁移](nextjs-path-rename-nxt24-2026-11-21.md)。真正受授权的登录/设备查询依旧默认关闭，公开 Pages 仅断开预览。按 [v0.1 批次计划](../planning/linux-v01-reuse-first-delivery-path-2026-11-24.md) 暂缓非必要视觉微调；新增依赖以 [实际 manifest](../../apps/web/package.json) 为准。


**NXT-12 framework cutover (2026-11-07):** Use `apps/web` **Next.js 16.4.5 stable** as the only forward-development UI app. Its Next.js App Router pages, Tailwind 4/shadcn-style components, TanStack Query, build-time Orval types and GitHub Pages static showcase have passed relevant locked-build/source gates. The old Vite UI/proxy have been removed from the current tree (NXT-23), and the Next.js UI moved from `apps/web-next` to `apps/web` (NXT-24). They remain accessible only as historical Git content, not a runnable product endpoint. Do not copy Vite-only development proxy logic into Next.js, or mount a credentialed route to replicate historical demo data. No real session, business data, Agent telemetry or production proxy deployment is authorized by this framework cutover; retain NXT-10/NXT-11 Caddy/Spring security acceptance.



## WEB-UI-01 · 全局 UI 统一（2026-11-29，DONE，限定设计/隔离验收）

独立于 MVP-14 的非编号专项；MVP-13 限定本机 DONE，13/16、71/100 不因视觉源码提交而变化。基线 main `87c83ec02fa50510774e0a3caea30883ea915850`。仅调整现有页面及共享展示组件；不新增真实搜索、筛选、分页、详情、心跳、注册、远控、写操作或任何权限，不改 API、会话/CSRF/RBAC、proof、Caddy、依赖锁、业务投影或默认断开路径。G-01～10 OPEN，生产 OFF。

### 设计原则与现行目标
- 参考 [Linear 2026 refresh](https://linear.app/now/behind-the-latest-design-refresh) 的安静导航、统一对齐与信息密度，[Vercel Geist](https://vercel.com/geist/introduction) 的语义色、文字层级和边框，[Tailscale Machines](https://tailscale.com/docs/features/access-control/device-management/how-to/filter) 的设备目录优先布局。仅参考设计原则，不复制品牌、素材、代码或未授权功能。
- 唯一 Web 继续使用 Next.js/React/Tailwind/Base UI/Lucide，保留既有 Card、Button、Select、Dialog、EvidenceNotice 和授权/断开入口。先复用现有组件，不引入新依赖、外部字体或并行 UI。
- 保留现行画布 #F5F7FA、白色表面、墨色 #172235、边框 #E4E9F0、靛蓝 #4D5FC9；以语义 CSS 变量统一文字、表面、交互、焦点；薄荷只作为非状态装饰，不暗示在线。4/8px 间距网格；8px 控件、12px 面板，常规正文 13–14px、页标题 24–28px；不使用大面积营销渐变、厚重阴影或大号英雄图抢占工作区。
- 登录：共享 LoginFrame，视觉与工作区一致，现有实际/禁用表单、提示、错误和重试保持真实；导航：桌面与 Base UI 移动 sheet 同语义、清楚选中和禁用态；工作区：紧凑页头、分组清晰；设备：保留原表格语义、白名单列和授权数据，横向滚动局限于表格，不增加假行或新的交互权限。
- 普通文本目标 WCAG AA 4.5:1；键盘焦点清晰、禁用态保留原语义，窄屏触控目标优先 44px，320/390/768/1280px 及短窗口检查，保留滚动、Escape、Base UI 焦点管理及 reduced-motion。未知、无数据、断开、拒绝与错误必须区分；失联/登出清空不改变。

### 实施过程（历史阶段记录）

首轮共享 CSS `e66f0804`、修复/专项断言 `052d747c` 已提交 main，052d747c 八项 CI SUCCESS。第二轮 `e9060362` 将登录专属 CSS 全部收敛至 `console-polish.css`，共享 LoginFrame 移除旧装饰插画，设计展示 V3 同步 12px/8px，重点文字采用实际 Chromium 计算对比度并记录于截图 manifest；`fbcf023d` 仅修复旧文案热更新测试。实际 CI、历史 FAIL 和剩余范围见[任务账本](../planning/local-mvp-tasks.md)。该对比度检查是重点文本回归，不是全量 WCAG 审计。该阶段尚未结项；后续状态见本节最终验收记录。

### 通用组件补充规范（第三轮）

- `b788417a`：统一现有操作类与 Base UI Select，控件圆角 8px、最小高度 44px，表格正文 13px、行辅助 12px；输入/选择器边界 `--lv-control-border: #8491a4`，焦点 `--lv-focus`。旧 native-select 样式删除，不更换实际组件。
- 状态前景/背景：在线 #166534/#E8F8F0，延迟 #805710/#FFF2DC，离线 #526174/#EFF2F6，待确认 #36547F/#EEF3FC。使用现有服务端证据投影的文字与类别，颜色绝不决定业务状态；设计示例不代表实时数据。
- 隔离 Chromium 新增授权页状态文字对比度 ≥4.5、控件尺寸/圆角/表格字号及预览设计标签、导航提示对比度采样，保持原有权限/滚动/键盘检查。源契约首次 FAIL 后 `b6f5aea5` 修复正则转义；具体执行结果和限制以账本为准，非全量 WCAG 审计。

### 全路由视觉矩阵（第四轮）

- `938359b2` 移除已退役的概览装饰插画样式，统一规划模块、监控与详情预览的页面标题、说明文字、空状态和安全提示；保留现有静态/真实授权边界。
- 隔离截图复用现有 Chromium 脚本，覆盖现有 11 个路由、320/390/768/1280/1440 五个窗口宽度，预定 55 张，文件名不含路径分隔符；只针对断开式生产构建预览，格式有效的合成 UUID 不代表真实设备，绝不截图真实凭据或资产数据。
- 扩大重点文字计算对比度采样，不等同全量 WCAG 审计或人工视觉批准；截图实际数量、manifest、CI 结果及未验项目以任务账本为准。

### 实证缺陷修复与视觉审阅（第五轮）

- 938359b2 的扩展视觉检查发现详情辅助文字实际 2.94:1，保留 FAIL。33825b89 消除旧全局颜色覆盖，现有三标签页各自检查可见状态与文字对比度 ≥4.5，不改变数据或权限。
- 实际审阅 b6f5aea 的 15 张旧版隔离截图发现 768px 顶部导航文字换行；0dd35de9 将 751–950px 搜索入口紧凑化并保留桌面侧栏，新增单行及不碰撞验证。旧截图审阅不代替最新功能 SHA 审阅。
- 最终 55 张矩阵、最新人工视觉审阅和完整对比度仍待验证，以账本为准。

### 最终功能验收与截图制品完整性（第六轮）

- 33825b89 与 0dd35de9 各七项 CI SUCCESS，功能源码稳定。实际解压 0dd35de9 制品 15310156131，759 次采样全部 ≥4.5:1，最低 5.63:1，详情说明最低 6.32:1，文档横溢 0px；五种宽度十普通路由截图已审阅。
- 制品 55 条记录却只有 51 独立 PNG：详情标签循环覆盖 viewport 名称。b6251e87 仅修复截图工具，强制矩阵及文件名唯一、文件集合完整且非空；待实际复核修复制品并补审详情，不能用旧 CI PASS 宣称完整视觉验收。
- 以上为专项范围的实际采样与视觉审阅，不是全量 WCAG、真实本机或独立 L3 认证。

### 最终验收与维护规则

产品 0dd35de9 七项 CI SUCCESS，验收工具 b6251e87 五项 SUCCESS；[最终 Chromium #46261998219](https://github.com/kunlong-luo/lanveriq/actions/runs/46261998219) 的 [制品 15310123977](https://github.com/kunlong-luo/lanveriq/actions/runs/46261998219/artifacts/15310123977) 已实际解压检查：55 独立 PNG 与 manifest 完全对应、759/759 重点文字对比度采样≥4.5:1（最低5.63:1，详情说明最低6.32:1）、最大横溢0px，五种宽度全部11路由。50张普通路由及五张详情截图已完成视觉审阅；三详情标签状态与平板页头检查 PASS。历史失败保留。

**专项 DONE。** 延续现有 CSS 导入顺序和 console-polish 语义 tokens，新增样式优先复用当前组件；不要求为删除所有旧 CSS 而继续改动已验收界面。全量 WCAG 审计、维护者本机观察和独立 L3 NOT RUN，生产门禁不变。后续按 MVP-14 独立任务推进，不将断开预览视作真实业务。

### 退出条件（已满足批准范围）
1. 设计规范先行、CSS 与共享组件视觉收敛；不得把待实现目标描述为已交付。
2. 精确功能 SHA 的 Next L1（单测/类型/构建/路由）、Chromium 视觉/键盘/窄屏、隔离 owner HTTPS（archive/native；认证、双组拒绝、失联清空、登出、匿名导航）、Pages 断开及 RD-2 安全回归实际 PASS；记录失败、PENDING、NOT RUN 和真实截图证据。
3. 更新 CURRENT_STATUS、任务账本及交接；未经验证不提高评分、不结项、不开始 MVP-14。实际本机或独立 L3 未执行则明确 NOT RUN。

## MVP-14 · 授权设备查询与详情（DONE，限定本机 MVP）

受控本机及隔离验收专用，复用现有表格、Base UI Select/Tabs、Card、EvidenceNotice 和统一 tokens；设备名称采用服务端前缀搜索，组筛选以 UUID 权限交集为准，UUID 升序游标分页，筛选重置游标，不伪造全局排序或总数。详情独立授权 GET 并按既有白名单展示，未知/拒绝/空/加载/错误分离，登出、失联及过期会话清除授权数据；网络字段受限，在线状态待确认。68d46f90/917ffdac 接线同工作区详情（无新增 Next 路由）、当前授权页组选择及服务端双向游标；复用 44px 控件、Card 与 Tabs，932ea58c 约束 owner 工作区 Grid 最小宽度，46e54fa1 真实键盘滚动等待；原窄屏返回断言失败，46e54fa1 archive/native L2 #46265748134 真实 UI/窄屏/键盘重验 PASS；93c1bdee 补原生安全预检且七项 CI SUCCESS，最终隔离 L2 #46266064589 双模式 PASS，本机待验；普通预览不接线，不放宽生产权限。实际执行证据见[任务账本](../planning/local-mvp-tasks.md)。

## Historical checkpoints (2026-10 to early 2026-11; not active instructions)

The following first-slice logs reflect source and CI **as of their original dates**. Directory names were reused during NXT-24; where an old paragraph mentions the Vite `apps/web`, it means the **deleted** Vite program, not today's Next.js package. Do not run earlier Vite build/proxy instructions or use stale old CSS colors.

**WEB-01 local health-only slice (2026-11-01):** The Vite React preview now uses an exact-path localhost development proxy for anonymous Spring Boot `GET /actuator/health`, with a non-polling TanStack Query and manual refresh. It never proxies `/api` or activates login/device endpoints. The source repo contains the shadcn/ui `components.json`, local Card composition and Tailwind 4 semantic tokens; this is an incremental style foundation, not a Next.js migration. It must display unavailable if Spring is down and must not present the synthetic metrics as live. The production static build has no Vite proxy. Real browser auth/business queries remain blocked by pending PG18/TLS/session acceptance.

**Status (2026-11-01):** A synthetic-only React/Vite preview has been implemented at `apps/web` and built in [Web CI #41274343864](https://github.com/kunlong-luo/lanveriq/actions/runs/41274343864), with working demo routes, search/filter and Radix Tabs. The frontend is **not connected to real Spring Boot APIs, Orval hooks, session, WSS or real device data**; production approval remains open. Product visuals are in [visual gallery](../visuals/README.md) and standardized by [STYLE_GUIDE](../visuals/STYLE_GUIDE.md). Visual drawings do not replace real components.

**V0.1 backend contract milestone:** The Spring Boot device-read controller now has a synthetic-only Springdoc OpenAPI generation and strict CI validation path. [Java CI #41190792718](https://github.com/kunlong-luo/lanveriq/actions/runs/41190792718) has **actually passed** Springdoc generation, JSON drift validation and contract artifact upload; that versioned `openapi.json` is suitable for a future Orval trial without opening the backend's docs endpoint. This is still not a completed React project or a production-accepted API; real PostgreSQL, HTTPS and cookie/session acceptance are separate.

**MON-01-OVERVIEW backend slice:** the planned monitoring-count endpoint now has a default-OFF controller, separate security chain, Postgres aggregate and a generated-OpenAPI contract test. A passing CI artifact is prerequisite for Orval use. No React code or real device data is present; this does not clear the manual database/TLS release gates.

**Source-generated frontend-client readiness check (2026-10-31):** A standalone `apps/server/contract-client-check` directory has exact versions and a checked-in pnpm lockfile for Orval 8 Fetch/TanStack Query, React 19 and TypeScript 7. The full frozen-install Java 25 pipeline [#41199936869](https://github.com/kunlong-luo/lanveriq/actions/runs/41199936869) has now passed: the source-generated three-route OpenAPI document produced real Orval Fetch/TanStack Query hooks and `tsc --noEmit` accepted them. Both the OpenAPI and the candidate client were uploaded as non-deployed workflow artifacts. This is **only a build verification harness** and does not create `apps/web`, React pages or live API access. When implementation starts, adopt the generated output instead of maintaining hand-written response types.

**Session bootstrap API readiness (source stage):** To avoid the React client guessing whether a stored Cookie still authenticates, the backend adds an opt-in `GET /api/v1/auth/session` with a minimal `login` response (no bearer tokens or permissions). The Springdoc-to-Orval gate is extended to include it. MockMvc tests simulate the Spring Security login/CSRF/cookie lifecycle, but actual browser, TLS and DB validation remains pending. [Java 25 CI #41261183351](https://github.com/kunlong-luo/lanveriq/actions/runs/41261183351) **passed** the full CSRF/login/session/authorization/logout MockMvc scenario, generated the four-route OpenAPI and typechecked the new Orval hooks. This remains a backend-only milestone; no frontend application has been created.

**Backend auth client contract preparation:** Real Spring Security form login and logout are now described through a conditional Springdoc customizer, and the real CSRF Controller exposes a typed response, allowing Orval to generate authenticated API mutations rather than writing bespoke login API calls in React. Neither production auth nor the frontend is enabled. [CI #41262871704](https://github.com/kunlong-luo/lanveriq/actions/runs/41262871704) passed the complete backend Springdoc/Orval/TypeScript gate for five GET operations plus login/logout POST mutations. Actual real browser/Caddy/TLS/PostgreSQL gates remain open.

**NXT-27 verified evidence:** [real Chromium and 15 screenshots #44880424398](https://github.com/kunlong-luo/lanveriq/actions/runs/44880424398), plus [Next.js L1 #44880424373](https://github.com/kunlong-luo/lanveriq/actions/runs/44880424373), [Pages #44880424353](https://github.com/kunlong-luo/lanveriq/actions/runs/44880424353) and [RD-2 OFF #44880424374](https://github.com/kunlong-luo/lanveriq/actions/runs/44880424374) on one functional SHA `ff66556d`. No production authorization.

## NXT-26 — active device-directory control standard

The canonical `apps/web` directory now uses **Base UI React 1.9 `Select`** for *both* group filtering and current-authorized-page sorting. Reuse `src/components/ui/console-select.tsx` and the final `console-polish.css` popup/trigger tokens; do not reintroduce the old `NativeSelect` or a homemade focus/menu implementation. Base UI owns keyboard, ARIA and popup positioning. The state stays entirely local to the **caller-provided authorized page**, and both controls are **disabled** in unconnected/signed-out/forbidden states. Use the existing React input for text search. The only enabled rows exist in an explicitly gated disposable GitHub Chromium fixture, never on Pages or the default local preview. See [NXT-26 acceptance](frontend-base-ui-select-nxt26.md).

## Stack — current manifests versus future options
- **Independent pnpm 12 package/lockfile in `apps/web`** (and a separate `apps/server/contract-client-check`); this repository does **not** use a root pnpm workspace to build all languages. Cargo owns Rust; **Gradle** owns Java. pnpm is a package manager, not an application framework.
- **Canonical today:** Next.js 16.4.5 App Router + React 19 + TypeScript, with Node.js 24 for local/private serving and a separate GitHub Pages static-only export. Vite/React Router are legacy migration material. Do not enable SSR authenticated-data fetching or production authorization by framework selection alone. [ADR-0008](../architecture/adrs/0008-nextjs-app-router-console.md).
- **Installed:** Tailwind CSS 4 + Base UI React 1.9.0 + source-owned shadcn-style components, not the historical Radix dependency. A shared UI package is not yet present or needed.
- **Lucide React** as primary stroke-based UI icon library; use explicitly approved/logos where necessary. Avoid installing multiple overlapping icon packs.
- **Installed behavior:** small native CSS transitions with `prefers-reduced-motion` support; **Motion is not installed** and is optional only after measured need.
- **Springdoc OpenAPI → Orval → generated TypeScript REST clients and TanStack Query hooks** rather than manually repeating request DTOs and API functions. Generation is done from an approved local OpenAPI artifact, not from an anonymously exposed production API endpoint. See [Orval](https://orval.dev/).
- **Installed but unconnected:** TanStack Query 5 has an isolated provider/state boundary; authenticated REST hooks and WSS invalidation are **not live**. **TanStack Table and Zustand are not installed**; current directory uses project-owned display components and only authorized in-memory rows.
- **Future candidates only (not installed):** Sonner, React Hook Form/Zod, Recharts, TanStack Table/Virtual, i18next and Motion. Add a dependency only with an approved feature, licensing review and corresponding tests.
- Keep strict API authorization on Spring Boot, not in React component visibility. A UI badge never proves monitoring or employee inactivity.

## UX token baseline — checked-in current CSS
- Canvas `#F5F7FA`, surfaces `#FFFFFF`, foreground/ink `#172235`, border `#E4E9F0`, indigo accent `#4D5FC9`, decorative mint `#CEF4E5`; authoritative location is `src/app/console-polish.css` imported **after** `lanveriq-bc.css` in `src/app/layout.tsx`.
- Unavailable/unknown is displayed as `—` or an explicit unconnected explanation, **never fake zeros or green online status**. Status is always communicated with words and icons, not color alone.
- Early blue/orange/lime and SVG palette proposals are **historical reference**, not the current UI CSS contract.

## Motion and performance
- Default button/hover transitions in CSS, typically 120–200 ms.
- Dialog/sheet transitions use small transforms and opacity, typically 160–240 ms; no flashy idle monitoring animation.
- WSS-driven notifications debounce/coalesce, and never animate each audit row. A disconnected WSS shows a visible degraded/connecting label and REST re-sync.
- Avoid unnecessary layout shifts; prefer skeletons and stable table heights. Virtualize large datasets only after profiling.

## Phase-controlled dependencies
| Phase | Actual need | Install when implementing |
|---|---|---|
| v0.1 (current) | Next.js App Router, pnpm 12, React19, Tailwind4, Base UI, Lucide; **Orval client only in offline build contract**; disabled login and disconnected directory | no new runtime deps or real API without security gates |
| v0.2 | Timeline charts, large table, internationalization | Recharts, Virtual/i18next as warranted |
| v0.3 | Tauri 2 desktop companion and authorized recording UX | optional shared UI package, no Electron |
| v1.0 | more sophisticated validation/testing | review/test expansion after MVP |

## Dependency governance
Use [ADR-0007](../architecture/adrs/0007-mature-ecosystem-first.md) for ecosystem admission; do not hand-edit generated API client files. **The existing Next.js package and lockfile are already checked in**; use frozen install and verified exact-SHA CI. Do not add undocumented packages or publish generated clients with credentials. Prefer official package documentation and licensing audit before commercialization. Keep examples synthetic and avoid copying Pagevela's unrelated editor/PWA modules.


**Historical Vite WEB-01 staged browser session transport:** the removed `apps/web/src/auth/sessionTransport.ts` (available in Git history only) used built-in fetch/URLSearchParams with HTTPS-only canonical origin, same-origin cookies, no-store, redirect rejection, CSRF refresh after session fixation, and fail-closed 401/403/429/503 handling. It is **not imported by the running UI** and the `/login` form remains disabled. Tests inject only in-memory HTTP stubs; real Origin/Cookie/Caddy/PG18 acceptance is still mandatory.

**Historical Vite WEB-01 lockfile (2026-11-01):** the original Vite-specific `apps/web/pnpm-lock.yaml` was generated by the first bootstrap and verified against Vite; it is **not** the current Next.js lockfile. The **current** `apps/web/pnpm-lock.yaml` belongs to Next.js and is independently locked/tested. The standard Web workflow must use `pnpm install --frozen-lockfile` and must keep GitHub Actions `contents: read`. The bootstrap workflow, which briefly required elevated write permission to pin the lockfile, must be removed. This does not close the browser login, Caddy/TLS, WSS, or genuine PostgreSQL integration gates.

**WEB-01-AUTH-PREVIEW + Orval compilation bridge (2026-11-01):** `/login` displays a standalone administrator sign-in screen, but both fields and submit button are disabled, with no credential state or network call. In backend Java CI, the actual Springdoc-generated OpenAPI is passed to Orval 8; the generated TypeScript is copied (uncommitted) into `apps/web/.generated-contract/`, then compiled with `apps/web/tsconfig.contract.json` against the actual locked Web versions of TypeScript and TanStack Query. `apps/web/contract-check/typecheck.ts` imports typed CSRF/login/logout/session and scoped health operations. This establishes **type compatibility only**, not an enabled browser authentication sequence. No real Caddy TLS, browser Origin/CSRF/cookie, RBAC, PostgreSQL or WSS acceptance is implied.

**Historical NXT-01 isolated Next.js candidate (2026-11-01):** The candidate, then at `apps/web-next` and now renamed into `apps/web`, provided a disabled-login/zero-real-data Next.js 16.4.3 App Router UI with its pnpm-generated and checked-in frozen lockfile. [CI #41287394823](https://github.com/kunlong-luo/lanveriq/actions/runs/41287394823) passed Node 24 install, unit tests, route guards, TypeScript, production build and actual preview HTTP smoke. A temporary write-capable lockfile bootstrap has been removed. At that historical checkpoint Vite still served the default preview. NXT-23/NXT-24 **later completed the UI-directory cutover**; authenticated Orval integration, real PG18/Caddy/browser production approval and physical Agent acceptance remain OPEN.

**NXT-02 Next.js UI port, automated portion complete (2026-11-01):**
The isolated `apps/web` now contains overview/monitoring fleet
panels with all metrics shown as **—** (unconnected, not zeros),
read-only device list with locally filtered *supplied* authorized rows,
detail tabs, registration flow, settings and disabled administrator
login. Actual CI verified routes, static/interactive component
contracts and production HTTP smoke at
[#41288117979](https://github.com/kunlong-luo/lanveriq/actions/runs/41288117979).
No fixture devices are imported into runtime. Responsive styling is
committed but manual cross-browser/keyboard/a11y checks are still
required before NXT-02 visual parity closure; no real Spring session
or Orval transport has been wired.

**NXT-03A Next.js type-safe, default-off read adapter (2026-11-01):**
The Next.js candidate includes a display-only validator, strict
HTTPS canonical browser-origin test double and no-store GET transport;
all unmounted from the actual pages. [Java CI
#41288584413](https://github.com/kunlong-luo/lanveriq/actions/runs/41288584413)
passed Springdoc/Orval code generation and a Next.js
`tsconfig.contract.json` check against **actual generated models**.
[Web Next CI #41288628345](https://github.com/kunlong-luo/lanveriq/actions/runs/41288628345)
passed normal non-network UI tests/build. Next.js Orval hooks are not
yet runtime dependencies and no authorized browser request has been
made. This distinction must be preserved in docs and UI until Caddy,
PostgreSQL, cookie/CSRF and RBAC are manually accepted.

**NXT-03B Query foundation and generated client compile (2026-11-01):**
The separate Next.js app now pins `@tanstack/react-query@5.105.0`
with a pnpm-produced lockfile. Its QueryClientProvider carries
conservative no-refetch, no-retry settings and a session-state clearing
utility exercised by fake-fetch permission/outage tests.
[Java CI #41289190664](https://github.com/kunlong-luo/lanveriq/actions/runs/41289190664)
passed compilation of complete Orval Fetch/Query hooks against the
**actual Next.js package**, and [Next.js CI #41289252650](https://github.com/kunlong-luo/lanveriq/actions/runs/41289252650)
passed UI tests and the production smoke. No runtime page imports
the generated client and no real business API has been enabled.
PostgreSQL 18, Caddy HTTPS and session/RBAC manual tests remain open.

2026-11-30 维护者接受分层证据，MVP-14 限定本机 DONE：93c1bdee 七项 CI SUCCESS，[双模式 HTTPS L2 #46266064589](https://github.com/kunlong-luo/lanveriq/actions/runs/46266064589) PASS；所有人真实详情、搜索/筛选、窄屏、键盘及安全收尾 PASS。本机多页/跨组与独立 L3 NOT RUN；疑似浏览器扩展注入 hydration 警告未做禁用扩展复验，不掩盖真实警告。14/16，71/100，生产门禁保持 OFF。后续任务不在本轮范围。


## PF-07 本机统一操作与错误语义（e2f37a45 11/11 SUCCESS）

现有授权工作区共用会话诊断文案：401/未登录、403/拒绝、429/限流、不可用/超时、锁定分离。刷新保持已知失败类别；身份变化仍锁定，不恢复旧数据。受控路由在检查/处理中提供取消等待，先使 operation epoch 失效、abort 请求、清空数据与临时输入，进入锁定，须通过现有明确安全登出流程；取消浏览器等待不是撤销服务端事务，不自动重试。首次登录提示沿用 IDEA/Web 入口；已授权设备清单末尾引导现有详情、已启用监控/管理区与 GPUI 手动诊断，不新增路由、不自动发起请求、不扩大管理/注册权限。公开预览不接线。L1 21 测试文件 PASS，owner HTTPS #48053927012 native/archive 实际取消负测 PASS；具体证据见 ACTIVE PLAN。

## EQ-05 授权设备筛选与结果焦点

在现有授权页区分未提交筛选草稿与服务端已执行查询。名称前缀归一化后与已应用条件比较，设备组及每页条数同时校验；草稿未应用或无效时明确提示，禁用前后翻页及对应回调，恢复有效已应用条件后才允许使用当前游标。应用或重置从第一页重新执行原授权链，不将旧行显示为新查询结果，不新增客户端权限缓存或全局总数。输入提示和对应错误使用稳定的无障碍描述关联，错误与等待/未应用状态分别表达。结果焦点由当前 operation scope 持有，取消、锁定或替代请求先使其失效再 abort；只消费当前请求的一次焦点，不恢复旧授权数据。复用现有 Base UI、44px 控件、窄屏和键盘约束，不扩展公开预览或真实授权。验收证据及未验范围见 [ACTIVE PLAN](../planning/linux-v01-reuse-first-delivery-path-2026-11-24.md)。
