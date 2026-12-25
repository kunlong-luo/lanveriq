# Lanveriq Agent — 独立 Rust 终端服务（生产仍 idle）

**ACTIVE SOURCE · Rust 1.100 · Tokio / SQLx SQLite / reqwest-rustls · v0.1 NOT RELEASE READY。**

此目录是真实 Agent 源码，不是可供普通用户直接安装的产品。编译好的程序、系统 `systemd` unit、发行包与 Tauri GUI **职责分离**：未来 Agent 可独立后台运行，不要求常驻托盘/Dock 图标，但必须有清晰的查看、停止和卸载入口及设备所有者授权。

## 目录用途

| 路径 | 内容 |
| --- | --- |
| `src/` | Rust 业务/身份、SQLite 持久待发送队列、ACK 校验、TLS 安全边界、平台适配 |
| `examples/` | **测试专用**的合成请求、只读 Linux 最小采样、注册/心跳等一次性实验，不是产品常驻采集入口 |
| `deploy/systemd/` | 只读审查过的 idle 系统服务模板；安装/启用依然需要正式授权 |
| `tools/linux/`、`tools/windows/` | systemd、包归档、PKI、ACL、OS 负测和隔离 CI；不是用户安装器 |
| `Cargo.toml`、`Cargo.lock`、`rust-toolchain.toml` | 唯一依赖/版本事实，使用已审成熟 Rust crates |

## 现有真实证据与界限

在一次性 GitHub Ubuntu 24.04 runner 上已证明 Rust 只读采样 OS/CPU/RAM（不含网卡、磁盘、进程、个人数据）→ SQLite outbox/重启 → Reqwest 双跳 mTLS → Spring/JPA/PG18 → 授权 Next.js Chromium 显示；断网保持 pending、过期/吊销/版本冲突拒绝均经隔离验收。[完整真实 Linux L2](../../docs/testing/linux-readonly-os-cpu-ram-to-nextjs-l2-2026-11-24.md)。

**正式 Agent daemon 并未默认启动定时采集或联网。** CI 环境变量仅可在一次性合成试验中使用，不能挪入生产开关。无受信发布包、正式 CA、设备授权或 Pop!_OS24 COSMIC L3，**没有可安装给员工的 Agent**。

**新 L2B-23 Agent 包管理能力实测：** [功能 SHA 2af1cf34 / #45376989866 SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/45376989866) 不只是用 `dpkg -i`：当期真实 Rust Agent .deb 被放进 CI 临时签名、固定 Signed-By 的 file: APT 仓库，在 networkless Ubuntu24 OCI 内执行真正的 `apt-get install`、同版本 `--reinstall` 和 `remove`；八个错误签名、索引/归档篡改、日期、包名替换负例原生 APT 拒绝。**产品仍没有可分发的正式签名 Agent、受限 Polkit GUI 安装器或 Pop!_OS24 实机授权；跨版本升级 NOT RUN。** [详细隔离安装验收](../../docs/development/desktop-tauri-l2b23-real-agent-signed-apt-oci-2026-11-24.md)。

## PF-02 受控运行入口（限定开发）

正式 Linux Agent CLI 新增 `heartbeat-session --approve-local-session --profile <absolute>`，仅复用 MVP-15 既有获批 owner-private profile、非 root 真实终端、原 SQLite/CA/身份和固定回环 mTLS；不创建 profile、不签发证书、不启动 systemd、不授权生产。原 example 保持兼容并委托同一实现。每次明确批准且其他写入者停止；固定 30s、最多 12 次、600s 窗口，Ctrl+C/SIGTERM 等待当前尝试完成后停止；失败或未知结果保持 durable pending/拒绝，不自动重试。CA pin 在打开 SQLite 前核对。正式 CLI 整合 d78e074a 11/11 CI SUCCESS。新增候选 `--desktop-session` 在同一明确批准的普通用户终端启动固定 debug GPUI；只传 START/STOP 与脱敏 ACK/终态帧，GUI 无密钥、路径或网络权限。120s 等待明确界面同意，离页/EOF/停止/信号终止后续心跳，当前尝试按原机制完成；不自动重连。只显示本次持久 ACK，非在线证明。会话完成后关闭结果窗口回收子进程。a4800f4f GPUI 原生编译/源守卫与 Batch A 回归、c6de2dc8 7/7 CI SUCCESS；不等于 PF-02 新入口联合验收。新候选修复正常停止后不足 30s 的显式重启：读既有 durable checkpoint，取消优先等待剩余间隔（最多 30s），不计 ACK，不发送网络请求；进入原 driver 前重新核验状态，时钟倒退超出界限、pending、halted 或 epoch 异常仍拒绝。重启 b3ed8ed5 Agent #47625124188 PASS。正式 CLI 每次持久 ACK 输出脱敏 ACKNOWLEDGED；现有 Batch A 增加 hosted-only 真实前台连续/停止/重启/过期/吊销验证候选，使用临时合成 SQLite 快照，[53620f4d #47625540524](https://github.com/kunlong-luo/lanveriq/actions/runs/47625540524) CLI PASS；350113f4 16/16，真实 GPUI 开停/离页 PASS；最终 1c7b7768 5/5、[Batch A #47628437515](https://github.com/kunlong-luo/lanveriq/actions/runs/47628437515) 三 jobs SUCCESS，真实停止后同设备 Web 自然在线/延迟/离线，原持久回执不变。PF-02 限定 DONE；不作为本机授权，真实独立宿主/安装/自启/生产仍 NOT RUN。

## 维护者开发测试（不是普通用户操作）

2026-12-10 性能专项：现有 Agent unit workflow 的 main 专用资源 job 复用锁定 Release 二进制及30秒示例TOML，在既有无网络、非root、只读 OCI 测三次10秒预热+至少300秒稳态；记录 CPU tick/elapsed、RSS/PSS/VmHWM、线程与采样子进程、正常SIGTERM。仅相关 idle 输入变更或显式main dispatch测量，不对每次PR运行。不新增配置、设备身份或采集。候选待验；不代表授权心跳或SQLite负载，详见[性能策略](../../docs/testing/strategy.md#performance)。

本目录的 rust-toolchain.toml 与 Desktop 使用一致的 Rust 1.100.0、minimal、rustfmt/clippy；Agent CI 校验实际工具版本及配置一致性，Desktop toolchain 独立变化也触发同一检查，沿用现有严格 fmt/Clippy/L1。2026-12-10 配置治理：现有 config/agent.example.toml 直接作为解析/文件测试输入，并与 Desktop v1 默认预览 fixture 比较；不新增配置文件、运行默认、证书或权限，不改变既有 AgentConfig 1 schema/范围。2026-12-10 定向源码优化候选：保留绝对路径与普通文件检查，并校验打开句柄的 metadata；实际读取最多64KiB+1，超限拒绝且不解析截断前缀，保持 UTF-8、版本、字段与5–300秒校验。新增无限合成源、精确上限、超限文件、目录与非法 UTF-8 负测；不宣称完整路径竞态防护或已测资源收益；392ac19b 最终10/10 CI SUCCESS，Agent 核心121/121（#48441502966）。后续传输层定向候选：已有序列化 Vec 直接交给 reqwest::Body，省去应用层第二次 Vec 复制；inventory 保留原始持久化负载供严格 ACK 校验，仍一次显式复制，不重新序列化。原512KiB请求、4KiB响应、TLS、ACK/CAS边界不变；新增实际 Body 字节与容量断言；d92a8784 最终10/11 SUCCESS、APT取消，后续同 Agent 源码 APT #48446585797 SUCCESS；不宣称全链零复制或实测吞吐/RSS 改善。库存 SQLite 定向优化候选：在既有事务中用常量锚点双 LEFT JOIN 一次读取两个 singleton，保留无行、仅 latest、仅 pending、两行的全部状态；共用 staging 与 verified/ACK 路径，已解码的原始 JSON String 校验后移动而非再复制。保留 SHA-256、规范化、设备绑定、修订与 CAS、128KiB，新增四状态回归，原篡改/重启/事务回滚测试保持；c760f719 首轮7/10、三项格式失败，7f0beb50 仅格式修正后9/9 SUCCESS（Agent #48452647709、Batch A #48452647651），不宣称实测延迟或RSS收益。Cargo.toml 的 publish=false 禁止误发布到 crates.io；不改变既有许可证声明、rust-version=1.94、Cargo.lock 或生产发行权限。具体规范见[工程标准](../../docs/development/standards.md)。

MVP-09 本机专用源码入口 `cargo +1.100.0 run --locked --example local_connection_probe -- --help`，不是普通用户安装器、GUI broker 或 systemd 子命令。仅明确批准的 MVP-03 既有测试 CA、独立核对的 CA DER SHA256、owner-only 合并身份 PEM 与已激活测试 UUID；不新建/复制证书。调用须给出 `--approve-local-probe --ca-pem <absolute> --ca-sha256 <lowercase-hex> --identity-pem <absolute> --device-id <existing-test-uuid>`。固定 HTTPS/127.0.0.1:443，TLS1.3/mTLS，仅 GET credential-epoch，无业务写入；输出固定状态码，不输出证书/UUID/指纹，成功只是该次观察。先核对本机服务归属和可信 CA，普通用户不使用此入口。增加 `--desktop-session` 后只启动同一 checkout 的固定 debug GPUI（二进制先在 apps/desktop 使用锁构建），在“连接配置”先校验草稿再点“本机检测”；匿名 stdio 只传固定请求与脱敏结果，最多一次，关闭后重启才可再次检测。普通启动离线，不打包、不安装。CI/本机证据见[任务账本](../../docs/planning/local-mvp-tasks.md)，不代表 GUI 网络已开放。

### MVP-09 本机连接检测最终验收

仅已批准的 MVP-03 本机测试环境。先确认现有 Caddy Agent 监听仅为 loopback:443、测试身份仍有效、服务端 CA DER SHA256 与之前独立核对的批准记录一致；**不能用当前文件自行计算的值当作批准来源**。如入口已关闭、CA 记录不可用、身份并非普通用户可读的既有 0600 合并 PEM，则停止并记录 BLOCKED，不创建身份、不改权限、不改 Caddy/Spring 默认开关。不要把 PEM、UUID、指纹、私有路径或终端历史提交到 Git/聊天。

本机维护规范：测试 Spring TLS 配置可持久化在用户 XDG config 根下的 `lanveriq/server/{tls,secrets}`，目录 0700、秘密 0600；保留系统原件及独立信任域。经维护者单独批准，可将现有已注册叶和匹配私钥合并为 owner-only 0600 PEM（不重新签发或注册），保留原指纹；新增私钥副本需受保护，不是默认探测器行为。可将**独立已批准**的公共 CA DER SHA256 单独保存为 `lanveriq/agent/edge-ca.sha256`（owner-only 0600），后续读取并重新比较证书 DER，禁止启动时从当前证书自动生成批准值或自动更新 pin；CA 变更须重新审批。每次显式批准检测仍必要。检查 Edge、Proxy、Backend、客户端证书及 CA 有效期；过期停止，不绕过。开发构建使用 `umask 022`，固定 debug 二进制须由当前用户持有、普通文件且无组/其他写权限；不得放宽启动守卫。一键启动与续期工具尚未实现。

在项目根目录下，先 `git status --short` 确认无相关本地改动；不自动清理。普通用户运行以下 Bash；提示的值仅从已批准的本机记录取得。

```bash
bash <<'BASH'
set -euo pipefail
[[ "$(id -u)" != 0 ]] || { echo "STOP: ordinary user required"; exit 1; }
cd "$(git rev-parse --show-toplevel)"
git pull --ff-only origin main
ss -ltn '( sport = :443 )'
read -r -p '已核实仅有获批的本机测试入口？输入 yes: ' confirmed </dev/tty
[[ "$confirmed" == yes ]] || exit 1
read -r -s -p '既有公共 CA PEM 绝对路径: ' ca </dev/tty; echo
read -r -s -p '独立批准的 CA DER SHA256 (小写64位): ' pin </dev/tty; echo
read -r -s -p '既有 owner-only 合并身份 PEM 绝对路径: ' identity </dev/tty; echo
read -r -s -p '既有已激活测试设备 UUID: ' device </dev/tty; echo
[[ "$ca" = /* && "$identity" = /* && "$pin" =~ ^[0-9a-f]{64}$ ]] || exit 1
[[ -f "$ca" && ! -L "$ca" && -f "$identity" && ! -L "$identity" ]] || exit 1
actual="$(openssl x509 -in "$ca" -outform DER | sha256sum | cut -d' ' -f1)"
[[ "$actual" == "$pin" ]] || { echo "STOP: CA pin mismatch"; exit 1; }
[[ "$(stat -c '%u:%a' "$identity")" == "$(id -u):600" ]] || { echo "STOP: identity custody mismatch"; exit 1; }
(cd apps/desktop && cargo +1.100.0 build --locked --offline)
cd apps/agent
cargo +1.100.0 run --quiet --locked --offline --example local_connection_probe -- \
  --approve-local-probe --desktop-session --ca-pem "$ca" --ca-sha256 "$pin" \
  --identity-pem "$identity" --device-id "$device"
BASH
```

在客户端进入连接配置→校验草稿→本机检测；成功应仅显示本次 mTLS 身份观察通过，重复点击禁用，离页/清空后旧结果消失。退出窗口后终端给出固定结果。拒绝/断开用另一次独立获批测试会话，错误 pin 或已有负例测试身份；只有现有测试入口自然关闭或另经许可的测试停机才测试断开，禁止停止无关服务。超时已有隔离真实 socket 证据，未执行本机超时须标 NOT RUN。比较既有 SQLite/outbox、配置和服务状态前后是否一致（只读，不新增数据库）；如果基线不可比，标 NOT RUN。仅回报脱敏状态、成功/拒绝/断开、离页清除、无副作用是否 PASS/FAIL/NOT RUN。不输出凭据。此为开发操作卡，不是签名发行或可信 broker；同 UID 可伪造 stdio，不能以 GUI 文本代替真实 Agent 请求证据。

### MVP-10 合成 CSR 演练（非真实注册）

仅在同一自有开发 checkout、普通非 root 用户执行。先确认工作区干净，不自动清理；已有依赖须可离线构建。无需提供 CA、设备 UUID、管理员会话、口令或身份路径：

```bash
git status --short
git pull --ff-only origin main
(cd apps/desktop && cargo +1.100.0 build --locked --offline)
```

从仓库根目录检查生成的固定 debug 客户端不是符号链接且属于当前用户；若仅该构建产物有组/其他用户写权限，可移除这些写权限，不修改目录、系统文件或已有身份权限：

```bash
BIN=apps/desktop/target/debug/lanveriq-desktop-gpui-candidate
test -f "$BIN" && test ! -L "$BIN" && test -O "$BIN" && chmod go-w -- "$BIN"
```

若任何检查失败则停止。下面命令每次开启独立单次开发会话，不安装、不启动 Agent 服务：

```bash
(cd apps/agent && cargo +1.100.0 run --locked --offline --example linux_enrollment_rehearsal -- --approve-synthetic-rehearsal)
```

专项本机验收（每次正常退出窗口，勿强杀）：

1. 普通客户端启动时，设备注册页演练控件不可用；真实注册和导入始终不可用。
2. 专用会话进入设备注册，未勾选同意时不能触发演练；勾选后点击「取消演练」，再次确认演练按钮禁用，正常退出应返回固定 STOP/退出 2（没有完成演练，不是成功）。若实际观察不一致则记录 FAIL。
3. 新开专用会话，明确同意仅使用临时合成材料并点击「演练准备」。成功只显示合成 CSR 演练及清理完成、未注册；不能再次启动。离页再返回时旧结果清除；正常退出应有固定 PASS。
4. 每次会话前后，普通用户可在同一个 Bash shell 仅比较属于自己的临时合成目录集合；不要输出路径、CSR 或密钥，不自动删除任何目录。无并发同类演练时，比较一致表示未观察到新增残留，并不证明从未创建材料或完成安全擦除。

```bash
csr_dirs() {
  (set -o pipefail
   find /tmp -maxdepth 1 -type d -uid "$(id -u)" -name 'lanveriq-synthetic-enrollment.*' -print0 |
     LC_ALL=C sort -z | sha256sum)
}
before=$(csr_dirs) || exit 1
# 在另一终端完成一次上述专用会话并正常退出，再执行：
after=$(csr_dirs) || exit 1
if [ "$before" = "$after" ]; then
  echo "PASS: synthetic temporary directory set unchanged"
else
  echo "STOP: temporary directory set changed; inspect privately"
fi
```

Agent example 使用现有 P-256/PKCS#10 helper，仅在 `/tmp` 创建全新 owner-private 合成目录，清理成功才返回固定 PREPARED。不访问现有设备、SQLite、网络或证书签发。取消前不会创建材料；已开始后取消或离页清除 GUI 结果，短暂演练继续清理；异常强制终止不能保证临时文件清除，不输出或复用材料。运行中取消若无法及时观察须标 NOT RUN。只回报上述逐项 PASS/FAIL/NOT RUN、固定终端结果、无新增残留及源码 SHA。真实注册需要独立授权与验收；合成成功不是身份有效、上线或独立 L3。

```bash
cd apps/agent
cargo fmt --all -- --check
cargo test --workspace --locked
cargo clippy --workspace --all-targets --locked -- -D warnings
cargo build --release --locked -p lanveriq-agent
```

PF-01 源码候选：实际 Linux Agent 新增显式 `enrollment-status` 只读子命令，按 `$XDG_DATA_HOME/lanveriq/enrollment/agent`（未设置则 `$HOME/.local/share/lanveriq/enrollment/agent`）固定定位；不接受路径/配置参数，不扫描旧身份、不建目录、不联网、不启动服务。仅输出 `NOT_PREPARED`、`AWAITING_REVIEW` 或 `RECONCILIATION_REQUIRED`；缺少可验证私有父目录、root、未独立审核的叶或中断记录一律需要核对。该布局尚未迁移任何真实身份，不是已获批产品注册入口；源码及真实二进制 CI 待验，无需本机运行。

SO-01 首次上线诊断使用 `enrollment-status --diagnose`。它只检查固定 XDG 布局的文件元数据。返回 `EXISTING_RUNTIME_PROTECTED` 时停在原地并保留已有身份和队列。返回 `ENROLLMENT_PARENT_MISSING` 时需由获批的准备流程建立私有目录。`EMPTY_PRIVATE_LAYOUT` 只表示本次检查的布局为空。

SO-01 首次心跳使用 `enrollment-heartbeat-loopback --confirm`。在原设备激活后，由普通用户在终端显式执行，并需要独立管理的短时批准和公有 TLS CA。批准绑定设备、证书、当前服务端凭据版本、标准 XDG 路径及策略版本。固定回环 mTLS 复验通过后，命令独占创建该设备的私有 SQLite，发送一次无资产及主机指标的心跳。收到精确 ACK 后显示 `ACKNOWLEDGED`。重复或状态不明确时保留数据库，交由核对流程处理。持续运行与跨主机试点需各自可验证的批准与入口。

真实包发行、版本/依赖、受限 Polkit 安装和服务控制将按 [Tauri/Agent 安装 ADR](../../docs/architecture/adrs/0013-tauri-desktop-installer-idle-agent.md)、[发行阻塞 Gate](../../docs/planning/release-gap-register.md)、[Linux 实机 L3 计划](../../docs/testing/linux-popos24-agent-acceptance.md) 另行验收；不要自行执行 `dpkg -i` 或 `systemctl enable` 认为完成产品安装。[当前状态](../../docs/CURRENT_STATUS.md)。

PF-07 synthetic outbox Release baseline candidate: existing Store tests and Agent CI measure three disposable databases, 1024 synthetic appends each, prepared ACK drain and clean reopen. No production runtime, schema, durability or authorization changes; final baseline and A/B CI PASS.  Idle f9a559a5 #48496188896 measured max RSS 6.701 MB, zero CPU tick delta and 3/3 normal stops.

PF-07 bounded Release idle and outbox checkpoint: 5497a3a0, Agent #48555253910 both jobs PASS. Idle max RSS 6.68 MB, CPU ticks unchanged over three 300s rounds. Pinned ABBA ACK median round P95 3.093 vs 3.173 ms: no demonstrated latency gain; exact-prefix single DELETE retained with correctness guard. See [performance evidence](../../docs/testing/strategy.md#performance) for scope and gaps; not active heartbeat or host resource proof.
