import { describe, expect, it } from 'vitest';
import { projectRestrictedNetwork, projectConsoleDetail, projectConsoleList, projectLocalInventory, validateScopedDirectoryPage } from './console-device-projection';

const one = '00000000-0000-7000-8000-000000000001';
const two = '00000000-0000-7000-8000-000000000002';
const device = (device_id = one) => ({
  device_id, group_id: '00000000-0000-7000-8000-000000000100',
  label: '合成单测终端', group_name: '安全测试组',
  enrollment_state: 'active', heartbeat_received_at: null,
  queue_count: null, os_name: null, agent_version: null,
  mac_address: 'SECRET-MAC', ip_address: 'SECRET-IP',
  employee_id: 'SECRET-USER',
});
const page = (items: unknown[], next_cursor: string | null = null) => ({ items, next_cursor });

describe('NXT-03 authorized REST response -> Next.js display state', () => {
  it('keeps latest metrics detail-only, exact, and separate from connectivity', () => {
    const host_metrics = {source:'agent_reported', sampled_at:'2026-12-12T00:00:00Z',
      received_at:'2026-12-12T00:00:01Z', freshness:'stale', cpu_usage_percent:0,
      memory_used_bytes:'9223372036854775807', uptime_seconds:null,
      system_volume_free_bytes:'0', private_path:'SECRET-PATH'};
    const response = {kind:'ok' as const,data:{...device(),host_metrics}};
    const detail = projectConsoleDetail(response, one);
    expect(detail).toMatchObject({kind:'ready',row:{connectivity:'unknown',
      hostMetrics:{freshness:'stale',cpu_usage_percent:0,
        memory_used_bytes:'9223372036854775807',system_volume_free_bytes:'0'}}});
    expect(JSON.stringify(detail)).not.toContain('SECRET-PATH');
    expect(JSON.stringify(validateScopedDirectoryPage(page([response.data])))).not.toContain('hostMetrics');
    expect(projectConsoleDetail({kind:'ok',data:device()},one)).toMatchObject({kind:'ready'});
    expect(JSON.stringify(projectConsoleDetail({kind:'ok',data:device()},one))).not.toContain('hostMetrics');
    for (const patch of [{cpu_usage_percent:101},{memory_used_bytes:9007199254740992},
      {sampled_at:'yesterday'},{freshness:'live'},{uptime_seconds:'-1'}]) {
      expect(projectConsoleDetail({kind:'ok',data:{...device(),
        host_metrics:{...host_metrics,...patch}}},one)).toEqual({kind:'unavailable'});
    }
    expect(projectConsoleDetail({kind:'ok',data:{...response.data,enrollment_state:'revoked'}},one))
      .toEqual({kind:'unavailable'});
  });

  it('keeps an authenticated empty page distinct from missing or invalid payload', () => {
    expect(validateScopedDirectoryPage(page([]))).toEqual({
      kind: 'ready', rows: [], hasMore: false, nextCursor: null,
    });
    for (const payload of [null, [], {}, { items: [] }, { next_cursor: null },
      { items: null, next_cursor: null }, page([], one)]) {
      expect(validateScopedDirectoryPage(payload)).toEqual({ kind: 'unavailable' });
    }
  });

  it('never infers online from an active credential or an old heartbeat', () => {
    const result = validateScopedDirectoryPage(page([
      { ...device(), heartbeat_received_at: '2026-11-01T07:05:09.123Z',
        os_name: 'Pop!_OS', queue_count: 0 },
    ]));
    expect(result.kind).toBe('ready');
    if (result.kind !== 'ready') return;
    expect(result.rows).toHaveLength(1);
    expect(result.rows[0]).toMatchObject({
      id: one, label: '合成单测终端', group: '安全测试组',
      connectivity: 'unknown', heartbeat: '2026-11-01T07:05:09.123Z',
      queue: 0, os: 'Pop!_OS',
    });
    expect(JSON.stringify(result)).not.toMatch(/SECRET-MAC|SECRET-IP|SECRET-USER/);
  });

  it('refuses missing mandatory fields, invented status and invalid counters', () => {
    for (const key of ['device_id', 'group_id', 'label', 'group_name', 'enrollment_state']) {
      const altered: Record<string, unknown> = { ...device() };
      delete altered[key];
      expect(validateScopedDirectoryPage(page([altered]))).toEqual({ kind: 'unavailable' });
    }
    for (const patch of [
      { device_id: '../api/v1/auth/logout' }, { group_id: '' },
      { enrollment_state: 'online' }, { heartbeat_received_at: 'yesterday' },
      { queue_count: -1 }, { queue_count: Number.MAX_SAFE_INTEGER + 1 },
      { queue_count: '0' }, { os_name: { nested: 'bad' } },
    ]) {
      expect(validateScopedDirectoryPage(page([{ ...device(), ...patch }])))
        .toEqual({ kind: 'unavailable' });
    }
  });

  it('keeps reported gap risk distinct from an empty queue or missing heartbeat', () => {
    const sample = {...device(), heartbeat_received_at:'2026-12-07T00:00:00Z', queue_count:0};
    for (const data_gap_status of ['reported_risk','none_reported','unknown']) {
      expect(validateScopedDirectoryPage(page([{...sample,data_gap_status}])))
        .toMatchObject({kind:'ready',rows:[{queue:0,dataGapStatus:data_gap_status}]});
    }
    expect(validateScopedDirectoryPage(page([device()])))
      .toMatchObject({kind:'ready',rows:[{dataGapStatus:'unknown'}]});
    for (const data of [{...sample,data_gap_status:'complete'},
      {...device(),data_gap_status:'reported_risk'}]) {
      expect(validateScopedDirectoryPage(page([data]))).toEqual({kind:'unavailable'});
    }
  });

  it('projects only bounded scoped CPU/memory and rejects unsafe inventory types', () => {
    const result = validateScopedDirectoryPage(page([{
      ...device(), os_name: 'Synthetic Inventory Linux',
      cpu_model: 'Synthetic Inventory CPU', memory_total_bytes: 8_000_000_000,
    }]));
    expect(result).toMatchObject({
      kind: 'ready', rows: [{
        id: one, os: 'Synthetic Inventory Linux',
        cpu: 'Synthetic Inventory CPU', memoryBytes: 8_000_000_000,
      }],
    });
    for (const patch of [
      {cpu_model: {serialized: 'unsafe'}},
      {cpu_model: 'x'.repeat(256)},
      {memory_total_bytes: -1},
      {memory_total_bytes: '8000000000'},
      {memory_total_bytes: Number.MAX_SAFE_INTEGER + 1},
    ]) {
      expect(validateScopedDirectoryPage(page([{...device(), ...patch}])))
        .toEqual({kind: 'unavailable'});
    }
    // Raw sensitive inventory never becomes a DirectoryRow.
    expect(JSON.stringify(result)).not.toMatch(/SECRET-MAC|SECRET-IP|SECRET-USER/);
  });

  it('enforces bounded ascending UUID keyset pagination without duplicates', () => {
    expect(validateScopedDirectoryPage(page([device(one), device(two)],two),{limit:2}))
      .toMatchObject({kind:'ready',hasMore:true,nextCursor:two});
    for (const payload of [
      page([device(two),device(one)]), page([device(one),device(one)]),
      page([device(one)],one), page([device(one),device(two)],one),
      page([device(one),device(two),device('00000000-0000-7000-8000-000000000003')]),
      { items:[device(one)], next_cursor: undefined },
    ]) {
      expect(validateScopedDirectoryPage(payload, {limit:2}))
        .toEqual({kind:'unavailable'});
    }
    expect(validateScopedDirectoryPage(page([device(one)]), {after:one}))
      .toEqual({kind:'unavailable'});
    expect(validateScopedDirectoryPage(page([]), {after:'bad'}))
      .toEqual({kind:'unavailable'});
    expect(validateScopedDirectoryPage(page([]), {limit:101}))
      .toEqual({kind:'unavailable'});
  });

  it('never preserves rows for denied, throttled, signed-out or failed requests', () => {
    for (const kind of ['signed_out','forbidden','throttled','unavailable'] as const) {
      expect(projectConsoleList({kind})).toEqual({kind});
    }
    expect(projectConsoleList({kind:'not_found'})).toEqual({kind:'unavailable'});
    expect(projectConsoleList({kind:'ok',data:{items:[]}})).toEqual({kind:'unavailable'});
  });
});

describe('MVP-07 same authorized device and inventory', () => {
  const raw = { ...device(), os_name: 'Synthetic Linux', os_version: '24.04', cpu_model: 'Synthetic CPU',
    memory_total_bytes: 8_000_000_000 };
  const listed = validateScopedDirectoryPage(page([raw]));
  it('only exposes matching allowlisted fields including reported OS version', () => {
    const projected = projectLocalInventory(listed, {kind:'ok', data:raw}, one);
    expect(projected).toMatchObject({id:one, os:'Synthetic Linux', osVersion:'24.04',
      cpu:'Synthetic CPU', memoryBytes:8_000_000_000});
    expect(JSON.stringify(projected)).not.toMatch(/SECRET-MAC|SECRET-IP|SECRET-USER|os_version/);
  });
  it('rejects missing, malformed, mismatched, unauthorized and incomplete data', () => {
    for (const data of [null, {...raw, device_id:two}, {...raw, os_name:null},
      {...raw, os_version:null}, {...raw, os_version:undefined}, {...raw, os_version:''},
      {...raw, os_version:'25.04'}, {...raw, os_version:24}, {...raw, os_version:'x'.repeat(256)},
      {...raw, cpu_model:''}, {...raw, memory_total_bytes:0},
      {...raw, memory_total_bytes:9_000_000_000}, {...raw, os_name:'Other'},
      {...raw, group_name:'Other group'}]) {
      expect(projectLocalInventory(listed, {kind:'ok', data}, one)).toBeNull();
    }
    for (const kind of ['signed_out','forbidden','throttled','unavailable','not_found'] as const) {
      expect(projectLocalInventory(listed, {kind}, one)).toBeNull();
    }
    expect(projectLocalInventory({kind:'unavailable'}, {kind:'ok',data:raw}, one)).toBeNull();
    expect(projectLocalInventory(validateScopedDirectoryPage(page([raw],one),{limit:1}),
      {kind:'ok',data:raw},one)).toBeNull();
    expect(projectLocalInventory(listed,{kind:'ok',data:raw},two)).toBeNull();
  });
});

describe('MVP-15 server connectivity snapshot', () => {
  it('projects server states without using the browser clock', () => {
    for (const connectivity_status of ['online', 'stale', 'offline', 'unknown'] as const) {
      expect(validateScopedDirectoryPage(page([{...device(), connectivity_status,
        heartbeat_received_at: '2026-11-01T07:05:09.123Z'}])))
        .toMatchObject({kind:'ready',rows:[{connectivity:connectivity_status}]});
    }
    expect(projectConsoleDetail({kind:'ok',data:{...device(),enrollment_state:'revoked',
      connectivity_status:'revoked'}},one)).toMatchObject({kind:'ready',row:{connectivity:'revoked'}});
  });
  it('rejects invalid or contradictory status instead of showing online', () => {
    for (const patch of [
      {connectivity_status:'invented'}, {connectivity_status:'online'},
      {connectivity_status:'stale'}, {connectivity_status:'online',enrollment_state:'revoked',
        heartbeat_received_at:'2026-11-01T07:05:09Z'},
    ]) expect(validateScopedDirectoryPage(page([{...device(),...patch}])))
      .toEqual({kind:'unavailable'});
  });
});

describe('MVP-14 scoped directory and detail projection', () => {
  it('rejects a returned row outside the requested group intersection', () => {
    const groupId=device().group_id;
    expect(validateScopedDirectoryPage(page([device()]), {groupId}))
      .toMatchObject({kind:'ready',rows:[{groupId}]});
    expect(validateScopedDirectoryPage(page([device()]), {groupId:two}))
      .toEqual({kind:'unavailable'});
  });
  it('projects only the requested device and keeps unknown status and omitted inventory honest', () => {
    const result=projectConsoleDetail({kind:'ok',data:device()},one);
    expect(result).toMatchObject({kind:'ready',row:{id:one,groupId:device().group_id,
      connectivity:'unknown',os:null,cpu:null,memoryBytes:null}});
    expect(JSON.stringify(result)).not.toMatch(/SECRET-MAC|SECRET-IP|SECRET-USER/);
    expect(projectConsoleDetail({kind:'ok',data:device(two)},one)).toEqual({kind:'unavailable'});
    for (const kind of ['signed_out','forbidden','throttled','unavailable','not_found'] as const) {
      expect(projectConsoleDetail({kind},one)).toEqual({kind});
    }
  });
});

describe('PF-03 detail-only inventory whitelist', () => {
  const snapshot = {
    source:'agent_reported', revision:'9223372036854775806',
    observed_at:'2026-12-06T08:00:00.123456Z', received_at:'2026-12-06T08:00:01.123456Z',
    manufacturer:null,model:null,cpu_arch:'x86_64',physical_cores:4,logical_cores:8,
    os_family:'linux',os_build:null,kernel_release:'synthetic-kernel',os_arch:'x86_64',
    hardware_state:'available',manufacturer_state:'unsupported',desktop_state:'permission_denied',
    operational:{volume_state:'available',network_state:'available',
      volumes:[{key:'root',mount_point:'/',filesystem:'ext4',total_bytes:'9223372036854775807',
        free_bytes:'0',is_system:true}],
      interfaces:[{key:'nic-1',name:'eth0',kind:null,link_state:null,is_virtual:null,
        address_count:0,mac_address:'SECRET-MAC',ip_address:'SECRET-IP'}]},
  };
  it('accepts bounded exact revision and capacity strings without retaining raw addresses', () => {
    const data = {...device(),inventory:snapshot};
    const result = projectConsoleDetail({kind:'ok',data},one);
    expect(result).toMatchObject({kind:'ready',row:{inventory:{revision:snapshot.revision,
      desktop_state:'permission_denied',operational:{volumes:[{free_bytes:'0'}],
        interfaces:[{address_count:0}]}}}});
    expect(JSON.stringify(result)).not.toMatch(/SECRET-MAC|SECRET-IP|SECRET-USER/);
    expect(JSON.stringify(validateScopedDirectoryPage(page([data])))).not.toContain('inventory');
    expect(projectConsoleDetail({kind:'ok',data:{...data,inventory:{...snapshot,operational:null}}},one))
      .toMatchObject({kind:'ready',row:{inventory:{operational:null}}});
  });
  it('rejects invalid revisions, states, counts, capacities and duplicate children', () => {
    for (const inventory of [
      {...snapshot,revision:'9223372036854775808'},
      {...snapshot,hardware_state:'healthy'},
      {...snapshot,physical_cores:9},
      {...snapshot,operational:{...snapshot.operational,
        interfaces:[{...snapshot.operational.interfaces[0],address_count:17}]}},
      {...snapshot,operational:{...snapshot.operational,
        volumes:[{...snapshot.operational.volumes[0],total_bytes:'1',free_bytes:'2'}]}},
      {...snapshot,operational:{...snapshot.operational,
        volumes:[snapshot.operational.volumes[0],snapshot.operational.volumes[0]]}},
    ]) expect(projectConsoleDetail({kind:'ok',data:{...device(),inventory}},one))
      .toEqual({kind:'unavailable'});
  });
});


describe('PF-03 independently audited raw network projection',()=>{
  const observed='2026-12-06T00:00:00Z', received='2026-12-06T00:00:01Z';
  const row = {id:one,inventory:{revision:'7',observed_at:observed,received_at:received,
    operational:{network_state:'available',interfaces:[{key:'eth0',name:'Synthetic NIC',address_count:2}]}}} as unknown as import('../components/device-directory').DirectoryRow;
  const ipv4={ip:'192.0.2.41',prefix_length:24,family:'ipv4',scope:'global'};
  const ipv6={ip:'2001:db8::41',prefix_length:64,family:'ipv6',scope:null};
  const nic={key:'eth0',name:'Synthetic NIC',mac_address:'02:00:00:00:00:01',addresses:[ipv4,ipv6]};
  const raw={device_id:one,source:'agent_reported',revision:'7',observed_at:observed,
    received_at:received,network_state:'available',interfaces:[nic]};
  it('accepts only same device, revision, times, summary and bounded typed addresses',()=>{
    expect(projectRestrictedNetwork({kind:'ok',data:raw},row)).toMatchObject({
      kind:'ready',detail:{revision:'7',interfaces:[nic]}});
    for (const patch of [{device_id:two},{revision:'8'},{source:'invented'},{received_at:observed},
      {interfaces:[]},{interfaces:[{...nic,mac_address:'secret'}]},
      {interfaces:[{...nic,addresses:[ipv4,{...ipv6,ip:'not-ip'}]}]},
      {interfaces:[{...nic,addresses:[ipv4,{...ipv6,prefix_length:129}]}]},
      {interfaces:[{...nic,addresses:[ipv6,{...ipv6,ip:'2001:db8:0:0:0:0:0:41'}]}]}]) {
      expect(projectRestrictedNetwork({kind:'ok',data:{...raw,...patch}},row)).toEqual({kind:'unavailable'});
    }
    expect(projectRestrictedNetwork({kind:'not_found'},row)).toEqual({kind:'not_found'});
    expect(projectRestrictedNetwork({kind:'ok',data:raw},{...row,inventory:undefined}))
      .toEqual({kind:'unavailable'});
  });
});
