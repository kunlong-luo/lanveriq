'use client';

import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Activity, Fingerprint, LockKeyhole, LogOut, Monitor, RefreshCcw } from 'lucide-react';
import { LoginFrame } from './components/login-preview';
import { ConsoleShell } from './components/console-shell';
import { DeviceDirectory, type DirectoryState } from './components/device-directory';
import { Card, CardHeader, CardDescription, CardTitle } from './components/ui/card';
import { createStagedNextConsoleAuth } from './lib/staged-console-auth';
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

export function StagedConsoleRouteBoundary({view, localOwner = false}: Readonly<{
  view: SyntheticRouteView | 'login'; localOwner?: boolean;
}>) {
  if (localOwner ? view !== 'login' && view !== 'devices' : view === 'login') {
    throw new Error('Invalid isolated Console route');
  }
  const [query] = useState(createConsoleQueryClient);
  const [status, setStatus] = useState<Status>('checking');
  const [principal, setPrincipal] = useState('');
  const [directory, setDirectory] = useState<DirectoryState>(emptyDirectory);
  const [overview, setOverview] = useState<ScopedConsoleOverview | null>(null);
  const username = useRef<HTMLInputElement>(null);
  const password = useRef<HTMLInputElement>(null);
  const epoch = useRef(0);
  const requestController = useRef<AbortController | null>(null);

  function erase() {
    query.clear();
    setPrincipal('');
    setDirectory(emptyDirectory);
    setOverview(null);
    if (username.current) username.current.value = '';
    if (password.current) password.current.value = '';
  }

  function clients(controller: AbortController) {
    const browserFetch: BrowserFetch = (input, init) =>
      window.fetch(input, {...init, signal: routeRequestSignal(controller.signal)});
    const sameOrigin = window.location.origin;
    return {
      auth: createStagedNextConsoleAuth(CONSOLE, sameOrigin, browserFetch,
        async () => {if (requestController.current === controller && !controller.signal.aborted) erase();}),
      reader: createStagedConsoleReader(CONSOLE, sameOrigin, browserFetch),
    };
  }

  function startOperation() {
    epoch.current += 1;
    requestController.current?.abort();
    const controller = new AbortController();
    requestController.current = controller;
    erase();
    return {token: epoch.current, controller};
  }

  function current(token: number, controller: AbortController) {
    return epoch.current === token && !controller.signal.aborted;
  }

  async function loadAuthorized(login: string, token: number, controller: AbortController) {
    if (localOwner && view === 'login') {
      if (current(token, controller)) window.location.replace('/devices');
      return;
    }
    const {reader, auth} = clients(controller);
    const page = await reader.list();
    if (!current(token, controller)) return;
    if (page.kind !== 'ready') {
      erase();
      setStatus(page.kind === 'signed_out' || page.kind === 'forbidden' ||
        page.kind === 'throttled' ? page.kind : 'unavailable');
      return;
    }
    if (localOwner) {
      // MVP-13 reads only the directory, not monitoring or device detail.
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
          setStatus(session.kind === 'forbidden' || session.kind === 'throttled'
            ? session.kind : session.kind === 'signed_out'
              ? 'signed_out' : 'unavailable');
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
      epoch.current += 1;
      controller.abort();
      requestController.current?.abort();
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
      epoch.current += 1;
      controller.abort();
      requestController.current?.abort();
      query.clear();
    };
    // Each real route page mounts its own isolated component instance.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query]);

  async function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (localOwner ? view !== 'login' || status !== 'signed_out' :
        status !== 'signed_out' && status !== 'unavailable') return;
    const name = username.current?.value ?? '';
    const secret = password.current?.value ?? '';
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
        setStatus(session.kind === 'signed_out' ? 'signed_out' : 'unavailable');
        return;
      }
      if (localOwner && session.login !== previous) {erase(); setStatus('locked'); return;}
      await loadAuthorized(session.login, token, controller);
    } catch {
      if (current(token, controller)) {erase(); setStatus('unavailable');}
    }
  }

  async function logout() {
    if (status !== 'ready' && status !== 'locked' &&
        !(localOwner && (status === 'unavailable' || status === 'forbidden' || status === 'throttled'))) return;
    const {token, controller} = startOperation();
    setStatus('working');
    try {
      const {auth, reader} = clients(controller);
      const result = await auth.logout();
      if (!current(token, controller)) return;
      if (localOwner && result === 'signed_out') {
        const session = await auth.session();
        if (!current(token, controller)) return;
        const page = await reader.list();
        if (!current(token, controller)) return;
        if (session.kind !== 'signed_out' || page.kind !== 'signed_out') {
          erase(); setStatus('locked'); return;
        }
        erase();
        if (view === 'devices') window.location.replace('/login');
        else setStatus('signed_out');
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
    const canLogin = isLogin && status === 'signed_out';
    const canLogout = !waiting && status !== 'signed_out';
    const message = waiting ? '正在验证会话，旧数据已清除。' :
      status === 'ready' ? '已验证当前设备组权限。' :
      status === 'signed_out' ? '未登录或凭据未通过，不显示设备。' :
      status === 'locked' ? '会话已锁定，请验证登出。' :
      status === 'forbidden' ? '当前请求被拒绝，请核对本机后端配置。' :
      status === 'throttled' ? '请求过于频繁，请稍后手动重试。' :
      '会话验证失败或超时，请确认后端运行后重新验证。未保留授权数据。';
    const logoutButton = canLogout && <button type="button" className="secondary-action" onClick={logout}>
      <LogOut size={16} aria-hidden="true"/> 安全登出并清除数据</button>;
    if (isLogin) return <main data-local-owner-view={view} data-local-owner-state={status}>
      <LoginFrame>
        <section className="login-card bc-login-form" aria-labelledby="login-title">
          <span className="login-icon"><Fingerprint size={24} aria-hidden="true"/></span>
          <p className="eyebrow">ADMIN CONSOLE / LOCAL OWNER</p>
          <h1 id="login-title">管理员登录</h1>
          <p className="login-intro">使用本机授权测试管理员账号登录。</p>
          <div className="warning-banner" role="status" aria-live="polite">
            <LockKeyhole size={18} aria-hidden="true"/><span>{message}</span>
          </div>
          {canLogin && <form className="login-fields" onSubmit={login} autoComplete="off">
            <label htmlFor="local-owner-user">管理员账号</label>
            <input id="local-owner-user" ref={username} required maxLength={255} autoComplete="off"/>
            <label htmlFor="local-owner-password">密码</label>
            <input id="local-owner-password" ref={password} type="password" required maxLength={4096} autoComplete="new-password"/>
            <button type="submit" className="primary-action">安全登录</button>
          </form>}
          {logoutButton}
          {(status === 'checking' || status === 'unavailable' || status === 'forbidden' ||
            status === 'throttled') && <a className="secondary-action" href="/login">
            <RefreshCcw size={16} aria-hidden="true"/> 重新验证会话</a>}
          <noscript>登录需要浏览器 JavaScript。请启用后重新加载页面。</noscript>
          <p className="login-footnote">仅本机授权验收，生产入口及设备操作关闭。</p>
        </section>
      </LoginFrame>
    </main>;
    return <ConsoleShell localOwner>
      <section className="page bc-assets-page" data-local-owner-view={view} data-local-owner-state={status}>
        <header className="bc-assets-workspace-head">
          <div className="bc-assets-workspace-title">
            <span className="bc-module-tag"><Monitor size={15} aria-hidden="true"/> B + C / 终端资产工作区</span>
            <h1>终端资产</h1>
            <p role="status" aria-live="polite">{message}</p>
          </div>
          <div className="bc-assets-workspace-actions">
            {status === 'ready' && <button type="button" className="secondary-action" onClick={refresh}>
              <RefreshCcw size={16} aria-hidden="true"/> 手动刷新</button>}
            {logoutButton}
            {status === 'signed_out' && <a className="primary-action" href="/login">前往登录</a>}
          </div>
        </header>
        {status === 'ready' && <section aria-label="当前已授权设备">
          <p>当前测试账号：{principal}</p>
          <div className="bc-section-label"><div><span>01 / DEVICE DIRECTORY</span><h2>设备清单</h2></div>
            <span className="bc-aside-note">仅展示经服务端授权的数据范围</span></div>
          <DeviceDirectory state={directory} allowDetailNavigation={false}/>
          <p className="freshness-note">只展示服务端授权的当前页。在线状态待确认，不根据注册状态推断。</p>
        </section>}
      </section>
    </ConsoleShell>;
  }
  const currentView = views.find(item => item.id === view)!;
  return <main className="page" data-route-view={view}
    data-route-state={status} data-route-principal={status === 'ready' ? principal : ''}>
    <div className="title-row">
      <div><p className="eyebrow">NXT-08 · DISPOSABLE MULTI-ROUTE SESSION GATE</p>
        <h1>{currentView.label} · 合成路由验收</h1>
        <p>每次真实 URL 导航均由 Spring 重新确认当前会话，不使用客户端身份缓存。</p>
      </div>
      <span className="backend-state"><LockKeyhole size={15}/> 临时验收环境</span>
    </div>
    {status === 'checking' || status === 'working' ? (
      <section role="status" aria-live="polite">正在重新验证合成管理员会话，不显示任何授权数据。</section>
    ) : status !== 'ready' ? (
      <section className="login-card">
        <div className="login-brand"><Activity size={22}/><strong>Lanveriq · 路由隔离</strong></div>
        <h2>{status === 'locked' ? '页面会话已锁定' : '合成会话尚未授权'}</h2>
        {status === 'locked' ? (
          <button className="primary-action" type="button" onClick={logout}>
            <LogOut size={16}/> 验证安全登出
          </button>
        ) : <form className="login-fields" onSubmit={login} autoComplete="off">
          <label htmlFor="route-user">合成管理员账号</label>
          <input id="route-user" ref={username} required autoComplete="off"/>
          <label htmlFor="route-pass">一次性合成密码</label>
          <input id="route-pass" ref={password} required type="password"
            autoComplete="new-password"/>
          <button className="primary-action" type="submit">仅在隔离环境登录</button>
        </form>}
        <p role="status" data-testid="route-auth-message">
          {status === 'signed_out' ? '未认证，不会展示设备或监控数据。' :
            status === 'locked' ? '页面隐藏后所有数据已清除，需要明确登出。' :
              status === 'forbidden' ? '访问被拒绝，没有授权数据。' :
                status === 'throttled' ? '请求受到限制，不会自动重试。' :
                  '会话无法安全确认，没有保留历史设备数据。'}
        </p>
      </section>
    ) : <section aria-label="当前会话已授权数据">
      <div className="title-row">
        <p data-testid="route-current-principal">当前合成账号：{principal}</p>
        <div className="top-actions">
          <button type="button" className="secondary-action" onClick={refresh}>
            <RefreshCcw size={16}/> 重新验证并刷新
          </button>
          <button type="button" className="secondary-action" onClick={logout}>
            <LogOut size={16}/> 安全登出
          </button>
        </div>
      </div>
      <nav className="staged-view-tabs" aria-label="受控多页面导航">
        {views.map(item => <a key={item.id} href={ROOT + '/' + item.id}
          className="secondary-action"
          aria-current={view === item.id ? 'page' : undefined}>{item.label}</a>)}
      </nav>
      {view !== 'devices' && overview && <div className="metric-grid">
        {([['已授权设备总数', overview.total], ['在线设备', overview.online],
          ['离线设备', overview.offline], ['待注册设备', overview.pending]] as const)
          .map(([label, value]) => <Card key={label} className="metric-card">
            <CardHeader><CardDescription>{label}</CardDescription>
              <CardTitle data-testid={'route-metric-' + label}>{value}</CardTitle>
            </CardHeader>
          </Card>)}
      </div>}
      {view !== 'monitoring' && <DeviceDirectory
        state={directory} allowDetailNavigation={false}/>}
      <p className="freshness-note">仅显示本次 URL 访问后重新验证的授权数据；
        全页跳转或会话失效会重新清空当前界面。</p>
    </section>}
  </main>;
}
