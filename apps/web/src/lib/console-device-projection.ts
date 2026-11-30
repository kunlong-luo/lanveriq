import type { DirectoryRow, DirectoryState } from '../components/device-directory';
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

/** Project an independently authorized detail response without retaining raw DTOs. */
export function projectConsoleDetail(response: StagedConsoleResponse, expectedId: string): ScopedDeviceDetail {
  if (!isCanonicalUuid(expectedId)) return { kind: 'unavailable' };
  if (response.kind !== 'ok') return { kind: response.kind };
  const row = parseRow(response.data);
  return row && row.id.toLowerCase() === expectedId.toLowerCase()
    ? { kind: 'ready', row } : { kind: 'unavailable' };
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
