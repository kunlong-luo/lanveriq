# MVP-13 所有人本机 Web 验收执行卡

**仅授权本机开发验收；非生产部署。** 已通过精确功能 [b85a8a92](https://github.com/kunlong-luo/lanveriq/commit/b85a8a9237e60c473697bc8075d35dcd9dd30c34) 的 [真实隔离 HTTPS/PG18/Chromium CI #46241576797](https://github.com/kunlong-luo/lanveriq/actions/runs/46241576797)。本机限定验收已 DONE（2026-11-29 所有人六项业务与四项收尾 PASS，非独立 L3；本机跨组 NOT RUN）；受影响 [Server #46241786231](https://github.com/kunlong-luo/lanveriq/actions/runs/46241786231)、[Linux #46241576744](https://github.com/kunlong-luo/lanveriq/actions/runs/46241576744) 及文档提交 e90ff3fd 四项 CI 已核实 SUCCESS，可进入明确批准的本机测试窗口。既有个人 PG18、已授权测试账号及既有可信 TLS/mTLS 证书必须有效，不签发新证书、不注册设备、不重采/重发、不写库存、不修改权限。所有其他业务和生产开关保持 OFF。

## 日常三入口（仅授权本机，不是部署）

维护者要求日常只启动前端、后端、桌面端；真实联调不再要求逐项填验收问卷。首次以普通用户保存既有连接参数（不保存密码、私钥或 proof，不修改 Caddyfile）：

```bash
python3 apps/web/tools/local-owner-web.py configure \
  --container YOUR_CADDY_CONTAINER \
  --caddyfile /absolute/path/to/the/actual/Caddyfile \
  --allow-online-install
```

如系统信任库缺少既有 Console CA，可在首次配置时添加 `--ca /absolute/path/to/approved-ca.crt`。保存位置为 `$XDG_CONFIG_HOME/lanveriq/web-local/connection.json`（默认 ~/.config，目录 0700/文件 0600，拒绝覆盖）；仅路径、容器名及在线 frozen 依赖许可。未配置时拒绝启动。 已知关闭站点支持空行、注释、Tab、CRLF 等格式差异；实际 bind、TLS 证书路径、TLS 1.3、503 及无额外路由仍严格核对。 已有 Console 的三项固定安全响应头（no-store、nosniff、no-referrer）允许并原样保留；拒绝其他或降级头部，保持 Agent/Enroll 和全局配置不变。configure 只读核对宿主/容器配置一致并 validate，失败指出差异项，不打印配置或写入 profile。无固定个人路径进入仓库。

1. Server 在 `apps/server` 使用 `./gradlew bootRun`（IDEA Terminal 或普通终端）。2026-12-11 维护者取消所有项目 IDEA Run Configuration，不再复用或新建专用 Run Configuration。2026-12-08 维护者要求文件驱动：按 [Server README](../../apps/server/README.md#本机配置文件驱动维护者要求-2026-12-08) 本机在 application.yml 选择 dev,mtls（源码默认 dev）并直接编辑 apps/server/src/main/resources 下现有 dev（本机覆盖）与 mtls（TLS 单一配置）YAML（命令工作目录=apps/server，普通 dev 不激活 mtls；无额外配置文件或启动参数；真实秘密不得写入打包资源/Git）；也保留原已验 test,mtls 方式的兼容性。旧 agent-upstream-mtls-acceptance 禁止使用。仅已批准本机联调窗口三项 Console/directory flags true，其余 OFF；默认运行配置始终 false。迁移现有值，不创建新秘密或信任。
2. 首次按下方迁移节执行 `pnpm dev:setup`；以后 `cd apps/web && pnpm dev`（`dev:local` 别名），从实际工作树原生 Next dev 热更新，Ctrl+C 只停 Next，不重写 Caddy。`pnpm dev:preview` 仍断开真实数据。
3. `cd apps/desktop && cargo +1.100.0 run --locked --offline`，现有 GPUI 窗口；不代表 Agent 自动联网或注册。

退出先 Ctrl+C Web，再停止本次专用 Server（Ctrl+C）与桌面端；普通 dev 配置保持 false。固定 Caddy 路由不随前端停止而关闭，后端仍运行时真实本机 API 仍可能可达，受原 Spring 认证与 RBAC 保护。停止使用、正式验收或代理规则变更时，执行 `pnpm dev:off` 恢复原始关闭配置并删除私有 Caddy proof，核对五条 HTTPS 503。正式验收可使用 `pnpm accept:local`（同一连接参数，仍需所有人报告及恢复 false 的有效运行证据）；本次已由所有人确认 native 开发模式业务及关闭入口/默认后端收尾，结合隔离 L2 结项，无须重复开启入口。仅在明确授权本机范围运行；无生产批准。

### 从旧临时启动器迁移（一次）

在 apps/web 目录：先 Ctrl+C 停旧前端，检查 3100 无监听。如果报告 Existing session，执行 `python3 tools/local-owner-web.py recover`，待原配置恢复成功。没有旧会话则无需 recover；不要删除恢复记录或残留目录。拉取 main 后执行 `pnpm dev:setup`，它仅在关闭 HTTPS 503、宿主/容器配置一致、443 loopback、3100 空闲、持久化 /data 的条件下写一次固定开发入口。仍保留原配置私有备份，状态位于 XDG_STATE_HOME/lanveriq/web-dev，证明只保存在私有本机状态及 Caddy 持久化卷；不要打印。已有连接 profile、CA、浏览器信任复用，不需重新 configure。若依赖未安装，只需一次 `pnpm install --frozen-lockfile`。之后可直接执行 `pnpm dev`，专用后端按需使用 `./gradlew bootRun` 启动，两者不要求固定顺序。后端未监听时仅通过严格 502/404 离线负测启动 Next，后端恢复后主动重新验证；已监听的后端仍须通过完整匿名负测，正式验收规则不变。如果 Docker 容器重建、配置/证明改变，拒绝猜测或自动覆盖；需人工确认恢复/重新启用。HMR 只允许固定 HTTPS Origin、GET WebSocket Upgrade 的 /_next/hmr，不新增通用代理。旧固定开发入口误用 /_next/webpack-hmr；拉取 52a49072 或更新版本后先停止 Next，再 `pnpm dev:off && pnpm dev:setup && pnpm dev` 一次更新代理，不手工改 Caddyfile 或重设 CA。普通构建、Pages 与普通 preview 不启用 dev 专属路由，生产 opt-in 报错。日常热更新源代码允许本机未提交编辑，不作为精确 SHA 验收；专项继续 committed archive。

本机所有人随后提供真实授权设备列表截图，正向登录/列表记 OWNER_REPORTED_PASS；实际启动 SHA、浏览器 HMR、其他负例及完整收尾尚待确认。原临时模式保留为 `pnpm dev:temporary`。

## Console 本机自动 TLS（维护者批准 2026-11-29）

短期测试 Edge CA 及 Console 叶会过期。仅 Console 可改为既有 Caddy 持久化 internal PKI，保持 loopback、TLS1.3、三项安全响应头和默认 503。一次性备份并人工编辑实际外部 Caddyfile 的 Console TLS 块为：

```caddy
tls internal {
    protocols tls1.3
}
```

不修改 Agent/Enroll、Proxy/Backend mTLS 或产品 CA；不自动删除原证书、重置 Docker 卷、关闭验证或信任未知证书。先 `docker exec YOUR_CADDY_CONTAINER caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile`，成功后 `docker kill --signal=USR1 YOUR_CADDY_CONTAINER`。如果已有连接 profile，从 apps/web 执行 `python3 tools/local-owner-web.py trust-local`：仅显式所有人操作，核对容器与 host 配置、closed Console internal TLS、loopback、固定 Caddy 持久化公开根路径、真实 HTTPS 503，保存 fingerprint 命名的公开根和私有连接配置；保留原 profile 备份。不自动导入系统/浏览器信任，不接受网络返回的未验证根。浏览器若不信任，所有人须根据打印的 PUBLIC_CA 路径及 ROOT_SHA256 显式审核、导入既有开发根（只在开发机/专用浏览器）。以后 `pnpm dev:local` 复用固定根；根轮换须重新明确审核。Caddy 必须持久化原 /data，不得每次启动重建 CA。后端 mTLS 的短期证书仍需独立维护，不声称已统一自动续期。现有手工叶模式仍受支持。

## 本机产品 UI 与入口体验

2eb6e8d0 恢复共享 B+C 登录双栏及控制台外壳；未开放模块不可导航。Caddy 只将浏览器 GET 文档导航（非 RSC）的认证 401 改为固定 `/login` 303，原始请求/RSC/API 拒绝不变；后端会话仍是权威，匿名 HTML 不转发到设备页。使用旧版 serve 的维护者应先 Ctrl+C 等待原配置恢复，再 pull 并按上方一次性迁移；不用重设 CA。维护者已报告浏览器信任配置完成，实际安全标识及新版页面仍待确认。

## 推荐：统一交互式验收（本机专用，非部署）

复用已经批准的本机 Server 配置及 `./gradlew bootRun`（下面第 2 节），先关闭固定开发入口（若启用则停止 Next 后执行 `pnpm dev:off`）；启动 Spring；停止之前手工启动的 Next.js（Ctrl+C），不要自动删除残留目录或旧失败备份。普通用户从 main 仓库根运行：

```bash
python3 apps/web/tools/local-owner-web.py run \
  --container YOUR_CADDY_CONTAINER \
  --caddyfile /absolute/path/to/the/actual/Caddyfile \
  --allow-online-install
```

省略最后一项则仅允许离线 frozen lockfile。系统信任库未安装既有 Console CA 时追加 `--ca /absolute/path/to/approved-ca.crt`；不使用 insecure 或自动信任。当前 helper 仅接受已核实的 host-network Caddy 2.11、admin off、精确关闭的 loopback Console 站点、既有 /etc/caddy/tls/lanveriq 证书布局；不适配未知部署。启动、端口、已关闭 HTTPS 基线、私有 proof 正负测、备份、容器 /tmp 私有 snippet、严格路径和方法、validate/SIGUSR1、HTTPS 匿名拒绝及收尾由工具负责。真实登录、列表、刷新、离线清除、登出按第 3 节浏览器操作，在终端逐项输入 p/f/n；真实跨组没有目标填 n。正常退出/Ctrl+C 尝试自动恢复 Caddy 并关闭本次 Next.js；异常杀死时使用相同参数将 run 换成 recover（无需 allow-online-install），再人工停止残留 Next.js。摘要不匹配时拒绝覆盖他人改动；保留私有原始备份。Server 三项恢复 false 并重启仍需所有人完成，工具不读取私有密钥或管理共享后端进程。输出报告中 SPRING_CLEANUP=NOT_RUN 不能替代最终 CLEANUP。

首次 helper 单元 CI [#46245929950](https://github.com/kunlong-luo/lanveriq/actions/runs/46245929950) SUCCESS（功能 3e86a0bf）；实际主机运行/恢复仍待验。上一轮手工启动和无/伪造 proof 404 为所有人报告；手工写入证书挂载目录失败、原因未证实，保留旧备份，不自动删除。优先使用 helper，不再复制长脚本。

## 1. 手工备用：从干净可追溯的 main 启动私有 Next.js

先检查工作树、分支和正在监听的服务；不自动 stash/reset/删除残留目录。使用普通用户在仓库根执行：

```bash
git status --short
git pull --ff-only origin main
git rev-parse HEAD
git merge-base --is-ancestor b85a8a9237e60c473697bc8075d35dcd9dd30c34 HEAD
bash apps/web/tools/run-local-console-probe.sh --accept-local-owner-web
```

启动器只使用提交归档，默认离线 frozen lockfile。遇到 STOP 先调查，依赖缺失时需另行允许在线安装。记录 Acceptance source，不回传 edge.caddy 的内容；它只保存在本次私有运行目录。3100 必须仅 loopback。

## 2. 临时打开唯一规范 HTTPS 测试入口

复用 MVP-07 已验收的本机 Spring 8443 TLS/mTLS、规范域名及 Caddy 受控配置。先确认当前有效配置/备份和恢复方法；只针对本项目临时启用 `LANVERIQ_CONSOLE_AUTH_ENABLED=true`、`LANVERIQ_CONSOLE_ORIGIN=https://console.lanveriq.internal`、`LANVERIQ_DEVICE_DIRECTORY_ENABLED=true`、`LANVERIQ_DEVICE_DIRECTORY_HTTP_ENABLED=true`。同时检查 JVM 参数无 false 覆盖；其他业务开关 OFF。

Caddy 仅在已有 loopback Console 主机上临时配置如下行为，沿用真实的本机证书路径与上游 Host/SNI，不能复制 CI 证书或猜测当前主机配置：

| 路径 | 行为 |
| --- | --- |
| /login | 清除来访 edge proof，再通过本次私有 edge.caddy 注入 proof，反代 127.0.0.1:3100；no-store |
| /devices | 先通过既有可信 Spring mTLS `forward_auth` 到 /api/v1/auth/session；普通请求和 RSC 401 原样拒绝，文档 GET 303 至 /login，不返回设备 HTML；认证成功后才注入本次 proof 并反代，no-store |
| /_next/static/* | 只反代 loopback Next 静态资源，不转发入口 proof |
| /api/v1/auth/csrf、session | 只允许 GET，转发既有可信 Spring |
| /api/v1/auth/login、logout | 只允许 POST，转发既有可信 Spring |
| /api/v1/devices | 只允许 GET，转发既有可信 Spring；后端执行组授权 |
| 其他路径/方法 | 拒绝；不启用详情、监控、注册、远控、采集 |

仅用本次启动器生成的 proof，禁止回传或复用。先 validate，再重载既有 Caddy；不要修改 Git 中部署参考文件，不放开非 loopback，不关闭 TLS 验证，不使用 curl -k。如果现有配置或证书路径无法确认，停止并只回传脱敏错误，不猜路径。

## 3. 真实浏览器验收

若页面长时间停在会话验证，先确认浏览器网络不是 Offline，硬刷新；448ce7f3 新增每次请求 10 秒期限与安全重试。失败不展示凭据或旧设备，点击重新验证后仍须 Spring 确认。若仍停在初始 SSR 状态，查看 Network 中 /api/v1/auth/session 的状态（401 是未登录的正常响应；无请求可能是脚本未加载；502/503 查后端和上游），不要回传响应正文、Cookie 或私有证明。

- 未登录在规范 HTTPS 浏览器访问 /devices：303 至 /login，无设备 HTML；原始/RSC 请求 401；直接访问 127.0.0.1:3100/login 与 /devices（无 proof、伪造 proof）均 404。
- 访问 https://console.lanveriq.internal/login，使用既有授权测试账号，登录自动进入 /devices，不需输入设备 UUID；核对授权设备与既有 MVP-05/07 记录（OS、CPU、内存只读，不分享实际标识或数据）。
- 手动刷新正常；浏览器离线/恢复或后端失联后旧数据清除，不自动恢复，恢复服务后重新验证登出/登录。
- 登出清除列表，session/list 401，再访问 /devices 文档 303 至登录页（原始/RSC 请求 401）。
- 本机无跨组测试目标则记 NOT RUN；隔离 L2 已有独立双组双向 404 PASS，禁止在本机造设备或修改权限。

## 4. 强制收尾（即使任何步骤失败）

先恢复原本关闭的 Caddy Console 配置，validate/reload，撤下临时 proof；恢复三个 Spring 功能开关 false 并重启本项目服务，确认其他门禁仍 OFF。停止 Next.js（Ctrl+C）；确认 3100 无监听、私有运行目录及 proof 清除，既有共享服务保持正常；规范 HTTPS /login、/devices、/api/v1/auth/session、/api/v1/auth/csrf、/api/v1/devices 恢复基线 503。失败立即停止本次验收并排查，不继续打开其他权限。

回传以下脱敏结果，不回传账号密码、Cookie、证书私钥、edge proof、设备 UUID 或原始库存：

```text
MVP13_SOURCE=<git SHA>
ANONYMOUS_EDGE=PASS/FAIL/NOT RUN
DIRECT_3100_NEGATIVE=PASS/FAIL/NOT RUN
LOGIN_DEVICE_LIST=PASS/FAIL/NOT RUN
REFRESH=PASS/FAIL/NOT RUN
OFFLINE_CLEAR=PASS/FAIL/NOT RUN
LOGOUT_DENY=PASS/FAIL/NOT RUN
LOCAL_CROSS_GROUP=PASS/FAIL/NOT RUN
CLEANUP=PASS/FAIL/NOT RUN
```

**生产门禁保持关闭。** 任务状态以[任务账本](../planning/local-mvp-tasks.md)为准。

### 2026-12-11 专用本机上游 PKI 恢复（维护者单独授权，待执行）

所有人报告原 `~/.local/share/lanveriq/pki/` 候选 backend/proxy 叶 2026-11-29 UTC 到期，两专用 CA 2026-12-04 UTC 到期；backend 链校验失败，两 PKCS12 密码检查失败且环境参数缺失。实际 Caddy 挂载/运行材料与候选文件是否相同尚未确认；不得把候选 pin 当作当前已核实信任。维护者单独批准仅 Backend/Proxy 本机开发 CA、叶和 PKCS12 轮换，不改变本卡普通观察的禁止签发规则。此次恢复不是 Agent/Enrollment/生产 CA 或设备身份签发许可。

先读现有私有 Web connection.json 确定容器和 Caddyfile，核对 Docker host network、实际 TLS bind/volume、所有引用、宿主和容器配置一致性，以及容器实际 proxy.crt/backend-ca.crt 与本机公有证书 DER 摘要；不输出私钥、密码、proof、容器完整环境或配置全文。若共享其他应用、独立 enrollment 信任、挂载来源不明或不匹配则停止，保留原件。确认范围后先停本次 Server/Web/GPUI 并按既有 dev:off 收尾；不停止共享 PostgreSQL/Redis/Caddy。受限 XDG state 保存原有确切文件、权限、配置和摘要备份；先在私有 staging 生成专用新 CA/叶（建议 CA 365 天、叶 90 天，届满前30天安排人工续期），保留 SAN/EKU 分离、TLS1.3、client-auth need、原拓扑；新 PKCS12 使用独立随机密码，受限外部秘密来源提供，不进 Git/打包/命令参数。验证链、时间、私钥匹配、证书指纹、信任库仅专用 Proxy CA、Caddy 所需 Backend CA；按实际挂载方式受控替换、validate/reload，检查匿名拒绝/错误CA拒绝/8443/可信HTTPS，恢复失败则关闭开发入口并保留备份（回滚到过期证书不表示可用）。不修改其他信任、Agent 私钥/证书/SQLite、DB 或全局 CA，不重建 Docker 卷，不启用生产/发行/自动恢复。密码及真实私钥不得上传或写入仓库；不新增项目配置文件、IDEA Run Configuration。当前仅授权和过期诊断已知，实际备份、签发、安装、验证均 NOT_RUN。

所有人后续只读证据（2026-12-11）：共享 Caddy host-network、TLS 父目录只读 bind；五处当前专用上游引用均在 Console 站点，实际 backend CA 与历史公有 CA 摘要相同；实际 proxy 叶 2026-12-01 UTC 到期且不同于历史候选。现有 Agent/edge/Console 文件不属此次轮换。先按现有 `dev:off` 完成关闭并确认不再引用专用上游材料；仅备份/替换实际 Caddy 三文件（proxy.crt、proxy.key、backend-ca.crt）及 Server 两 PKCS12。专用新 CA/叶可由本机管理员在私有 root staging 生成（365/90天），CA 与签发密钥仅留在私有恢复状态目录，旧候选 PKI 原件不覆盖；两个随机 PKCS12 密码以独立 0600 本机私有秘密文件保存于既有 Server TLS 目录，通过原环境变量读取，不是新增项目配置。无共享容器重启；现有 dev:setup 恢复固定开发入口并按原守卫验证，任何失败停止，不跳过验证或轮换其他信任。实际备份/生成/安装/联调仍 NOT_RUN。

维护者随后明确取消旧证书备份要求：仅针对本次五个已确认专用目标，可直接覆盖旧过期材料；不复制旧 PKCS12 或旧 Caddy TLS 文件。此前备份要求以此决定为准，仍保留新材料私有 staging、先验证再安装、关闭开发入口、限定写入及禁止共享服务重启的要求。保留既有历史 PKI、Agent/其他信任与数据库不变；无旧材料回滚保证，安装中断时保持入口关闭并从已验证新材料修复，不能宣称轮换已完成。新 CA 私钥与密码继续受限保管。实际本机轮换 NOT_RUN。

所有人实际安装报告（2026-12-11）：首次生成已通过链验证但 sudo PATH 缺少 keytool，未安装；继续复用同一批私有新材料，以普通用户已有 keytool 完成两个 PKCS12（分别单一 PrivateKeyEntry 和 trustedCertEntry）并安装，Caddy validate 返回 Valid configuration，PKI_INSTALL=PASS。两新叶有效期至 2027-03-11 12:25:28 UTC；CA 365 天为生成参数，私有原始材料由 root 保存，不记录私钥/密码/私有位置/指纹。新密码从既有 Server TLS 目录下 server.p12.password/truststore.p12.password 以受限外部环境提供，原五个 mTLS 占位符不变；Server 终端从实际 Caddy 公有 proxy.crt 计算 DER SHA256 并与本次已审核的新指纹比对，拒绝旧候选 pin。保留现有已批准 DB 连接与 Flyway 值。按现有 dev:setup 恢复入口，Server bootRun 与 Web dev 可独立启动，只对获批会话临时提供三个 Console/directory 环境开关，退出即清理，不恢复 IDEA 或增加 YAML。Caddy validate 同时报告 agent.lanveriq.internal 的 unmanaged Edge 证书过期；这不属于本次上游轮换，禁止自动更换 Agent/Edge/其他 CA，单独记录缺口。实际 Caddy reload 后 mTLS 握手、Web 登录与 PF07 本机观察仍 NOT_RUN；不要把配置验证等同于握手验收。

2026-12-11 所有人报告 IDEA dev,mtls 启动（Tomcat 8443、PostgreSQL 18.7、Flyway V35 已存在且无迁移、3.743秒）及在 mtls 文件加入三个 Console/directory 开关后登录成功。维护者要求将该非秘密覆盖集中进现有 application-mtls.yml 的单一 lanveriq 节点（后续明确取消 dev & mtls 条件文档），替代本卡此前临时 dev 条件段/三个环境变量步骤；普通 dev/test 保持关闭，所有显式 mtls 组合共享三项默认，隔离 CI 继续显式覆盖原有授权值。结束后停止专用进程、恢复 dev、关闭入口，保持公共默认 OFF。实际密码/本机 pin 不进入 Git，独立握手负测、设备详情及四项 PF07 观察仍待报告。

2026-12-11 PF07 后续本机报告：普通 GPUI 启动离线，系统/用户级均未发现 Lanveriq unit files，未发现匹配 lanveriq-agent 进程；只读检查 Agent Edge 叶 2026-12-01 03:51:06 UTC、设备叶 2026-12-02 09:34:53 UTC 到期。均过期，保留独立缺口；方案B 四项观察不要求真实 Agent 在线，不开启心跳、不重签/注册、不安装服务。Web 登录及 GPUI 启动为部分观察，不代表四项联合通过；仍需设备列表/详情语义、离线导航/校验与取消清空、安全登出及既有 dev:off 收尾报告，实际功能 SHA 待核对。无需重复证书诊断或本机环境准备。

2026-12-11 维护者明确确认 PF-07 原四项本机观察及安全收尾全部 PASS（4/4，所有人报告，含恢复 dev 及 dev:off）；不重复验收或重新启动。远端功能 SHA 38e8b767，后续 cb338b6c 仅文档；实际本机 checkout SHA 尚未回报，待只读 git rev-parse HEAD 核对。最终同源 Batch A #48791270307 待运行，仍未正式限定结项。不把所有人观察当作独立 L3，不开放 Agent 在线/注册/安装或生产能力。

2026-12-11 PF-07 最终限定结项：维护者回报本机 HEAD 8910b7a73bb9cd336f1436d87182a8907b591bc4，两个后续提交 cb338b6c/8910b7a7 仅文档，已核对功能版本38e8b767 9/9 SUCCESS、Batch A #48791270307 3/3。此前四项本机观察及安全收尾4/4所有人PASS，未独立检查本机未提交修改及实际二进制，不等于独立L3。方案B限定DONE；无需再次启动、诊断、恢复Agent或重复验收。Agent两叶过期及真实在线NOT_RUN保留，生产/发行OFF，下一PF08需独立开发授权。
