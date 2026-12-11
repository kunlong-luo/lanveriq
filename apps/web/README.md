# Lanveriq Web — 唯一 Next.js 管理控制台

**ACTIVE SOURCE · Next.js 16.4.5 / React 19 / TypeScript 7 / Tailwind 4 / Base UI 1.9 · v0.1 NOT RELEASE READY.**

这个目录是**唯一的 Web 管理后台**。`apps/web-next` 与历史 Vite Web 代码已经移除；不要重新建第二个 UI。当前桌面端为独立 GPUI 原生 Rust 应用，不是额外 Web 控制台。详细 [NXT-24 历史迁移](../../docs/development/nextjs-path-rename-nxt24-2026-11-21.md)。

## 当前确切能力

- 普通开发预览和公开 [GitHub Pages](https://kunlong-luo.github.io/lanveriq/) 只能浏览**断开真实服务的静态展示**；不要输入真实账号密码。
- CI 专用临时 Next.js 路由在受控 Linux runner 上已通过 Rust Agent→Caddy/mTLS→Spring/JPA→PostgreSQL18→授权 React DOM，**这不是正式产品登录和可开启的生产业务入口**。[最近真实隔离链路 L2](../../docs/testing/linux-readonly-os-cpu-ram-to-nextjs-l2-2026-11-24.md)。
- 保留 TypeScript 类型、API 契约和受控浏览器安全负测。不开启真实 Agent 采集、生产联网、远控、FIDO 信任或证书签发。

## MVP-13 本机正式路径（限定本机 DONE）

普通 `/login`、`/devices` 和 Pages 仍断开。明确授权的非 root 本机模式 `bash apps/web/tools/run-local-console-probe.sh --accept-local-owner-web` 从提交归档生成这两条正式形态路径，仅监听 127.0.0.1:3100；复用同源认证、授权设备投影和临时 edge proof。隔离构建、错误凭证 404、空 SSR 和详情路径拒绝已通过；[真实隔离 Caddy/Spring/PG18/Chromium #46241576797](https://github.com/kunlong-luo/lanveriq/actions/runs/46241576797) 已通过双组登录、RBAC、失联、登出及匿名拒绝。受影响回归均 PASS；2026-11-29 所有人六项业务及四项安全收尾 PASS，52a49072 九项 CI SUCCESS（含 archive/native HTTPS）；本机跨组 NOT RUN、隔离双组 PASS，不等于独立 L3。未来明确授权的重复验收可使用执行卡中的 `python3 tools/local-owner-web.py run` 统一流程（自动启动、受限 Caddy 临时入口、负测、恢复；IDEA 及真实浏览器仍由所有人确认）；按[本机执行卡](../../docs/operations/mvp13-local-owner-web.md)进行，仅在明确批准的本机测试窗口运行，**不是生产部署方式**。见[任务账本](../../docs/planning/local-mvp-tasks.md)。

## 本机真实联调入口（明确授权）

按[本机执行卡](../../docs/operations/mvp13-local-owner-web.md)保存既有私有连接参数、配置受信 CA；从旧临时入口退出并恢复后，在本目录一次性 `pnpm dev:setup` 启用固定 loopback 开发入口。直接 `pnpm dev`（`dev:local` 为别名；不要求后端先启动）直接运行当前源码的 Next.js dev server，支持热更新，不再构建归档、不在日常启动/退出时改 Caddyfile。后端未监听时仅允许可信 HTTPS 且业务路径 502、未开放路由 404 的离线启动；登录页可用，显示服务暂不可用，未确认 signed-out 会话前不挂载凭据表单或登录按钮；首次不可用仅显示重新检测连接，当前页面发生会话变更尝试或会话锁定仍保留安全登出（展示历史非授权依据）；真实会话/设备数据不可用，后端恢复后主动重新验证。浏览器不能仅凭连接失败确定后端停止、网络或TLS具体原因。已监听的后端仍须通过原匿名拒绝检查；正式验收和独立注册运行时仍要求完整后端证据。Ctrl+C 只停止前端，空闲时还须停止专用后端；固定 Caddy API 路由在后端运行期间仍可访问且受真实认证/RBAC 保护。需关闭入口、切换安全验收或更新代理契约时先 `pnpm dev:off`，正式报告 `pnpm accept:local`。普通 `pnpm dev:preview` 与 build/Pages 永远断开；`pnpm dev:temporary` 保留旧短时验收启动模式。不得修改生产默认或其他 CA/mTLS。

## API 契约检查（仅开发与 CI）

后端真实 Springdoc 契约由 `cd apps/server && ./gradlew test` 生成。在 `apps/web` 下执行 `pnpm install --frozen-lockfile`、`pnpm api:verify`（或分别 `pnpm api:generate`、`pnpm api:typecheck`）。Orval 8.44.0 为开发依赖，[配置](contract-check/orval.config.mjs)只读取同仓真实生成 JSON；输出 `.generated-contract/` 已忽略且不挂载到生产路由。严格 generated-only TypeScript 检查继承唯一 tsconfig.json 的 target/module/strict/noEmit/isolatedModules，明确关闭 skipLibCheck、incremental、业务 alias/Next plugin，仅包含 .generated-contract；再用 tsconfig.contract.json 检查跨应用类型；保留 Fetch/TanStack Query、认证 mutation、两个分页 header marker 和敏感字段拒绝。依赖安装构建脚本仅允许现行审查的 esbuild；单一 Web 锁文件。现有 [契约 CI](../../.github/workflows/server-contract-milestone.yml) 负责 Java 与 Web 跨应用验收，产物仅 CI 归档，不发布。原独立后端 Node 工程已退休，真实业务请求实现不改。

## 开发者本地预览（不是终端安装）

要求 Node.js 24、Corepack/pnpm 12；在本目录运行：

```bash
corepack enable
corepack install
pnpm install --frozen-lockfile
pnpm run verify:routes
pnpm test
pnpm typecheck
pnpm build
pnpm dev:preview
# http://127.0.0.1:3100
```

此开发服务只监听 127.0.0.1；成功打开页面并不意味着 Spring 后端、数据库、实际设备或登录已经连通。不要从旧 Vite/5173 工作目录运行。

## 目录职责和规范

| 目录 | 功能 |
| --- | --- |
| `src/app/` | Next.js App Router 页面/路由和局部布局；业务路由安全放行另需授权 |
| `src/components/` | React 管理台与受控组件展示 |
| `src/lib/` | 客户端投影/安全逻辑、测试和共用约束 |
| `tools/` | 源码/路由/浏览器安全验证与 CI fixtures；不要当生产初始化脚本 |
| `public/`（若存在） | 只读公开静态资源，不包含私钥或生产终端数据 |

请以[当前 UI 规范](../../docs/development/frontend-design-system.md)、[工程规范](../../docs/development/standards.md)、[协议定义](../../docs/architecture/api-contract.md)、[唯一事实入口](../../docs/CURRENT_STATUS.md)、[发布门禁](../../docs/planning/release-gap-register.md)为准。历史 NXT-02～24 的运行记录按日期保留在 `docs/testing/`、`docs/development/`，不是现行部署说明。

**生产 Web 登录/设备管理 OPEN；v0.1 NOT RELEASE READY。**


TypeScript 工程约束：唯一 `tsconfig.json` 包含 `next.config.ts`、所有 `src/**/*.ts`/`tsx`（包括 owner-only 和测试）、Next 生成声明；普通构建不纳入 Orval 生成根，独立契约检查保留。现有 `test_runtime_isolation.mjs` 使用锁定 TypeScript AST 解析器核对实际解析的 root 文件和严格选项，CI 在 typegen/build 后再次核对；实际编译仍由 `pnpm typecheck` 和 Next build 执行。不另建 Vite/Pages TypeScript 配置、不以 exclude 隐藏受保护源码类型错误，不改变运行时隔离。生成物仍不提交。2026-12-10 会话维护候选：现有 route boundary 将 begin/invalidate/owns/current/epoch 检查集中于每次挂载独立的内存 operation scope；取消、离页、离线、监控及管理锁定统一失效，过期子组件不能清除新会话或触发刷新；保持现有 query/data 清理、真实 session 复核、请求顺序、10s 单请求超时、显式登出及无自动恢复。现有测试新增替换、迟到回调和实例隔离断言；dd85d83b 最终10/10 SUCCESS（Next #48446991069 21文件、route boundary 27项；owner HTTPS #48446991088 native/archive 两 jobs SUCCESS），不视为实测性能收益。2026-12-10 配置治理：保留两类独立契约检查，不合并检查范围；现有 runtime isolation 测试解析实际 generated-only 继承与根文件，契约 CI 对主 tsconfig 和 .node-version 变化触发，并核对实际 Node/pnpm 与仓库版本。保留兼容 dev 命令与固定 loopback Caddy/Next 路由，安全参数由现有启动器提供，不新增 .env 或配置文件。

**契约治理补充：** `pnpm api:generate` 先复用 Server Python OpenAPI 校验，再调用唯一 Orval；拒绝外部 `$ref`/`$dynamicRef` 和含匿名/其他认证替代项的受保护操作。契约 CI 删除固定的旧生成 JSON（仅 disposable CI 工作区）、禁用任务输出缓存并重新执行真实 Springdoc 生成，保留严格 generated-only 与跨应用两层实际编译。DTO 必需/可选断言集中在 typecheck.ts，generated-client.ts 复用并额外检查实际 login/logout mutation、directory/session query hook 类型；不调用 hook、不替换运行时请求。生成物只允许忽略及短期归档，不引入生成缓存、独立 Node 工程或真实服务连接。
