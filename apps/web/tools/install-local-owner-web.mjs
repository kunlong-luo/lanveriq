import { existsSync, mkdirSync, readFileSync, realpathSync, renameSync, statSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';

// The ordinary owner mounts exactly two URLs. An explicit hosted build-only
// gate adds the real monitoring product URL in that disposable archive, never the
// normal repository or static export. It grants no Spring authorization.
const runtime = process.env.XDG_RUNTIME_DIR;
const runnerTemp = process.env.RUNNER_TEMP;
const root = realpathSync(process.cwd());
const explicitLocal = process.argv[2] === '--local-owner-archive' &&
    runtime?.startsWith('/') && root === resolve(runtime, 'lanveriq/console-probe/apps/web') &&
    !process.env.CI && !process.env.GITHUB_ACTIONS;
const isolatedBuild = process.argv[2] === '--synthetic-build-only' &&
    process.env.GITHUB_ACTIONS === 'true' && process.env.CI === 'true' &&
    process.env.LANVERIQ_LOCAL_WEB_BUILD_TEST === '1' && runnerTemp?.startsWith('/') &&
    root === resolve(runnerTemp, 'lanveriq-local-web-build/apps/web');
const singleOwner = process.argv[3] === '--single-owner-enrollment';
if ((process.argv.length !== 3 && (process.argv.length !== 4 || !singleOwner)) ||
    singleOwner && isolatedBuild && process.env.RUNNER_ENVIRONMENT !== 'github-hosted' ||
    (!explicitLocal && !isolatedBuild) ||
    process.getuid?.() === 0 || process.env.LANVERIQ_PAGES_STATIC_EXPORT ||
    existsSync(join(root, '.git')) || statSync(resolve(root, '../..')).uid !== process.getuid?.()) {
  throw new Error('Refused: disposable owner archive or explicit synthetic build test only');
}
const monitoringGate=process.env.LANVERIQ_LOCAL_WEB_MONITORING_BUILD_TEST ?? '0';
if (!['0','1'].includes(monitoringGate) ||
    monitoringGate==='1' && (!isolatedBuild || process.env.RUNNER_ENVIRONMENT!=='github-hosted'))
  throw new Error('Refused: monitoring route requires explicit hosted build-only gate');
const monitoring=monitoringGate==='1';
const src = join(root, 'src');
const login = join(src, 'app/(auth)/login/page.tsx');
const previewDevices = join(src, 'app/(console)/devices/page.tsx');
const previewMonitoring = join(src, 'app/(console)/monitoring/page.tsx');
const localGroup = join(src, 'app/(local-owner)');
if (!readFileSync(login, 'utf8').includes('LoginPreview') ||
    !readFileSync(previewDevices, 'utf8').includes("kind: 'unconnected'") ||
    monitoring&&!readFileSync(previewMonitoring,'utf8').includes('UnconnectedMetrics') ||
    existsSync(join(src, 'proxy.ts')) || existsSync(localGroup)) {
  throw new Error('Refused: expected unchanged disconnected preview');
}
const put = (path, content) => writeFileSync(path, content, {encoding:'utf8', mode:0o600, flag:'wx'});
put(join(src, 'local-console-probe-edge.ts'), `import { timingSafeEqual } from 'node:crypto';
export function acceptsLocalProbeEdge(supplied: string | null, expected: string | undefined) {
  if (!supplied || !expected || !/^[a-f0-9]{64}$/.test(expected) ||
      !/^[a-f0-9]{64}$/.test(supplied)) return false;
  return timingSafeEqual(Buffer.from(supplied), Buffer.from(expected));
}
`);
put(join(src, 'proxy.ts'), `import { NextResponse, type NextRequest } from 'next/server';
import { acceptsLocalProbeEdge } from './local-console-probe-edge';
export const config = { matcher: ['/login/:path*', '/devices/:path*'${monitoring?", '/monitoring/:path*'":''}] };
export function proxy(request: NextRequest) {
  if (!['/login', '/devices'${monitoring?", '/monitoring'":''}].includes(request.nextUrl.pathname) ||
      !acceptsLocalProbeEdge(request.headers.get('x-lanveriq-local-probe-edge'),
      process.env.LANVERIQ_LOCAL_PROBE_EDGE_SECRET)) {
    return new NextResponse('Not found', {status:404, headers:{
      'Cache-Control':'no-store', 'Content-Type':'text/plain; charset=utf-8',
      'X-Content-Type-Options':'nosniff',
    }});
  }
  const response = NextResponse.next();
  response.headers.set('Cache-Control', 'private, no-store');
  response.headers.set('Referrer-Policy', 'no-referrer');
  return response;
}
`);
const page = view => `import { headers } from 'next/headers';
import { notFound } from 'next/navigation';
import { acceptsLocalProbeEdge } from '@/local-console-probe-edge';
import { StagedConsoleRouteBoundary } from '@/staged-console-route-boundary';
export const dynamic = 'force-dynamic';
export default async function LocalOwnerPage() {
  const incoming = await headers();
  if (!acceptsLocalProbeEdge(incoming.get('x-lanveriq-local-probe-edge'),
      process.env.LANVERIQ_LOCAL_PROBE_EDGE_SECRET)) notFound();
  return <StagedConsoleRouteBoundary view="${view}" localOwner${singleOwner&&view==='devices'?' singleOwnerEnrollment':''}${monitoring?' ownerMonitoring':''}${view==='monitoring'?' monitoringRealtime':''}/>;
}
`;
// Remove preview layout from this one URL; other preview routes remain inert.
// Originals are kept outside src within the private archive, never in Git.
renameSync(login, join(root, 'login-preview.page.tsx.bak'));
renameSync(previewDevices, join(root, 'devices-preview.page.tsx.bak'));
mkdirSync(join(localGroup, 'devices'), {recursive:true, mode:0o700});
put(login, page('login'));
put(join(localGroup, 'devices/page.tsx'), page('devices'));
if(monitoring){
  renameSync(previewMonitoring, join(root, 'monitoring-preview.page.tsx.bak'));
  mkdirSync(join(localGroup,'monitoring'),{recursive:true,mode:0o700});
  put(join(localGroup,'monitoring/page.tsx'),page('monitoring'));
}
console.log(monitoring?'Mounted three owner routes in hosted build-only archive; no backend enabled':
  'Mounted two owner-only routes in disposable archive; Spring remains authoritative');
