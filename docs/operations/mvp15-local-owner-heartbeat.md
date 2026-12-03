# MVP-15 方案 A · 本机心跳验收操作卡

**2026-11-30 DONE（限定本机方案 A）：隔离 L1/L2/续期联合验收 PASS；本机续期、首次 7 ACK、状态转换和四项收尾 OWNER_REPORTED_PASS。** [Rust L1](https://github.com/kunlong-luo/lanveriq/actions/runs/46376012805)、[完整隔离 L2](https://github.com/kunlong-luo/lanveriq/actions/runs/46377086413)、[helper 单测与 Caddy adapt](https://github.com/kunlong-luo/lanveriq/actions/runs/46377423652) SUCCESS。helper 已由所有人实际运行；第二次 ACK 数和本机 HEAD 未提供，独立 L3 NOT RUN。以下仅为历史操作参考，不授权重开入口。 仅限维护者批准的既有单台测试设备和个人 loopback 开发环境；不批准生产、注册、CA、采集、远控、自动恢复或正式 reviewer 信任。见[账本](../planning/local-mvp-tasks.md)。

## 历史本机准备与统一入口

所有人已确认既有设备级 DB 存在、原 Edge CA 重新批准并保存 CA_PIN=PASS；PG18 原唯一匹配客户端叶曾过期，未撤销；所有人已报告续期数据库提交及最终 LOCAL_RENEWAL=PASS。**已结项，不重复续期、预检或心跳验收。** 不要求重复人工查询或输入路径。

自动身份预检 [#46383120516](https://github.com/kunlong-luo/lanveriq/actions/runs/46383120516) 20 单测、真实 Caddy adapt 和隔离 PG18 只读查询 PASS；本机自动身份发现亦由所有人报告 PASS。新 helper 复用 XDG 持久化位置（不创建凭据或数据库）：

- agent 的已批准 edge-ca.sha256、原 pki/edge-ca.crt；必须匹配，不从当前 CA 自批。
- 已知 config/agent/device-identity.pem 与 data/pki/agent-identity.pem；只读取公有叶/SAN，设备目录必须存在且私有。通过既有本机 spark-postgres 只读查询注册指纹、active/撤销、有效期及 epoch，唯一匹配才继续；无匹配、多匹配、过期均 STOP。
- 复用既有 server/secrets/LANVERIQ_DB_PASSWORD（若存在且 owner-private），否则一次隐藏输入本机密码；不保存新密码、不打印路径或指纹。固定本机 Docker Unix context；未知环境拒绝，不猜测替代。
- 仅需以下统一命令；doctor 不改 DB/服务，configure 保存一次私有 profile，run 缺 profile 自动准备，已有 profile 不覆盖。现有数据库须停止所有 writer、空队列、正确绑定、无正式/旧 heartbeat 历史；真实 Rust/服务端仍独立拒绝不符合条件的发送。自动预检不是信任授权。

```bash
python3 apps/web/scripts/local-owner-heartbeat.py doctor
```

凭据续期及最终隔离 CI 已通过（本机为所有人报告）；无需再运行 doctor。普通 IDEA 配置不变；之后使用既有 [MVP-14 Web](mvp14-local-owner-web.md) 专用 IDEA Local Web、pnpm dev 环境，复用已获准的 [外部 mTLS 验收配置](../../apps/server/config/acceptance/upstream-mtls.yml)（2026-12-03 起：Active profiles=`test`，Working directory=`apps/server`，专用 Program arguments=`--spring.config.additional-location=file:./config/acceptance/upstream-mtls.yml`；TLS1.3、client-auth=need、原已批准 LANVERIQ_CADDY_UPSTREAM_CLIENT_DER_SHA256、canonical host 保持不变；旧专项 Profile 禁止使用），仅在专用 IDEA 临时启用 LANVERIQ_AGENT_INGRESS_ASSERTIONS_ENABLED、LANVERIQ_AGENT_CREDENTIAL_EPOCH_HTTP_ENABLED、LANVERIQ_AGENT_HEARTBEAT_HTTP_ENABLED；原普通配置保持 false。核对有效 JVM 参数、loopback、其他业务 OFF。工具不控制共享 IDEA 进程或更改默认 application.yml。

## 一次性本机续期（已 OWNER_REPORTED_PASS；以下保留历史操作，不再执行）

新增 `renewal-plan` 只读检查候选：既有唯一过期身份、固定 local-test-devices、无 pending/heartbeat history；维护者只确认原 SQLite writer 已停，工具检查原库设备绑定、空队列、正式/legacy/开发 heartbeat rows 与 sticky markers，前后快照一致。任何阻塞禁止自动重建、清除或换 epoch。PG18 续期核心 [#46384410280](https://github.com/kunlong-luo/lanveriq/actions/runs/46384410280) 与只读计划 [#46384495257](https://github.com/kunlong-luo/lanveriq/actions/runs/46384495257) SUCCESS；新增 local-owner-renewal.py 的 renew/recover 仅候选：原 CA/同钥/48h、独立授权、真实管理员离线审核、数据库精确 audit 后原子安装，私有 journal 保留冲突，禁止并行 heartbeat。临时 OpenSSL 与安装恢复 [#46385980829](https://github.com/kunlong-luo/lanveriq/actions/runs/46385980829)、普通权限 PG18 恢复证明 [#46386392561](https://github.com/kunlong-luo/lanveriq/actions/runs/46386392561) SUCCESS，互斥版本 #46386604158 SUCCESS；5e897509 严格绑定新叶指纹；联合验收 d98e4495 首轮因合成 EC key 编码失败，340186a4 修复 PKCS#8 后 [联合 PG18 #46388202316](https://github.com/kunlong-luo/lanveriq/actions/runs/46388202316) SUCCESS；真实 OpenSSL、真实 Argon2 认证、私有 manifest、精确新叶绑定、PG18 提交/审计及文件安装串联通过；仅替换测试库只读查询运输层，未运行真实 owner CLI。最终 [Linux #46388202328 attempt 2](https://github.com/kunlong-luo/lanveriq/actions/runs/46388202328/attempts/2) 三 jobs SUCCESS；首轮跨 runner 来源组合校验 FAIL 保留，根因未证实，复验未改校验。维护者要求不再新增独立检查脚本，直接进入一次性本机续期；真实签发仍须原 CA 独立批准和真实管理员确认。不使用 SQL 延期、跳过 TLS 或重新注册设备来解决过期。

先停止专用 IDEA、Next.js 与全部 Agent SQLite writer，保持原 Agent Caddy 入口关闭；使用普通所有人交互终端，不使用 sudo。在仓库根确认未审查的改动不会被覆盖，快进同步 main，执行现有入口（无需另跑 doctor 或 renewal-plan）：

```bash
git pull --ff-only origin main
python3 -B apps/web/scripts/local-owner-renewal.py renew
```

仅确认原独立批准的 client CA、一次 48 小时测试叶和所有 writer 已停止时，输入 `RENEW LOCAL TEST`；按工具提示进行本机密码和真实管理员认证、确认。原 CA/key 或本机状态不满足则 STOP，不替换或生成新 CA。只回报 `LOCAL_RENEWAL=PASS; no Agent ingress opened` 或脱敏 STOP；若存在 pending journal，不重复 renew、不删除，按现有 recover 语义处理。成功后才启动专用 IDEA/Web 和下述心跳入口。2026-11-30 所有人终端报告 LOCAL_RENEWAL_DATABASE_COMMITTED、正常关闭 JPA/Hikari 和 LOCAL_RENEWAL=PASS; no Agent ingress opened。后续本机心跳及收尾已 OWNER_REPORTED_PASS；未独立见证本机或核实 HEAD。

## 历史验收流程（已执行，不再重开入口）

在根目录执行：

```bash
python3 -B apps/web/scripts/local-owner-heartbeat.py run
```

确认其它 SQLite writer 停止并输入 yes。先离线构建，再核对原 Caddy 503、备份并临时开启限定 GET/POST，验证错路径/方法、缺证书、当前 epoch 后启动 Rust 前台会话。授权窗口 10 分钟、最多 12 次，间隔至少 30 秒；异常拒绝即停止。勿同时执行 pnpm dev:off 或修改 Caddy。只观察既有 Web 设备列表/详情，必要时使用页面刷新：

1. 启动后该设备 online，心跳时间更新；至少观察两次 ACK 的时间变化。
2. Ctrl+C 停止，等待 ACK 持久化和 CADDY_HEARTBEAT_CLEANUP=PASS。记录 ACKNOWLEDGED_COUNT。停止后超过 90 秒未收到心跳为 stale，超过 300 秒为 offline；按实际最后服务端 receipt 时间判断。
3. 再次执行 run，批准同一设备新会话，验证 online、心跳时间更新。不得在未决/quarantine 状态自动重启。
4. Ctrl+C，确认限定入口恢复 503、ACK 结果与 CADDY_HEARTBEAT_CLEANUP=PASS。若异常停止且残留状态，仅确认前台进程已退出后执行同一脚本 recover。若共享配置发生变化，保留私有备份 STOP，不能强制覆盖。
5. 按 MVP-14 关闭 Next.js、恢复 Web Caddy、停止专用 IDEA；普通 IDEA 的 auth/directory 与 agent heartbeat/epoch/ingress 开关恢复其原始关闭值并核对有效运行配置。不要把生产开关改为 true。

报告只需：HEAD、首次 online/时间更新、stale、offline、重新 online、两次 ACK count、CADDY_HEARTBEAT_CLEANUP 和 IDEA/Web 安全收尾 PASS/FAIL/NOT RUN；不回传敏感信息。真实撤销/跨组负测用隔离 L2 补充，不破坏本机真实证书。任何失败保持 IN PROGRESS/BLOCKED，独立 L3 NOT RUN。

## 结项证据（2026-11-30）

两次 epoch GET 因 JVM false 覆盖而失败，Caddy 均安全恢复；修正专用配置后 HEARTBEAT_EDGE=PASS。首次会话 7 ACK、STOPPED、CADDY_HEARTBEAT_CLEANUP=PASS；同一设备 online、心跳时间有效、队列 0。2026-11-30 所有人确认业务验收及四项安全收尾全部完成。 第二次 ACK 精确数、本机 HEAD 未报告；本机撤销/跨组及独立 L3 NOT RUN。生产默认 OFF，不再次执行本卡。
