# MVP-15 方案 A · 本机心跳验收操作卡

**自动化验收通过，本机操作条件就绪（本机 NOT RUN）。** [Rust L1](https://github.com/kunlong-luo/lanveriq/actions/runs/46376012805)、[完整隔离 L2](https://github.com/kunlong-luo/lanveriq/actions/runs/46377086413)、[helper 单测与 Caddy adapt](https://github.com/kunlong-luo/lanveriq/actions/runs/46377423652) SUCCESS。helper 尚未真实运行于所有人主机。 仅限维护者批准的既有单台测试设备和个人 loopback 开发环境；不批准生产、注册、CA、采集、远控、自动恢复或正式 reviewer 信任。见[账本](../planning/local-mvp-tasks.md)。

## 一次性准备

从仓库根核对 main、工作树与已核实 SHA。复用 MVP-09 已有的 owner-only 合并身份 PEM、独立批准的 Agent edge CA PEM 与 XDG config 根下 agent/edge-ca.sha256；不从当前 CA 自行生成批准值。既有 XDG data 根下 agent/device-id.txt 和 agent/devices/<device>/outbox.db 必须由当前用户私有持有，不能使用旧全局 outbox 替代。若全局 device-id.txt 对应设备目录不存在，f76bfd3f 修复后仅隐藏询问已批准真实设备的既有设备级 outbox.db 绝对路径，从目录提取 UUID，不能自动猜测或修改全局 device-id.txt。原数据库已绑定同一设备、没有未发队列或正式/legacy heartbeat 历史、停止所有 writer 后才可测试；任何不确定或不安全路径 STOP，不改权限、不重建/复制数据库、不删 sidecar 或 pending。启动器仅支持已知的 owner Caddy 基线，未知配置 STOP。

仅在本机专用配置执行；普通 IDEA 配置不变。先完成下方 configure（无需启动任何服务）。成功后使用既有 [MVP-14 Web](mvp14-local-owner-web.md) 专用 IDEA Local Web 及 pnpm dev 环境，复用已获准的 agent-upstream-mtls-acceptance 配置（TLS1.3、client-auth=need、现有 LANVERIQ_CADDY_UPSTREAM_CLIENT_DER_SHA256，不新建或重新自批摘要；canonical LANVERIQ_AGENT_INGRESS_EXPECTED_HOST=agent.lanveriq.internal），并在专用 IDEA 中另外临时启用：

- LANVERIQ_AGENT_INGRESS_ASSERTIONS_ENABLED=true（如果原专用配置已为 true，保留）
- LANVERIQ_AGENT_CREDENTIAL_EPOCH_HTTP_ENABLED=true
- LANVERIQ_AGENT_HEARTBEAT_HTTP_ENABLED=true

核对 JVM 参数无冲突覆盖、Spring 8443 与 Caddy 443 均只监听 loopback；其他业务开关 OFF。保留原运行配置，停止专用后端后才恢复临时开关。不得更改默认 application.yml。

首次配置（只保存私有 profile，不联网、不改数据库）：

```bash
python3 apps/web/scripts/local-owner-heartbeat.py configure
```

若提示默认设备数据库不存在，先隐藏输入以前实际验收的已批准设备级 outbox.db 路径；随后本机隐藏输入既有 CA 和合并身份 PEM 路径；确认现有测试 policy_version=1，非该版本 STOP。工具不会在 Git/聊天打印 UUID、指纹、路径或证书。已有 profile 不覆盖。若先前预检 STOP: UNSAFE_PATH，不能推断该问题已修复；新入口仍要求既有私有路径，不自动迁移。

## 验收流程（configure 成功后）

在根目录执行：

```bash
python3 apps/web/scripts/local-owner-heartbeat.py run
```

确认其它 SQLite writer 停止并输入 yes。先离线构建，再核对原 Caddy 503、备份并临时开启限定 GET/POST，验证错路径/方法、缺证书、当前 epoch 后启动 Rust 前台会话。授权窗口 10 分钟、最多 12 次，间隔至少 30 秒；异常拒绝即停止。勿同时执行 pnpm dev:off 或修改 Caddy。只观察既有 Web 设备列表/详情，必要时使用页面刷新：

1. 启动后该设备 online，心跳时间更新；至少观察两次 ACK 的时间变化。
2. Ctrl+C 停止，等待 ACK 持久化和 CADDY_HEARTBEAT_CLEANUP=PASS。记录 ACKNOWLEDGED_COUNT。停止后超过 90 秒未收到心跳为 stale，超过 300 秒为 offline；按实际最后服务端 receipt 时间判断。
3. 再次执行 run，批准同一设备新会话，验证 online、心跳时间更新。不得在未决/quarantine 状态自动重启。
4. Ctrl+C，确认限定入口恢复 503、ACK 结果与 CADDY_HEARTBEAT_CLEANUP=PASS。若异常停止且残留状态，仅确认前台进程已退出后执行同一脚本 recover。若共享配置发生变化，保留私有备份 STOP，不能强制覆盖。
5. 按 MVP-14 关闭 Next.js、恢复 Web Caddy、停止专用 IDEA；普通 IDEA 的 auth/directory 与 agent heartbeat/epoch/ingress 开关恢复其原始关闭值并核对有效运行配置。不要把生产开关改为 true。

报告只需：HEAD、首次 online/时间更新、stale、offline、重新 online、两次 ACK count、CADDY_HEARTBEAT_CLEANUP 和 IDEA/Web 安全收尾 PASS/FAIL/NOT RUN；不回传敏感信息。真实撤销/跨组负测用隔离 L2 补充，不破坏本机真实证书。任何失败保持 IN PROGRESS/BLOCKED，独立 L3 NOT RUN。