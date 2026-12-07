import { Activity, Clock3, HardDrive, Monitor, ShieldCheck, WifiOff } from 'lucide-react';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from './ui/card';
import { EvidenceNotice, EvidenceValue } from './ui/evidence-state';
import type { ScopedConsoleOverview } from '../lib/staged-console-overview';

const metrics = [
  { name: '已授权设备总数', Icon: Monitor, description: '尚未获取授权设备列表' },
  { name: '在线设备', Icon: Activity, description: '无已验证的心跳汇总' },
  { name: '延迟 / 离线设备', Icon: WifiOff, description: '不可从断开连接推断数量' },
  { name: '已撤销证书', Icon: ShieldCheck, description: '需服务器权限校验' },
] as const;

export function UnconnectedMetrics() {
  return <div className="metric-grid" aria-label="未连接设备指标">
    {metrics.map(({ name, Icon, description }, index) => <Card key={name}
      className={`metric-card metric-card-${index + 1}`}>
      <CardHeader className="metric-card-header">
        <div className="metric-card-upper">
          <span className="metric-icon"><Icon size={21} aria-hidden="true"/></span>
          <span className="metric-card-number" aria-hidden="true">0{index + 1}</span>
        </div>
        <CardDescription>{name}</CardDescription>
        <CardTitle className="metric-placeholder" aria-label={`${name}：未连接`}>—</CardTitle>
      </CardHeader>
      <CardContent className="metric-card-bottom">
        <span className="metric-hint">{description}</span>
        <span className="metric-card-unconnected">未连接</span>
      </CardContent>
    </Card>)}
  </div>;
}

/** A validated, scope-filtered REST snapshot; a socket is not implied by these counts. */
export function ScopedMonitoringMetrics({overview, testIdPrefix, subscribed=false}: Readonly<{
  overview: ScopedConsoleOverview;
  testIdPrefix: 'route-metric-' | 'candidate-metric-'; subscribed?:boolean;
}>) {
  const counters = [
    ['已授权设备总数', overview.total],
    ['在线设备', overview.online],
    ['心跳过期设备', overview.stale],
    ['离线设备', overview.offline],
    ['已撤销设备', overview.revoked],
    ['待注册设备', overview.pending],
    ['已退役设备', overview.retired],
  ] as const;
  return <section aria-label="已授权监控数据">
    <p className="freshness-note">
      服务端快照时间：<time dateTime={overview.asOf}>{overview.asOf}</time>
      {subscribed?' · 实时通道已订阅；统计仍来自本次 REST 快照。':' · 实时推送未连接，仅展示本次 REST 快照。'}
    </p>
    <div className="metric-grid">
      {counters.map(([label, value]) => <Card key={label} className="metric-card">
        <CardHeader><CardDescription>{label}</CardDescription>
          <CardTitle data-testid={testIdPrefix + label}>{value}</CardTitle>
        </CardHeader>
      </Card>)}
    </div>
  </section>;
}

export function ConnectivityBreakdown() {
  return <Card className="connectivity-card">
    <CardHeader><CardTitle>设备连接分布</CardTitle>
      <CardDescription>在线、延迟、离线与注册状态须分别由后端统计。</CardDescription></CardHeader>
    <CardContent className="connectivity-content">
      <div className="bc-connectivity-visual">
        <div className="connectivity-empty-bar" role="img" aria-label="暂无连接状态统计数据">
          <span className="bc-connection-ring-center" aria-hidden="true">
            <strong>—</strong><small>设备总数</small>
          </span>
        </div>
        <div className="connectivity-legend">
          {['在线', '延迟', '离线', '已撤销'].map(label => <span key={label}>
            <i aria-hidden="true" /><span>{label}</span><strong>—</strong></span>)}
        </div>
      </div>
      <p className="freshness-note"><Clock3 size={18} aria-hidden="true"/>
        连接状态、上报时间、库存更新时间应分别展示。暂无数据时不计算健康百分比。</p>
    </CardContent>
  </Card>;
}

export function InventoryFreshness() {
  return <Card>
    <CardHeader><CardTitle>采集与库存覆盖</CardTitle>
      <CardDescription>只读展示待接入的数据新鲜度与队列概览。</CardDescription></CardHeader>
    <CardContent className="placeholder-stack">
      <div><HardDrive size={19} aria-hidden="true"/><span>最新库存快照</span><EvidenceValue context="最新库存快照" /></div>
      <div><Activity size={19} aria-hidden="true"/><span>心跳接收状态</span><EvidenceValue context="心跳接收状态" /></div>
      <div><Clock3 size={19} aria-hidden="true"/><span>待发送队列统计</span><EvidenceValue context="待发送队列统计" /></div>
    </CardContent>
  </Card>;
}

/**
 * An intentionally unplotted chart frame: a trend line without verified
 * heartbeat events would mislead users, even if labeled "preview".
 */
export function ActivityTrend() {
  return <Card className="bc-activity-card">
    <CardHeader>
      <CardTitle>设备活动趋势</CardTitle>
      <CardDescription>时间范围与趋势数据须经服务端核验后呈现。</CardDescription>
    </CardHeader>
    <CardContent className="bc-activity-content">
      <div className="bc-empty-chart" role="img" aria-label="暂无经过授权的设备活动趋势数据">
        <EvidenceNotice status="unconnected" variant="chart"
          title="未连接数据源" description="当前不绘制虚构心跳或趋势曲线" />
      </div>
      <p className="bc-chart-footnote"><Clock3 size={15} aria-hidden="true" />
        时间窗口、分组和聚合规则需要基于真实授权事件。</p>
    </CardContent>
  </Card>;
}
