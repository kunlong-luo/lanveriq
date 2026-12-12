import type { AssetInterface, AssetVolume, CollectionState, DirectoryRow, DirectoryState, HostMetricDetail, InventoryDetail } from '../components/device-directory';
import { isCanonicalUuid } from './uuid';

/**
 * NXT-03 source-generated DTO -> display-only boundary, intentionally
 * unmounted. Springdoc/Orval is the source of truth for wire schema; this
 * validator checks only security-critical fields and displayed values, and
 * discards additional fields such as MAC/IP/user IDs.
 *
 * A successful HTTP response is not proof of an authentic Spring session:
 * that is validated by the backend on every request, with independent
 * PostgreSQL, Caddy TLS and browser acceptance required before wiring.
 */
const connectivityStates = new Set(['online', 'stale', 'offline', 'revoked', 'unknown']);
const gapStates = new Set(['unknown', 'reported_risk', 'none_reported']);
const enrollments = new Set(['pending_certificate', 'active', 'revoked', 'retired']);
const isObject = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value);
const boundedText = (value: unknown): value is string =>
  typeof value === 'string' && value.trim().length > 0 && value.length <= 255;
const optionalText = (value: unknown): value is string | null | undefined =>
  value === null || value === undefined ||
  (typeof value === 'string' && value.length <= 255);
const hasOwn = (object: Record<string, unknown>, key: string) =>
  Object.prototype.hasOwnProperty.call(object, key);

const isoDateTime =
  /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|[+-]\d{2}:\d{2})$/;

function receivedAt(value: unknown): value is string | null | undefined {
  return value === null || value === undefined ||
    (typeof value === 'string' && isoDateTime.test(value) &&
     Number.isFinite(Date.parse(value)));
}

const assetText = (value: unknown, max: number): value is string | null =>
  value === null || (typeof value === 'string' && value.length <= max &&
    !/[\u0000-\u001f\u007f-\u009f]/u.test(value));
const assetKey = (value: unknown): value is string =>
  typeof value === 'string' && /^[A-Za-z0-9._:-]{1,128}$/.test(value);
const integer = (value: unknown, min: number, max: number): value is number =>
  typeof value === 'number' && Number.isSafeInteger(value) && value >= min && value <= max;
const nullableInteger = (value: unknown, min: number, max: number): value is number | null =>
  value === null || integer(value, min, max);
const nullableBoolean = (value: unknown): value is boolean | null =>
  value === null || typeof value === 'boolean';
const decimal = (value: unknown): value is string =>
  typeof value === 'string' && /^(0|[1-9][0-9]{0,18})$/.test(value) &&
  BigInt(value) <= 9223372036854775807n;
const collectionStates = new Set<unknown>([
  null, 'available', 'not_collected', 'unsupported', 'unavailable',
  'permission_denied', 'transient_error',
]);
const collectionState = (value: unknown): value is CollectionState => collectionStates.has(value);

/** Only explicit typed fields enter the view, never the server's raw JSON. */
function parseAssetDetail(raw: unknown): InventoryDetail | null {
  if (!isObject(raw) || raw.source !== 'agent_reported' ||
      !decimal(raw.revision) || raw.revision === '0' ||
      typeof raw.observed_at !== 'string' || !receivedAt(raw.observed_at) ||
      typeof raw.received_at !== 'string' || !receivedAt(raw.received_at) ||
      !assetText(raw.manufacturer, 256) || !assetText(raw.model, 256) ||
      !assetText(raw.cpu_arch, 64) ||
      !nullableInteger(raw.physical_cores, 1, 1024) ||
      !nullableInteger(raw.logical_cores, 1, 2048) ||
      (raw.physical_cores !== null && raw.logical_cores !== null &&
        raw.physical_cores > raw.logical_cores) ||
      (raw.os_family !== 'linux' && raw.os_family !== 'windows') ||
      !assetText(raw.os_build, 128) || !assetText(raw.kernel_release, 128) ||
      !assetText(raw.os_arch, 64) || !collectionState(raw.hardware_state) ||
      !collectionState(raw.manufacturer_state) || !collectionState(raw.desktop_state)) return null;

  let operational: InventoryDetail['operational'] = null;
  if (raw.operational !== null) {
    const op = raw.operational;
    if (!isObject(op) || !collectionState(op.volume_state) ||
        !collectionState(op.network_state) ||
        !Array.isArray(op.volumes) || op.volumes.length > 64 ||
        !Array.isArray(op.interfaces) || op.interfaces.length > 32) return null;
    const volumes: AssetVolume[] = [];
    const volumeKeys = new Set<string>();
    for (const v of op.volumes) {
      if (!isObject(v) || !assetKey(v.key) || volumeKeys.has(v.key) ||
          !assetText(v.mount_point, 256) || !v.mount_point?.trim() ||
          !assetText(v.filesystem, 64) || !decimal(v.total_bytes) ||
          (v.free_bytes !== null && (!decimal(v.free_bytes) ||
            BigInt(v.free_bytes) > BigInt(v.total_bytes))) ||
          !nullableBoolean(v.is_system)) return null;
      volumeKeys.add(v.key);
      volumes.push({key:v.key, mount_point:v.mount_point, filesystem:v.filesystem,
        total_bytes:v.total_bytes, free_bytes:v.free_bytes, is_system:v.is_system});
    }
    const interfaces: AssetInterface[] = [];
    const interfaceKeys = new Set<string>();
    for (const n of op.interfaces) {
      if (!isObject(n) || !assetKey(n.key) || interfaceKeys.has(n.key) ||
          !assetText(n.name, 128) || !n.name?.trim() || !assetText(n.kind, 32) ||
          (n.link_state !== null && n.link_state !== 'up' &&
            n.link_state !== 'down' && n.link_state !== 'unknown') ||
          !nullableBoolean(n.is_virtual) || !integer(n.address_count, 0, 16)) return null;
      interfaceKeys.add(n.key);
      interfaces.push({key:n.key, name:n.name, kind:n.kind, link_state:n.link_state,
        is_virtual:n.is_virtual, address_count:n.address_count});
    }
    operational = {volume_state:op.volume_state, network_state:op.network_state, volumes, interfaces};
  }
  return {source:raw.source, revision:raw.revision, observed_at:raw.observed_at,
    received_at:raw.received_at, manufacturer:raw.manufacturer, model:raw.model,
    cpu_arch:raw.cpu_arch, physical_cores:raw.physical_cores, logical_cores:raw.logical_cores,
    os_family:raw.os_family, os_build:raw.os_build, kernel_release:raw.kernel_release,
    os_arch:raw.os_arch, hardware_state:raw.hardware_state, manufacturer_state:raw.manufacturer_state,
    desktop_state:raw.desktop_state, operational};
}

function parseRow(raw: unknown): DirectoryRow | null {
  if (!isObject(raw) ||
      !isCanonicalUuid(raw.device_id) || !isCanonicalUuid(raw.group_id) ||
      !boundedText(raw.label) || !boundedText(raw.group_name) ||
      typeof raw.enrollment_state !== 'string' ||
      !enrollments.has(raw.enrollment_state) ||
      !optionalText(raw.os_name) || !optionalText(raw.os_version) || !optionalText(raw.cpu_model) ||
      (raw.memory_total_bytes !== null && raw.memory_total_bytes !== undefined &&
       (typeof raw.memory_total_bytes !== 'number' ||
        !Number.isSafeInteger(raw.memory_total_bytes) || raw.memory_total_bytes < 0)) ||
      !optionalText(raw.agent_version) ||
      !receivedAt(raw.heartbeat_received_at) ||
      (raw.data_gap_status != null &&
        (typeof raw.data_gap_status !== 'string' || !gapStates.has(raw.data_gap_status))) ||
      (raw.data_gap_status != null && raw.data_gap_status !== 'unknown' &&
        typeof raw.heartbeat_received_at !== 'string') ||
      (raw.connectivity_status != null &&
        (typeof raw.connectivity_status !== 'string' || !connectivityStates.has(raw.connectivity_status))) ||
      ((raw.connectivity_status === 'online' || raw.connectivity_status === 'stale') &&
        (raw.enrollment_state !== 'active' || typeof raw.heartbeat_received_at !== 'string')) ||
      (raw.enrollment_state !== 'active' && raw.connectivity_status === 'offline') ||
      (raw.queue_count !== null && raw.queue_count !== undefined &&
       (typeof raw.queue_count !== 'number' ||
        !Number.isSafeInteger(raw.queue_count) || raw.queue_count < 0))) {
    return null;
  }
  return {
    id: raw.device_id,
    label: raw.label,
    group: raw.group_name,
    groupId: raw.group_id,
    os: raw.os_name || null,
    osVersion: raw.os_version || null,
    cpu: typeof raw.cpu_model === 'string' ? raw.cpu_model : null,
    memoryBytes: typeof raw.memory_total_bytes === 'number' ? raw.memory_total_bytes : null,
    enrollment: raw.enrollment_state as DirectoryRow['enrollment'],
    // Server snapshot only; absent evidence never implies online.
    connectivity: (raw.connectivity_status ?? 'unknown') as DirectoryRow['connectivity'],
    heartbeat: typeof raw.heartbeat_received_at === 'string'
      ? new Date(raw.heartbeat_received_at).toISOString() : null,
    queue: typeof raw.queue_count === 'number' ? raw.queue_count : null,
    dataGapStatus: (raw.data_gap_status ?? 'unknown') as DirectoryRow['dataGapStatus'],
  };
}

export type ScopedDirectoryOptions = Readonly<{
  limit?: number; after?: string; groupId?: string; labelPrefix?: string;
}>;

export type ValidatedDirectoryPage =
  | Readonly<{ kind: 'ready'; rows: readonly DirectoryRow[]; hasMore: boolean; nextCursor: string | null }>
  | Readonly<{ kind: 'unavailable' }>;

export function validateScopedDirectoryPage(
  data: unknown,
  options: ScopedDirectoryOptions = {},
): ValidatedDirectoryPage {
  const limit = options.limit ?? 50;
  if (!Number.isSafeInteger(limit) || limit < 1 || limit > 100 ||
      (options.after !== undefined && !isCanonicalUuid(options.after)) ||
      (options.groupId !== undefined && (!isCanonicalUuid(options.groupId) ||
        options.groupId === '00000000-0000-0000-0000-000000000000'))) {
    return { kind: 'unavailable' };
  }
  if (!isObject(data) || !Array.isArray(data.items) ||
      !hasOwn(data, 'next_cursor') || data.items.length > limit) {
    return { kind: 'unavailable' };
  }
  const cursor = data.next_cursor;
  if (cursor !== null && !isCanonicalUuid(cursor)) return { kind: 'unavailable' };

  const rows: DirectoryRow[] = [];
  let previousId = options.after?.toLowerCase();
  for (const entry of data.items) {
    const row = parseRow(entry);
    if (!row || (options.groupId !== undefined &&
        row.groupId?.toLowerCase() !== options.groupId.toLowerCase())) {
      return { kind: 'unavailable' };
    }
    const id = row.id.toLowerCase();
    if (previousId !== undefined && id <= previousId) return { kind: 'unavailable' };
    rows.push(row);
    previousId = id;
  }
  if (cursor !== null &&
      (rows.length !== limit || cursor.toLowerCase() !== previousId)) {
    return { kind: 'unavailable' };
  }
  return { kind: 'ready', rows, hasMore: cursor !== null, nextCursor: cursor };
}

export type StagedConsoleResponse =
  | Readonly<{ kind: 'ok'; data: unknown }>
  | Readonly<{ kind: 'signed_out' | 'forbidden' | 'throttled' | 'unavailable' | 'not_found' }>;

export function projectConsoleList(
  response: StagedConsoleResponse,
  options: ScopedDirectoryOptions = {},
): DirectoryState {
  switch (response.kind) {
    case 'ok':
      return validateScopedDirectoryPage(response.data, options);
    case 'signed_out':
    case 'forbidden':
    case 'throttled':
    case 'unavailable':
      return { kind: response.kind };
    case 'not_found':
      return { kind: 'unavailable' };
  }
}

export type ScopedDeviceDetail =
  | Readonly<{ kind: 'ready'; row: DirectoryRow }>
  | Readonly<{ kind: 'signed_out' | 'forbidden' | 'throttled' | 'unavailable' | 'not_found' }>;

function parseHostMetrics(raw: unknown): HostMetricDetail | null {
  if (!isObject(raw) || raw.source !== 'agent_reported' ||
      (raw.freshness !== 'fresh' && raw.freshness !== 'stale') ||
      typeof raw.sampled_at !== 'string' || !receivedAt(raw.sampled_at) ||
      typeof raw.received_at !== 'string' || !receivedAt(raw.received_at) ||
      !nullableInteger(raw.cpu_usage_percent, 0, 100) ||
      (raw.memory_used_bytes !== null && !decimal(raw.memory_used_bytes)) ||
      (raw.uptime_seconds !== null && !decimal(raw.uptime_seconds)) ||
      (raw.system_volume_free_bytes !== null && !decimal(raw.system_volume_free_bytes)) ||
      [raw.cpu_usage_percent, raw.memory_used_bytes, raw.uptime_seconds,
        raw.system_volume_free_bytes].every(value => value === null)) return null;
  return {source:'agent_reported', sampled_at:raw.sampled_at, received_at:raw.received_at,
    freshness:raw.freshness, cpu_usage_percent:raw.cpu_usage_percent,
    memory_used_bytes:raw.memory_used_bytes, uptime_seconds:raw.uptime_seconds,
    system_volume_free_bytes:raw.system_volume_free_bytes};
}

/** Project an independently authorized detail response without retaining raw DTOs. */
export function projectConsoleDetail(response: StagedConsoleResponse, expectedId: string): ScopedDeviceDetail {
  if (!isCanonicalUuid(expectedId)) return { kind: 'unavailable' };
  if (response.kind !== 'ok') return { kind: response.kind };
  const row = parseRow(response.data);
  if (!row || row.id.toLowerCase() !== expectedId.toLowerCase() || !isObject(response.data)) {
    return {kind:'unavailable'};
  }
  const metrics = response.data.host_metrics == null ? undefined
    : parseHostMetrics(response.data.host_metrics);
  if (metrics === null || (metrics && row.enrollment !== 'active')) return {kind:'unavailable'};
  const detail = metrics ? {...row,hostMetrics:metrics} : row;
  if (response.data.inventory == null) return {kind:'ready',row:detail};
  const inventory = parseAssetDetail(response.data.inventory);
  return inventory ? {kind:'ready',row:{...detail,inventory}} : {kind:'unavailable'};
}

/** Separate ephemeral restricted read, never retained in DirectoryRow or query cache. */
export type RestrictedNetworkDetail = Readonly<{
  revision: string;
  interfaces: ReadonlyArray<Readonly<{key:string; name:string; mac_address:string|null;
    addresses: ReadonlyArray<Readonly<{ip:string; prefix_length:number; family:'ipv4'|'ipv6'; scope:string|null}>>}>>;
}>;
export type RestrictedNetworkResult =
  | Readonly<{kind:'ready'; detail:RestrictedNetworkDetail}>
  | Readonly<{kind:'signed_out'|'forbidden'|'throttled'|'unavailable'|'not_found'}>;

function validIp(value: unknown, family: 'ipv4'|'ipv6'): value is string {
  if (typeof value !== 'string') return false;
  if (family === 'ipv4') {
    const parts = value.split('.');
    return parts.length === 4 && parts.every(p => /^(0|[1-9][0-9]{0,2})$/.test(p) && Number(p)<=255);
  }
  if (!/^[0-9a-f:.]{2,45}$/.test(value) || !value.includes(':')) return false;
  try { return new URL('http://['+value+']/').hostname.startsWith('['); }
  catch { return false; }
}

export function projectRestrictedNetwork(response: StagedConsoleResponse, row: DirectoryRow): RestrictedNetworkResult {
  if (response.kind !== 'ok') return {kind:response.kind};
  const raw = response.data;
  const asset = row.inventory;
  const summary = asset?.operational;
  if (!asset || !summary || !isObject(raw) ||
      raw.device_id !== row.id || raw.source !== 'agent_reported' ||
      raw.revision !== asset.revision || raw.observed_at !== asset.observed_at ||
      raw.received_at !== asset.received_at || raw.network_state !== summary.network_state ||
      !Array.isArray(raw.interfaces) || raw.interfaces.length !== summary.interfaces.length ||
      raw.interfaces.length > 32) return {kind:'unavailable'};
  const interfaces: RestrictedNetworkDetail['interfaces'][number][] = [];
  for (const [index,nic] of raw.interfaces.entries()) {
    const expected = summary.interfaces[index];
    if (!isObject(nic) || nic.key !== expected.key || nic.name !== expected.name ||
        !(nic.mac_address === null || typeof nic.mac_address === 'string' &&
          /^([0-9a-f]{2}:){5}[0-9a-f]{2}$/.test(nic.mac_address)) ||
        !Array.isArray(nic.addresses) || nic.addresses.length !== expected.address_count ||
        nic.addresses.length > 16) return {kind:'unavailable'};
    const addresses: RestrictedNetworkDetail['interfaces'][number]['addresses'][number][] = [];
    const unique = new Set<string>();
    for (const address of nic.addresses) {
      if (!isObject(address) || (address.family !== 'ipv4' && address.family !== 'ipv6') ||
          !validIp(address.ip,address.family) ||
          !integer(address.prefix_length,0,address.family === 'ipv4' ? 32 : 128) ||
          (address.scope !== null && (typeof address.scope !== 'string' ||
            !['global','private','link_local','loopback','unknown'].includes(address.scope)))) {
        return {kind:'unavailable'};
      }
      const normalizedIp = address.family === 'ipv6'
        ? new URL('http://['+address.ip+']/').hostname : address.ip;
      const key = normalizedIp+'/'+address.prefix_length;
      if (unique.has(key)) return {kind:'unavailable'};
      unique.add(key);
      addresses.push({ip:address.ip,prefix_length:address.prefix_length,
        family:address.family,scope:address.scope});
    }
    interfaces.push({key:expected.key,name:expected.name,mac_address:nic.mac_address,addresses});
  }
  return {kind:'ready',detail:{revision:asset.revision,interfaces}};
}

/** Single-owner local MVP-07 only. Never retain raw detail or show a
 * list/detail pair that disagrees on the authorized device or inventory.
 * Missing or inconsistent os_version must never be inferred. */
export function projectLocalInventory(
  page: DirectoryState, response: StagedConsoleResponse, expectedId: string,
): DirectoryRow | null {
  if (!isCanonicalUuid(expectedId) || page.kind !== 'ready' || page.hasMore ||
      page.rows.length !== 1 || response.kind !== 'ok') return null;
  const listed = page.rows[0];
  const detail = parseRow(response.data);
  if (!detail || listed.id !== expectedId || detail.id !== expectedId ||
      listed.label !== detail.label || listed.group !== detail.group ||
      !boundedText(detail.os) || !boundedText(detail.osVersion) || !boundedText(detail.cpu) ||
      typeof detail.memoryBytes !== 'number' || detail.memoryBytes <= 0 ||
      listed.os !== detail.os || listed.osVersion !== detail.osVersion || listed.cpu !== detail.cpu ||
      listed.memoryBytes !== detail.memoryBytes) return null;
  return detail;
}
