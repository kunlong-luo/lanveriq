'use client';

import { useEffect, useId, useRef, useState, type FormEvent } from 'react';
import { Activity, Fingerprint, LockKeyhole, LogOut, Monitor, RefreshCcw } from 'lucide-react';
import { LoginFrame } from './components/login-preview';
import { ConsoleShell } from './components/console-shell';
import { DeviceDirectory, statusLabel, type DirectoryState } from './components/device-directory';
import { DeviceDetailTabs } from './components/device-detail-tabs';
import { ScopedMonitoringMetrics } from './components/health-sections';
import { StagedRealtimeMonitoring } from './staged-realtime-monitoring';
import { Input } from './components/ui/input';
import { ConsoleSelect } from './components/ui/console-select';
import type { ScopedDirectoryOptions, ScopedDeviceDetail, RestrictedNetworkDetail } from './lib/console-device-projection';
import { Card, CardHeader, CardDescription, CardTitle } from './components/ui/card';
import { consoleSessionGuidance, createStagedNextConsoleAuth, freshSessionFailure, ownerLoginPresentation } from './lib/staged-console-auth';
import { StagedEnrollmentPanel } from './staged-enrollment-panel';
import { StagedAdminManagementPanel } from './staged-admin-management-panel';
import { createStagedConsoleReader, type BrowserFetch } from './lib/staged-console-read';
import { createConsoleQueryClient, clearConsoleSessionState } from './lib/console-query-policy';
import { isConsistentScopedDirectoryPage, parseScopedConsoleOverview, type ScopedConsoleOverview } from './lib/staged-console-overview';

/**
 * NXT-08-A: MULTI-PAGE synthetic acceptance candidate, NOT production routing.
 *
 * This component is intentionally unreachable from committed src/app and
 * src/components. The fourth-gated disposable CI installer alone creates
 * three separate Next.js App Router pages referencing it. MVP-13 also reuses
 * this component in a separately generated owner-only archive; committed
 * /login and /devices remain inert.
 *
 * Each actual document navigation starts with an empty SSR shell and a
 * fresh Spring Session GET. No identity, device or metric is transferred via
 * React context, URLs, browser storage, RSC payloads or query cache.
 * The real Spring Security filter chain alone authorizes database responses.
 */
const CONSOLE = 'https://console.lanveriq.internal';
const ROOT = '/synthetic-console-route';
const views = [
  { id: 'overview', label: '概览' },
  { id: 'devices', label: '终端资产' },
  { id: 'monitoring', label: '监控中心' },
] as const;

export type SyntheticRouteView = (typeof views)[number]['id'];
type Status = 'checking' | 'working' | 'ready' | 'signed_out' | 'locked' |
  'forbidden' | 'throttled' | 'unavailable';
const emptyDirectory: DirectoryState = {kind: 'unconnected'};
type OwnerQuery = Readonly<{options: ScopedDirectoryOptions; previous: readonly (string | undefined)[]}>;
const initialOwnerQuery: OwnerQuery = {options:{}, previous:[]};
export const SESSION_REQUEST_TIMEOUT_MS = 10000;

// Timeout is separate from the operation controller: the caller still
// handles an unavailable response. A visibility/offline abort invalidates
// the operation epoch and may never restore old data.
export function routeRequestSignal(signal: AbortSignal, timeoutMs = SESSION_REQUEST_TIMEOUT_MS) {
  return AbortSignal.any([signal, AbortSignal.timeout(timeoutMs)]);
}

/** A page that loses visibility or network must not reuse an uncertain session. */
export function invalidateRouteSession(status: Status): Status {
  return status === 'signed_out' ? 'signed_out' : 'locked';
}

// One in-memory operation scope per mounted route. No authorization decision
// is cached here: every caller still performs its original server checks.
export function createRouteOperationScope() {
  let epoch = 0;
  let active: AbortController | null = null;
  let focusPending = false;

  function invalidate() {
    epoch += 1;
    const previous = active;
    active = null;
    focusPending = false;
    previous?.abort();
  }

  function owns(controller: AbortController): boolean {
    return active === controller && !controller.signal.aborted;
  }

  return {
    begin(focusResult = false) {
      invalidate();
      const controller = new AbortController();
      active = controller;
      focusPending = focusResult;
      return {token: epoch, controller};
    },
    consumeResultFocus(): boolean {
      const pending = focusPending && active !== null && !active.signal.aborted;
      focusPending = false;
      return pending;
    },
    invalidate,
    owns,
    current(token: number, controller: AbortController): boolean {
      return epoch === token && owns(controller);
    },
    snapshot() { return epoch; },
    isCurrentEpoch(token: number): boolean {
      return epoch === token && active !== null && !active.signal.aborted;
    },
  };
}

export function StagedConsoleRouteBoundary({view, localOwner = false, developmentEnrollment=false, monitoringRealtime=false, ownerMonitoring=false, ownerManagement=false, singleOwnerEnrollment=false}: Readonly<{
  view: SyntheticRouteView | 'login' | 'enrollment'; localOwner?: boolean; developmentEnrollment?:boolean; monitoringRealtime?:boolean; ownerMonitoring?:boolean; ownerManagement?:boolean; singleOwnerEnrollment?:boolean;
}>) {
  // Enrollment and realtime routes require their explicit build mounts.
  if (singleOwnerEnrollment && (!localOwner || view !== 'devices' || developmentEnrollment || ownerManagement || monitoringRealtime) ||
      ownerManagement && (!localOwner || developmentEnrollment || view !== 'devices' || monitoringRealtime) ||
      ownerMonitoring && (!localOwner || developmentEnrollment ||
          !['login','devices','monitoring'].includes(view)) ||
      monitoringRealtime && (view !== 'monitoring' || (localOwner && !ownerMonitoring)) ||
      developmentEnrollment&&!localOwner ||
      (localOwner ? view !== 'login' && view !== 'devices' &&
          !(view==='enrollment'&&developmentEnrollment) &&
          !(view==='monitoring'&&ownerMonitoring&&monitoringRealtime)
        : view === 'login' || view==='enrollment')) {
    throw new Error('Invalid isolated Console route');
  }
  const [query] = useState(createConsoleQueryClient);
  const [status, setStatus] = useState<Status>('checking');
  // UI-only history for this mounted login page. Never evidence of a
  // server session, and never persisted or used to grant authorization.
  const [loginMutationAttempted, setLoginMutationAttempted] = useState(false);
  const [principal, setPrincipal] = useState('');
  const [directory, setDirectory] = useState<DirectoryState>(emptyDirectory);
  const [overview, setOverview] = useState<ScopedConsoleOverview | null>(null);
  const [ownerQuery, setOwnerQuery] = useState<OwnerQuery>(initialOwnerQuery);
  const [ownerDetail, setOwnerDetail] = useState<ScopedDeviceDetail | null>(null);
  const [networkDetail,setNetworkDetail] = useState<RestrictedNetworkDetail|null>(null);
  const [operation] = useState(createRouteOperationScope);
  const resultHeading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (status === 'ready' && operation.consumeResultFocus()) {
      resultHeading.current?.focus();
    }
  }, [status, operation]);
  const username = useRef<HTMLInputElement>(null);
  const password = useRef<HTMLInputElement>(null);
  const {current} = operation;

  function erase() {
    query.clear();
    setPrincipal('');
    setDirectory(emptyDirectory);
    setOverview(null);
    setOwnerQuery(initialOwnerQuery);
    setOwnerDetail(null);
    setNetworkDetail(null);
    if (username.current) username.current.value = '';
    if (password.current) password.current.value = '';
  }

  function clients(controller: AbortController) {
    const browserFetch: BrowserFetch = (input, init) =>
      window.fetch(input, {...init, signal: routeRequestSignal(controller.signal)});
    const sameOrigin = window.location.origin;
    return {
      auth: createStagedNextConsoleAuth(CONSOLE, sameOrigin, browserFetch,
        async () => {if (operation.owns(controller)) erase();}),
      reader: createStagedConsoleReader(CONSOLE, sameOrigin, browserFetch),
    };
  }

  function startOperation(focusResult = false) {
    const started = operation.begin(focusResult);
    erase();
    return started;
  }

  function lockCurrentOperation(token: number) {
    if (!operation.isCurrentEpoch(token)) return;
    operation.invalidate();
    erase();
    setStatus('locked');
  }

  async function loadAuthorized(login: string, token: number, controller: AbortController,
    requested: OwnerQuery = initialOwnerQuery) {
    if (localOwner && view === 'login') {
      if (current(token, controller)) window.location.replace(developmentEnrollment?'/enrollment':'/devices');
      return;
    }
    if (monitoringRealtime) {
      // The caller has just confirmed the current session. Do not fetch or
      // retain an unused pre-subscription list/overview here: the feed owns
      // fresh auth, scope discovery and the post-ACK authoritative snapshot.
      if (current(token, controller)) {
        setPrincipal(login);
        setStatus('ready');
      }
      return;
    }
    const {reader, auth} = clients(controller);
    if(localOwner&&view==='enrollment'){
      // Do not request the ordinary asset directory to start enrollment.
      const confirmed=await auth.session();
      if(!current(token,controller))return;
      if(confirmed.kind!=='authenticated'||confirmed.login!==login){
        erase();setStatus(confirmed.kind==='signed_out'?'signed_out':'locked');return;
      }
      setPrincipal(login);setStatus('ready');return;
    }
    const page = await reader.list(localOwner ? requested.options : {});
    if (!current(token, controller)) return;
    if (page.kind !== 'ready') {
      erase();
      setStatus(page.kind === 'signed_out' || page.kind === 'forbidden' ||
        page.kind === 'throttled' ? page.kind : 'unavailable');
      return;
    }
    if (localOwner) {
      // Owner directory reads never load monitoring.
      // A second session check rejects an identity change during the read.
      const confirmed = await auth.session();
      if (!current(token, controller)) return;
      if (confirmed.kind !== 'authenticated' || confirmed.login !== login) {
        erase();
        setStatus(confirmed.kind === 'signed_out' ? 'signed_out' : 'locked');
        return;
      }
      setPrincipal(login);
      setDirectory(page);
      setOwnerQuery(requested);
      setStatus('ready');
      return;
    }
    const response = await reader.overview();
    if (!current(token, controller)) return;
    const metrics = response.kind === 'ok' ?
      parseScopedConsoleOverview(response.data) : null;
    if (!metrics || !isConsistentScopedDirectoryPage(page, metrics)) {
      erase();
      setStatus(response.kind === 'signed_out' || response.kind === 'forbidden' ||
        response.kind === 'throttled' ? response.kind : 'unavailable');
      return;
    }
    // Verify identity again after the independently scoped REST reads.
    const confirmed = await auth.session();
    if (!current(token, controller)) return;
    if (confirmed.kind !== 'authenticated' || confirmed.login !== login) {
      erase();
      setStatus(confirmed.kind === 'signed_out' || confirmed.kind === 'forbidden' ||
        confirmed.kind === 'throttled' ? confirmed.kind : 'locked');
      return;
    }
    setPrincipal(login);
    setDirectory(page);
    setOverview(metrics);
    setStatus('ready');
  }

  // Route entry is NOT an authority assertion. On every fresh URL navigation,
  // the client rechecks Spring's actual session before ever fetching devices.
  // This synthetic-only GET is intentionally different from the inert public
  // preview: no credential form is posted on mount.
  useEffect(() => {
    let active = true;
    const {token, controller} = startOperation();
    setStatus('checking');
    async function revalidate() {
      try {
        const session = await clients(controller).auth.session();
        if (!active || !current(token, controller)) return;
        if (session.kind !== 'authenticated') {
          erase();
          setStatus(freshSessionFailure(session.kind));
          return;
        }
        await loadAuthorized(session.login, token, controller);
      } catch {
        if (active && current(token, controller)) {
          erase();
          setStatus('unavailable');
        }
      }
    }
    void revalidate();
    const lock = () => {
      operation.invalidate();
      erase();
      setStatus(invalidateRouteSession);
    };
    const visibility = () => {
      if (document.visibilityState === 'hidden') lock();
    };
    document.addEventListener('visibilitychange', visibility);
    window.addEventListener('pagehide', lock);
    window.addEventListener('offline', lock);
    return () => {
      active = false;
      document.removeEventListener('visibilitychange', visibility);
      window.removeEventListener('pagehide', lock);
      window.removeEventListener('offline', lock);
      operation.invalidate();
      query.clear();
    };
    // Each real route page mounts its own isolated component instance.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query, operation]);

  async function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (localOwner ? view !== 'login' || status !== 'signed_out' :
        status !== 'signed_out' && status !== 'unavailable') return;
    const name = username.current?.value ?? '';
    const secret = password.current?.value ?? '';
    if (localOwner && view === 'login') setLoginMutationAttempted(true);
    const {token, controller} = startOperation();
    setStatus('working');
    try {
      const response = await clients(controller).auth.login(name, secret);
      if (!current(token, controller)) return;
      if (response.kind !== 'authenticated' || response.login !== name) {
        erase();
        setStatus(response.kind === 'forbidden' || response.kind === 'throttled'
          ? response.kind : response.kind === 'signed_out' ||
            response.kind === 'invalid_credentials' ? 'signed_out' : 'unavailable');
        return;
      }
      await loadAuthorized(name, token, controller);
    } catch {
      if (current(token, controller)) {erase(); setStatus('unavailable');}
    }
  }

  async function refresh() {
    if (status !== 'ready') return;
    const previous = principal;
    const {token, controller} = startOperation();
    setStatus('working');
    try {
      const session = await clients(controller).auth.session();
      if (!current(token, controller)) return;
      if (session.kind !== 'authenticated') {
        erase();
        setStatus(freshSessionFailure(session.kind));
        return;
      }
      if (session.login !== previous) {erase(); setStatus('locked'); return;}
      await loadAuthorized(session.login, token, controller);
    } catch {
      if (current(token, controller)) {erase(); setStatus('unavailable');}
    }
  }

  async function ownerRead(requested: OwnerQuery, deviceId?: string, revealNetwork = false) {
    if (monitoringRealtime || (localOwner ? view !== 'devices' : view !== 'monitoring') ||
        status !== 'ready' || (!localOwner && revealNetwork)) return;
    // The monitoring detail starts from a visible row and still requires
    // independent REST authorization. No restricted network read here.
    if (!localOwner && deviceId !== undefined &&
        (directory.kind !== 'ready' || !directory.rows.some(row => row.id === deviceId))) return;
    const previous = principal;
    const {token, controller} = startOperation(true);
    setStatus('working');
    try {
      const {auth, reader} = clients(controller);
      const session = await auth.session();
      if (!current(token, controller)) return;
      if (session.kind !== 'authenticated' || session.login !== previous) {
        erase();
        setStatus(session.kind === 'signed_out' ? 'signed_out' : 'locked');
        return;
      }
      if (deviceId === undefined) {
        await loadAuthorized(previous, token, controller, requested);
        return;
      }
      let result = await reader.scopedDetail(deviceId);
      if (!current(token, controller)) return;
      if (result.kind !== 'ready' && result.kind !== 'not_found') {
        erase();
        setStatus(result.kind);
        return;
      }
      let restricted: RestrictedNetworkDetail|null = null;
      if (revealNetwork && result.kind === 'ready') {
        if (!result.row.inventory?.operational) {
          result = {kind:'not_found'};
        } else {
          const network = await reader.network(result.row);
          if (!current(token, controller)) return;
          if (network.kind === 'ready') restricted = network.detail;
          else if (network.kind === 'not_found') result = {kind:'not_found'};
          else { erase(); setStatus(network.kind); return; }
        }
      }
      const confirmed = await auth.session();
      if (!current(token, controller)) return;
      if (confirmed.kind !== 'authenticated' || confirmed.login !== previous) {
        erase();
        setStatus(confirmed.kind === 'signed_out' ? 'signed_out' : 'locked');
        return;
      }
      setPrincipal(previous);
      setOwnerQuery(requested);
      setOwnerDetail(result);
      setNetworkDetail(restricted);
      setStatus('ready');
    } catch {
      if (current(token, controller)) {erase(); setStatus('unavailable');}
    }
  }

  function cancelPending() {
    if (status !== 'checking' && status !== 'working') return;
    operation.invalidate();
    erase();
    // An aborted browser request is not proof that a server transaction
    // was cancelled. Only explicit verified logout releases the lock.
    setStatus(invalidateRouteSession);
  }

  async function logout() {
    if (status !== 'ready' && status !== 'locked' &&
        !(localOwner && (status === 'unavailable' || status === 'forbidden' || status === 'throttled'))) return;
    if (localOwner && view === 'login') setLoginMutationAttempted(true);
    const {token, controller} = startOperation();
    setStatus('working');
    try {
      const {auth, reader} = clients(controller);
      const result = await auth.logout();
      if (!current(token, controller)) return;
      if (localOwner && result === 'signed_out') {
        const session = await auth.session();
        if (!current(token, controller)) return;
        // The independently scoped enrollment page must not fetch old
        // asset records merely to verify a logout.
        const page = developmentEnrollment?null:await reader.list();
        if (!current(token, controller)) return;
        if (session.kind !== 'signed_out' || (page!==null&&page.kind !== 'signed_out')) {
          erase(); setStatus('locked'); return;
        }
        erase();
        if (view === 'devices'||view==='enrollment'||view==='monitoring') window.location.replace('/login');
        else {
          setLoginMutationAttempted(false);
          setStatus('signed_out');
        }
        return;
      }
      erase();
      setStatus(result === 'signed_out' ? 'signed_out' : 'locked');
    } catch {
      if (current(token, controller)) {erase(); setStatus('locked');}
    }
  }

  if (localOwner) {
    const isLogin = view === 'login';
    const waiting = status === 'checking' || status === 'working';
    const loginPresentation = ownerLoginPresentation(status, loginMutationAttempted);
    const canLogin = isLogin && loginPresentation.canLogin;
    const canLogout = isLogin ? loginPresentation.canLogout : !waiting && status !== 'signed_out';
    const message = status === 'ready' && view === 'enrollment'
      ? '已确认当前会话；注册范围和各项审批仍须服务器验证。'
      : consoleSessionGuidance(status);
    const cancelButton = waiting && <button type="button" className="secondary-action"
      onClick={cancelPending}>取消等待</button>;
    const logoutButton = canLogout && <button type="button" className="secondary-action" onClick={logout}>
      <LogOut size={16} aria-hidden="true"/> 安全登出并清除数据</button>;
    if (isLogin) return <main data-local-owner-view={view} data-local-owner-state={status}>
      <LoginFrame>
        <section className="login-card bc-login-form" aria-labelledby="login-title">
          <span className="login-icon"><Fingerprint size={24} aria-hidden="true"/></span>
          <p className="eyebrow">ADMIN CONSOLE</p>
          <h1 id="login-title">管理员登录</h1>
          <p className="login-intro">登录 Lanveriq 管理工作区。</p>
          <div className="warning-banner" role="status" aria-live="polite" aria-atomic="true">
            <LockKeyhole size={18} aria-hidden="true"/>
            <span><strong>{loginPresentation.title}</strong><br/>{loginPresentation.description}</span>
          </div>
          {canLogin && <form className="login-fields" onSubmit={login} autoComplete="off">
            <label htmlFor="local-owner-user">管理员账号</label>
            <input id="local-owner-user" ref={username} required maxLength={255} autoComplete="off"/>
            <label htmlFor="local-owner-password">密码</label>
            <input id="local-owner-password" ref={password} type="password" required maxLength={4096} autoComplete="new-password"/>
            <button type="submit" className="primary-action">安全登录</button>
          </form>}
          {loginPresentation.canRecheck && <a className={status === 'unavailable' ? 'primary-action' : 'secondary-action'} href="/login">
            <RefreshCcw size={16} aria-hidden="true"/> {status === 'unavailable' && !loginMutationAttempted ? '重新检测连接' : '重新验证会话'}</a>}
          {cancelButton}
          {logoutButton}
          <noscript>登录需要浏览器 JavaScript。请启用后重新加载页面。</noscript>
          <p className="login-footnote">仅限已授权账号。未确认会话前不会显示设备数据。</p>
        </section>
      </LoginFrame>
    </main>;
    if(view==='enrollment')return <ConsoleShell localOwner developmentEnrollment>
      <section className="page" data-local-owner-view={view} data-local-owner-state={status}>
        <header className="bc-assets-workspace-head">
          <div className="bc-assets-workspace-title"><h1>设备注册</h1><p role="status">{message}</p></div>
          <div className="bc-assets-workspace-actions">
            {status==='ready'&&<button type="button" className="secondary-action" onClick={refresh}>重新验证会话</button>}
            {cancelButton}
            {logoutButton}
            {status==='signed_out'&&<a className="primary-action" href="/login">前往登录</a>}
          </div>
        </header>
        {status==='ready'&&<StagedEnrollmentPanel principal={principal} requireDevelopment/>}
      </section>
    </ConsoleShell>;
    if(view==='monitoring'&&ownerMonitoring&&monitoringRealtime){
      const feedEpoch=operation.snapshot();
      return <ConsoleShell localOwner ownerMonitoring ownerMonitoringActive>
        <section className="page bc-monitoring-page" data-local-owner-view={view} data-local-owner-state={status}>
          <header className="bc-assets-workspace-head">
            <div className="bc-assets-workspace-title">
              <span className="bc-module-tag">MONITORING CENTER / B + C</span>
              <h1>监控中心</h1>
              <p role="status" aria-live="polite">{message}</p>
            </div>
            <div className="bc-assets-workspace-actions">
              {status==='ready'&&<button type="button" className="secondary-action" onClick={refresh}>
                <RefreshCcw size={16} aria-hidden="true"/> 重新验证并连接</button>}
              {cancelButton}
            {logoutButton}
              {status==='signed_out'&&<a className="primary-action" href="/login">前往登录</a>}
            </div>
          </header>
          {status==='ready'&&<StagedRealtimeMonitoring key={feedEpoch} principal={principal}
            onLocked={()=>lockCurrentOperation(feedEpoch)}/>}
        </section>
      </ConsoleShell>;
    }
    const managementEpoch=operation.snapshot();
    const lockManagement=()=>lockCurrentOperation(managementEpoch);
    const refreshManagement=()=>{
      if(operation.isCurrentEpoch(managementEpoch))void refresh();
    };
    return <ConsoleShell localOwner developmentEnrollment={developmentEnrollment} ownerMonitoring={ownerMonitoring} ownerManagement={ownerManagement}>
      <section className="page bc-assets-page" data-local-owner-view={view} data-local-owner-state={status}>
        <header className="bc-assets-workspace-head">
          <div className="bc-assets-workspace-title">
            <span className="bc-module-tag"><Monitor size={15} aria-hidden="true"/> B + C / 终端资产工作区</span>
            <h1>终端资产</h1>
            <p role="status" aria-live="polite">{message}</p>
          </div>
          <div className="bc-assets-workspace-actions">
            {status === 'ready' && !ownerDetail && <button type="button" className="secondary-action" onClick={refresh}>
              <RefreshCcw size={16} aria-hidden="true"/> 手动刷新</button>}
            {cancelButton}
            {logoutButton}
            {status === 'signed_out' && <a className="primary-action" href="/login">前往登录</a>}
          </div>
        </header>
        {status === 'ready' && singleOwnerEnrollment &&
          <StagedEnrollmentPanel key={principal} principal={principal} singleOwner/>}
        {status === 'ready' && <section className="owner-authorized-workspace" aria-label="当前已授权设备">
          <p>当前测试账号：{principal}</p>
          {ownerDetail ? <>
            <button type="button" className="secondary-action" onClick={() => ownerRead(ownerQuery)}>返回设备清单</button>
            <h2 tabIndex={-1} ref={resultHeading}>设备详情</h2>
            {ownerDetail.kind === 'ready' ? <>
              <button type="button" className="secondary-action"
                onClick={() => void ownerRead(ownerQuery, ownerDetail.row.id)}>重新读取详情</button>
              <Card><CardHeader><CardTitle>{ownerDetail.row.label}</CardTitle>
                <CardDescription>设备组：{ownerDetail.row.group} · 连接状态：{statusLabel[ownerDetail.row.connectivity]}</CardDescription></CardHeader></Card>
              <DeviceDetailTabs row={ownerDetail.row} networkDetail={networkDetail}
                onReadNetwork={() => void ownerRead(ownerQuery,ownerDetail.row.id,true)}
                onHideNetwork={() => setNetworkDetail(null)}/>
              {ownerManagement&&['active','pending_certificate'].includes(ownerDetail.row.enrollment)&&
                <StagedAdminManagementPanel key={managementEpoch} principal={principal} onLocked={lockManagement}
                  onMutation={refreshManagement} device={{id:ownerDetail.row.id,label:ownerDetail.row.label}}/>}
            </> : <p role="status">设备不存在或当前账号无权访问。</p>}
          </> : <>
            <div className="bc-section-label"><div><span>01 / DEVICE DIRECTORY</span><h2 tabIndex={-1} ref={resultHeading}>设备清单</h2></div>
              <span className="bc-aside-note">仅展示经服务端授权的数据范围</span></div>
            {directory.kind === 'ready' && <DeviceDirectory state={directory} allowDetailNavigation={false}
              onOpenDetail={id => void ownerRead(ownerQuery, id)}
              scopedControls={<OwnerDirectoryControls page={directory} request={ownerQuery} onRead={ownerRead}/>}/>}
            {ownerManagement&&<StagedAdminManagementPanel key={managementEpoch} principal={principal}
              onLocked={lockManagement} onMutation={refreshManagement}/>}
          </>}
          <p className="freshness-note">只展示服务端授权的当前页。连接状态为本次服务端查询时的心跳证据，手动刷新后重新确认；不根据注册状态推断。</p>
          <Card>
            <CardHeader>
              <CardTitle>本机操作指引</CardTitle>
              <CardDescription>
                先从设备清单打开已授权设备详情，核对注册、连接和队列状态；三者相互独立。
              </CardDescription>
              <CardDescription>{ownerMonitoring
                ? '在现有监控中心核对实时状态；断开时依照页面提示重新验证。'
                : '当前入口未开放实时监控；不根据历史记录推断在线。'}</CardDescription>
              <CardDescription>{ownerManagement
                ? '仅在现有管理区执行获批操作并查看审计与只读诊断；每次仍由服务端确认权限。'
                : '当前入口未开放管理写入；需要管理操作时由管理员另行授权。'}</CardDescription>
              <CardDescription>本机 Agent 状态和故障可在 GPUI 代理服务、安全诊断页面手动核对。取消或结果不确定时保留原身份及数据，不自动重试。</CardDescription>
            </CardHeader>
          </Card>
        </section>}
      </section>
    </ConsoleShell>;
  }
  const currentView = views.find(item => item.id === view)!;
  const feedEpoch = operation.snapshot();
  return <main className="page" data-route-view={view}
    data-route-state={status} data-route-principal={status === 'ready' ? principal : ''}>
    <div className="title-row">
      <div><p className="eyebrow">{monitoringRealtime ? 'PF-05 · DISPOSABLE REALTIME MONITORING' : 'NXT-08 · DISPOSABLE MULTI-ROUTE SESSION GATE'}</p>
        <h1>{currentView.label} · 合成路由验收</h1>
        <p>每次真实 URL 导航均由 Spring 重新确认当前会话，不使用客户端身份缓存。</p>
      </div>
      <span className="backend-state"><LockKeyhole size={15}/> 临时验收环境</span>
    </div>
    {status === 'checking' || status === 'working' ? (
      <section><p role="status" aria-live="polite">正在重新验证合成管理员会话，不显示任何授权数据。</p>
        <button type="button" className="secondary-action" onClick={cancelPending}>取消等待</button></section>
    ) : status !== 'ready' ? (
      <section className="login-card">
        <div className="login-brand"><Activity size={22}/><strong>Lanveriq · 路由隔离</strong></div>
        <h2>{status === 'locked' ? '页面会话已锁定' : '合成会话尚未授权'}</h2>
        {status === 'locked' ? (
          <button className="primary-action" type="button" onClick={logout}>
            <LogOut size={16}/> 验证安全登出
          </button>
        ) : status === 'forbidden' || status === 'throttled' ? (
          <a className="secondary-action" href={ROOT + '/' + currentView.id}>重新验证会话</a>
        ) : <form className="login-fields" onSubmit={login} autoComplete="off">
          <label htmlFor="route-user">合成管理员账号</label>
          <input id="route-user" ref={username} required autoComplete="off"/>
          <label htmlFor="route-pass">一次性合成密码</label>
          <input id="route-pass" ref={password} required type="password"
            autoComplete="new-password"/>
          <button className="primary-action" type="submit">仅在隔离环境登录</button>
        </form>}
        <p role="status" data-testid="route-auth-message">
          {consoleSessionGuidance(status)}
        </p>
      </section>
    ) : <section aria-label="当前会话已授权数据">
      <div className="title-row">
        <p data-testid="route-current-principal">当前合成账号：{principal}</p>
        <div className="top-actions">
          <button type="button" className="secondary-action" onClick={refresh}>
            <RefreshCcw size={16}/> {monitoringRealtime ? '重新验证并连接' : '重新验证并刷新'}
          </button>
          <button type="button" className="secondary-action" onClick={logout}>
            <LogOut size={16}/> 安全登出
          </button>
        </div>
      </div>
      {!monitoringRealtime && <nav className="staged-view-tabs" aria-label="受控多页面导航">
        {views.map(item => <a key={item.id} href={ROOT + '/' + item.id}
          className="secondary-action"
          aria-current={view === item.id ? 'page' : undefined}>{item.label}</a>)}
      </nav>}
      {monitoringRealtime ? <StagedRealtimeMonitoring key={feedEpoch} principal={principal} onLocked={()=>{
        // A delayed callback from a disposed feed must not erase a newer
        // login, logout verification, or manually restarted feed.
        lockCurrentOperation(feedEpoch);
      }}/> : <>
      {view !== 'devices' && overview && <ScopedMonitoringMetrics
        overview={overview} testIdPrefix="route-metric-"/>}
      {view === 'monitoring' && ownerDetail ? <section aria-label="当前已授权设备详情">
        <button type="button" className="secondary-action" onClick={() => void ownerRead(initialOwnerQuery)}>返回监控列表</button>
        <h2 tabIndex={-1} ref={resultHeading}>设备详情</h2>
        {ownerDetail.kind === 'ready' ? <>
          <Card><CardHeader><CardTitle>{ownerDetail.row.label}</CardTitle>
            <CardDescription>设备组：{ownerDetail.row.group} · 连接状态：{statusLabel[ownerDetail.row.connectivity]}</CardDescription></CardHeader></Card>
          <DeviceDetailTabs row={ownerDetail.row}/>
        </> : <p role="status">设备不存在或当前账号无权访问。</p>}
      </section> : <>
        {view === 'monitoring' && <h2 tabIndex={-1} ref={resultHeading}>终端健康列表</h2>}
        <DeviceDirectory state={directory} allowDetailNavigation={false}
          onOpenDetail={view === 'monitoring' ? id => void ownerRead(initialOwnerQuery, id) : undefined}/>
      </>}
      <p className="freshness-note">仅显示本次 URL 访问后重新验证的授权数据；
        全页跳转或会话失效会重新清空当前界面。</p>
      </>}
    </section>}
  </main>;
}

const ownerPageLimits = ['1','20','50','100'] as const;

// Presentation only: compare the draft with the last authorized query.
// Do not page the old cursor while the form displays unapplied filters.
export function ownerDirectoryDraft(prefix: string, group: string, limit: string,
  groups: ReadonlyMap<string,string>, applied: ScopedDirectoryOptions) {
  const normalizedPrefix = prefix.trim();
  const validPrefix = Array.from(normalizedPrefix).length <= 64 &&
    Array.from(prefix).every(char => {
      const point = char.codePointAt(0)!;
      return point > 31 && !(point >= 127 && point <= 159) && !(point >= 0xd800 && point <= 0xdfff);
    });
  const validGroup = group === '' || groups.has(group);
  const validLimit = ownerPageLimits.some(value => value === limit);
  const changed = normalizedPrefix !== (applied.labelPrefix ?? '') ||
    group !== (applied.groupId ?? '') || limit !== String(applied.limit ?? 50);
  const valid = validPrefix && validGroup && validLimit;
  return {normalizedPrefix, validPrefix, validGroup, validLimit, changed, valid, canPage: valid && !changed};
}

/** The form is mounted only for a freshly verified page; no stored rows or credentials. */
function OwnerDirectoryControls({page, request, onRead}: Readonly<{
  page: Extract<DirectoryState,{kind:'ready'}>;
  request: OwnerQuery;
  onRead: (request: OwnerQuery) => void;
}>) {
  const [prefix, setPrefix] = useState(request.options.labelPrefix ?? '');
  const [group, setGroup] = useState(request.options.groupId ?? '');
  const [limit, setLimit] = useState(String(request.options.limit ?? 50));
  const groups = new Map<string,string>();
  for (const row of page.rows) if (row.groupId) groups.set(row.groupId,row.group);
  if (group && !groups.has(group) && group === request.options.groupId) groups.set(group,'当前筛选设备组');
  const prefixHintId = useId();
  const prefixErrorId = useId();
  const draft = ownerDirectoryDraft(prefix, group, limit, groups, request.options);
  return <div className="scoped-directory-controls">
    <form className="directory-controls" onSubmit={event => {
      event.preventDefault();
      if (!draft.valid) return;
      onRead({options:{limit:Number(limit),labelPrefix:draft.normalizedPrefix || undefined,groupId:group || undefined},previous:[]});
    }}>
      <label className="directory-search"><span className="sr-only">设备名称前缀</span>
        <Input aria-label="设备名称前缀" placeholder="按设备名称前缀搜索" value={prefix}
          onChange={event => setPrefix(event.target.value)} aria-invalid={!draft.validPrefix}
          aria-describedby={draft.validPrefix ? prefixHintId : prefixHintId+' '+prefixErrorId}/></label>
      <div className="directory-select"><ConsoleSelect label="服务端设备组筛选" value={group}
        disabled={false} onChange={setGroup} options={[{value:'',label:'全部授权设备组'},
          ...Array.from(groups,([value,label])=>({value,label}))]}/></div>
      <div className="directory-sort"><ConsoleSelect label="每页条数" value={limit} disabled={false}
        onChange={value => {if (ownerPageLimits.some(option => option === value)) setLimit(value);}}
        options={ownerPageLimits.map(value=>({value,label:value+' 条/页'}))}/></div>
      <button type="submit" className="primary-action" disabled={!draft.valid}>应用筛选</button>
      <button type="button" className="secondary-action" onClick={()=>onRead(initialOwnerQuery)}>重置查询</button>
    </form>
    <p id={prefixHintId} className="freshness-note">名称按前缀匹配；设备组选项仅来自当前授权页。筛选或调整每页条数后从第一页查询。</p>
    {!draft.validPrefix && <p id={prefixErrorId} role="alert">名称前缀最多 64 个字符，不能包含控制字符或无效字符。</p>}
    {!draft.validGroup && <p role="alert">设备组不在当前可选范围，请重新选择或重置查询。</p>}
    {!draft.validLimit && <p role="alert">每页条数无效，请重新选择或重置查询。</p>}
    {!draft.canPage && <p role="status">当前筛选尚未应用；先应用有效筛选或重置查询，再翻页。</p>}
    <div className="top-actions" aria-label="服务端分页">
      <button type="button" className="secondary-action" disabled={!draft.canPage || !request.previous.length} onClick={() => {
        if (!draft.canPage || !request.previous.length) return;
        onRead({options:{...request.options,after:request.previous.at(-1)},previous:request.previous.slice(0,-1)});
      }}>上一页</button>
      <span aria-live="polite">第 {request.previous.length+1} 页</span>
      <button type="button" className="secondary-action" disabled={!draft.canPage || !page.hasMore || !page.nextCursor} onClick={() => {
        if (!draft.canPage || !page.hasMore || !page.nextCursor) return;
        onRead({options:{...request.options,after:page.nextCursor},previous:[...request.previous,request.options.after]});
      }}>下一页</button>
    </div>
  </div>;
}
