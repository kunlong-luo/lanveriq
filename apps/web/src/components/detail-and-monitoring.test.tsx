import { describe, expect, it } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { DeviceDetailTabs } from './device-detail-tabs';
import { ActivityTrend, ConnectivityBreakdown, InventoryFreshness, UnconnectedMetrics } from './health-sections';

describe('NXT-02 read-only monitoring and detail presentation', () => {
  it('renders all metrics as unavailable rather than as fabricated zeros', () => {
    const html = renderToStaticMarkup(<UnconnectedMetrics />);
    expect(html).toContain('在线设备');
    expect(html).toContain('已授权设备总数');
    expect(html).toContain('无已验证的心跳汇总');
    expect(html).not.toContain('0 台');
    expect(html).not.toContain('演示设备 A');
  });
  it('keeps server connectivity, inventory freshness and queue coverage distinct', () => {
    const connection = renderToStaticMarkup(<ConnectivityBreakdown />);
    const inventory = renderToStaticMarkup(<InventoryFreshness />);
    expect(connection).toContain('设备连接分布');
    expect(connection).toContain('暂无连接状态统计数据');
    expect(connection).toContain('不计算健康百分比');
    expect(inventory).toContain('最新库存快照');
    expect(inventory).toContain('心跳接收状态');
    expect(inventory).toContain('待发送队列统计');
    expect(inventory).toContain('aria-label="最新库存快照：未连接"');
    expect(inventory).toContain('aria-label="心跳接收状态：未连接"');
    expect(inventory).toContain('aria-label="待发送队列统计：未连接"');
    expect(inventory).not.toContain('0 台');
  });
  it('does not invent a heartbeat trend when the data source is disconnected', () => {
    const html = renderToStaticMarkup(<ActivityTrend />);
    expect(html).toContain('设备活动趋势');
    expect(html).toContain('暂无经过授权的设备活动趋势数据');
    expect(html).toContain('不绘制虚构心跳或趋势曲线');
    expect(html).toContain('data-evidence-status="unconnected"');
    expect(html).toContain('lv-evidence-notice--chart');
    expect(html).toContain('role="note"');
    expect(html).not.toContain('<svg class="recharts');
  });

  it('renders scoped capacity and null fields without inventing values', () => {
    const html = renderToStaticMarkup(<DeviceDetailTabs row={{
      id:'00000000-0000-7000-8000-000000000001',label:'Synthetic',group:'Test',
      os:'Linux',osVersion:'24.04',cpu:'Synthetic CPU',memoryBytes:8_000_000_000,
      enrollment:'active',connectivity:'unknown',heartbeat:null,queue:null,
      inventory:{source:'agent_reported',revision:'1',
        observed_at:'2026-12-06T08:00:00Z',received_at:'2026-12-06T08:00:01Z',
        manufacturer:null,model:null,cpu_arch:'x86_64',physical_cores:null,logical_cores:8,
        os_family:'linux',os_build:null,kernel_release:null,os_arch:'x86_64',
        hardware_state:'available',manufacturer_state:'unsupported',desktop_state:'not_collected',
        operational:{volume_state:'available',network_state:'not_collected',interfaces:[],
          volumes:[{key:'root',mount_point:'/',filesystem:'ext4',total_bytes:'500000000000',
            free_bytes:'0',is_system:true}]}},
    }}/>);
    expect(html).toContain('挂载磁盘');
    expect(html).toContain('500,000,000,000 B');
    expect(html).toContain('0 B');
    expect(html).toContain('物理核心：尚未核验');
    expect(html).not.toContain('磁盘信息受限');
  });

  it('provides accessible read-only hardware/network/health tabs', () => {
    const html = renderToStaticMarkup(<DeviceDetailTabs />);
    expect(html).toContain('role="tablist"');
    expect(html).toContain('role="tab"');
    expect(html).toContain('aria-selected="true"');
    expect(html).toContain('role="tabpanel"');
    expect(html).toContain('硬件资产未连接');
    expect(html).toContain('网络');
    expect(html).toContain('data-evidence-status="unconnected"');
    // Inactive Base UI panels may be unmounted at SSR; Chromium tests
    // select Network/Health and assert their restricted/unverified semantics.
    expect(html).toContain('lv-evidence-notice--detail');
    expect(html).toContain('健康');
    expect(html).not.toContain('Intel Core');
  });
});
