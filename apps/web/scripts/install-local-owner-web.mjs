import { existsSync, mkdirSync, readFileSync, realpathSync, renameSync, statSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';

// This mounts exactly two product URLs in a disposable archive, never the
// normal repository or static export. It grants no Spring authorization.
const runtime = process.env.XDG_RUNTIME_DIR;
const expectedRoot = runtime && resolve(runtime, 'lanveriq/console-probe/apps/web');
const root = realpathSync(process.cwd());
if (process.argv.length !== 3 || process.argv[2] !== '--local-owner-archive' ||
    !runtime?.startsWith('/') || root !== expectedRoot || process.getuid?.() === 0 ||
    process.env.CI || process.env.GITHUB_ACTIONS ||
    process.env.LANVERIQ_PAGES_STATIC_EXPORT || existsSync(join(root, '.git')) ||
    statSync(resolve(root, '../..')).uid !== process.getuid?.()) {
  throw new Error('Refused: local-owner disposable archive only');
}
const src = join(root, 'src');
const login = join(src, 'app/(auth)/login/page.tsx');
const previewDevices = join(src, 'app/(console)/devices/page.tsx');
const localGroup = join(src, 'app/(local-owner)');
if (!readFileSync(login, 'utf8').includes('LoginPreview') ||
    !readFileSync(previewDevices, 'utf8').includes("kind: 'unconnected'") ||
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
export const config = { matcher: ['/login/:path*', '/devices/:path*'] };
export function proxy(request: NextRequest) {
  if (!acceptsLocalProbeEdge(request.headers.get('x-lanveriq-local-probe-edge'),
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
  return <StagedConsoleRouteBoundary view="${view}" localOwner/>;
}
`;
// Remove preview layout from this one URL; other preview routes remain inert.
// Originals are kept outside src within the private archive, never in Git.
renameSync(login, join(root, 'login-preview.page.tsx.bak'));
renameSync(previewDevices, join(root, 'devices-preview.page.tsx.bak'));
mkdirSync(join(localGroup, 'devices'), {recursive:true, mode:0o700});
put(login, page('login'));
put(join(localGroup, 'devices/page.tsx'), page('devices'));
console.log('Mounted two owner-only routes in disposable archive; Spring remains authoritative');
