import { canonicalConsoleOrigin, type BrowserFetch } from './staged-console-read';

/**
 * NXT-04-A: staged AUTH transport for a future HTTPS-only browser pilot.
 * Source adapted from apps/web/src/auth/sessionTransport.ts, not a new
 * password protocol or an authorization bypass. NEVER import this from
 * Next.js app/pages/components before real Caddy console HTTPS, browser
 * CSRF/Origin/session fixation and PostgreSQL RBAC acceptance.
 *
 * This module does not read browser globals, create a proxy, accept browser
 * cookies manually, persist credentials, or perform background polling.
 */
export type StagedSessionState =
  | Readonly<{ kind: 'authenticated'; login: string }>
  | Readonly<{ kind: 'signed_out' | 'invalid_credentials' | 'forbidden' | 'throttled' | 'unavailable' }>;
export type StagedLogoutState = 'signed_out' | 'forbidden' | 'unavailable';

// PF-07: presentation only. No transport, automatic recovery or authority.
export type ConsoleSessionViewStatus = 'checking' | 'working' | 'ready' | 'locked' |
  Exclude<StagedSessionState['kind'], 'authenticated'>;

const sessionGuidance: Readonly<Record<ConsoleSessionViewStatus, string>> = {
  checking: '正在验证会话，旧数据已清除。',
  working: '正在验证会话，旧数据已清除。',
  ready: '已验证当前设备组权限。',
  signed_out: '未登录或凭据未通过，不显示设备。',
  invalid_credentials: '凭据无效，未保留任何设备数据。',
  locked: '会话已锁定，授权数据已清除。请验证安全登出；取消等待不等于撤销服务端事务。',
  forbidden: '当前请求被拒绝，授权数据已清除。请核对当前账号权限及本机后端配置。',
  throttled: '请求过于频繁，授权数据已清除。请稍后手动操作，不会自动重试。',
  unavailable: '会话验证失败或超时，未保留授权数据。请确认本机后端、网络和信任配置后手动重新验证。',
};

export function consoleSessionGuidance(status: ConsoleSessionViewStatus): string {
  return sessionGuidance[status];
}

// Owner login presentation only. An unavailable fetch cannot reliably
// distinguish a stopped backend, an upstream TLS error or a network failure.
export function ownerLoginPresentation(status: ConsoleSessionViewStatus, sessionMutationAttempted = false) {
  const labels: Readonly<Record<ConsoleSessionViewStatus, readonly [string, string]>> = {
    checking: ['正在检测连接', '正在确认服务连接和当前会话，请稍候。'],
    working: ['正在安全验证', '正在处理当前请求，请稍候。'],
    ready: ['会话已验证', '正在进入工作区。'],
    signed_out: ['服务已连接', '请输入管理员账号和密码。'],
    invalid_credentials: ['登录未通过', '请核对账号和密码后重试。'],
    locked: ['会话已锁定', '已清除本地授权数据。请验证安全登出后继续。'],
    forbidden: ['访问被拒绝', '请确认账号权限，或重新验证连接。'],
    throttled: ['请求过于频繁', '请稍后手动重试。'],
    unavailable: ['服务暂不可用', '后端可能尚未启动，或连接异常。请确认服务后重新检测连接。'],
  };
  const [title, description] = labels[status];
  return {title, description, canLogin: status === 'signed_out',
    canLogout: status === 'locked' || status === 'ready' ||
      status === 'forbidden' || status === 'throttled' ||
      (status === 'unavailable' && sessionMutationAttempted),
    canRecheck: status === 'checking' || status === 'unavailable' ||
      status === 'forbidden' || status === 'throttled'};
}

// Preserve known denial and throttling instead of presenting them as outages.
// Used only for a fresh session check; identity mismatches remain locked.
export function freshSessionFailure(kind: Exclude<StagedSessionState['kind'], 'authenticated'>):
  'signed_out' | 'forbidden' | 'throttled' | 'unavailable' {
  return kind === 'signed_out' || kind === 'forbidden' || kind === 'throttled'
    ? kind : 'unavailable';
}

export function createStagedNextConsoleAuth(
  expectedConsoleOrigin: string,
  browserOrigin: string,
  fetcher: BrowserFetch,
  erasePreviousAuthorizedRows: () => Promise<void>,
) {
  const origin = canonicalConsoleOrigin(expectedConsoleOrigin);
  if (canonicalConsoleOrigin(browserOrigin) !== origin) {
    throw new Error('Console browser origin mismatch');
  }

  function request(path: string, init: RequestInit = {}): Promise<Response> {
    return fetcher(new URL(path, origin), {
      ...init,
      credentials: 'same-origin',
      mode: 'same-origin',
      cache: 'no-store',
      redirect: 'error',
      referrerPolicy: 'no-referrer',
    });
  }

  function strictJson(response: Response): boolean {
    const cache = response.headers.get('cache-control');
    return !response.redirected &&
      response.headers.get('content-type')?.toLowerCase().includes('application/json') === true &&
      (cache?.toLowerCase().split(',').some(p => p.trim() === 'no-store') ?? false);
  }

  // A successful login rotates the session ID; never reuse a pre-login
  // CSRF token for subsequent privileged operations.
  async function freshCsrf(): Promise<string | null> {
    try {
      const response = await request('/api/v1/auth/csrf', { method: 'GET' });
      if (response.status !== 200 || !strictJson(response)) return null;
      const data: unknown = await response.json();
      if (!data || typeof data !== 'object' || Array.isArray(data)) return null;
      const token = (data as Record<string, unknown>).csrfToken;
      // Match the real isolated Chromium gate: a short or malformed token
      // must never be accepted as proof of a Spring CSRF session.
      if (typeof token !== 'string' || token.length < 8 || token.length > 4096 ||
          token.trim() !== token) return null;
      return token;
    } catch { return null; }
  }

  async function session(): Promise<StagedSessionState> {
    try {
      const response = await request('/api/v1/auth/session', { method: 'GET' });
      if (response.status === 200 && strictJson(response)) {
        const data: unknown = await response.json();
        if (data && typeof data === 'object' && !Array.isArray(data) &&
            typeof (data as Record<string, unknown>).login === 'string') {
          const login = (data as { login: string }).login;
          if (login.length > 0 && login.length <= 255 && login.trim() === login) {
            return { kind: 'authenticated', login };
          }
        }
      }
      // Every unauthenticated, denied, throttled, malformed or offline
      // response drops all previously authorized query rows immediately.
      await erasePreviousAuthorizedRows();
      if (response.status === 401) return { kind: 'signed_out' };
      if (response.status === 403) return { kind: 'forbidden' };
      if (response.status === 429) return { kind: 'throttled' };
      return { kind: 'unavailable' };
    } catch {
      try { await erasePreviousAuthorizedRows(); } catch { /* fail closed */ }
      return { kind: 'unavailable' };
    }
  }

  async function login(username: string, password: string): Promise<StagedSessionState> {
    // A new identity must never inherit the previous administrator's rows.
    try { await erasePreviousAuthorizedRows(); }
    catch { return { kind: 'unavailable' }; }
    if (typeof username !== 'string' || username.length < 1 || username.length > 255 ||
        typeof password !== 'string' || password.length < 1 || password.length > 4096) {
      return { kind: 'unavailable' };
    }
    const token = await freshCsrf();
    if (!token) return { kind: 'unavailable' };
    try {
      const response = await request('/api/v1/auth/login', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/x-www-form-urlencoded',
          'X-CSRF-TOKEN': token,
        },
        body: new URLSearchParams({ username, password }),
      });
      if (response.status === 401) return { kind: 'invalid_credentials' };
      if (response.status === 403) return { kind: 'forbidden' };
      if (response.status === 429) return { kind: 'throttled' };
      if (response.status !== 204 || response.redirected) return { kind: 'unavailable' };
      // A successful login must rotate the CSRF token as well as the
      // HttpSession identifier. Merely fetching the same token again does
      // not establish that the browser crossed the fixation boundary.
      const renewedToken = await freshCsrf();
      if (!renewedToken || renewedToken === token) return { kind: 'unavailable' };
      return await session();
    } catch { return { kind: 'unavailable' }; }
  }

  async function logout(): Promise<StagedLogoutState> {
    try { await erasePreviousAuthorizedRows(); }
    catch { return 'unavailable'; }
    const token = await freshCsrf();
    if (!token) return 'unavailable';
    try {
      const response = await request('/api/v1/auth/logout', {
        method: 'POST',
        headers: { 'X-CSRF-TOKEN': token },
      });
      if (!response.redirected && response.status === 204) return 'signed_out';
      if (response.status === 403) return 'forbidden';
      return 'unavailable';
    } catch { return 'unavailable'; }
  }

  return { freshCsrf, session, login, logout };
}
