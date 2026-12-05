# Lanveriq G-08 — PostgreSQL 备份与恢复操作边界

## 2026-11-25 现行 G-08 设备清单备份验证与恢复流程（隔离合成，非生产 runbook）

**范围：** 先证明真实数据库事务可在原始 PG18 SIGKILL/WAL 之后提交，再用原生 `pg_dump -Fc` 导出，`pg_restore --list` 核对库存模式，然后恢复到全新、无端口映射的内部隔离 PG18.7 OCI 数据库，比较 `device_inventory_current` 的 snapshot UUID、revision、received_at、digest 及 interfaces/volumes/Flyway 行数。仅使用真实 Rust SQLite→mTLS→Spring→PG18→Next.js 的 GitHub disposable synthetic fixtures；**不面向员工设备执行**。

- **已通过：** [真实 PG18 全新实例恢复，功能 `b64a14ad` / Linux #45586283694 两 jobs SUCCESS](../development/linux-pg18-wal-backup-fresh-restore-l2-2026-11-25.md)；此流程不是 PostgreSQL WAL/PITR 的替代，也没有验证附件/系统配置/CA/KMS 的恢复。
- **损坏拒绝 L2 PASS：** [格式头损坏、截断归档及 `--single-transaction` 失败原子性](../development/linux-pg18-corrupt-backup-atomic-reject-l2-2026-11-25.md)，功能 `3687edd7` / [Linux #45588502849 两 jobs SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/45588502849)。失败与修复均留在专项报告。
- **恢复前门禁：** 有合法授权的测试范围与隔离数据；校验备份来源、创建者、完整性摘要、版本、权限、保留时间及独立受托方签收；缺失任何独立证据**不得把实验演练标为 G-08 生产 PASS**。成功导入≠备份来自真实可信源。
- **恢复时：** 使用隔离新实例/新库和 `pg_restore --exit-on-error --single-transaction`，拒绝已有业务库原地覆盖，失败要审计和销毁临时恢复环境；核对清单及迁移版本后，才由独立审核人决定是否可用于后续非生产检查。
- **灾备无法闭环的事实：** 尚无获批准的独立备份管理域、加密与密钥封存、可信时间与抗回滚高水位、生产定时备份/告警、跨机保管、真实演练记录、可测量 RPO/RTO、批准的恢复主体、Pop!_OS L3；G-02/G-08 OPEN。不能把同一个 CI 管理员创建的 SHA-256 自证完整性视为安全托管。

## G-08 本地 PG18 归档证据工具（2026-11-25 · L1/L2 PASS）

[源码](../../tools/pg_backup_evidence.py) · [归档与恢复绑定测试](../../tools/test_pg_backup_evidence.py) · 功能 [`06897384`](https://github.com/kunlong-luo/lanveriq/commit/06897384adff08fe63d4fe875045890857960a6b) · [Server unit #45588705792 SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/45588705792)。

此 Python 标准库工具**不进行数据库备份或恢复**，仅对明确授权的隔离测试中已有的 `pg_dump --format=custom` 归档建立同 OS 用户域的本地 SHA-256 证据，并在恢复前核对格式头 `PGDMP`、文件字节数、摘要、所有权、只限所有者的访问权限、非软链接及非多重硬链接。JSON 证据严格限定字段及值；默认不可覆盖现有证据；始终标注 `production_restore_authorized=false`、`independent_custody_verified=false`。用法仅针对一次性合成备份文件：

```bash
umask 077
# 在批准的离线合成测试目录事先生成 /private/lab.dump
python3 tools/pg_backup_evidence.py create /private/lab.dump /private/lab.evidence.json
python3 tools/pg_backup_evidence.py verify /private/lab.dump /private/lab.evidence.json
```

如果同一管理员同时改写归档和证据，依然可以生成一致 SHA-256：**这不是签名、高水位、独立 WORM、可信时间、生产灾备或可恢复性证明**。现已在 [真实 Linux PG18 WAL→备份→新库恢复验收](../development/linux-pg18-wal-backup-fresh-restore-l2-2026-11-25.md) 中接入 `create/verify`，要求正常归档通过、格式损坏及截断档与冒充生产授权的 JSON 被拒绝，且原有真实 Rust/mTLS/Next.js 链不断。功能 [`94f21974`](https://github.com/kunlong-luo/lanveriq/commit/94f219747d767761f31de036470eb630ec535b89)，[Linux #45589325627 两 jobs SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/45589325627)。原生执行日志已验证归档证据 create/verify、损坏档和伪造生产授权拒绝及完整 Rust/mTLS/PG18 恢复；**同一 CI 管理域**不是外部保管。[全库存/子表/Flyway 完整内容比对及等数量篡改拒绝](../development/linux-pg18-full-row-restore-tamper-l2-2026-11-25.md) `8e52d9ab` / [Linux #45612605286 两 jobs SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/45612605286)。本轮 [恢复库独立重启](../development/linux-pg18-restored-restart-measured-drill-l2-2026-11-25.md) `e6a7ae12` / [#45615090308 两 jobs SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/45615090308)，单次合成 dump 0.125s、恢复重启复查 4.052s。下一步 [真实 Spring Boot/Hibernate 无 Web 连接恢复库](../development/linux-pg18-restored-spring-jpa-context-l2-2026-11-25.md) `dcde55e1` / [#45616194271 FAIL](https://github.com/kunlong-luo/lanveriq/actions/runs/45616194271)（Docker none 后续不能挂 bridge）；修复 `45683e64` / [#45618414247 两 jobs SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/45618414247)；这只是同 runner 内部私网连通性，不是自动恢复/生产切流或真实 RPO/RTO。G-08 OPEN。

## 2026-11-26 跨 GitHub 运行器 PG18 恢复增量（L2 PASS）

[专项报告](../development/linux-pg18-cross-runner-artifact-restore-l2-2026-11-26.md) · 功能 [`b31f45ef`](https://github.com/kunlong-luo/lanveriq/commit/b31f45efe1972b3bfedb9961bc39cbc5f7a11e4f) · [Linux #45742025955 三 jobs SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/45742025955)：已有的真实 Rust/mTLS/Spring/PG18 合成备份经同一 GitHub Actions 管理域的短期 artifact 交到**第二个独立 runner 任务**，使用另一 PG18.7 容器原生恢复、重启及全行/Flyway 比对。**绝不等于独立备份管理员、跨实体物理主机托管、独立密钥/WORM、可信高水位或 SRE RPO/RTO 实测**。该功能精确 SHA 已取得三 job SUCCESS，接收端日志确认实际 PG18.7 恢复、重启、完整行/Flyway 比对与无发布端口，**仅 CI L2 PASS**；备份与证据仅合成、artifact 最短保留 1 日，不得导入真实个人数据。

## 下一阶段 G-02/G-08：独立保管、真实跨机器恢复、SRE 签收（NOT RUN）

**2026-11-26 执行准备：** [获批非生产物理恢复机的 SRE 执行卡](g08-physical-dr-operator-card-2026-11-26.md)和[仅手动执行的隔离 PG18.7 恢复脚本](../../apps/server/tools/pg18-physical-dr-lab.sh)已提交；[精确功能 SHA `9052844f` 的 L1 拒绝 CI #45743205846 SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/45743205846)。只验 shell/未授权/CI/同主机声明拒绝，**没有在真实独立机器执行恢复**；无保管人证据、RPO/RTO 或 SRE 签名，以下五阶段仍全 NOT RUN。

**严格前置：** [恢复库 Spring/JPA 实测](../development/linux-pg18-restored-spring-jpa-context-l2-2026-11-25.md) 的修复功能 SHA 两个 job 必须先 L2 PASS。当前修复 L2 PASS（首轮 FAIL 证据保留），仅满足进入下一阶段的技术前置。以下任务为**待审批的实际验收清单**，不可用加密单测、同一 runner 或签字模板代替实证。

| 阶段 | 验收对象与负向证据 | 独立责任方 | 当前 |
| --- | --- | --- | --- |
| 1. 保管管理域 | 备份管理、数据库 root、介质删除权、KMS/HSM 与不可回退高水位分别由不同主体控制；真实 ACL、跨管理员删除/回退、密钥封存与撤销测试；Object Lock API 不代替底层 root 控制 | 独立保管人 + 安全 | **NOT RUN** |
| 2. 完整的离线备份移交 | PG18 数据与 WAL/恢复点、Flyway/配置/证书依赖明确范围；可信时间、来源、完整性、保留期、独立签名回执；不可由原管理员同时改写原文及见证 | 备份保管人 + PKI | **NOT RUN** |
| 3. 不同实体机器恢复 | 经批准在另一台隔离物理主机、新介质、新 PG18 实例操作；恢复库与子表完整内容/Flyway 核验、Spring 只读启动、损坏归档/失效密钥/回滚拒绝、不得原地覆写或生产切流 | 恢复操作员 + 独立审核 | **NOT RUN** |
| 4. 故障注入和目标测量 | 源机不可用、备份不完整、保管人失联、密钥不可取、篡改及恢复失败；记录原始时间戳、真实 RPO/RTO、差异和回滚。试行目标 RPO ≤24h、RTO ≤4h，未达标不得标 PASS | SRE | **NOT RUN** |
| 5. 签收与可追溯证据 | 功能/脚本 SHA、GitHub run、真实源/目标主机证明、独立管理 ACL/KMS/WORM/高水位证据、归档及恢复日志、原始失败、双人复核和 SRE/安全/法务签名/日期 | SRE + 安全 + 法务 | **NOT RUN** |

**拒绝优先：** 任一签收缺失、由同一主体自审、证据不可复核、权限边界可被源系统 root 越过、跨机器恢复失败或 RPO/RTO 未达目标，均保持 **G-02/G-08 OPEN**。仅在事先授权的隔离设备执行，不采集真实员工数据；生产联网、采集、自动恢复、远控、证书签发和未经授权安装继续 OFF。供应商选择参见 [独立 WORM 真实验收](../security/independent-worm-custody-acceptance-d4-c18g-2026-11-22.md)，无需默认加入任何对象存储 SDK。

## Scope
Back up PostgreSQL database, application configuration and policy versions, internal CA/required certificates and secrets through a protected separate channel, media manifests and video segments according to retention. Agent SQLite outbox is endpoint-local; it is **not** the central audit authority until accepted by server.

## PostgreSQL
Use a consistent PostgreSQL-aware backup (`pg_dump` for small pilot, verified WAL/PITR tooling if warranted) and restore to an isolated test instance. Don't back up PostgreSQL by casually copying live data directory. Record PostgreSQL version, migration version, backup timestamp and integrity. Encryption at rest and limited access are mandatory.

**2026-12-03 单库治理补充：** 本机持久业务备份范围为 `lanveriq`，不得顺手导出共享实例的其他项目库或角色密码；PG 版本、Flyway、归档完整性、所有者私有权限及隔离恢复需核对。现有合成恢复与独立物理演练入口保留，不新增自动备份/原地覆盖脚本；真实数据备份与恢复须另获授权，Redis 短 TTL 提示不作为业务事实备份，Agent SQLite 按独立端点耐久性边界处理。

## Media
Independent video disk/NAS backup only where policy permits. Ensure restore reconciles media files to PostgreSQL manifest; missing video must surface as lost/unavailable, not valid recording. Separate retention/backup expiry and legal hold.

## Recovery objectives
Proposed pilot targets RPO ≤24 hours and RTO ≤4 hours; these are goals, not guaranteed until a restore drill passes. Credential compromise requires reissue/rotation and audit, not restoration of a previously stolen credential.

## Test scenarios
Corrupt DB, incomplete backup, migration failure, missing volume, lost media file, agent local disk failure, and expired certificates. Record restoration steps, actual completion and gaps. Do not copy employee data into public issue attachments.

## 不再在运行手册复制历史验收

历史 D4-C18a/b/f/g/j 分别保留为独立报告，运行手册只保留决策和当前有效的检查入口：

- [D4-C18a 数据库拥有者回退反例](../security/fido-mds-db-owner-rewind-d4-c18a-2026-11-22.md)：即使 PG18 触发器及数据库自审计存在，拥有者仍可能回退记录；[原生 PG18 #45018857143 SUCCESS](https://github.com/kunlong-luo/lanveriq/actions/runs/45018857143)，**非备份恢复**。
- [D4-C18b 旧库/新库实际 `pg_dump/pg_restore`](../security/fido-mds-real-pg-restore-d4-c18b-2026-11-22.md)：`4e9dcdac`，[PG18 #45019585915](https://github.com/kunlong-luo/lanveriq/actions/runs/45019585915) 与 [Linux #45019585916](https://github.com/kunlong-luo/lanveriq/actions/runs/45019585916) SUCCESS；外部高水位同步回退仍能欺骗同域校验。
- [D4-C18f 无供应商锁定的外部 WORM 选型及威胁矩阵](../security/independent-worm-provider-evaluation-d4-c18f-2026-11-22.md)：同一管理域的 Ceph/RADOS root 不能用 Object Lock API 限制来代替。
- [D4-C18g 管理域分离与 WORM-01～11 批准/验收方案](../security/independent-worm-custody-acceptance-d4-c18g-2026-11-22.md) 和 [D4-C18j 介质毁坏、签发/ACK、高水位与恢复故障矩阵](../security/independent-worm-lab-execution-package-d4-c18j-2026-11-23.md) 均是 **NOT RUN** 的实物/跨域实验，不允许以 CI 通过替代签收。

文档优先级：[当前事实](../CURRENT_STATUS.md) → [唯一发布门禁](../planning/release-gap-register.md) → 本操作边界 → 各 dated 证据。**G-02/G-08 OPEN；v0.1 NOT RELEASE READY。**


## PF-01 本机 V30 至 V34 迁移（2026-12-04，已获限定批准）

维护者已明确批准备份并验证现有 Lanveriq PostgreSQL 数据库、Flyway V30→V34，保护原业务数据/设备身份/证书，生产及正式发行 OFF。仅适用于维护者当前自有本机，不是 G-08 或正式生产操作卡。维护者实际报告：V30/零失败；归档 SHA256/TOC、临时 pg_restore 与原 37 张 public 业务表摘要匹配，但恢复目标多出 spatial_ref_sys（38 张），严格恢复验收 FAIL；原库只有 plpgsql 1.0、无 spatial_ref_sys、归档 TOC 无 PostGIS，临时镜像初始化污染是已定位的环境差异。迁移 NOT RUN。使用实际原生 pg_dump/pg_restore 和项目现有 Spring Boot/Flyway，不新增依赖、运行工程、持久数据库或工具文件。原 `pg_backup_evidence.py` 只适用合成归档，不用于给本机真实归档贴合成标签。

**执行前：** 在项目根目录，确认工作区干净（先将旧 `apps/web/scripts/` 保留到仓库外，不删除文件），同步已审查 main；保持所有 Lanveriq 写入端停止，确认没有其他进程连接或写入该数据库。不得在有其他写者或不能保护原身份时继续。需要现有 Java 25/Gradle、Docker socket 权限和一次原有数据库密码；不要输入到聊天或命令行参数。下列命令会创建私有备份目录，使用同一实际 PG18 镜像创建网络隔离、tmpfs 的临时恢复容器（小型个人开发库，数据库大小限 256 MiB；实际恢复数据受内存大小限制），保留原归档与私有日志，仅清理本次容器。执行过程中不得开启其他应用。归档包含敏感业务数据，不外传，不上传 CI。现有备份保管/角色 ACL 完整恢复/数据库之外 PKI 和 SQLite 独立恢复不在该检查证明内。行摘要仅覆盖 public 原有普通表数据，保留新增 nullable 字段的单独空值核对；不证明其他 schema、外部数据或权限配置无变更。启动使用 dev 配置且无 Web listener，实际 migration-only 使用原应用非 Web 启动模式而非额外工具；JPA validate 随后检查，启动失败或超时即停止，即使迁移可能已提交，也不得自动重试。**2026-12-05 恢复修正（维护者本机 PASS）：** 初始化使用独立 pf01_bootstrap 数据库，随后仅在隔离容器中从 template0 建立干净 lanveriq；检查空库/扩展，保留严格全表摘要比较与阶段化 STOP。不得忽略额外表或修改现有实例扩展。默认执行新鲜完整备份、恢复及迁移；若仅复验已有归档，将下方首行 `bash <<'PF01'` 改成 `bash -s -- "$HOME/lanveriq-pf01-v30.<原目录后缀>" <<'PF01'`（使用自己的原私有目录）。复验模式不构建、不重新备份、不输入密码、不迁移，先核对当前 V30 与原表摘要、归档校验值；保留原目录不覆盖，新的证据另存。旧归档仅有行摘要基线，不能证明当前 schema/sequence/ACL 未变，故不直接用作后续写入的唯一回退保障；实际迁移默认产生并验证新鲜归档。维护者第二次实际执行：新鲜归档校验、template0、严格恢复比对及清理 PASS，迁移 stage STOP；日志 0 字节，后续只读 V30/零失败/无其他客户端，密码单独隐藏输入及 Java 可用 PASS，宿主无 psql（不必安装），实际认证与 Java/Flyway 失败原因未证实。**限定续跑（2026-12-05 维护者本机 PASS；仅保留为已完成操作的可追溯说明）：** 将下方首行改为 `bash -s -- --resume "$HOME/lanveriq-pf01-v30.<本次已通过恢复的目录后缀>" <<'PF01'`。仅使用本次明确已实际恢复 PASS、迁移未开始且所有写者持续停止的归档；保留原私有目录，核验原/恢复/迁移前摘要完全一致、零字节迁移日志、当前 V30、归档 SHA256，并将当前只读 pg_dump 和旧归档分别经同一 pg_restore 转成 SQL 流后在内存管道计算 SHA256（固定 restrict key 仅用于比较、永不执行 SQL），要求逻辑输出逐字节一致，覆盖归档内 schema、数据、序列、对象 ACL；若有任何差异（包括无害顺序差异）停止，不放宽检查。不证明全局角色、外部文件或完整 ACL 恢复。使用既有 Gradle 增量构建校验 jar，不再创建恢复容器，不重复持久归档；仅通过全部前置才隐藏输入一次密码，记录读取/空值/启动及退出码，不输出私密日志。失败保留证据，不自动重试。

**实际结论（2026-12-05）：** 维护者按 9db97dd9 对应操作报告 `PF01_LOCAL_MIGRATION=PASS`：V30 基线、已验归档 SHA256 与当前完整逻辑 dump 一致、迁移进程正常退出、V31–V34 已应用、失败 0、新开发注册记录/归属标记为空、原 public 业务行摘要不变、未操作原身份/PKI 路径。保留此前两次失败记录和私有归档/日志，不提交真实归档、摘要或路径。原空日志 STOP 的确切原因未证实。**本机此项已通过，不得重复执行下方 V30 迁移块。** 下一步现有 `python3 tools/check.py pf01-preflight --local` 只读检查，独立角色/信任/注册另行授权；不证明完整角色 ACL 恢复、物理灾备或独立 L3，G-08 OPEN。

```bash
bash <<'PF01'
set -Eeuo pipefail
umask 077
stage=preflight
restore_id=''
cleanup() {
  local rc=$?
  trap - EXIT
  if [[ -n $restore_id ]]; then
    docker_local rm -f -v "$restore_id" >/dev/null ||
      { echo 'STOP: 临时恢复容器清理失败，保留备份'; rc=1; }
  fi
  if (( rc != 0 )); then printf 'STOP: stage=%s; 保留私有备份与日志，不自动重试/恢复\n' "$stage"; fi
  exit "$rc"
}
trap cleanup EXIT
resume=false
if [[ ${1:-} == --resume ]]; then
  [[ $# == 2 && -n $2 ]]
  resume=true
  source_archive=$2
else
  [[ $# -le 1 ]]
  source_archive=${1:-}
fi
[[ $(id -u) != 0 && ! -v CI && ! -v GITHUB_ACTIONS ]]
[[ -z $(git --no-optional-locks status --porcelain=v1 --untracked-files=normal) ]] ||
  { echo 'STOP: 工作区不干净，先保留本地文件'; exit 1; }
git diff --quiet 6d3db42e2b0b7b9b397e3c47e562a38f8bf47b8c -- apps/server ||
  { echo 'STOP: Server 源码与已审查版本不同'; exit 1; }
[[ -f apps/server/gradlew ]]
repo=$(pwd -P)
work=$(mktemp -d "$HOME/lanveriq-pf01-v30.XXXXXXXX")
echo "Private backup directory: $work"
docker_local() { /usr/bin/docker --host unix:///var/run/docker.sock "$@"; }
cid=$(docker_local inspect -f '{{.Id}}' spark-postgres)
[[ $cid =~ ^[a-f0-9]{64}$ ]]
[[ $(docker_local inspect -f '{{.Name}}|{{.State.Running}}' "$cid") == '/spark-postgres|true' ]]
[[ $(docker_local port "$cid" 5432/tcp) == '127.0.0.1:5432' ]]
image=$(docker_local inspect -f '{{.Image}}' "$cid")
[[ $image =~ ^sha256:[a-f0-9]{64}$ ]]
# 使用现有 Docker 内本地管理员连接，不读取密码或业务明文到终端。
sql() {
  local c=$1 user=$2 statement=$3
  docker_local exec -e 'PGOPTIONS=-c default_transaction_read_only=on -c statement_timeout=10000 -c lock_timeout=1000' \
    "$c" psql -X -w -qAt -v ON_ERROR_STOP=1 -U "$user" -d lanveriq \
    -c "BEGIN READ ONLY; $statement; COMMIT"
}
history() {
  sql "$1" "$2" "SELECT max(version::integer),count(*) FILTER (WHERE NOT success),count(*) FILTER (WHERE version IN ('31','32','33','34') AND success),to_regclass('public.development_enrollment_close_receipts') IS NOT NULL FROM public.flyway_schema_history WHERE version IS NULL OR version ~ '^[0-9]+$'"
}
idle() {
  [[ $(sql "$cid" root "SELECT count(*)=0 FROM pg_stat_activity WHERE datname=current_database() AND backend_type='client backend' AND pid<>pg_backend_pid()") == t ]] ||
    { echo 'STOP: 仍有数据库客户端；停止 Lanveriq 写入端，不自动杀进程'; exit 1; }
}
snapshot() {
  # 比较原 public 表的逐行 SHA256（稳定排序），不输出明文行。
  # 迁移新增的两个 nullable 归属字段和新收据表单独核对。
  docker_local exec -i -e 'PGOPTIONS=-c default_transaction_read_only=on -c statement_timeout=60000 -c lock_timeout=1000' \
    "$1" psql -X -w -qAt -v ON_ERROR_STOP=1 -U "$2" -d lanveriq <<'SQL'
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL timezone='UTC';
SET LOCAL datestyle='ISO, YMD';
SET LOCAL bytea_output='hex';
SET LOCAL extra_float_digits=3;
SELECT format('SELECT %L; SELECT encode(sha256(convert_to((%s)::text,''UTF8'')),''hex'') FROM %I.%I t ORDER BY 1;',
 'table:'||tablename,
 CASE tablename WHEN 'enrollment_tokens' THEN 'to_jsonb(t)-''development_approval_id'''
 WHEN 'devices' THEN 'to_jsonb(t)-''development_pair_approval_id'''
 ELSE 'to_jsonb(t)' END, schemaname,tablename)
FROM pg_tables
WHERE schemaname='public' AND tablename NOT IN
 ('flyway_schema_history','development_enrollment_approval_claims',
 'development_enrollment_issue_receipts','development_enrollment_pair_receipts',
 'development_enrollment_lifecycle_receipts','development_enrollment_close_receipts')
ORDER BY tablename COLLATE "C"
\gexec
COMMIT;
SQL
}
[[ $(sql "$cid" root "SELECT current_database()='lanveriq' AND current_setting('server_version_num')::int BETWEEN 180000 AND 189999 AND EXISTS(SELECT 1 FROM pg_database WHERE datname=current_database() AND pg_get_userbyid(datdba)='lanveriq')") == t ]]
[[ $(history "$cid" root) == '30|0|0|f' ]]
[[ $(sql "$cid" root "SELECT count(*)=1 AND count(*) FILTER (WHERE extname='plpgsql' AND extversion='1.0')=1 FROM pg_extension") == t ]]
[[ $(sql "$cid" root "SELECT to_regclass('public.spatial_ref_sys') IS NULL") == t ]]
[[ $(sql "$cid" root "SELECT pg_database_size(current_database())<=268435456") == t ]] ||
  { echo 'STOP: 数据库超过本次临时内存恢复范围'; exit 1; }
idle
echo 'PASS: V30 baseline; no other client observed'
# 既有归档默认只用于恢复复验；显式续跑须通过额外完整逻辑内容比较。
if [[ -n $source_archive ]]; then
  stage=existing_archive
  [[ -d $source_archive && ! -L $source_archive && -O $source_archive ]]
  [[ $(stat -c %a "$source_archive") == 700 ]]
  for f in lanveriq-v30.dump lanveriq-v30.dump.sha256 original.rows.sha256; do
    [[ -s "$source_archive/$f" && -f "$source_archive/$f" && ! -L "$source_archive/$f" && -O "$source_archive/$f" ]]
    [[ $(stat -c %a "$source_archive/$f") == 600 ]]
  done
  archive="$source_archive/lanveriq-v30.dump"
  [[ $(cd "$source_archive" && sha256sum lanveriq-v30.dump) == "$(cat "$source_archive/lanveriq-v30.dump.sha256")" ]]
  idle
  snapshot "$cid" root >"$work/original.rows.sha256" 2>"$work/snapshot.log"
  cmp -s "$source_archive/original.rows.sha256" "$work/original.rows.sha256"
  echo 'PASS: existing archive checksum and current V30 public rows match original evidence'
  if [[ $resume == true ]]; then
    stage=resume_evidence
    for f in restored.rows.sha256 pre-migration.rows.sha256 archive.toc; do
      [[ -s "$source_archive/$f" && -f "$source_archive/$f" && ! -L "$source_archive/$f" && -O "$source_archive/$f" ]]
      [[ $(stat -c %a "$source_archive/$f") == 600 ]]
    done
    [[ -f "$source_archive/migrate.log" && ! -L "$source_archive/migrate.log" && -O "$source_archive/migrate.log" && ! -s "$source_archive/migrate.log" ]]
    cmp -s "$source_archive/original.rows.sha256" "$source_archive/restored.rows.sha256"
    cmp -s "$source_archive/original.rows.sha256" "$source_archive/pre-migration.rows.sha256"
    stage=resume_build
    (cd apps/server && ./gradlew --no-daemon bootJar) >"$work/build.log" 2>&1
    jar="$repo/apps/server/build/libs/lanveriq-server-0.1.0-SNAPSHOT.jar"
    [[ -f $jar ]]
    java_bin=$(command -v java)
    [[ $("$java_bin" -version 2>&1) == *'version "25'* ]]
    stage=resume_archive_equivalence
    idle
    # 仅比较、不执行 SQL。固定 restrict key 消除 pg_restore 随机输出差异。
    old_hash=$(docker_local exec -i "$cid" pg_restore --restrict-key=PF01CompareOnly -f - <"$archive" 2>"$work/old-archive-compare.log" | sha256sum)
    live_hash=$(docker_local exec -e 'PGOPTIONS=-c default_transaction_read_only=on -c lock_timeout=1000' "$cid" pg_dump -w -U root -d lanveriq --format=custom 2>"$work/live-dump-compare.log" | docker_local exec -i "$cid" pg_restore --restrict-key=PF01CompareOnly -f - 2>"$work/live-archive-compare.log" | sha256sum)
    [[ $old_hash == "$live_hash" ]] || { echo 'STOP: verified archive differs from current logical dump; no migration'; exit 1; }
    echo 'PASS: existing verified archive matches current full logical dump'
  fi
else
  stage=build
  (cd apps/server && ./gradlew --no-daemon bootJar) >"$work/build.log" 2>&1
  jar="$repo/apps/server/build/libs/lanveriq-server-0.1.0-SNAPSHOT.jar"
  [[ -f $jar ]]
  java_bin=$(command -v java)
  [[ $("$java_bin" -version 2>&1) == *'version "25'* ]] ||
    { echo 'STOP: 请使用现有 Java 25 环境'; exit 1; }
  stage=backup
  idle
  snapshot "$cid" root >"$work/original.rows.sha256" 2>"$work/snapshot.log"
  archive="$work/lanveriq-v30.dump"
  docker_local exec -e 'PGOPTIONS=-c default_transaction_read_only=on -c lock_timeout=1000' \
    "$cid" pg_dump -w -U root -d lanveriq --format=custom >"$archive" 2>"$work/dump.log"
  [[ -s $archive ]]
  (cd "$work" && sha256sum lanveriq-v30.dump >lanveriq-v30.dump.sha256 && sha256sum -c lanveriq-v30.dump.sha256)
fi
stage=archive_toc
docker_local exec -i "$cid" pg_restore --list <"$archive" >"$work/archive.toc" 2>"$work/toc.log"
if grep -Eq ' EXTENSION - postgis([[:space:]]|$)' "$work/archive.toc"; then
  echo 'STOP: unexpected PostGIS archive extension'; exit 1
fi
if [[ $resume == false ]]; then
stage=restore_container
# 一次性无网络、无宿主 bind、PG18 数据全部在 tmpfs；不新建持久数据库。
restore_id=$(docker_local create --pull=never --network none \
  --name "lanveriq-pf01-restore-$(basename "$work" | sed 's/.*\.//')" \
  --security-opt no-new-privileges \
  --tmpfs /var/lib/postgresql:rw,nosuid,nodev,noexec,size=1g \
  -e POSTGRES_DB=pf01_bootstrap -e POSTGRES_USER=lanveriq \
  -e POSTGRES_HOST_AUTH_METHOD=trust "$image")
[[ $restore_id =~ ^[a-f0-9]{64}$ ]]
[[ $(docker_local inspect -f '{{.HostConfig.NetworkMode}}|{{.HostConfig.Privileged}}' "$restore_id") == 'none|false' ]]
[[ -z $(docker_local inspect -f '{{range .Mounts}}{{if ne .Type "tmpfs"}}unexpected{{end}}{{end}}' "$restore_id") ]]
stage=restore_start
docker_local start "$restore_id" >/dev/null
ready=false
for _ in $(seq 1 60); do
  if docker_local exec "$restore_id" pg_isready -h 127.0.0.1 -U lanveriq -d pf01_bootstrap >/dev/null 2>&1; then ready=true; break; fi
  sleep 1
done
[[ $ready == true ]]
stage=restore_clean_database
# 只在已确认隔离的临时容器创建目标库，绝不使用镜像自动初始化的业务库。
docker_local exec "$restore_id" createdb -w -U lanveriq --maintenance-db=pf01_bootstrap --template=template0 lanveriq >"$work/restore-create.log" 2>&1
[[ $(sql "$restore_id" lanveriq "SELECT count(*)=1 AND count(*) FILTER (WHERE extname='plpgsql' AND extversion='1.0')=1 FROM pg_extension") == t ]]
[[ $(sql "$restore_id" lanveriq "SELECT count(*)=0 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public'") == t ]]
echo 'PASS: isolated template0 target has no public relations or PostGIS'
stage=restore_archive
docker_local exec -i "$restore_id" pg_restore -w -U lanveriq -d lanveriq \
  --no-owner --no-privileges --exit-on-error --single-transaction \
  <"$archive" >"$work/restore.log" 2>&1
stage=restore_compare
[[ $(sql "$restore_id" lanveriq "SELECT count(*)=1 AND count(*) FILTER (WHERE extname='plpgsql' AND extversion='1.0')=1 FROM pg_extension") == t ]]
[[ $(history "$restore_id" lanveriq) == '30|0|0|f' ]]
snapshot "$restore_id" lanveriq >"$work/restored.rows.sha256" 2>"$work/restored-snapshot.log"
cmp -s "$work/original.rows.sha256" "$work/restored.rows.sha256"
stage=restore_cleanup
docker_local rm -f -v "$restore_id" >/dev/null
restore_id=''
echo 'PASS: actual temporary restore, V30 history and original public rows match; temporary container removed'
fi
# 数据恢复检查不等于 ACL/外部保管/G-08 验收。
stage=pre_migration_recheck
idle
snapshot "$cid" root >"$work/pre-migration.rows.sha256" 2>"$work/pre-migration.log"
cmp -s "$work/original.rows.sha256" "$work/pre-migration.rows.sha256"
[[ $(history "$cid" root) == '30|0|0|f' ]]
if [[ -n $source_archive ]]; then
  [[ $(cd "$source_archive" && sha256sum lanveriq-v30.dump) == "$(cat "$source_archive/lanveriq-v30.dump.sha256")" ]]
  if [[ $resume == false ]]; then
    echo 'PF01_RESTORE_RECHECK=PASS; MIGRATION=NOT_RUN'
    exit 0
  fi
else
  (cd "$work" && sha256sum -c lanveriq-v30.dump.sha256)
fi
stage=migration
# 仅受审已构建 jar；净化继承环境，dev + 非 Web，业务保持关闭。
# 只提示一次现有 schema owner 密码，隐藏输入、不写文件、不进 argv。
echo 'Backup and isolated recovery verified. Applying V31-V34 only.'
if (
  cd "$work"
  env -i HOME="$HOME" PATH="$PATH" bash -c '
    printf "现有 lanveriq PostgreSQL 密码（隐藏）: " >/dev/tty
    if ! IFS= read -rs LANVERIQ_DB_PASSWORD </dev/tty; then
      printf "\n" >/dev/tty
      echo "STOP: PASSWORD_READ_FAILED" >&2
      echo "STOP: PASSWORD_READ_FAILED" >/dev/tty
      exit 21
    fi
    printf "\n" >/dev/tty
    if [[ -z $LANVERIQ_DB_PASSWORD ]]; then
      echo "STOP: PASSWORD_EMPTY" >&2
      echo "STOP: PASSWORD_EMPTY" >/dev/tty
      exit 22
    fi
    export LANVERIQ_DB_PASSWORD
    echo "PASS: PASSWORD_INPUT; JAVA_LAUNCH_ATTEMPT" >&2
    echo "PASS: PASSWORD_INPUT; JAVA_LAUNCH_ATTEMPT" >/dev/tty
    exec timeout --signal=TERM --kill-after=15s 240s "$@"
  ' _ "$java_bin" -jar "$jar" \
    --spring.profiles.active=dev \
    --spring.config.location=classpath:/application.yml \
    --spring.datasource.url=jdbc:postgresql://127.0.0.1:5432/lanveriq \
    --spring.datasource.username=lanveriq \
    --spring.main.web-application-type=none \
    --spring.main.keep-alive=false \
    --spring.flyway.enabled=true \
    --spring.flyway.target=34 \
    --spring.flyway.group=true \
    --spring.flyway.clean-disabled=true \
    --spring.flyway.baseline-on-migrate=false \
    --spring.flyway.out-of-order=false \
    --spring.flyway.validate-on-migrate=true \
    --spring.sql.init.mode=never \
    --spring.jpa.hibernate.ddl-auto=validate \
    '--spring.datasource.hikari.data-source-properties.options=-c lock_timeout=5000 -c statement_timeout=120000' \
    --lanveriq.bootstrap.enabled=false \
    --lanveriq.local-enrollment.enabled=false \
    --lanveriq.enrollment.development-http-enabled=false \
    --lanveriq.enrollment.development-close-enabled=false \
    --lanveriq.enrollment.console-http-enabled=false \
    --lanveriq.enrollment.pairing-http-enabled=false \
    --lanveriq.console.auth.enabled=false \
    --lanveriq.redis.enabled=false \
    --lanveriq.remote.enabled=false
) >"$work/migrate.log" 2>&1; then
  echo 'PASS: migration process exited successfully'
else
  rc=$?
  echo "STOP: MIGRATION_EXIT_CODE=$rc"
  echo "MIGRATION_LOG_BYTES=$(stat -c %s "$work/migrate.log")"
  exit "$rc"
fi
stage=post_migration_verify
idle
[[ $(history "$cid" root) == '34|0|4|t' ]]
[[ $(sql "$cid" root "SELECT (SELECT count(*) FROM development_enrollment_approval_claims)+(SELECT count(*) FROM development_enrollment_issue_receipts)+(SELECT count(*) FROM development_enrollment_pair_receipts)+(SELECT count(*) FROM development_enrollment_lifecycle_receipts)+(SELECT count(*) FROM development_enrollment_close_receipts)+(SELECT count(*) FROM enrollment_tokens WHERE development_approval_id IS NOT NULL)+(SELECT count(*) FROM devices WHERE development_pair_approval_id IS NOT NULL)") == 0 ]]
snapshot "$cid" root >"$work/post-migration.rows.sha256" 2>"$work/post-migration.log"
cmp -s "$work/original.rows.sha256" "$work/post-migration.rows.sha256"
echo 'PASS: V31-V34 applied; zero failed migrations; new development records empty'
echo 'PASS: original public business rows unchanged; no existing identity/PKI paths touched'
echo 'PF01_LOCAL_MIGRATION=PASS'
echo 'Production/release OFF; independent role/trust/registration NOT_AUTHORIZED'
PF01
```

仅回传终端 PASS/STOP 标记（私有路径可脱敏）；不要发 dump、行摘要、日志原文、密码或证书。若 STOP，先确认已应用版本及实际状态；不执行 Flyway repair/clean、不手动改历史、不原地覆盖恢复，不自行重跑。仅 `PF01_LOCAL_MIGRATION=PASS` 成功后再运行原 `tools/check.py pf01-preflight --local`，继续独立角色/PKI 的单独授权。工程 G-08 保持 OPEN。

## PF-01 V35 独立部署前置（待单独批准）

现行默认 Flyway target=34；维护者已报告 V35 宿主限定迁移 PASS（d04dcb50），不再执行迁移。标题保留既有链接；以下原执行卡与命令为历史证据，不是当前操作许可。实际角色/信任/注册仍未授权。复用唯一 lanveriq PostgreSQL 18、原私有备份与恢复流程；不新增持久库、Redis 或工具。

- **迁移单独批准前：** 固定已通过相应 CI 的源码和 V35 文件 SHA；确认 V34 历史、无失败、schema public、pf01_authority 尚不存在，核对实际 DB/schema owner、现行登录角色及有效 ACL/成员关系、16 表的所有权/RLS/策略、触发器和原业务行基线。V35 创建 schema、四个新表、函数及 public 触发器，不建立登录角色、不写旧业务行；创建 schema 需要受审迁移身份具备 DB CREATE，不能授给 runtime/approver/arbiter。现有策略或角色/权限不明即 STOP，不静默合并。迁移锁/耗时、老数据兼容仍需在隔离恢复库验证。
- **恢复验证：** 停止实际写者，制作新鲜私有完整逻辑归档并校验 SHA/TOC；在单次无网络的同版本临时环境实际恢复并核对业务行、schema、序列、所有权、ACL、角色成员关系与 RLS 元数据。原先 V34 行摘要恢复证据不等于本次 ACL 恢复证据。全局角色及密码摘要如需保留仅限授权者本机受保护归档，不进 Git 或聊天；逻辑恢复到不同集群的 role OID 可能变化，尤其 V35 scope 记录绑定 OID，不允许按旧 OID 盲目恢复权限或重绑。V35 前恢复与后续已配置 authority 的灾备是不同边界。
- **历史迁移验收要求（2026-12-05 已获限定批准且实际 PASS）：** 先在临时恢复库以受审 schema/DB owner 验证 V34→V35、真实 Flyway validate、锁及旧角色兼容；仅确认后才允许单次实际 migration-only non-web 显式 target35（普通启动仍保持 target34，所有业务/issuer/Redis/远控开关 OFF）。核对 V35 唯一成功、零失败、新 authority 四表为空、原 public 业务数据不变、既有 ACL/身份/PKI 未扩大或覆盖。不得把迁移成功当作独立运行就绪；禁止 repair/clean、手工篡改 Flyway 历史或原地覆盖恢复。失败保留私有归档及诊断，停止并重新审查。
- **独立配置另行批准：** 根据现有 V35 install_scope_policies 与同角色 PG18 测试审核具体最小列 ACL、具名旧角色兼容和无继承/成员关系的独立 LOGIN runtime、LOGIN approver、NOLOGIN arbiter；只给 arbiter 受审固定 SECURITY DEFINER 函数所有权与所需读/插入权限，临时 schema CREATE 必须撤回；审批者仅固定 publish/revoke EXECUTE，不给任意 DML；独立用户/组及运行者只见本范围，真实认证必要的 password_hash 仅在已核验精确 users RLS 后授予独立 runtime。禁止复制 CI 凭据或将测试 SQL 直接部署。真实连接、跨范围拒绝、lock-only、审计、任意宽权限/成员关系拒绝、原角色兼容及 ready() 必须分别验证；ready() 不是任意策略正确性的完整证明。后续独立 PKI、OS/checkout、TLS、实际签署/注册/关闭仍按 ACTIVE PLAN 单独授权。

**集中审批/交付顺序（2026-12-05）：** 58586b0f 必需 PG18/compile/Batch A 因测试编译失败；a168ccbe 最终 6/6 SUCCESS（PG18 #47481572362、Batch A #47481572380）。已固定功能 SHA `a168ccbea9171797566d354c38f7ff2e747185a2`；V35 源码 Git blob `d8b42c7dd8d49cde33f2bc9d6a3b489f64d7ae9e`（非归档 SHA256）。下一步单独批准本次 V34 备份、临时恢复及 V35 migration-only；角色配置、独立 OS/PKI/TLS 和业务写入分别授权，不把迁移批准扩展到 grants、签发、注册。临时恢复需保留原对象所有者与具名旧角色的 ACL/RLS 语义，不能用 --no-owner/--no-acl 的恢复结果证明权限等价；若所需角色定义不能安全隔离复现则 STOP。迁移后还须在临时恢复库验证计划使用的正常启动配置与 V35 兼容（保持业务 OFF），未通过前不得恢复写者或自行更改默认 Flyway target。故障时停止写入、保存失败状态与归档，恢复方案须另获批准；禁止自动原地覆盖、任意 OID 重绑或复用过期批准。既有 V30→V34 操作块已完成，不得直接重跑或简单替换版本号。

### 本机操作交付卡（历史已完成；只限 V35，不是权限或签发授权）

**已完成，不得重复执行本节任何迁移命令。**

**批准范围：** 在现有单一持久数据库 lanveriq 上停止其写入端，建立私有 V34 新鲜归档并在一次性隔离 PG18.7 环境完成恢复及 V35 迁移预演；全部前置 PASS 后，才可使用同一受审 jar/迁移身份执行一次实际 V34→V35。保留原 Agent SQLite、身份、证书、Caddy 与其他项目数据库；不安装软件、不改变信任、不建立持久第二库、不授予角色权限。任一 STOP 不自动续跑，实际恢复覆盖/角色配置另行批准。

| 顺序 | 具体操作及证据 | 拒绝条件 |
| --- | --- | --- |
| 1. 固定源和停写 | 审核 clean main 与功能 SHA 的 apps/server 无差异；git hash-object 核对 V35 blob；沿用 Java25/Gradle bootJar 与已有私有 Docker socket。停止仅 Lanveriq 的 Web/Server/Agent 写入会话，独立核验 PG18.7、127.0.0.1 绑定、实际 DB/schema owner、Flyway V34 唯一成功/零失败、authority schema 不存在。已有只读报告不必另行重复，必要检查纳入同一备份窗口。 | 未知写者、非预期版本/镜像、原工作树变更、角色或权限范围不清。 |
| 2. 新鲜归档 | umask 077、全新私有目录；原生 pg_dump -Fc，记录 pg_restore --list 与 sha256sum；同时保留全 public 行内容摘要、schema/sequence/owner、数据库/对象/列 ACL、角色属性和成员关系、16 表 RLS/策略及 trigger 基线。以 pg_roles 等无密码目录核对本库 owner/ACL 依赖角色；不导出共享集群所有角色密码，不把私有元数据发给聊天或 CI。 | 归档/摘要不完整、存在不明对象/角色/外部依赖、无法维持停写。 |
| 3. 隔离恢复 | 沿用现有同镜像、network none、无宿主数据挂载的临时恢复容器，从 template0 建库。由审核者按第2步具名角色依赖在临时实例复现所需角色属性与成员关系；密码独立生成且仅临时使用；明确核对数据库 owner、数据库级 ACL 与对象 ACL（不使用 --no-owner/--no-acl 作为权限等价证明），pg_restore --exit-on-error --single-transaction；逐项比对 V34 schema、行、序列、所有权、ACL、RLS、角色语义及原普通角色可用性。 | 无法安全复现所需角色或任何差异；不能以数量一致替代完整语义。 |
| 4. 隔离迁移预演 | 使用同一已审查 jar、临时 schema/DB owner、非 Web 启动、显式 target35。临时 Java 执行端须只连接恢复库（可用已审核本地 Java25 OCI 镜像加入临时 PG 容器网络命名空间、只读 jar 挂载、无宿主配置/密钥挂载；无合适环境则 STOP）。实际 Flyway validate、V35唯一成功、authority四表空、原业务行/ACL/序列一致；检查新增 trigger、迁移锁等待与耗时，以及既有正常启动配置兼容性，业务均 OFF。 | 任何失败、超时、已有角色语义改变、默认 target34 的启动兼容性未验证。 |
| 5. 持久库单次迁移 | 重新核验停写、V34、归档及当前完整逻辑基线一致；在受审本机非 Web jar 使用明确已核验 owner、仅显式 target35；不把密码置于 argv/Git/聊天，不修改默认配置。执行后核对相同 V35/四表/业务行/ACL/序列/trigger 证据，原身份/PKI/SQLite 未操作；尚不恢复写者。 | 任何异常保留归档、私有日志和实际 Flyway 状态；不得 repair/clean、手改历史、自动重试或原地覆盖。 |
| 6. 交接 | 仅报告各阶段 PASS/STOP、V34/V35/失败数、原业务与权限是否一致、临时环境清理及原身份保护结论；不提供敏感值。下一批才审批实际最小权限、独立运行身份和 TLS 材料。 | 任一阶段 NOT RUN/FAIL 不标迁移 PASS 或 PF-01 DONE。 |

已有 V30→V34 命令块只保留历史，不能简单替换版本。新鲜归档原生入口（仅批准且确认停写、实际容器和访问身份后，以下为操作片段，不是完整执行脚本）：

```bash
umask 077
work=$(mktemp -d "${XDG_STATE_HOME:-$HOME/.local/state}/lanveriq-pf01-v35.XXXXXXXX")
/usr/bin/docker --host unix:///var/run/docker.sock exec \
  -e 'PGOPTIONS=-c default_transaction_read_only=on -c lock_timeout=1000' \
  spark-postgres pg_dump -w -U root -d lanveriq --format=custom >"$work/lanveriq-v34.dump"
/usr/bin/docker --host unix:///var/run/docker.sock exec -i spark-postgres \
  pg_restore --list <"$work/lanveriq-v34.dump" >"$work/archive.toc"
(cd "$work" && sha256sum lanveriq-v34.dump >lanveriq-v34.dump.sha256 && sha256sum -c lanveriq-v34.dump.sha256)
```

使用上述片段前确认 XDG state 父目录为可信的绝对私有路径且存在、spark-postgres/root 与现有实际环境匹配；每条命令失败立即停止，归档不可覆盖。归档生成不代表可恢复。第4/5步沿用既有原应用入口的 flags：spring.profiles.active=dev、spring.config.location=classpath:/application.yml、spring.main.web-application-type=none、spring.main.keep-alive=false、spring.flyway.enabled=true、spring.flyway.target=35、spring.flyway.group=true、clean-disabled=true、baseline-on-migrate=false、out-of-order=false、validate-on-migrate=true、spring.sql.init.mode=never、spring.jpa.hibernate.ddl-auto=validate；显式关闭全部业务、issuer、Redis/远控并设置有界 lock_timeout/statement_timeout。实际 JDBC 地址、登录角色及隔离 Java 启动方式按下方批准操作的固定本机拓扑核对；不符合即 STOP。以上为历史操作要求；实际迁移及恢复结论见本节末尾。当前仍 PF-01 BLOCKED，G-05 FROZEN，PF-02 未开始；生产及正式发行 OFF。

### 已批准的一次本机 V35 操作（2026-12-05）

维护者已明确批准本机唯一 PostgreSQL 的新鲜 V34 备份、一次性隔离恢复、所有权与 ACL/RLS 验证，全部前置 PASS 后执行一次 V34→V35。**已实际 PASS，仅保留历史，不得再执行下方操作块。** 实际运行角色、审批角色、PKI、注册、信任变更不在授权内；临时容器内仅为恢复而复现已有角色，不是宿主角色授权。G-05 FROZEN、PF-02 NOT STARTED、生产及正式发行 OFF。

**执行前：** 在已同步、干净的 main 仓库根目录，以现有普通开发用户停止 Lanveriq 自己的 Server/Agent/Web 写入端并保持停止；不停止共享 PostgreSQL/Redis 或其他项目，不修改 Caddy、设备身份、SQLite、PKI。下面仅支持原已验本机 `spark-postgres`、PG18.7、127.0.0.1:5432、`root` 只读管理员与 `lanveriq` 迁移 owner、无额外角色依赖/成员关系/已有 RLS/自定义 schema/外部表/大型对象，数据库 ≤256MiB。若实际不同必须 STOP 后审查，不能删掉检查或扩大角色权限。临时恢复保留对象所有者与 ACL；数据库创建/数据库级权限从原归档 TOC 单独恢复，然后其余对象单事务恢复，完整 schema（含数据库 owner/ACL）、角色属性及行/序列/旧历史逐一比较。既有角色密码不导出，临时角色无真实密码，隔离 PostgreSQL 仅 loopback trust。为了复用现有 Java25 而不下载镜像/开放端口，短暂使用现有 sudo 的 nsenter 加入临时容器仅 loopback 的网络命名空间，runuser 降权为原非 root UID 执行同一 jar；不执行 root checkout、不安装软件、不修改 sudo/OS 配置。缺少现成命令/授权则 STOP。原普通 target34 配置的非 Web 启动兼容性在隔离 V35 实库先验证（非实际 HTTP/四端启动验收），不允许放宽 Flyway validate；不擅自改默认 target。原 DB 密码只在最后一次隐藏输入，不进 argv、日志或 Git。归档/日志保留在私有 XDG state 目录，仅回传 PASS/STOP 脱敏行。此为已完成的历史受审操作方案；此前任何 STOP 保留所有写者停止状态，不自行重试/恢复。不要重复旧 V30→V34 块。

以下为单个 Bash 操作块，先阅读，再完整复制执行（不要以 root 执行）。没有新建项目工具或持久数据库：

```bash
# PF01_V35_BEGIN
set -Eeuo pipefail
umask 077
stage=preflight
restore_id=''
restore_name=''
work=''
resume=false
if [[ $# == 1 && $1 == --resume-backup ]]; then resume=true; elif [[ $# != 0 ]]; then exit 2; fi
docker_local() { /usr/bin/docker --host unix:///var/run/docker.sock "$@"; }
cleanup() {
  local rc=$?
  trap - EXIT
  if [[ -n $restore_id ]]; then
    if [[ $restore_id =~ ^[a-f0-9]{64}$ && $restore_id != "${cid:-}" && -n $restore_name ]] &&
       [[ $(docker_local inspect -f '{{.Name}}|{{.HostConfig.NetworkMode}}' "$restore_id") == "/$restore_name|none" ]]; then
      docker_local rm -f -v "$restore_id" >/dev/null || { echo 'STOP: isolated container cleanup'; rc=1; }
    else
      echo 'STOP: temporary container identity not confirmed; no container removed'
      rc=1
    fi
  fi
  if (( rc != 0 )); then
    printf 'STOP: stage=%s; keep private backup/logs; no retry or restore over live DB\n' "$stage"
  else
    echo 'PASS: isolated container removed; backup retained'
    echo 'PF01_V35_LOCAL_MIGRATION=PASS'
  fi
  exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
[[ $(id -u) != 0 && ! -v CI && ! -v GITHUB_ACTIONS ]]
[[ $(git branch --show-current) == main ]]
[[ -z $(git --no-optional-locks status --porcelain=v1 --untracked-files=normal) ]]
base=a168ccbea9171797566d354c38f7ff2e747185a2
git diff --quiet "$base" -- apps/server
[[ $(git hash-object apps/server/src/main/resources/db/migration/V35__bind_independent_development_authority.sql) == d8b42c7dd8d49cde33f2bc9d6a3b489f64d7ae9e ]]
repo=$(pwd -P)
java_bin=$(readlink -f "$(command -v java)")
[[ $("$java_bin" -version 2>&1) == *'version "25'* ]]
owner=$(id -un)
[[ -x /usr/bin/nsenter && -x /usr/sbin/runuser && -x /usr/sbin/ip && -x /usr/bin/timeout ]]
cid=$(docker_local inspect -f '{{.Id}}' spark-postgres)
[[ $cid =~ ^[a-f0-9]{64}$ ]]
[[ $(docker_local inspect -f '{{.Name}}|{{.State.Running}}' "$cid") == '/spark-postgres|true' ]]
[[ $(docker_local port "$cid" 5432/tcp) == '127.0.0.1:5432' ]]
image=$(docker_local inspect -f '{{.Image}}' "$cid")
[[ $image =~ ^sha256:[a-f0-9]{64}$ ]]
# All catalog queries use an explicitly read-only connection.
sql() {
  docker_local exec -e 'PGOPTIONS=-c default_transaction_read_only=on -c statement_timeout=10000 -c lock_timeout=1000' \
    "$1" psql -X -w -qAt -v ON_ERROR_STOP=1 -U root -d lanveriq -c "$2"
}
idle() {
  [[ $(sql "$cid" "SELECT count(*)=0 FROM pg_stat_activity WHERE datname=current_database() AND backend_type='client backend' AND pid<>pg_backend_pid()") == t ]]
}
history() {
  sql "$1" "SELECT max(version::int),count(*) FILTER(WHERE NOT success),count(*) FILTER(WHERE version='35' AND success) FROM public.flyway_schema_history"
}
# Only the known two-role local topology is supported by this execution block.
# Do not export cluster-wide roles/passwords or silently omit unknown ACL roles.
role_boundary() {
  sql "$1" "SELECT
    EXISTS(SELECT 1 FROM pg_roles WHERE rolname='root' AND rolsuper AND rolcanlogin)
    AND EXISTS(SELECT 1 FROM pg_roles WHERE rolname='lanveriq' AND rolcanlogin AND NOT rolsuper AND NOT rolcreaterole AND NOT rolcreatedb AND NOT rolreplication AND NOT rolbypassrls AND rolconnlimit=-1 AND rolvaliduntil IS NULL AND rolconfig IS NULL)
    AND NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='root' AND rolconfig IS NOT NULL)
    AND NOT EXISTS(SELECT 1 FROM pg_auth_members m JOIN pg_roles r ON r.oid=m.member OR r.oid=m.roleid WHERE r.rolname IN ('root','lanveriq'))
    AND NOT EXISTS(SELECT 1 FROM pg_db_role_setting s WHERE s.setdatabase=(SELECT oid FROM pg_database WHERE datname=current_database()) OR (s.setdatabase=0 AND s.setrole IN (0,'root'::regrole,'lanveriq'::regrole)))
    AND NOT EXISTS(SELECT 1 FROM pg_shdepend d JOIN pg_roles r ON r.oid=d.refobjid WHERE d.refclassid='pg_authid'::regclass AND (d.dbid=(SELECT oid FROM pg_database WHERE datname=current_database()) OR (d.dbid=0 AND d.classid='pg_database'::regclass AND d.objid=(SELECT oid FROM pg_database WHERE datname=current_database()))) AND r.rolname NOT IN ('root','lanveriq','pg_database_owner'))"
}
role_state() {
  sql "$1" "SELECT jsonb_build_array(rolname,rolsuper,rolinherit,rolcreaterole,rolcreatedb,rolcanlogin,rolreplication,rolbypassrls,rolconnlimit,rolvaliduntil,rolconfig) FROM pg_roles WHERE rolname IN ('root','lanveriq') ORDER BY rolname"
}
# Hash a fresh logical schema dump; fixed restrict key is for comparison only,
# never execute the comparison SQL. --create includes database owner/ACL.
schema_hash() {
  docker_local exec -e 'PGOPTIONS=-c default_transaction_read_only=on -c lock_timeout=1000' "$1" \
    pg_dump -w -U root -d lanveriq --schema-only --create --restrict-key=PF01CompareOnly | sha256sum
}
# Stable original-table row digests and sequence values. No row values printed.
rows() {
  docker_local exec -i -e 'PGOPTIONS=-c default_transaction_read_only=on -c statement_timeout=60000 -c lock_timeout=1000' \
    "$1" psql -X -w -qAt -v ON_ERROR_STOP=1 -U root -d lanveriq <<'SQL'
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL timezone='UTC';
SET LOCAL datestyle='ISO, YMD';
SET LOCAL bytea_output='hex';
SET LOCAL extra_float_digits=3;
SELECT format('SELECT %L; SELECT encode(sha256(convert_to(to_jsonb(t)::text,''UTF8'')),''hex'') FROM %I.%I t ORDER BY 1;',
 'table:'||tablename,schemaname,tablename)
FROM pg_tables WHERE schemaname='public' AND tablename<>'flyway_schema_history'
ORDER BY tablename COLLATE "C"
\gexec
SELECT format('SELECT %L,last_value,is_called FROM %I.%I;',
 'sequence:'||sequencename,schemaname,sequencename)
FROM pg_sequences WHERE schemaname='public' ORDER BY sequencename COLLATE "C"
\gexec
COMMIT;
SQL
}
old_history() {
  sql "$1" "SELECT to_jsonb(t) FROM public.flyway_schema_history t WHERE version IS DISTINCT FROM '35' ORDER BY installed_rank"
}
# Compare cross-cluster schema definitions without treating TOC OIDs/order
# as schema semantics. The original raw hashes remain retained and compared
# strictly for same-cluster rechecks. Never execute the comparison SQL.
# PF-01 known PG18 dump/restore rendering change; no DDL execution.
# https://www.postgresql.org/message-id/1fa24f41862f214b44bcf94556db51c9946d28bd.camel@cybertec.at
saved_schema_dir=''
cast_equivalence() {
  [[ $(sql "$1" "SELECT count(*)=1 AND bool_and(castmethod='b' AND castfunc=0 AND castcontext='i') FROM pg_catalog.pg_cast WHERE castsource='pg_catalog.varchar'::regtype AND casttarget='pg_catalog.text'::regtype") == t ]]
}
compare_known_casts() {
  local left=$1 right=$2 reference=$3
  [[ -n $reference ]] || return 1
  python3 - "$left" "$right" "$reference" <<'PY'
import collections, pathlib, re, sys
# Only simple string constants in the one reviewed ANY(array cast) spelling.
# Consume quoted strings/identifiers before matching inside them. Never
# rewrite arbitrary SQL, function bodies, comments, casts, or whitespace.
literal = r"'[A-Za-z0-9_.:/+@ -]+'"
element = literal + r"::character varying"
legacy = r"= ANY \(\(ARRAY\[(?P<items>" + element + r"(?:, " + element + r")*)\]\)::text\[\]\)"
lexer = re.compile(legacy + r"""|'(?:''|[^'\\\r\n])*'|"(?:""|[^"\r\n])*" """.rstrip())
def transform(line):
    def rewrite(m):
        if m["items"] is None:
            return m[0]
        return "= ANY (ARRAY[" + ", ".join("(" + item + ")::text" for item in m["items"].split(", ")) + "])"
    return lexer.sub(rewrite, line), sum(m["items"] is not None for m in lexer.finditer(line))
def kind(line):
    if re.match(r"^[ \t]+CONSTRAINT [A-Za-z_][A-Za-z_0-9]* CHECK \(", line):
        return "check"
    if re.match(r"^CREATE UNIQUE INDEX [A-Za-z_][A-Za-z_0-9]* ON public\.[A-Za-z_][A-Za-z_0-9]* USING btree \(", line) and " WHERE " in line:
        return "index"
    return None
def collect(left, right):
    if len(left) != len(right):
        raise ValueError("LINE_COUNT")
    changed = collections.Counter()
    for a, b in zip(left, right):
        if a == b:
            continue
        k = kind(a)
        if not k or k != kind(b) or any(x in a or x in b for x in ("\\", "$", "--", "/*", "*/")):
            raise ValueError("UNREVIEWED_STATEMENT")
        x, n = transform(a)
        y, m = transform(b)
        # One exact rewrite per line; all remaining bytes (including
        # identifiers, literal values/order and surrounding logic) equal.
        if n+m != 1 or x != y:
            raise ValueError("UNREVIEWED_DEFINITION")
        changed[(k, x)] += 1
    return changed
def read(p):
    return pathlib.Path(p).read_bytes().decode("utf-8").splitlines(keepends=True)
def self_test():
    a = "    CONSTRAINT ck CHECK (((val)::text = ANY ((ARRAY['a'::character varying, 'b'::character varying])::text[])))\n"
    b = "    CONSTRAINT ck CHECK (((val)::text = ANY (ARRAY[('a'::character varying)::text, ('b'::character varying)::text])))\n"
    i = "CREATE UNIQUE INDEX ix ON public.foo USING btree (a, action) WHERE ((action)::text = ANY ((ARRAY['x'::character varying, 'y'::character varying])::text[]));\n"
    j = "CREATE UNIQUE INDEX ix ON public.foo USING btree (a, action) WHERE ((action)::text = ANY (ARRAY[('x'::character varying)::text, ('y'::character varying)::text]));\n"
    if collect([a,i],[b,j]) != collect([b,j],[a,i]) or len(collect([a,i],[b,j])) != 2:
        raise ValueError("SELFTEST_POSITIVE")
    for aa, bb in ((a,b.replace("'b'","'c'")), (a,b.replace("ck CHECK","other CHECK")),
        (a,b.replace("ANY","ALL")), (i,j.replace("UNIQUE ","")), (a,b.replace(")))",")) OR TRUE)")),
        (a,b.replace("('a'::character varying)::text, ('b'::character varying)::text","('b'::character varying)::text, ('a'::character varying)::text")),
        (a,a.replace("::text[]","::varchar[]"))):
        try:
            collect([aa],[bb])
        except ValueError:
            continue
        raise ValueError("SELFTEST_NEGATIVE")
    print("PASS: schema comparator synthetic positive/reverse and 7 negative cases")
try:
    self_test()
    ref = pathlib.Path(sys.argv[3])
    allowed = collect(read(ref/"v34_restore.left.sql"), read(ref/"v34_restore.right.sql"))
    counts = collections.Counter()
    for (k,_),n in allowed.items():
        counts[k] += n
    # Bind the exception to the actual owner-reported 16 line pairs.
    if counts != {"check":15, "index":1}:
        raise ValueError("REFERENCE_COUNT")
    actual = collect(read(sys.argv[1]), read(sys.argv[2]))
    if actual - allowed:
        raise ValueError("NEW_DEFINITION")
    print("PASS: exact reviewed varchar-array cast equivalence; check="+str(sum(n for (k,_),n in actual.items() if k=="check"))+" index="+str(sum(n for (k,_),n in actual.items() if k=="index")))
except (OSError, UnicodeError):
    print("STOP: SCHEMA_CAST_PROOF_INPUT")
    raise SystemExit(1)
except ValueError as e:
    print("STOP: SCHEMA_CAST_PROOF_"+str(e))
    raise SystemExit(1)
PY
}
compare_schema_pair() {
  local left=$1 right=$2 tag=$3 side db stem
  [[ $tag == v34_restore || $tag == v35_migrated ]]
  [[ $restore_id =~ ^[a-f0-9]{64}$ && $restore_id != "$cid" ]]
  [[ $(docker_local inspect -f '{{.Name}}|{{.HostConfig.NetworkMode}}|{{.State.Running}}' "$restore_id") == "/$restore_name|none|true" ]]
  for side in left right; do
    if [[ $side == left ]]; then db=$left; else db=$right; fi
    stem="/var/lib/postgresql/pf01-schema-$tag-$side"
    # Use identical pg_dump/pg_restore options for both sides. Preserve
    # all object definitions, database metadata, owners and privileges.
    docker_local exec -e 'PGOPTIONS=-c default_transaction_read_only=on -c lock_timeout=1000' "$db" \
      pg_dump -w -U root -d lanveriq --schema-only -Fc |
      docker_local exec -i "$restore_id" sh -c 'umask 077; cat >"$1"' _ "$stem.dump"
    docker_local exec "$restore_id" pg_restore --schema-only --create --list "$stem.dump" >"$work/$tag.$side.toc"
  done
  # Map the complete TOC descriptor to the archive-local ID, rejecting
  # duplicates or malformed rows. Ignore only the three archive/catalog
  # numeric identifiers. Require an identical nonempty object inventory.
  # Use the left archive's natural order for both script renders.
  python3 - "$work" "$tag" <<'PY'
import collections, pathlib, re, sys
work, tag = pathlib.Path(sys.argv[1]), sys.argv[2]
def inventory(side):
    result = {}
    for line in (work/f"{tag}.{side}.toc").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith(";"):
            continue
        m = re.fullmatch(r"([0-9]+); [0-9]+ [0-9]+ (.+)", line)
        if not m or m[2] in result:
            print("STOP: SCHEMA_TOC_AMBIGUOUS_OR_MALFORMED", flush=True)
            raise SystemExit(1)
        result[m[2]] = line
    if not result or not any(k.startswith("DATABASE - lanveriq ") for k in result):
        print("STOP: SCHEMA_TOC_DATABASE_MISSING", flush=True)
        raise SystemExit(1)
    return result
left, right = inventory("left"), inventory("right")
if left.keys() != right.keys():
    print(f"STOP: SCHEMA_OBJECT_INVENTORY_DIFF left_only={len(left.keys()-right.keys())} right_only={len(right.keys()-left.keys())}", flush=True)
    raise SystemExit(1)
for side, items in (("left",left),("right",right)):
    (work/f"{tag}.{side}.aligned.toc").write_text("".join(items[k]+"\n" for k in left),encoding="utf-8")
print("PASS: complete schema TOC inventory matches", flush=True)
PY
  for side in left right; do
    stem="/var/lib/postgresql/pf01-schema-$tag-$side"
    docker_local exec -i "$restore_id" sh -c 'umask 077; cat >"$1"' _ "$stem.toc" <"$work/$tag.$side.aligned.toc"
    # No -d/--dbname: pg_restore only renders SQL. The same restrict
    # key is comparison-only; never replay or disclose these files.
    docker_local exec "$restore_id" pg_restore --schema-only --create \
      --restrict-key=PF01CompareOnly --use-list="$stem.toc" -f - "$stem.dump" >"$work/$tag.$side.sql"
  done
  if ! cmp -s "$work/$tag.left.sql" "$work/$tag.right.sql"; then
    # Retain exact private SQL and a private diff, expose only categories
    # and counts so the next decision is based on actual differences.
    diff -u "$work/$tag.left.sql" "$work/$tag.right.sql" >"$work/$tag.private.diff" || [[ $? == 1 ]]
    # Check the real built-in binary cast in both clusters. A fallback
    # is allowed only for exact definitions from the retained evidence.
    if [[ -n $saved_schema_dir ]]; then
      cast_equivalence "$left"
      cast_equivalence "$right"
      if compare_known_casts "$work/$tag.left.sql" "$work/$tag.right.sql" "$saved_schema_dir"; then
        echo "PASS: complete aligned schema matches except reviewed equivalent casts ($tag)"
        return 0
      fi
    fi
    python3 - "$work/$tag.private.diff" <<'PY'
import collections, pathlib, re, sys
counts=collections.Counter()
for line in pathlib.Path(sys.argv[1]).read_text(encoding="utf-8",errors="replace").splitlines():
    if not line.startswith(("+","-")) or line.startswith(("+++","---")):
        continue
    body=line[1:].strip()
    if not body: kind="WHITESPACE"
    elif body.startswith("--"): kind="COMMENT"
    elif re.match(r"(?:CREATE|ALTER|COMMENT ON|SECURITY LABEL ON) DATABASE\b",body,re.I): kind="DATABASE"
    elif re.match(r"(?:GRANT|REVOKE|ALTER DEFAULT PRIVILEGES)\b",body,re.I): kind="ACL"
    elif re.match(r"(?:CREATE|ALTER)\s+(?:TABLE|INDEX|SEQUENCE|FUNCTION|PROCEDURE|TRIGGER|TYPE|SCHEMA|EXTENSION|POLICY)\b",body,re.I): kind="DDL"
    elif body.startswith(("SET ","\\connect","\\restrict","\\unrestrict")): kind="SESSION"
    else: kind="OTHER_SQL"
    counts[kind]+=1
print("STOP: SCHEMA_ALIGNED_SQL_DIFF "+",".join(f"{k}={v}" for k,v in sorted(counts.items())))
PY
    return 1
  fi
  echo "PASS: complete schema SQL matches after TOC alignment ($tag)"
}
# Pre/post snapshot of original owners, ACLs, RLS flags and existing triggers.
# Full schema hashes additionally compare all objects before/after rehearsal.
acl_state() {
  docker_local exec -i -e 'PGOPTIONS=-c default_transaction_read_only=on -c statement_timeout=10000' \
    "$1" psql -X -w -qAt -v ON_ERROR_STOP=1 -U root -d lanveriq <<'SQL'
WITH snap(v) AS (
 SELECT jsonb_build_array('db',datname,pg_get_userbyid(datdba),datacl::text) FROM pg_database WHERE datname=current_database()
 UNION ALL SELECT jsonb_build_array('schema',nspname,pg_get_userbyid(nspowner),nspacl::text) FROM pg_namespace WHERE nspname='public'
 UNION ALL SELECT jsonb_build_array('relation',c.relname,c.relkind,pg_get_userbyid(c.relowner),c.relacl::text,c.relrowsecurity,c.relforcerowsecurity) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public'
 UNION ALL SELECT jsonb_build_array('column',c.relname,a.attname,a.attacl::text) FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND a.attnum>0 AND NOT a.attisdropped
 UNION ALL SELECT jsonb_build_array('function',p.oid::regprocedure::text,pg_get_userbyid(p.proowner),p.proacl::text) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='public'
 UNION ALL SELECT jsonb_build_array('type',t.typname,pg_get_userbyid(t.typowner),t.typacl::text) FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace WHERE n.nspname='public'
 UNION ALL SELECT jsonb_build_array('default_acl',pg_get_userbyid(a.defaclrole),n.nspname,a.defaclobjtype,a.defaclacl::text) FROM pg_default_acl a LEFT JOIN pg_namespace n ON n.oid=a.defaclnamespace WHERE a.defaclnamespace=0 OR n.nspname='public'
 UNION ALL SELECT jsonb_build_array('trigger',c.relname,t.tgname,t.tgenabled,pg_get_triggerdef(t.oid)) FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid JOIN pg_namespace n ON n.oid=c.relnamespace JOIN pg_proc p ON p.oid=t.tgfoid JOIN pg_namespace f ON f.oid=p.pronamespace WHERE n.nspname='public' AND NOT t.tgisinternal AND f.nspname<>'pf01_authority'
)
SELECT v::text FROM snap ORDER BY v::text COLLATE "C";
SQL
}
no_existing_policies() {
  [[ $(sql "$1" "SELECT NOT EXISTS(SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND (c.relrowsecurity OR c.relforcerowsecurity OR EXISTS(SELECT 1 FROM pg_policy p WHERE p.polrelid=c.oid)))") == t ]]
}
[[ $(sql "$cid" "SELECT current_database()='lanveriq' AND current_setting('server_version_num')::int=180007 AND pg_get_userbyid(datdba)='lanveriq' AND dattablespace=(SELECT oid FROM pg_tablespace WHERE spcname='pg_default') FROM pg_database WHERE datname=current_database()") == t ]]
[[ $(sql "$cid" "SELECT current_setting('server_encoding')='UTF8' AND to_regnamespace('pf01_authority') IS NULL AND pg_database_size(current_database())<=268435456 AND (SELECT count(*)=1 AND count(*) FILTER(WHERE extname='plpgsql' AND extversion='1.0')=1 FROM pg_extension) AND NOT EXISTS(SELECT 1 FROM pg_namespace WHERE nspname !~ '^pg_' AND nspname NOT IN ('public','information_schema')) AND NOT EXISTS(SELECT 1 FROM pg_largeobject_metadata) AND NOT EXISTS(SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND (c.relkind IN ('f','m','p') OR c.reltablespace<>0))") == t ]]
[[ $(history "$cid") == '34|0|0' ]]
[[ $(sql "$cid" "SELECT count(*)=1 FROM public.flyway_schema_history WHERE version='34' AND success") == t ]]
[[ $(role_boundary "$cid") == t ]]
no_existing_policies "$cid"
idle
state_root=${XDG_STATE_HOME:-$HOME/.local/state}
[[ $state_root == /* && -d $state_root && ! -L $state_root && -O $state_root ]]
[[ $(realpath -e "$state_root") == "$state_root" ]]
source_work=''
if [[ $resume == true ]]; then
  # Only a single private backup-stage STOP candidate from the old block.
  # Do not guess between multiple archives, or resume any attempted migration.
  shopt -s nullglob
  candidates=()
  for d in "$state_root"/lanveriq-pf01-v35.*; do
    [[ -d $d && ! -L $d && -O $d && $(stat -c %a "$d") == 700 ]] || continue
    [[ -f "$d/database.toc" && ! -L "$d/database.toc" && ! -s "$d/database.toc" &&
       ! -e "$d/restore.log" && ! -e "$d/rehearsal.log" && ! -e "$d/migrate.log" ]] || continue
    candidates+=("$d")
  done
  [[ ${#candidates[@]} == 1 ]] || { echo 'STOP: unique backup-stage archive not found'; exit 1; }
  source_work=${candidates[0]}
  for f in lanveriq-v34.dump lanveriq-v34.dump.sha256 archive.toc roles.before acl.before rows.before history.before schema.before; do
    [[ -f "$source_work/$f" && ! -L "$source_work/$f" && -O "$source_work/$f" &&
       -s "$source_work/$f" && $(stat -c %a "$source_work/$f") == 600 &&
       $(stat -c %h "$source_work/$f") == 1 ]]
  done
  # A checksum file must name only the original archive, not another file.
  [[ $(cat "$source_work/lanveriq-v34.dump.sha256") =~ ^[a-f0-9]{64}\ \ lanveriq-v34\.dump$ ]]
  (cd "$source_work" && sha256sum -c lanveriq-v34.dump.sha256)
  [[ $(grep -Ec '^[0-9]+; [0-9]+ [0-9]+ DATABASE - lanveriq ' "$source_work/archive.toc" || true) == 0 ]]
  # Reuse the already retained private aligned SQL, not another experiment.
  # Bind it to the same original backup and the four matching restored
  # baselines; a prior attempted migration is never a candidate.
  schema_candidates=()
  for d in "$state_root"/lanveriq-pf01-v35.*; do
    [[ -d $d && ! -L $d && -O $d && $(stat -c %a "$d") == 700 ]] || continue
    [[ -s "$d/v34_restore.left.sql" && -s "$d/v34_restore.right.sql" &&
       -s "$d/v34_restore.private.diff" &&
       ! -e "$d/rehearsal.log" && ! -e "$d/ordinary-start.log" && ! -e "$d/migrate.log" ]] || continue
    schema_candidates+=("$d")
  done
  stage=retained_schema_precheck
  [[ ${#schema_candidates[@]} == 1 ]] || { echo 'STOP: unique prior schema evidence not found'; exit 1; }
  saved_schema_dir=${schema_candidates[0]}
  for f in v34_restore.left.sql v34_restore.right.sql v34_restore.private.diff lanveriq-v34.dump.sha256 roles.before acl.before rows.before history.before schema.before roles.restored acl.restored rows.restored history.restored; do
    [[ -f "$saved_schema_dir/$f" && ! -L "$saved_schema_dir/$f" && -O "$saved_schema_dir/$f" &&
       -s "$saved_schema_dir/$f" && $(stat -c %a "$saved_schema_dir/$f") == 600 &&
       $(stat -c %h "$saved_schema_dir/$f") == 1 ]]
  done
  cmp -s "$source_work/lanveriq-v34.dump.sha256" "$saved_schema_dir/lanveriq-v34.dump.sha256"
  for f in roles acl rows history schema; do cmp -s "$source_work/$f.before" "$saved_schema_dir/$f.before"; done
  for f in roles acl rows history; do cmp -s "$saved_schema_dir/$f.before" "$saved_schema_dir/$f.restored"; done
  cast_equivalence "$cid"
  compare_known_casts "$saved_schema_dir/v34_restore.left.sql" "$saved_schema_dir/v34_restore.right.sql" "$saved_schema_dir"
  echo 'PASS: retained schema proof verified before any container or migration'
fi
# Only after the retained proof succeeds, request the existing sudo access
# for isolated network namespace entry; Java still runs nonroot.
stage=preflight
sudo -v </dev/tty
work=$(mktemp -d "$state_root/lanveriq-pf01-v35.XXXXXXXX")
echo 'PASS: scoped V34 baseline; no other client observed'
stage=build
(cd apps/server && ./gradlew --no-daemon bootJar) >"$work/build.log" 2>&1
jar="$repo/apps/server/build/libs/lanveriq-server-0.1.0-SNAPSHOT.jar"
[[ -f $jar && ! -L $jar ]]
jar_hash=$(sha256sum "$jar")
stage=backup
idle
role_state "$cid" >"$work/roles.before"
acl_state "$cid" >"$work/acl.before"
rows "$cid" >"$work/rows.before"
old_history "$cid" >"$work/history.before"
schema_hash "$cid" >"$work/schema.before"
archive="$work/lanveriq-v34.dump"
if [[ $resume == true ]]; then
  for f in roles acl rows history schema; do
    cmp -s "$source_work/$f.before" "$work/$f.before" || { echo "STOP: original baseline differs: $f"; exit 1; }
  done
  # Preserve the original private archive; use a separate private copy.
  cp --reflink=auto -- "$source_work/lanveriq-v34.dump" "$archive"
  cp -- "$source_work/lanveriq-v34.dump.sha256" "$work/lanveriq-v34.dump.sha256"
  (cd "$work" && sha256sum -c lanveriq-v34.dump.sha256)
  # Compare full logical archive, including database-level definitions and ACL;
  # stream a read-only dump for comparison, never create another fresh backup.
  old_hash=$(docker_local exec -i "$cid" pg_restore --create --restrict-key=PF01CompareOnly -f - <"$archive" | sha256sum)
  live_hash=$(docker_local exec -e 'PGOPTIONS=-c default_transaction_read_only=on -c lock_timeout=1000' "$cid" pg_dump -w -U root -d lanveriq -Fc | docker_local exec -i "$cid" pg_restore --create --restrict-key=PF01CompareOnly -f - | sha256sum)
  [[ $old_hash == "$live_hash" ]] || { echo 'STOP: original archive differs from live V34'; exit 1; }
  echo 'PASS: existing V34 archive and complete baseline match; no new backup'
else
  docker_local exec -e 'PGOPTIONS=-c default_transaction_read_only=on -c lock_timeout=1000' \
    "$cid" pg_dump -w -U root -d lanveriq --format=custom >"$archive" 2>"$work/dump.log"
  [[ -s $archive ]]
  (cd "$work" && sha256sum lanveriq-v34.dump >lanveriq-v34.dump.sha256 && sha256sum -c lanveriq-v34.dump.sha256)
fi
stage=archive_toc
# --list without --create filters database-level entries on PostgreSQL 18.
docker_local exec -i "$cid" pg_restore --create --list <"$archive" >"$work/archive.toc" 2>"$work/toc.log"
# Database creation and database-level metadata are restored separately;
# CREATE DATABASE cannot run inside the subsequent atomic object restore.
awk '/^[0-9]+; [0-9]+ [0-9]+ (DATABASE |ACL - DATABASE |COMMENT - DATABASE |SECURITY LABEL - DATABASE )/{print}' "$work/archive.toc" >"$work/database.toc"
[[ $(grep -Ec '^[0-9]+; [0-9]+ [0-9]+ DATABASE - lanveriq ' "$work/database.toc" || true) == 1 ]] || { echo 'STOP: expected exactly one database creation TOC entry'; exit 1; }
echo 'PASS: fresh V34 archive and TOC'
stage=isolated_restore
restore_name="lanveriq-pf01-v35-$(basename "$work" | sed 's/.*\.//')"
restore_id=$(docker_local create --pull=never --network none \
  --name "$restore_name" \
  --security-opt no-new-privileges \
  --tmpfs /var/lib/postgresql:rw,nosuid,nodev,noexec,size=1g \
  -e POSTGRES_DB=pf01_bootstrap -e POSTGRES_USER=root \
  -e POSTGRES_HOST_AUTH_METHOD=trust "$image")
[[ $restore_id =~ ^[a-f0-9]{64}$ && $restore_id != "$cid" ]]
[[ $(docker_local inspect -f '{{.HostConfig.NetworkMode}}|{{.HostConfig.Privileged}}' "$restore_id") == 'none|false' ]]
[[ -z $(docker_local inspect -f '{{range .Mounts}}{{if ne .Type "tmpfs"}}unexpected{{end}}{{end}}' "$restore_id") ]]
docker_local start "$restore_id" >/dev/null
ready=false
for _ in $(seq 1 60); do
  if docker_local exec "$restore_id" pg_isready -h 127.0.0.1 -U root -d pf01_bootstrap >/dev/null 2>&1; then ready=true; break; fi
  sleep 1
done
[[ $ready == true ]]
# Recreate only the known local owner in the disposable cluster, no password.
inherit=$(sql "$cid" "SELECT CASE WHEN rolinherit THEN 'INHERIT' ELSE 'NOINHERIT' END FROM pg_roles WHERE rolname='lanveriq'")
[[ $inherit == INHERIT || $inherit == NOINHERIT ]]
docker_local exec "$restore_id" psql -X -w -v ON_ERROR_STOP=1 -U root -d pf01_bootstrap \
  -c "CREATE ROLE lanveriq LOGIN $inherit NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS" >"$work/role-restore.log" 2>&1
docker_local exec -i "$restore_id" sh -c 'umask 077; cat >/var/lib/postgresql/pf01-archive.dump' <"$archive"
docker_local exec -i "$restore_id" sh -c 'umask 077; cat >/var/lib/postgresql/pf01-database.toc' <"$work/database.toc"
docker_local exec "$restore_id" pg_restore -w -U root -d pf01_bootstrap --create --exit-on-error \
  --use-list=/var/lib/postgresql/pf01-database.toc /var/lib/postgresql/pf01-archive.dump >"$work/create.log" 2>&1
[[ $(sql "$restore_id" "SELECT count(*)=0 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public'") == t ]]
[[ $(sql "$restore_id" "SELECT count(*)=1 AND count(*) FILTER(WHERE extname='plpgsql' AND extversion='1.0')=1 FROM pg_extension") == t ]]
docker_local exec "$restore_id" pg_restore -w -U root -d lanveriq --exit-on-error --single-transaction \
  /var/lib/postgresql/pf01-archive.dump >"$work/restore.log" 2>&1
[[ $(history "$restore_id") == '34|0|0' && $(role_boundary "$restore_id") == t ]]
no_existing_policies "$restore_id"
role_state "$restore_id" >"$work/roles.restored"
acl_state "$restore_id" >"$work/acl.restored"
rows "$restore_id" >"$work/rows.restored"
old_history "$restore_id" >"$work/history.restored"
schema_hash "$restore_id" >"$work/schema.restored"
for f in roles acl rows history; do
  cmp -s "$work/$f.before" "$work/$f.restored" || { echo "STOP: RESTORE_BASELINE_DIFF $f"; exit 1; }
done
echo 'PASS: isolated V34 roles, ACL/RLS, rows, sequences and history match'
stage=isolated_schema_compare
if cmp -s "$work/schema.before" "$work/schema.restored"; then
  echo 'PASS: raw V34 schema export matches'
else
  echo 'INFO: raw V34 schema export differs; checking complete aligned definitions'
  compare_schema_pair "$cid" "$restore_id" v34_restore
fi
echo 'PASS: isolated V34 restore; rows, sequences, schema, owners, ACL/RLS, role attributes and history match'
stage=isolated_migration
pid=$(docker_local inspect -f '{{.State.Pid}}' "$restore_id")
[[ $pid =~ ^[1-9][0-9]*$ ]]
host_net=$(readlink /proc/self/ns/net)
target_net=$(sudo -n /usr/bin/readlink "/proc/$pid/ns/net")
[[ $target_net =~ ^net:\[[0-9]+\]$ && $target_net != "$host_net" ]]
owner_uid=$(id -u)
[[ $(sudo -n /usr/bin/nsenter -t "$pid" -n -- /usr/sbin/ip -o link show | wc -l) == 1 ]]
sudo -n /usr/bin/nsenter -t "$pid" -n -- /usr/sbin/ip -o link show lo >/dev/null
# Same real jar, existing dev profile, no listener, no bootstrap or business capabilities.
flags=(--spring.profiles.active=dev --spring.config.location=classpath:/application.yml
  --spring.datasource.url=jdbc:postgresql://127.0.0.1:5432/lanveriq --spring.datasource.username=lanveriq
  --spring.main.web-application-type=none --spring.main.keep-alive=false
  --spring.flyway.enabled=true --spring.flyway.group=true --spring.flyway.clean-disabled=true
  --spring.flyway.baseline-on-migrate=false --spring.flyway.out-of-order=false --spring.flyway.validate-on-migrate=true
  --spring.sql.init.mode=never --spring.jpa.hibernate.ddl-auto=validate
  '--spring.datasource.hikari.data-source-properties.options=-c lock_timeout=5000 -c statement_timeout=120000'
  --lanveriq.bootstrap.enabled=false --lanveriq.local-enrollment.enabled=false
  --lanveriq.enrollment.development-http-enabled=false --lanveriq.enrollment.development-close-enabled=false
  --lanveriq.enrollment.console-http-enabled=false --lanveriq.enrollment.pairing-http-enabled=false
  --lanveriq.console.auth.enabled=false --lanveriq.client-cert-registration.enabled=false
  --lanveriq.agent.ingress.assertions-enabled=false --lanveriq.agent.activation.http-enabled=false
  --lanveriq.agent.heartbeat.http-enabled=false --lanveriq.agent.inventory.http-enabled=false
  --lanveriq.agent.credential-epoch.http-enabled=false --lanveriq.device-directory.enabled=false
  --lanveriq.device-directory.http-enabled=false --lanveriq.monitoring.overview-http-enabled=false
  --lanveriq.device-revocation.enabled=false --lanveriq.redis.enabled=false --lanveriq.remote.enabled=false)
isolated_java() {
  [[ $(docker_local inspect -f '{{.State.Pid}}' "$restore_id") == "$pid" ]]
  [[ $(docker_local inspect -f '{{.HostConfig.NetworkMode}}|{{.State.Running}}' "$restore_id") == 'none|true' ]]
  (cd "$work"
   sudo -n /usr/bin/nsenter -t "$pid" -n -- /usr/sbin/runuser -u "$owner" -- \
     /usr/bin/env -i HOME="$work" PATH=/usr/bin:/bin LANVERIQ_DB_PASSWORD=pf01-isolated-only \
     /bin/bash -c '
       [[ $(id -u) == "$1" && $(id -u) != 0 && $(readlink /proc/self/ns/net) == "$2" && "$2" != "$3" ]] || exit 23
       shift 3
       exec "$@"
     ' _ "$owner_uid" "$target_net" "$host_net" \
     /usr/bin/timeout --signal=TERM --kill-after=15s 240s "$java_bin" -jar "$jar" "${flags[@]}" "$@")
}
verify_v35() {
  [[ $(history "$1") == '35|0|1' && $(role_boundary "$1") == t ]]
  [[ $(sql "$1" "SELECT count(*)=4 FROM pg_tables WHERE schemaname='pf01_authority'") == t ]]
  [[ $(sql "$1" "SELECT (SELECT count(*) FROM pf01_authority.scope)+(SELECT count(*) FROM pf01_authority.approval)+(SELECT count(*) FROM pf01_authority.revocation)+(SELECT count(*) FROM pf01_authority.terminal)=0") == t ]]
  [[ $(sql "$1" "SELECT count(*)=8 AND bool_and(t.tgenabled IN ('O','A')) FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid JOIN pg_namespace n ON n.oid=c.relnamespace JOIN pg_proc p ON p.oid=t.tgfoid JOIN pg_namespace f ON f.oid=p.pronamespace WHERE n.nspname='public' AND f.nspname='pf01_authority'") == t ]]
  no_existing_policies "$1"
  role_state "$1" >"$work/roles.$2"
  acl_state "$1" >"$work/acl.$2"
  rows "$1" >"$work/rows.$2"
  old_history "$1" >"$work/history.$2"
  schema_hash "$1" >"$work/schema.$2"
  for f in roles acl rows history; do cmp -s "$work/$f.before" "$work/$f.$2"; done
}
isolated_java --spring.flyway.target=35 >"$work/rehearsal.log" 2>&1
echo 'PASS: isolated V35 Flyway/application process exited successfully'
stage=isolated_v35_verify
verify_v35 "$restore_id" rehearsed
echo 'PASS: isolated V35 state and original baseline verified'
# Verify the unchanged default target=34 on V35 with all features OFF.
# If the normal config fails validation, do NOT touch the persistent DB.
stage=isolated_ordinary_start
isolated_java >"$work/ordinary-start.log" 2>&1
stage=isolated_ordinary_verify
verify_v35 "$restore_id" ordinary
cmp -s "$work/schema.rehearsed" "$work/schema.ordinary"
echo 'PASS: isolated V35 migration and unchanged default non-Web startup'
stage=live_recheck
[[ $(docker_local inspect -f '{{.Id}}|{{.State.Running}}' spark-postgres) == "$cid|true" ]]
[[ $(docker_local port "$cid" 5432/tcp) == '127.0.0.1:5432' ]]
idle
[[ $(history "$cid") == '34|0|0' && $(role_boundary "$cid") == t ]]
no_existing_policies "$cid"
[[ $(sha256sum "$jar") == "$jar_hash" ]]
(cd "$work" && sha256sum -c lanveriq-v34.dump.sha256)
role_state "$cid" >"$work/roles.recheck"
acl_state "$cid" >"$work/acl.recheck"
rows "$cid" >"$work/rows.recheck"
old_history "$cid" >"$work/history.recheck"
schema_hash "$cid" >"$work/schema.recheck"
for f in roles acl rows history schema; do cmp -s "$work/$f.before" "$work/$f.recheck"; done
# Strict full logical archive equality before live write (fixed key, never executed).
old_hash=$(docker_local exec -i "$cid" pg_restore --create --restrict-key=PF01CompareOnly -f - <"$archive" | sha256sum)
live_hash=$(docker_local exec -e 'PGOPTIONS=-c default_transaction_read_only=on -c lock_timeout=1000' "$cid" pg_dump -w -U root -d lanveriq -Fc | docker_local exec -i "$cid" pg_restore --create --restrict-key=PF01CompareOnly -f - | sha256sum)
[[ $old_hash == "$live_hash" ]]
idle
echo 'PASS: live V34 still matches verified archive; applying V35 once'
stage=live_migration
(
  cd "$work"
  /usr/bin/env -i HOME="$work" PATH=/usr/bin:/bin /bin/bash -c '
    printf "Existing lanveriq DB password (hidden): " >/dev/tty
    IFS= read -rs LANVERIQ_DB_PASSWORD </dev/tty || exit 21
    printf "\n" >/dev/tty
    [[ -n $LANVERIQ_DB_PASSWORD ]] || exit 22
    export LANVERIQ_DB_PASSWORD
    exec "$@"
  ' _ /usr/bin/timeout --signal=TERM --kill-after=15s 240s "$java_bin" -jar "$jar" "${flags[@]}" --spring.flyway.target=35
) >"$work/migrate.log" 2>&1
stage=live_verify
idle
verify_v35 "$cid" migrated
stage=live_schema_compare
if cmp -s "$work/schema.rehearsed" "$work/schema.migrated"; then
  echo 'PASS: raw V35 schema export matches'
else
  echo 'INFO: raw V35 schema export differs; checking complete aligned definitions'
  compare_schema_pair "$restore_id" "$cid" v35_migrated
fi
echo 'PASS: V35 exactly once; zero failed migrations; original rows/ACL/roles/history match; authority empty'
echo 'PASS: no Agent/SQLite/PKI paths operated on; business and release OFF'
echo 'Do not restart writers yet; independent role/trust/registration NOT_AUTHORIZED'
stage=cleanup
# EXIT cleanup emits the sole final PASS marker only if container removal succeeds.
# PF01_V35_END
```

**2026-12-05 本机首次 STOP 与限定续跑：** 维护者报告 ea811f4e 执行中 V34 基线/无其他客户端/新鲜归档 SHA256 PASS，stage=backup STOP；未到隔离恢复/迁移，保留原归档及日志。已定位操作块缺陷：PostgreSQL 18.7 的 PrintTOCSummary 按 _tocEntryRequired 筛选，普通 --list 不列 DATABASE 及数据库级 ACL/属性；原检查却要求 DATABASE。参见 [PG18.7 源码](https://sources.debian.org/src/postgresql-18/18.7-1/src/bin/pg_dump/pg_backup_archiver.c/)，修正为 --create --list（仅列目录，不连接/创建数据库），增加独立 archive_toc 阶段和明确拒绝。真实首次停止的准确命令尚待原私有 TOC 证实，不宣称实际恢复成功。限定续跑用 Bash 参数 --resume-backup；只在唯一私有旧备份目录符合空 database.toc、原 TOC 无 DATABASE、原摘要/ACL/角色/历史齐全、无恢复/迁移日志且写者持续停止时自动选择；保留原文件，新工作目录私有复制并复核完整基线及含数据库级定义的流式逻辑 dump 一致性，任何差异 STOP。无需重建新鲜备份；不复用其他失败或已尝试迁移的目录。没有任何实际角色授权或宿主迁移成功证据，PF-01 BLOCKED、G-05 FROZEN、PF-02 未开始、生产/发行 OFF。

**2026-12-05 第二次 STOP（1db22639）：** 文档/Next/preview/RD-2 4/4 SUCCESS；维护者报告原 V34 归档 checksum、完整基线及流式逻辑比较、修正 TOC 均 PASS；stage=isolated_restore STOP，隔离恢复未取得 PASS，V35 预演/宿主迁移 NOT RUN。保留两次私有目录，禁止直接重跑；仅检查已有日志是否创建、错误类别及原/恢复基线是否一致（不输出原文、摘要、角色或路径），只读核对宿主 Flyway 与临时容器数量。失败子步骤尚未证实，不提前更改恢复策略或放宽 ACL/RLS/所有权验证。下一步依据脱敏结果集中修复，仍复用原归档。

```bash
python3 - <<'PY'
import os, re, stat, filecmp
from pathlib import Path
root = Path(os.environ.get("XDG_STATE_HOME") or str(Path.home()/".local/state"))
matches = []
for p in root.glob("lanveriq-pf01-v35.*"):
    try:
        st=p.lstat()
        toc=p/"database.toc"
        if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or stat.S_IMODE(st.st_mode)!=0o700:
            continue
        if toc.is_symlink() or not toc.is_file():
            continue
        if not re.search(r"^\d+; \d+ \d+ DATABASE - lanveriq ",toc.read_text(errors="replace"),re.M):
            continue
        if any((p/f).exists() for f in ("rehearsal.log","ordinary-start.log","migrate.log")):
            continue
        matches.append(p)
    except OSError:
        continue
print("RESTORE_CANDIDATES="+str(len(matches)))
if len(matches)!=1:
    print("STOP: unique isolated-restore candidate not found")
    raise SystemExit(2)
p=matches[0]
rules=[
 ("DATABASE_EXISTS",r'database .* already exists'),
 ("ROLE_EXISTS",r'role .* already exists'),
 ("ROLE_MISSING",r'role .* does not exist'),
 ("RELATION_EXISTS",r'relation .* already exists'),
 ("RELATION_MISSING",r'relation .* does not exist'),
 ("PERMISSION_DENIED",r'permission denied|must be (?:owner|superuser)|not permitted'),
 ("DB_CREATE_ERROR",r'create database.*cannot|could not create database'),
 ("LOCALE_ERROR",r'locale|collation|encoding'),
 ("CONNECTION_ERROR",r'connection .* failed|could not connect|connection refused|no such file or directory'),
 ("SYNTAX_ERROR",r'syntax error|unrecognized configuration parameter'),
 ("ARCHIVE_ERROR",r'could not read|unsupported version|invalid archive|unexpected end'),
 ("SPACE_ERROR",r'no space left|out of memory'),
]
for f in ("role-restore.log","create.log","restore.log"):
    q=p/f
    if not q.exists():
        print(f+"=NOT_CREATED")
    elif q.is_symlink() or not q.is_file():
        print(f+"=UNSAFE")
    else:
        v=q.read_text(errors="replace")
        codes=[key for key,pattern in rules if re.search(pattern,v,re.I)]
        errors=bool(re.search(r'\b(?:ERROR|FATAL|PANIC):|pg_restore: error:|psql: error:',v,re.I))
        print(f+"="+("EMPTY" if not v else "ERROR_"+("+".join(codes) or "UNCLASSIFIED") if errors else "NONEMPTY_NO_ERROR"))
for f in ("roles","acl","rows","history","schema"):
    a,b=p/(f+".before"),p/(f+".restored")
    if not b.exists():
        print(f.upper()+"=NOT_CAPTURED")
    elif any(q.is_symlink() or not q.is_file() for q in (a,b)):
        print(f.upper()+"=UNSAFE")
    else:
        print(f.upper()+"="+("MATCH" if filecmp.cmp(a,b,shallow=False) else "DIFF"))
PY
/usr/bin/docker --host unix:///var/run/docker.sock exec \
  -e 'PGOPTIONS=-c default_transaction_read_only=on -c statement_timeout=3000' \
  spark-postgres psql -X -w -qAt -v ON_ERROR_STOP=1 -U root -d lanveriq \
  -c "SELECT 'LIVE_VERSION='||max(version::int)||'; FAILED='||count(*) FILTER(WHERE NOT success)||'; AUTHORITY='||(to_regnamespace('pf01_authority') IS NOT NULL)::text FROM public.flyway_schema_history;"
/usr/bin/docker --host unix:///var/run/docker.sock ps -a \
  --filter 'name=^/lanveriq-pf01-v35-' --format '{{.Status}}' |
  awk 'END{print "TEMP_CONTAINERS=" NR+0}'
```

**2026-12-05 第二次恢复诊断及 Schema 比较修订：** 维护者报告唯一恢复目录，role-restore.log NONEMPTY_NO_ERROR、create.log/restore.log EMPTY、ROLES/ACL/ROWS/HISTORY MATCH、SCHEMA DIFF；宿主 LIVE_VERSION=34、FAILED=0、AUTHORITY=false、TEMP_CONTAINERS=0。实际隔离恢复命令已执行，数据/权限/角色/历史匹配，但完整 Schema 门禁未通过，真实结构差异还是导出顺序差异未确定。0350c246 文档 4/4 SUCCESS。保留原归档、二次失败与原始 hash；同集群前后比较继续严格不变。仅对跨集群原始 schema-only hash 不同，使用 PostgreSQL 18 原生 pg_dump custom、pg_restore --schema-only --create --list 与 --use-list 的完整 TOC 对齐：拒绝重复/异常条目，要求完整对象清单（含数据库）相等，以左侧自然顺序重新渲染两侧完整 SQL（不连接执行、不省略 owner/ACL、不删除 SQL 内容、不排序 SQL 行），逐字节相等才通过；真实差异保留私有 SQL/diff 并仅输出类型和数量。参见 [PG18 pg_restore](https://www.postgresql.org/docs/18/app-pgrestore.html)。此修订仅改本机手册，尚未实际执行，不能声称之前 Schema DIFF 已解决；不得降低验证要求。仍从原唯一备份阶段 STOP 目录以 --resume-backup 限定续跑，不生成新鲜备份，不复用第二次临时容器。若 V34 的完整结构不等即在任何迁移前 STOP。V35 宿主迁移仍 NOT RUN。

**2026-12-05 第三次 STOP（894af339）：** 维护者报告复用原归档及完整基线、TOC、恢复后的 ROLES/ACL/RLS/ROWS/SEQUENCES/HISTORY、完整 schema TOC 清单均 PASS，完整对齐 SQL 比较 STOP: OTHER_SQL=32（增删行合计，非32个对象），stage=isolated_schema_compare；V35 预演及宿主迁移 NOT RUN。3fa6c0c3 2/4，docs/Next FAIL（CURRENT_STATUS 容量问题，docs 已见日志），894af339 最终 4/4 SUCCESS。现有完整私有 SQL/diff 已保留，不重跑恢复、不改比较策略，先仅在原目录读取差异；以下只读命令输出行多重集诊断（仅诊断，不是通过条件）、差异块脱敏 token（名称/值用临时别名，保留相同 token 对应关系）及本机版本/容器数量。不得发送原 SQL/diff 或摘要，不按行排序通过，不把 OTHER_SQL 直接视为无害。待明确根因后再修订集中方案。

```bash
# PF01_V35_SCHEMA_DIAG_BEGIN
python3 - <<'PY'
import collections, difflib, os, pathlib, re, stat
root = pathlib.Path(os.environ.get("XDG_STATE_HOME") or str(pathlib.Path.home()/".local/state"))
files = ("v34_restore.left.sql", "v34_restore.right.sql", "v34_restore.private.diff")
def private(p, directory=False):
    try:
        s = p.lstat()
        return (stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode)) and s.st_uid == os.getuid() and stat.S_IMODE(s.st_mode) == (0o700 if directory else 0o600)
    except OSError:
        return False
dirs = [p for p in root.glob("lanveriq-pf01-v35.*")
        if private(p, True) and all(private(p/f) for f in files)
        and not any((p/f).exists() for f in ("rehearsal.log","ordinary-start.log","migrate.log"))]
print("SCHEMA_DIFF_CANDIDATES="+str(len(dirs)))
if len(dirs) != 1:
    raise SystemExit("STOP: unique private schema difference not found")
p=dirs[0]
left,right=[(p/f).read_text(encoding="utf-8").splitlines() for f in files[:2]]
print("FULL_LINE_MULTISET="+("MATCH" if collections.Counter(left)==collections.Counter(right) else "DIFF"))
print("TRIM_TRAILING_COMMA_MULTISET="+("MATCH" if collections.Counter(x.strip().removesuffix(",") for x in left)==collections.Counter(x.strip().removesuffix(",") for x in right) else "DIFF"))
# Diagnostic only: tokenize every changed line and show safe grammar tokens;
# identifiers/literals are assigned ephemeral aliases, never output values.
keywords=set("""CREATE ALTER TABLE CONSTRAINT CHECK NOT NULL DEFAULT UNIQUE PRIMARY KEY FOREIGN REFERENCES ON UPDATE DELETE CASCADE RESTRICT SET NO ACTION MATCH FULL SIMPLE DEFERRABLE INITIALLY DEFERRED IMMEDIATE VALIDATED VALID ENFORCED INHERIT INHERITS GENERATED ALWAYS AS IDENTITY BY STORED VIRTUAL COLLATE COLLATION USING INDEX WITH WITHOUT TIME ZONE SELECT FROM WHERE AND OR IS DISTINCT BETWEEN IN ANY ALL CASE WHEN THEN ELSE END TRUE FALSE CAST ARRAY INTEGER BIGINT SMALLINT TEXT BOOLEAN UUID TIMESTAMP TIMESTAMPTZ NUMERIC BYTEA JSON JSONB CHARACTER VARYING VARCHAR DOUBLE PRECISION REAL DATE INTERVAL OWNER TO GRANT REVOKE EXECUTE FUNCTION RETURNS LANGUAGE BEGIN RETURN EXCEPTION IF LOOP FOR EACH ROW STATEMENT BEFORE AFTER INSERT TRIGGER POLICY ENABLE DISABLE SECURITY DEFINER INVOKER DATABASE SCHEMA SEQUENCE EXTENSION AS CHECK OPTION""".split())
tokens=re.compile(r"""'(?:''|[^'])*'|"(?:""|[^"])*"|\$[A-Za-z_0-9]*\$|[A-Za-z_][A-Za-z_0-9$]*|[0-9]+(?:\.[0-9]+)?|::|<=|>=|<>|!=|[(),.;=<>+*/%[\]:-]|[^\s]""",re.X)
aliases={}
def alias(t):
    if t.upper() in keywords: return t.upper()
    if t in ("::","<=",">=","<>","!=") or (len(t)==1 and t in "(),.;=<>+*/%[]:-"): return t
    if t not in aliases: aliases[t]="X"+str(len(aliases)+1)
    return aliases[t]
def shape(line):
    return " ".join(alias(t) for t in tokens.findall(line))
sm=difflib.SequenceMatcher(a=left,b=right,autojunk=False)
changes=[x for x in sm.get_opcodes() if x[0]!="equal"]
print("DIFF_BLOCKS="+str(len(changes)))
for k,(_,i,j,u,v) in enumerate(changes,1):
    print(f"BLOCK_{k}: left={j-i} right={v-u}")
    for sign,lines in (("-",left[i:j]),("+",right[u:v])):
        for line in lines:
            print(sign+" "+shape(line))
PY
/usr/bin/docker --host unix:///var/run/docker.sock exec \
  -e 'PGOPTIONS=-c default_transaction_read_only=on -c statement_timeout=3000' \
  spark-postgres psql -X -w -qAt -v ON_ERROR_STOP=1 -U root -d lanveriq \
  -c "SELECT 'LIVE_VERSION='||max(version::int)||'; FAILED='||count(*) FILTER(WHERE NOT success)||'; AUTHORITY='||(to_regnamespace('pf01_authority') IS NOT NULL)::text FROM public.flyway_schema_history;"
/usr/bin/docker --host unix:///var/run/docker.sock ps -a \
  --filter 'name=^/lanveriq-pf01-v35-' --format '{{.Status}}' |
  awk 'END{print "TEMP_CONTAINERS=" NR+0}'
# PF01_V35_SCHEMA_DIAG_END
```

**2026-12-05 第三次差异根因与限定等价证明：** 1fcb2da7 最终 4/4 SUCCESS；维护者实际脱敏结果：15个差异块、增删各16行（15 CHECK、1 部分 UNIQUE INDEX），全部为同一 varchar 常量数组整体转 text[] 与逐元素转 text 的反解析表达差异，原逻辑、名称及枚举值别名一致；FULL_LINE_MULTISET/去尾逗号仍 DIFF。宿主 V34/失败0/authority不存在/临时容器0。与 PostgreSQL 官方邮件列表 [2026-01-07 同例](https://www.postgresql.org/message-id/1fa24f41862f214b44bcf94556db51c9946d28bd.camel@cybertec.at) 相符；[PG18 pg_cast](https://www.postgresql.org/docs/18/catalog-pg-cast.html) 中 b 表示 binary-coercible。修订仅允许在两侧实际内置 varchar→text 隐式 binary cast 无函数的前提下，将受审简单字符串常量 ANY 数组转换表达做一次精确改写；其余 SQL 字节完全一致，约束/索引名、列、字面值及顺序、括号、AND/OR、NULL、唯一性、所有权及 ACL 均不可变。绑定原私有16行差异集合，不接受其他定义或泛化排序；真实差异保留 STOP。比较器合成正反例与7项负例已在 Python 复核，执行端同样自检。--resume-backup 在 sudo/容器前自动选择唯一原归档及第三次保留的 SQL，核对原基线与恢复角色/ACL/rows/history、原归档 checksum 文件、实际内置 cast，先验证原私有16对 SQL 再继续；任何不符 STOP，不再盲目恢复。新恢复与 V35 跨集群比较也只接受原已审集合内的等价定义；同集群 hash 严格不变。已知归档不重新生成，旧临时库已清理所以仍需一次隔离恢复和预演。此方案未在宿主实际执行，V35 NOT RUN；默认 target34、角色/信任/注册/关闭均未变，71/100、PF-01 BLOCKED、G-05 FROZEN、PF-02 未开始、生产/发行 OFF。

**本机最终结论（2026-12-05）：** 2026-12-05 维护者按 d04dcb50（功能 a168ccbe，V35 blob d8b42c7dd8d49cde33f2bc9d6a3b489f64d7ae9e）报告 `PF01_V35_LOCAL_MIGRATION=PASS`：原私有 V34 归档 SHA256/当前完整逻辑基线 PASS；真实隔离 PG18.7 恢复、角色/所有者/ACL/RLS、行/序列/历史、完整 TOC 与限定15 CHECK+1部分唯一索引的 varchar[]→text[] 等价证明 PASS；比较器合成正反例及7负例 PASS；同正式 jar 隔离 target35 与默认 target34 非 Web 启动 PASS；实际单次 V35 成功、失败0、authority四表空、原行/角色/ACL/历史不变，实际 V35 完整 TOC/定义复核 PASS，临时容器已清理、备份保留、报告未操作原 Agent/SQLite/PKI 路径、业务及发行 OFF。此为维护者本机限定操作报告，非独立 L3、真实四端/HTTP、独立信任或物理灾备；未测量性能，外部身份文件未另行做前后独立摘要复核。不得重跑 V30→34 或 V34→35、不得以旧归档覆盖现有库。 d04dcb50 四项 CI SUCCESS。保持写者停止，下一步独立角色权限与恢复审查；不重跑已完成操作，不复制实际归档/日志到 Git 或聊天，G-08 OPEN。此前三次 STOP 保留为历史。

**结果边界（历史验收条件）：** 只有最终 `PF01_V35_LOCAL_MIGRATION=PASS` 且本机所有者确认原身份/SQLite/PKI/服务边界未变，才记录本机 V35 迁移 PASS；若最后阶段 STOP，可能 V35 已提交，先只读核对 Flyway 状态，不降级、不 repair/clean、不覆盖原库。角色与独立 PKI/TLS、业务写入、共同撤回仍待分别批准。该本机逻辑备份不证明独立物理灾备，G-08 OPEN。

**2026-12-05 V35 后续权限部署恢复边界（仅审查）：** 现有 V35 迁移 PASS 不再复跑；[独立部署审查](../architecture/enrollment-bootstrap.md#pf-01-v35-实际独立数据库部署审查2026-12-05未授权执行)记录同库三新角色、16表、实际有效 ACL/PUBLIC/跨库、旧 owner 与具名 legacy 风险。新 scope 不可变，事务提交前整体 rollback；提交后禁止用旧 V34 归档覆盖，禁止 DROP/重建角色、禁 trigger/RLS、删 scope/历史。若独立角色验收失败，维持写者停止，单独批准关闭登录/精确撤回并保留 scope，已有动作必须先走独立 close。具体部署、凭据及恢复变更 NOT_AUTHORIZED；当前只复用原私有备份和已验基线，待审实际目录，不新增验收工具。

**后续权限前置（2026-12-05）：** [集中只读目录报告](../architecture/enrollment-bootstrap.md#e-本机实际有效权限集中只读核对2026-12-05)复用既有 V35、仅聚合实际 ACL/PUBLIC/HBA/候选冲突及已知产品列。无新归档、迁移、配置重载或权限操作；若 HBA/跨库需要修订须独立授权、私有基线及恢复方案，不能将文件视图当加载态证明。原 V35 迁移 PASS 保持。

**实际 HBA 报告及恢复边界（2026-12-05）：** 61f2b30b 4/4 SUCCESS；维护者报告 V35/空 authority/停写与现有 ACL 基线正常，本库无 PUBLIC CONNECT/TEMP，其他库仍有公开连接，HBA 7 条前6 trust/末 SCRAM、ssl off。参见[认证修订候选](../architecture/enrollment-bootstrap.md#f2-认证阻塞最小修订待独立批准非可执行配置)。仅候选新角色规则的 HBA 独立批准、私有原文件/包含关系/权限及原字节恢复、解析/加载及旧连接兼容；不得在 SQL rollback 中假称 HBA 恢复。实际 HBA 修改/重载、角色创建、授权均 NOT RUN。已验 V35 不重复迁移或用 V34 归档覆盖。

**2026-12-05 限定 HBA 授权（已获批，执行受前置阻塞）：** 维护者批准仅 pf01_runtime/pf01_approver 认证边界。详见[实际操作窗口及恢复顺序](../architecture/enrollment-bootstrap.md#g1-确定性认证规则模板与执行次序尚不可直接应用)。先核独立 OS/实际 TCP peer/旧 trust 不可达及真实 HBA 持久管理路径；缺任一即 STOP，不提前写配置或生成重复归档。全部前置通过才私有保存原文件/包含关系/owner/mode/挂载/SHA、精确前缀、原字节后缀、解析、加载观察及旧连接验证；失败只恢复本次可确认的原文件并重新加载、保留证据。实际备份/写入/reload NOT RUN；禁止修改其他库/旧规则、创建角色、GRANT、签发注册或用 V34 归档覆盖 V35。新角色真实 LOGIN 仍为另一批准批次。

**2026-12-05 独立 OS 准备恢复边界（仅方案）：** [集中身份准备方案](../architecture/enrollment-bootstrap.md#h-pf-01-独立-os-身份集中准备方案2026-12-05仅审查)限定至多四个新专用非root UID/私有主组/HOME与通用XDG目录，复用符合要求既有专用身份；原账号/目录/SQLite/PKI/Caddy不得修改。实际准备须单独批准，私有记录原基线及精确新UID/GID/路径；失败停写保留证据，不自动删除账号/目录、userdel -r、复用UID或移除DB scope/历史。HBA已获限定授权但真实独立身份/peer/旧trust尚未验；仅按G1恢复本次实际修改，不能以账号回收或数据库旧备份代替。实际OS/HBA变更NOT RUN，不重复V35。

**2026-12-05 OS集中准备已授权：** [本机执行入口](../architecture/enrollment-bootstrap.md#i-已批准独立-os-集中准备的本机执行入口2026-12-05)限定四具名锁定账户、私有组及空通用目录，现有合格账号优先复用；保留私有UID/GID/peer与操作证据，失败保留精确已创建资源，不自动删除。仅原账号组、所选旧身份路径元数据、V35/HBA不变核对，非新备份。HBA本块固定NOT RUN（独立人员/完整旧trust与管理路径未验），后续沿用已授权G1；不重复迁移或覆盖原库。实际本机执行NOT RUN。

**首次OS创建 STOP（2026-12-05）：** 维护者报告 63d3b0ca Server 账户已创建锁定，ACTIVE_OR_LINGER 停止于 HOME 前；不删除、不杀进程、不改现有 UID/GID、linger 或 HBA。按[数字身份冲突定位](../architecture/enrollment-bootstrap.md#j-首次-os-准备-stop-与数字身份冲突定位2026-12-05)仅窄只读查 UID/GID/linger/sub-ID，后续修订已创建身份须单独批准。V35 保持已验，不重复迁移；实际本机完整准备尚未完成。

**数字 UID 冲突已证实（2026-12-05）：** 9b6a180d 4/4 SUCCESS；维护者报告 Server 锁定/HOME无/linger无/NSS唯一，1个container cgroup分类进程同UID，GID与sub-ID无碰撞，余三账户不存在。见[统一分配修订](../architecture/enrollment-bootstrap.md#k-已证实容器数字-uid-冲突与统一身份分配修订2026-12-05)。保持候选锁定，追加明确UID修订授权前不写账户；原UID仍有进程不强制usermod、不停容器、不直接改系统账号文件或广泛chown，若需维护窗口另批。后续四身份显式分配预审NSS/进程/subid/现有容器及持久文件权属，失败保留证据。HBA/DB权限均NOT RUN；V35不重跑。

**数字身份修订已获限定批准（2026-12-05）：** 2d98b10d 4/4 SUCCESS；仅未使用Server UID修订，GID保持，余三沿用原准备授权。旧自动分配入口冻结（历史63d3b0ca）；[L节](../architecture/enrollment-bootstrap.md#l-数字身份修订授权与当前执行阻塞2026-12-05)只读明确具体冲突容器（若需安排维护），旧UID活动时不执行usermod、不停容器、不删账户、不改原owner；实际四身份静态分配未审定。未产生新备份或写本机配置，HBA/权限/PKI NOT RUN。若自然退出再按既定安全条件审定并继续，若需容器维护另批明确窗口；V35不重跑。

**已确认具体冲突容器（2026-12-05）：** acc3f30d 4/4 SUCCESS；维护者报告唯一冲突 spark-iot-web、旧UID活动，停止保护生效。见[限定维护候选](../architecture/enrollment-bootstrap.md#m-已确认-spark-iot-web-数字-uid-冲突及限定维护候选2026-12-05)。若另批短暂停机，仅在提前审定全部数字ID、原容器依赖/持久数据/正常停止与恢复条件后对精确原容器受控操作；不重建或强制停止，不碰共享库或其他容器。UID修订后优先恢复原容器并验证原身份/权属/可用性，失败不自动删除/回迁账号，保留证据；无法安全恢复则停止其余操作交原管理者。实际维护尚未授权、UID/HBA未改；V35不重跑。

**spark-iot-web 限定维护已批准（2026-12-05）：** 1d562abf 4/4 SUCCESS；[集中续跑N](../architecture/enrollment-bootstrap.md#n-已批准-spark-iot-web-限定维护及集中身份续跑2026-12-05)在本机停机前审实际依赖/持久owner及ACL/静态分配/恢复条件；普通 stop 超时会SIGKILL，仅允许 TERM 的 docker stop --timeout -1，不强杀、不重建、不中断其他服务。实际停止后才修订未使用Server UID，不改GID，成功或失败优先恢复精确原容器并核实原可用性及权属。若CLI中断，daemon停止可能仍进行，不竞态start/重复stop；由现场管理者观察恢复。失败保留私有记录及账户、不回迁冲突UID。原V35不重复迁移/恢复；HBA仍须完整独立前置。实际维护/UID/OS/HBA NOT RUN。

**sudo列表前置STOP修订（2026-12-05）：** 8abedf9c 4/4 SUCCESS；维护者实际STOP于static_identity_and_container_review的SUDO_POLICY_NOT_PROVEN_DENIED，未停止容器、修订UID或创建余三账户；无恢复动作。见[O节](../architecture/enrollment-bootstrap.md#o-实际-sudo-列表误判修订2026-12-05)：sudo root list-other-user 的明确否定可rc0（上游源码），修订N2为严格具名完整拒绝文本/无警告+rc0/1、files来源与visudo只读检查、10项合成自测和脱敏结果；权限列表或未知STOP，不改sudoers。仅从原未变更起点使用新固定提交，N1维护/恢复边界不变；HBA/DB权限未执行，不重复V35。

**现场安全退出（2026-12-05）：** aa25057f 4/4；维护者实际sudo分类10/10、Server rc0明确否定、数字初筛PASS、spark-iot-web healthy且旧UID活动，随后 LOCAL_REVIEW_NOT_CONFIRMED（停机前正常退出）。未停止容器、改UID、创建余三账号或写HBA，无恢复操作；私有候选数字不入Git。见[现场事实阻塞](../architecture/enrollment-bootstrap.md#p-实际-sudo-pass静态初筛完成与现场安全退出2026-12-05)，不得盲输确认或重复旧诊断；若现场覆盖不足，维持BLOCKED并单独审局部隔离替代。V35不重跑。
