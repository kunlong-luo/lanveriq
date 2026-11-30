# MVP-14 所有人本机 Web 设备详情与查询执行卡

**已结项（2026-11-30，限定本机 MVP）：** 最终功能 93c1bdee 七项 CI SUCCESS，[#46266064589](https://github.com/kunlong-luo/lanveriq/actions/runs/46266064589) archive/native 双模式 L2 PASS，所有人业务、安全及四项收尾 OWNER_REPORTED_PASS。真实多页/跨组及独立 L3 NOT RUN，所有人未提供精确本机 HEAD。历史 403 根因和疑似扩展注入警告未独立复核。以下为已完成验收的操作参考，不授权再次开启入口或新增采集；执行证据以[任务账本](../planning/local-mvp-tasks.md)为准。

## 范围与复用
沿用 [MVP-13](mvp13-local-owner-web.md) 已准备的规范 HTTPS、私有 loopback Caddy、独立 IDEA Local Web、原可信 CA/代理 mTLS、既有授权管理员和已存在设备。该卡中的历史 MVP-13 路径范围不被追溯修改；MVP-14 只在临时/日常本机 renderer 额外允许 GET /api/v1/devices/{canonical UUID}，详情在 /devices 工作区切换，直接 /devices/{id} 不成为真实本机详情路由。禁止新增设备/权限/库存、后台采集、心跳接收、远控、注册、证书签发及生产入口。

## 受控入口更新（仅在精确 CI 已通过后）
先关闭已运行的 Next.js（Ctrl+C），停止专用 IDEA。旧固定开发入口如存在，在 apps/web 用原版 pnpm dev:off 恢复关闭；遇 Existing session / digest mismatch 停止并按既有执行卡 recover，不删证据。若入口已经关闭，不重复 dev:off。工作树干净且在 main 时，git pull --ff-only origin main，记录 git rev-parse HEAD。检查没有未审查本地改动。
在 apps/web 运行 pnpm dev:setup，仅生成已验证的私有入口，旧连接 profile 及 CA 不重设。启动既有 IDEA Local Web 专用配置（三个 Console/directory flags true、规范 Origin，其他业务 OFF），然后 pnpm dev。不得开启默认 IDEA 配置的功能开关。若原生 dev 或证书异常，停止并报告脱敏错误，不使用 insecure、不打印 proof、不手写通配 Caddy 路由。

## 一次浏览器验收
1. 未登录访问规范 /devices 应跳登录，直接/RSC/伪造 proof 拒绝按旧卡；匿名 GET 规范 UUID 详情应为 401，非 UUID 路径、详情 POST、详情后缀 /inventory 应为 404（93c1bdee 起原生 pnpm dev 与临时 helper 均执行匿名/路径负向检查；原生启动时 login 502 为预期，其他拒绝仍须匹配；不可向真实 Agent 发请求）。
2. 真实授权登录，核对现有授权列表；前缀查询已有设备名称与不匹配前缀，分别仅显示匹配行及明确空结果。选择当前页已授权组，应用后仍由服务端过滤；重置返回默认页。UI 组选项只来自当前授权页，不声称完整枚举。
3. 选择每页 1 条，如有至少两条授权设备，验证下一页/上一页均重新读服务器，设备不重复、末页禁用下一页、筛选重置第一页；仅一台设备时验证末页禁用，双页标 NOT RUN，不新建设备。
4. 打开授权详情，核对实际 OS/版本/CPU/内存与已有库存，未上报值不能显示假数据；网络受限，连接待确认，返回设备清单重新授权读取。Tab 键、方向键和窄屏滚动均可用。无真实跨组设备则本机跨组 NOT RUN，隔离双组证据单列。
5. 详情或筛选时断网，旧数据清除，恢复网络不自动展示；安全登出后列表及详情 401，重新访问 /devices 跳登录。禁止回传设备 UUID、原始库存、Cookie、凭据或证书。

## 安全收尾（即使业务失败）
停止 Next，停止专用 IDEA；运行 pnpm dev:off，确认恢复原 Caddyfile、关闭入口及私有 proof 清理（包括规范 UUID 详情路径恢复 503）；3100 无监听。默认 IDEA 后端三个 Console/directory flags false，启动正常；保持其他门禁 OFF。任何失败保留原始备份、停止，不继续后续任务。

仅回传一份脱敏观察报告：
```text
MVP14_SOURCE=<git SHA>
ANONYMOUS_EDGE=PASS/FAIL/NOT RUN
AUTHORIZED_DETAIL=PASS/FAIL/NOT RUN
PREFIX_EMPTY_RESET=PASS/FAIL/NOT RUN
GROUP_FILTER=PASS/FAIL/NOT RUN
PAGINATION_BOUNDARY=PASS/FAIL/NOT RUN
MULTI_PAGE=PASS/FAIL/NOT RUN
KEYBOARD_NARROW=PASS/FAIL/NOT RUN
OFFLINE_CLEAR=PASS/FAIL/NOT RUN
LOGOUT_DENY=PASS/FAIL/NOT RUN
LOCAL_CROSS_GROUP=PASS/FAIL/NOT RUN
CLEANUP=PASS/FAIL/NOT RUN
```

不把所有人报告升级为独立 L3；任务结项以实际分层证据及维护者批准范围为准。生产门禁全部关闭，MVP-15 不在范围内。
