'use client';

import { Tabs } from '@base-ui/react/tabs';
import { Activity, Cpu, Network, Stethoscope } from 'lucide-react';
import { EvidenceNotice, EvidenceValue, type EvidenceStatus } from './ui/evidence-state';
import { statusLabel, type CollectionState, type DirectoryRow, type HostMetricDetail } from './device-directory';
import type { RestrictedNetworkDetail } from '../lib/console-device-projection';
import { Card, CardHeader, CardTitle, CardDescription } from './ui/card';

const tabs = [
  { id: 'hardware', label: '硬件', Icon: Cpu },
  { id: 'network', label: '网络', Icon: Network },
  { id: 'health', label: '健康', Icon: Activity },
  { id: 'diagnostics', label: '诊断', Icon: Stethoscope },
] as const;

type TabId = (typeof tabs)[number]['id'];

const descriptions: Record<TabId, { status: EvidenceStatus; title: string; message: string }> = {
  hardware: {
    status: 'unconnected',
    title: '硬件资产未连接',
    message: 'CPU、内存、磁盘、操作系统均需来自通过授权的库存快照，不能使用占位硬件参数。',
  },
  network: {
    status: 'restricted',
    title: '网络信息受限',
    message: 'IP、MAC、网卡等敏感字段需要后端按设备组与数据类别分别授权，当前不显示。',
  },
  health: {
    status: 'unverified',
    title: '尚无可信健康证据',
    message: '未收到已授权的服务器心跳与采集覆盖信息，不能推断设备在线或离线。',
  },
  diagnostics: {
    status: 'unverified',
    title: '尚无授权诊断快照',
    message: '诊断只使用当前已授权的设备详情，不发起远程命令、主动探测或自动恢复。',
  },
};

const collectionLabels: Record<Exclude<CollectionState, null>, string> = {
  available: '已报告可用', not_collected: '未采集', unsupported: '不支持',
  unavailable: '不可用', permission_denied: '采集权限被拒绝', transient_error: '临时采集错误',
};
const collectionLabel = (state: CollectionState | undefined): string =>
  state == null ? '未验证' : collectionLabels[state];

const bytes = (value: string | null) => value === null ? null : `${BigInt(value).toLocaleString('zh-CN')} B`;
const booleanLabel = (value: boolean | null) => value === null ? null : value ? '是' : '否';

function DetailFields({fields}: {fields: readonly (readonly [string, string | number | null | undefined])[]}) {
  return <dl className="detail-summary-grid">
    {fields.map(([label,value]) => <div className="detail-summary-item" key={label}>
      <dt>{label}</dt><dd>{value === '' || value == null ? <EvidenceValue status="unverified" context={label}/> : value}</dd>
    </div>)}
  </dl>;
}

/** Latest authorized snapshot only. Server determines freshness at query time. */
export function HostMetricSummary({sample}: {sample?: HostMetricDetail}) {
  if (!sample) return <EvidenceNotice status="unverified" title="暂无授权主机运行指标"
    description="未收到当前授权的轻量指标；未知不等于零。"/>;
  return <section aria-label="主机运行指标">
    <h3>主机运行指标</h3>
    <p>{sample.freshness === 'fresh' ? '查询时为近期样本' : '样本已过期，仅供历史参考'} · Agent 报告，非实时探测</p>
    <DetailFields fields={[
      ['CPU 使用率',sample.cpu_usage_percent == null ? null : sample.cpu_usage_percent + '%'],
      ['已使用内存',bytes(sample.memory_used_bytes)],
      ['运行时长',sample.uptime_seconds == null ? null : BigInt(sample.uptime_seconds).toLocaleString('zh-CN') + ' 秒'],
      ['系统卷剩余空间',bytes(sample.system_volume_free_bytes)],
      ['指标采样时间（UTC）',sample.sampled_at],
      ['服务器指标接收时间（UTC）',sample.received_at],
    ]}/>
  </section>;
}

/** Pure snapshot interpretation: no timers, network probes or inferred root causes. */
export function deviceDiagnosticSummary(row: DirectoryRow): readonly (readonly [string, string])[] {
  const connectivity = row.enrollment === 'revoked' || row.enrollment === 'retired'
    ? '身份已撤销或退役；不尝试恢复连接'
    : row.enrollment === 'pending_certificate' ? '注册尚未完成；检查授权注册流程'
    : row.connectivity === 'online' ? '服务器最近心跳状态为在线；不代表所有服务正常'
    : row.connectivity === 'stale' ? '服务器心跳延迟；请在终端检查 Agent 和网络'
    : row.connectivity === 'offline' ? '服务器报告离线；请在终端核查运行与网络状态'
    : '连接状态未知；不能确认故障原因';
  const queue = row.queue == null ? '尚无队列证据'
    : row.queue > 0 ? '存在待发送记录；仅表示最近上报的积压，不代表已经丢失'
    : '最近上报队列为零；不代表历史数据完整';
  const gaps = row.dataGapStatus === 'reported_risk' ? '已报告缺口风险；实际丢失量未知'
    : row.dataGapStatus === 'none_reported' ? '未报告缺口风险；不能证明数据完整'
    : '缺口风险未知';
  return [
    ['连接诊断', connectivity],
    ['发送队列', queue],
    ['数据覆盖', gaps],
    ['资产采集', row.inventory ? collectionLabel(row.inventory.hardware_state) : '尚无授权资产快照'],
  ];
}

/**
 * NXT-15: Base UI owns the WAI-ARIA tabs, roving focus and arrow-key
 * activation. Only visual classes and safe read-only messages live here.
 * No data fetch, browser storage or inferred device health.
 */
export function DeviceDetailTabs({row,networkDetail,onReadNetwork,onHideNetwork}: Readonly<{
  row?: DirectoryRow; networkDetail?: RestrictedNetworkDetail|null;
  onReadNetwork?: () => void; onHideNetwork?: () => void;
}> = {}) {
  const inventory = row?.inventory;
  const operational = inventory?.operational;
  return <Card className="detail-tabs-card">
    <Tabs.Root defaultValue={networkDetail ? "network" : "hardware"} className="bc-device-tabs"
      onValueChange={value => { if (value !== "network") onHideNetwork?.(); }}>
      <CardHeader><CardTitle>设备资产与健康</CardTitle>
        <CardDescription>{row ? '仅展示本次服务端授权的白名单字段。' : '这些标签页仅提供正式只读详情页的布局。'}</CardDescription>
      </CardHeader>
      <Tabs.List className="detail-tab-list" aria-label="设备详情分类" activateOnFocus>
        {tabs.map(({ id, label, Icon }) =>
          <Tabs.Tab key={id} value={id}
            className={state => state.active ? 'detail-tab selected' : 'detail-tab'}>
            <Icon size={17} aria-hidden="true"/>{label}
          </Tabs.Tab>)}
      </Tabs.List>
      {tabs.map(({ id }) => {
        const detail = descriptions[id];
        return <Tabs.Panel key={id} value={id} className="detail-tab-content">
          {row && id === 'hardware' ? <>
            <DetailFields fields={[
              ['操作系统', row.os], ['系统版本', row.osVersion],
              ['系统类型', inventory?.os_family], ['系统架构', inventory?.os_arch],
              ['系统构建', inventory?.os_build], ['内核版本', inventory?.kernel_release],
              ['CPU', row.cpu], ['CPU 架构', inventory?.cpu_arch],
              ['物理核心', inventory?.physical_cores], ['逻辑核心', inventory?.logical_cores],
              ['内存', row.memoryBytes == null ? null : `${(row.memoryBytes / 1_000_000_000).toLocaleString('zh-CN', {maximumFractionDigits:1})} GB`],
              ['制造商', inventory?.manufacturer], ['型号', inventory?.model],
            ]}/>
            <h3>挂载磁盘</h3>
            {operational ? <>
              <p>采集状态：{collectionLabel(operational.volume_state)}</p>
              {operational.volumes.map(volume => <section key={volume.key} aria-label={volume.mount_point}>
                <DetailFields fields={[
                  ['挂载点', volume.mount_point], ['文件系统', volume.filesystem],
                  ['总容量', bytes(volume.total_bytes)], ['可用容量（快照）', bytes(volume.free_bytes)],
                  ['系统卷', booleanLabel(volume.is_system)],
                ]}/>
              </section>)}
              {operational.volumes.length === 0 && <p>本次快照无已报告的磁盘条目。</p>}
            </> : <EvidenceNotice status={inventory ? 'restricted' : 'unverified'}
              title={inventory ? '磁盘信息受限' : '尚无磁盘快照'}
              description="仅在当前设备组和数据类别授权后显示磁盘信息。"/>}
          </> : row && id === 'network' && operational ? <>
            <p>采集状态：{collectionLabel(operational.network_state)}</p>
            <p>仅显示授权网卡概要；原始 IP/MAC 不在此健康接口公开。</p>
            {operational.interfaces.map(nic => <section key={nic.key} aria-label={nic.name}>
              <DetailFields fields={[
                ['网卡名称', nic.name], ['类型', nic.kind], ['链路状态', nic.link_state],
                ['虚拟网卡', booleanLabel(nic.is_virtual)], ['已报告地址数', nic.address_count],
              ]}/>
            </section>)}
            {operational.interfaces.length === 0 && <p>本次快照无已报告的网卡条目。</p>}
            {onReadNetwork && <button type="button" className="secondary-action" onClick={onReadNetwork}>
              {networkDetail ? '重新读取 IP/MAC' : '授权读取 IP/MAC（审计）'}</button>}
            {networkDetail && <section aria-label="本次授权网络地址">
              <p>已审计的 Agent 报告 · 修订 {networkDetail.revision} · 仅本次显示</p>
              <button type="button" className="secondary-action" onClick={onHideNetwork}>隐藏 IP/MAC</button>
              {networkDetail.interfaces.map(nic => <section key={nic.key} aria-label={nic.name+' 地址'}>
                <DetailFields fields={[['MAC',nic.mac_address]]}/>
                {nic.addresses.map(address => <DetailFields key={address.ip+'/'+address.prefix_length}
                  fields={[[address.family==='ipv4'?'IPv4':'IPv6',address.ip+'/'+address.prefix_length],
                    ['地址范围',address.scope]]}/>)}
                {nic.addresses.length===0 && <p>本次快照无已报告地址。</p>}
              </section>)}
            </section>}
          </> : row && id === 'health' ? <><DetailFields fields={[
            ['连接状态（查询时）', statusLabel[row.connectivity]],
            ['服务器最近接收心跳（UTC）', row.heartbeat ?? '尚无已接收心跳'],
            ['最近上报待发送队列', row.queue == null ? null : `${row.queue} 条`],
            ['最近上报数据缺口风险', row.dataGapStatus === 'reported_risk' ? '已报告缺口风险（实际丢失量未知）' :
              row.dataGapStatus === 'none_reported' ? '未报告缺口风险（不代表数据完整）' : '未知'],
            ['资产数据来源', inventory ? 'Agent 报告（非独立硬件核验）' : null],
            ['资产修订', inventory?.revision],
            ['Agent 观察时间（UTC）', inventory?.observed_at],
            ['服务器资产接收时间（UTC）', inventory?.received_at],
            ['采集覆盖', collectionLabel(inventory?.hardware_state)],
            ['制造商型号采集', collectionLabel(inventory?.manufacturer_state)],
            ['桌面会话采集', collectionLabel(inventory?.desktop_state)],
          ]}/><HostMetricSummary sample={row.hostMetrics}/></> : row && id === 'diagnostics' ? <>
            <h3>授权快照诊断</h3>
            <p>仅依据本次服务器授权数据；不是实时探测或根因确认。</p>
            <DetailFields fields={deviceDiagnosticSummary(row)}/>
            <DetailFields fields={[
              ['最近接收心跳（UTC）', row.heartbeat],
              ['待发送记录', row.queue == null ? null : String(row.queue) + ' 条'],
              ['资产快照接收时间（UTC）', inventory?.received_at],
            ]}/>
            <p>若需进一步排查，请通过已批准的本地 Agent 诊断流程核实。此页面不会执行命令或自动恢复。</p>
          </> : <EvidenceNotice status={detail.status} title={detail.title}
            description={detail.message} />}
        </Tabs.Panel>;
      })}
    </Tabs.Root>
  </Card>;
}
