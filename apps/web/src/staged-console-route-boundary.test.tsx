import { describe, expect, it } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { StagedConsoleRouteBoundary, createRouteOperationScope, invalidateRouteSession, ownerDirectoryDraft, routeRequestSignal, type SyntheticRouteView } from './staged-console-route-boundary';

describe('NXT-08-A isolated App Router multi-page session boundary', () => {
  it.each(['overview', 'devices', 'monitoring'] as const)(
    'never SSRs credentials, authorized navigation, metrics or device rows on %s', view => {
      const html = renderToStaticMarkup(<StagedConsoleRouteBoundary view={view}/>);
      expect(html).toContain('data-route-view="' + view + '"');
      expect(html).toContain('data-route-state="checking"');
      expect(html).toContain('正在重新验证合成管理员会话');
      expect(html).toContain('取消等待');
      expect(html).not.toContain('data-route-principal="synthetic-browser-a"');
      expect(html).not.toContain('SyntheticBrowserA-1');
      expect(html).not.toContain('已授权设备总数');
      expect(html).not.toContain('href="/synthetic-console-route/');
      expect(html).not.toContain('id="route-pass"');
      expect(html).not.toContain('role="tablist"');
      expect(html).not.toContain('action="/api');
      expect(html).not.toContain('sessionStorage');
      expect(html).not.toContain('localStorage');
    },
  );

  it('keeps each route deterministic and excludes account information from markup', () => {
    for (const view of ['overview', 'devices', 'monitoring'] as SyntheticRouteView[]) {
      const html = renderToStaticMarkup(<StagedConsoleRouteBoundary view={view}/>);
      expect(html).toContain('data-route-view="' + view + '"');
      expect(html).toContain('data-route-principal=""');
      expect(html).not.toContain('/api/v1/');
    }
  });
});

describe('PF-05 explicit isolated realtime route', () => {
  it('starts with an empty deterministic shell and no live data or dead links', () => {
    const html=renderToStaticMarkup(<StagedConsoleRouteBoundary view="monitoring" monitoringRealtime/>);
    expect(html).toContain('data-route-state="checking"');
    expect(html).toContain('data-route-principal=""');
    expect(html).toContain('PF-05 · DISPOSABLE REALTIME MONITORING');
    expect(html).not.toContain('data-monitoring-feed=');
    expect(html).not.toContain('已授权设备总数');
    expect(html).not.toContain('href="/synthetic-console-route/');
    expect(html).not.toContain('/ws');
  });
  it('does not enable the realtime feed on owner, enrollment or other views', () => {
    expect(()=>renderToStaticMarkup(<StagedConsoleRouteBoundary view="monitoring" localOwner monitoringRealtime/>)).toThrow();
    expect(()=>renderToStaticMarkup(<StagedConsoleRouteBoundary view="devices" monitoringRealtime/>)).toThrow();
    expect(()=>renderToStaticMarkup(<StagedConsoleRouteBoundary view="overview" monitoringRealtime/>)).toThrow();
    expect(()=>renderToStaticMarkup(<StagedConsoleRouteBoundary view="enrollment" localOwner developmentEnrollment monitoringRealtime/>)).toThrow();
  });
});

describe('PF-05 explicit owner monitoring build boundary',()=>{
  it('renders the existing owner shell and current monitoring navigation without data',()=>{
    const html=renderToStaticMarkup(<StagedConsoleRouteBoundary view="monitoring" localOwner ownerMonitoring monitoringRealtime/>);
    expect(html).toContain('data-local-owner-view="monitoring"');
    expect(html).toContain('data-local-owner-state="checking"');
    expect(html).toContain('href="/monitoring"');
    expect(html).toContain('href="/devices"');
    expect(html).not.toContain('data-monitoring-feed=');
    expect(html).not.toContain('已授权设备总数');
    expect(html).not.toContain('href="/overview"');
    expect(html).not.toContain('href="/enrollment"');
  });
  it('keeps default owner navigation closed and denies enrollment or missing explicit gates',()=>{
    const ordinary=renderToStaticMarkup(<StagedConsoleRouteBoundary view="devices" localOwner/>);
    expect(ordinary).not.toContain('href="/monitoring"');
    expect(()=>renderToStaticMarkup(<StagedConsoleRouteBoundary view="monitoring" localOwner ownerMonitoring/>)).toThrow();
    expect(()=>renderToStaticMarkup(<StagedConsoleRouteBoundary view="monitoring" ownerMonitoring monitoringRealtime/>)).toThrow();
    expect(()=>renderToStaticMarkup(<StagedConsoleRouteBoundary view="enrollment" localOwner ownerMonitoring developmentEnrollment/>)).toThrow();
    const admitted=renderToStaticMarkup(<StagedConsoleRouteBoundary view="devices" localOwner ownerMonitoring/>);
    expect(admitted).toContain('href="/monitoring"');
    expect(admitted).not.toContain('data-monitoring-feed=');
  });
});

// MVP-13: an interrupted initial session check must not leave a stale
// credentialed page or an indefinite checking state after a network loss.
describe('MVP-13 interrupted route session', () => {
  it.each(['checking', 'working', 'ready', 'locked', 'forbidden', 'throttled', 'unavailable'] as const)(
    'requires explicit logout after interruption in %s', status => {
      expect(invalidateRouteSession(status)).toBe('locked');
    },
  );
  it('does not invent a session for a confirmed signed-out page', () => {
    expect(invalidateRouteSession('signed_out')).toBe('signed_out');
  });
});


describe('route operation lifecycle (no authorization cache)', () => {
  it('supersedes and aborts the old operation before a new one becomes current', () => {
    const scope = createRouteOperationScope();
    expect(scope.isCurrentEpoch(scope.snapshot())).toBe(false);
    const first = scope.begin();
    let currentDuringAbort = true;
    first.controller.signal.addEventListener('abort', () => {
      currentDuringAbort = scope.current(first.token, first.controller);
    });
    const second = scope.begin();
    expect(currentDuringAbort).toBe(false);
    expect(first.controller.signal.aborted).toBe(true);
    expect(scope.owns(first.controller)).toBe(false);
    expect(scope.isCurrentEpoch(first.token)).toBe(false);
    expect(scope.current(first.token, second.controller)).toBe(false);
    expect(scope.current(second.token, first.controller)).toBe(false);
    expect(scope.current(second.token, second.controller)).toBe(true);
  });

  it('invalidates child callbacks, late responses and auth cleanup after cancel or unmount', async () => {
    const scope = createRouteOperationScope();
    const first = scope.begin();
    let finish!: () => void;
    const late = new Promise<void>(resolve => { finish = resolve; });
    const result = late.then(() => ({
      publish: scope.current(first.token, first.controller),
      erase: scope.owns(first.controller),
      child: scope.isCurrentEpoch(first.token),
    }));
    scope.invalidate();
    expect(first.controller.signal.aborted).toBe(true);
    expect(scope.isCurrentEpoch(scope.snapshot())).toBe(false);
    const next = scope.begin();
    finish();
    await expect(result).resolves.toEqual({publish:false, erase:false, child:false});
    expect(scope.current(next.token, next.controller)).toBe(true);
    scope.invalidate();
    scope.invalidate();
    expect(next.controller.signal.aborted).toBe(true);
    expect(scope.owns(next.controller)).toBe(false);
    expect(scope.isCurrentEpoch(next.token)).toBe(false);
  });

  it('consumes result focus once for the current requested operation only', () => {
    const scope = createRouteOperationScope();
    scope.begin();
    expect(scope.consumeResultFocus()).toBe(false);
    scope.begin(true);
    expect(scope.consumeResultFocus()).toBe(true);
    expect(scope.consumeResultFocus()).toBe(false);
  });

  it('discards focus from superseded, locked or aborted operations', () => {
    const scope = createRouteOperationScope();
    const old = scope.begin(true);
    scope.begin();
    expect(old.controller.signal.aborted).toBe(true);
    expect(scope.consumeResultFocus()).toBe(false);
    scope.begin(true);
    scope.invalidate();
    expect(scope.consumeResultFocus()).toBe(false);
    const cancelled = scope.begin(true);
    cancelled.controller.abort();
    expect(scope.consumeResultFocus()).toBe(false);
    scope.begin();
    expect(scope.consumeResultFocus()).toBe(false);
    scope.begin(true);
    expect(scope.consumeResultFocus()).toBe(true);
  });

  it('does not share operations across route instances', () => {
    const a = createRouteOperationScope();
    const b = createRouteOperationScope();
    const first = a.begin();
    const other = b.begin();
    expect(a.current(other.token, other.controller)).toBe(false);
    a.invalidate();
    expect(b.current(other.token, other.controller)).toBe(true);
    expect(first.controller.signal.aborted).toBe(true);
  });
});

describe('owner directory filter draft and authorized cursor presentation', () => {
  const groups = new Map([['group-a','Group A']]);
  it('permits paging only for the applied normalized filters, independent of cursor', () => {
    expect(ownerDirectoryDraft('', '', '50', groups, {}).canPage).toBe(true);
    expect(ownerDirectoryDraft(' A ', 'group-a', '20', groups,
      {labelPrefix:'A',groupId:'group-a',limit:20,after:'old-cursor'})).toMatchObject({
        normalizedPrefix:'A', valid:true, changed:false, canPage:true,
      });
    for (const draft of [
      ownerDirectoryDraft('A', '', '50', groups, {}),
      ownerDirectoryDraft('', 'group-a', '50', groups, {}),
      ownerDirectoryDraft('', '', '20', groups, {}),
    ]) {
      expect(draft).toMatchObject({valid:true, changed:true, canPage:false});
    }
  });

  it('rejects invalid prefixes, unavailable groups and unsupported page sizes', () => {
    for (const prefix of ['字'.repeat(65), 'A\n', '\u007f', '\ud800']) {
      expect(ownerDirectoryDraft(prefix, '', '50', groups, {})).toMatchObject({
        validPrefix:false, valid:false, canPage:false,
      });
    }
    expect(ownerDirectoryDraft('字'.repeat(64), '', '50', groups, {}).validPrefix).toBe(true);
    expect(ownerDirectoryDraft('', 'unavailable-group', '50', groups, {})).toMatchObject({
      validGroup:false, valid:false, canPage:false,
    });
    expect(ownerDirectoryDraft('', '', '51', groups, {})).toMatchObject({
      validLimit:false, valid:false, canPage:false,
    });
  });
});

describe('MVP-13 request deadline', () => {
  it('cancels the request without invalidating the parent operation', async () => {
    const parent = new AbortController();
    const signal = routeRequestSignal(parent.signal, 5);
    await new Promise<void>(resolve => {
      const watchdog = setTimeout(resolve, 1000);
      signal.addEventListener('abort', () => { clearTimeout(watchdog); resolve(); }, {once:true});
    });
    expect(signal.aborted).toBe(true);
    expect(parent.signal.aborted).toBe(false);
  });
  it('propagates explicit lock cancellation immediately', () => {
    const parent = new AbortController();
    const signal = routeRequestSignal(parent.signal);
    parent.abort();
    expect(signal.aborted).toBe(true);
  });
});

describe('MVP-13 local owner pages', () => {
  it.each(['login', 'devices'] as const)('SSR has no credentials or device data on %s', view => {
    const html = renderToStaticMarkup(<StagedConsoleRouteBoundary view={view} localOwner/>);
    expect(html).toContain('data-local-owner-state="checking"');
    expect(html).not.toContain('id="local-owner-password"');
    expect(html).toContain('取消等待');
    expect(html).not.toContain('本机操作指引');
    expect(html).not.toContain('当前测试账号');
    // The shared shell may describe the device list; no actual table or rows may SSR.
    expect(html).not.toContain('class="device-table"');
    expect(html).not.toContain('<tbody');
    expect(html).not.toContain('SyntheticBrowserA-1');
    expect(html).not.toContain('/api/v1/');
    expect(html).toContain(view === 'login' ? 'bc-login-frame' : 'bc-console');
    if (view === 'devices') expect(html).not.toContain('href="/overview"');
    else {
      expect(html).toContain('重新验证会话');
      expect(html).toContain('正在检测连接');
      expect(html).not.toContain('>安全登录</button>');
      expect(html).not.toContain('安全登出并清除数据');
      expect(html).not.toContain('id="local-owner-user"');
      expect(html).not.toContain('IDEA');
      expect(html).not.toContain('<form');
    }
  });
  it('mounts only an empty enrollment session shell in separate development mode',()=>{
    const html=renderToStaticMarkup(<StagedConsoleRouteBoundary view="enrollment" localOwner developmentEnrollment/>);
    expect(html).toContain('data-local-owner-view="enrollment"');
    expect(html).toContain('data-local-owner-state="checking"');
    expect(html).not.toContain('生成五分钟一次性注册凭据');
    expect(html).not.toContain('当前测试账号');
    expect(()=>renderToStaticMarkup(<StagedConsoleRouteBoundary view="enrollment" localOwner/>)).toThrow();
    expect(()=>renderToStaticMarkup(<StagedConsoleRouteBoundary view="enrollment" developmentEnrollment/>)).toThrow();
  });
  it('rejects views outside the explicit local scope', () => {
    expect(() => renderToStaticMarkup(<StagedConsoleRouteBoundary view="overview" localOwner/>)).toThrow();
    expect(() => renderToStaticMarkup(<StagedConsoleRouteBoundary view="login"/>)).toThrow();
  });
});


describe('PF-06 explicit isolated owner management mount',()=>{
  it('does not SSR management data or expose the ordinary default path',()=>{
    const ordinary=renderToStaticMarkup(<StagedConsoleRouteBoundary view="devices" localOwner/>);
    const admitted=renderToStaticMarkup(<StagedConsoleRouteBoundary view="devices" localOwner ownerManagement/>);
    expect(ordinary).not.toContain('本机隔离管理候选');
    expect(admitted).toContain('本机隔离管理候选');
    expect(admitted).not.toContain('读取授权设备组');
    expect(admitted).not.toContain('/api/v1/admin/');
  });
  it('refuses synthetic non-owner and independent development modes',()=>{
    expect(()=>renderToStaticMarkup(<StagedConsoleRouteBoundary view="devices" ownerManagement/>)).toThrow();
    expect(()=>renderToStaticMarkup(<StagedConsoleRouteBoundary view="enrollment" localOwner developmentEnrollment ownerManagement/>)).toThrow();
  });
});

describe('SO-01 explicit temporary Owner device page', () => {
  it('starts with an empty session and refuses enrollment on other mounts', () => {
    const html=renderToStaticMarkup(<StagedConsoleRouteBoundary view="devices" localOwner singleOwnerEnrollment/>);
    expect(html).toContain('data-local-owner-state="checking"');
    expect(html).not.toContain('加载授权设备组与待审核设备');
    expect(()=>renderToStaticMarkup(<StagedConsoleRouteBoundary view="devices" singleOwnerEnrollment/>)).toThrow();
    expect(()=>renderToStaticMarkup(<StagedConsoleRouteBoundary view="devices" localOwner developmentEnrollment singleOwnerEnrollment/>)).toThrow();
    expect(()=>renderToStaticMarkup(<StagedConsoleRouteBoundary view="login" localOwner singleOwnerEnrollment/>)).toThrow();
  });
});
