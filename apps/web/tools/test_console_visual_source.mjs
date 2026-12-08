import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

const root = new URL('../', import.meta.url);
const read = path => readFileSync(new URL(path, root), 'utf8');

test('Next.js 16 App Router is the canonical operations UI with the final theme', () => {
  const packageJson = JSON.parse(read('package.json'));
  assert.match(packageJson.scripts.build, /^next build$/);
  assert.equal(packageJson.dependencies.next, '16.4.5');
  const layout = read('src/app/layout.tsx');
  assert.match(layout, /import '\.\/globals\.css';/);
  assert.match(layout, /import '\.\/lanveriq-bc\.css';/);
  assert.match(layout, /import '\.\/console-polish\.css';/);
  assert.ok(layout.indexOf('console-polish.css') > layout.indexOf('lanveriq-bc.css'));
});

test('operational overview removes illustration, retains real disconnected boundary', () => {
  const overview = read('src/app/(console)/overview/page.tsx');
  assert.doesNotMatch(overview, /hero-artwork|bc-illustration-laptop|illustration-server/);
  assert.match(overview, /className="lv-hero-guardrails"/);
  assert.match(overview, /<strong>远程连接<\/strong> 未启用/);
  assert.match(overview, /<strong>设备采集<\/strong> 未启用/);
  assert.match(overview, /<UnconnectedMetrics\s*\/>/);
  assert.match(overview, /<DeviceDirectory state=\{\{ kind: 'unconnected' \}\}\s*\/>/);
  assert.doesNotMatch(overview, /演示设备|Math\.random|伪造统计/);
});

test('visual refinement stays a CSS-only accessible layer', () => {
  const theme = read('src/app/console-polish.css');
  assert.match(theme, /--background:\s*#f5f7fa/i);
  assert.match(theme, /--lan-violet:\s*#4d5fc9/i);
  assert.match(theme, /\.bc-overview \.overview-hero/);
  assert.match(theme, /--lan-editorial-surface:\s*#fff/i);
  assert.match(theme, /--lv-surface:\s*var\(--card\)/);
  assert.match(theme, /\.bc-overview \.overview-hero\s*\{[^}]*background:\s*var\(--lv-surface\)/);
  assert.doesNotMatch(theme, /background:\s*radial-gradient\(circle at 88% 19%/);
  assert.match(theme, /\.bc-console \.nav-item\.selected/);
  assert.match(theme, /\.lv-hero-guardrails/);
  assert.match(theme, /@media\s*\(max-width:\s*750px\)/);
  assert.match(theme, /prefers-reduced-motion/);
  assert.doesNotMatch(theme, /html\s*,\s*body\s*\{[^}]*overflow:\s*hidden/i);
  const design = read('src/app/(console)/design-system/page.tsx');
  for (const token of ['#4D5FC9','#4669D1','#CEF4E5','#172235','#F5F7FA','#E4E9F0'])
    assert.ok(design.includes(token), 'design-system must reflect '+token);
  assert.ok(!design.includes('#6A5BFF'), 'do not advertise abandoned purple palette');
});

test('local route palette is wired to the visible search control, never to device APIs', () => {
  const shell = read('src/components/console-shell.tsx');
  const palette = read('src/components/console-command-palette.tsx');
  const nav = read('src/lib/console-navigation.ts');
  assert.match(shell, /<ConsoleCommandPalette \/>/);
  assert.match(palette, /<Dialog\.Popup className="bc-command-dialog"/);
  assert.match(palette, /event\.key\.toLowerCase\(\) !== 'k'/);
  assert.match(palette, /findConsolePages\(query\)/);
  assert.match(nav, /consoleRoutes\.filter\(/);
  assert.doesNotMatch(palette, /fetch\(|axios|WebSocket|localStorage|sessionStorage|staged-console/);
  assert.doesNotMatch(shell, /全局搜索尚未开放/);
  const styles = read('src/app/console-polish.css');
  assert.match(styles, /\.bc-command-dialog\s*\{/);
  assert.match(styles, /\.bc-command-input-row:focus-within/);
});

test('NXT-26 directory controls use accessible Base UI Select, no native dropdown', () => {
  const directory = read('src/components/device-directory.tsx');
  const select = read('src/components/ui/console-select.tsx');
  const style = read('src/app/console-polish.css');
  const chromium = read('tools/verify-directory-fixture-chromium.py');
  assert.match(directory, /import \{ ConsoleSelect \} from '\.\/ui\/console-select'/);
  assert.match(directory, /<ConsoleSelect label="筛选设备组"/);
  assert.match(directory, /<ConsoleSelect label="排序当前授权页"/);
  assert.doesNotMatch(directory, /NativeSelect|<select|<option/);
  assert.match(select, /@base-ui\/react\/select/);
  assert.match(select, /<Select\.Trigger/);
  assert.match(select, /<Select\.Popup/);
  assert.match(select, /<Select\.Item/);
  assert.match(select, /disabled=\{disabled\}/);
  assert.doesNotMatch(select, /fetch\(|localStorage|WebSocket|staged-console|axios/);
  assert.match(style, /\.lv-select-trigger/);
  assert.match(style, /\.lv-select-popup/);
  assert.match(style, /@media \(max-width: 750px\)/);
  assert.match(chromium, /get_by_role\("option"/);
  assert.doesNotMatch(chromium, /\.select_option\(|native-select/);
});

test('NXT-27 shared evidence states are static, scoped and consistent across pages', () => {
  const state = read('src/components/ui/evidence-state.tsx');
  const monitoring = read('src/components/health-sections.tsx');
  const detailTabs = read('src/components/device-detail-tabs.tsx');
  const detailPage = read('src/app/(console)/devices/[id]/page.tsx');
  const chromium = read('tools/verify-preview-chromium.py');
  const css = read('src/app/console-polish.css');
  const legacyCss = read('src/app/lanveriq-bc.css');
  for (const token of ['unconnected', 'restricted', 'unverified', 'role="note"']) {
    assert.ok(state.includes(token), 'evidence-state missing '+token);
  }
  assert.doesNotMatch(state, /fetch\(|axios|WebSocket|localStorage|sessionStorage|staged-console|useEffect|useState|navigator\./);
  assert.match(monitoring, /import \{ EvidenceNotice, EvidenceValue \}/);
  assert.match(monitoring, /<EvidenceNotice status="unconnected" variant="chart"/);
  assert.match(detailTabs, /status: 'restricted'/);
  assert.match(detailTabs, /status: 'unverified'/);
  assert.match(detailTabs, /<EvidenceNotice status=\{detail.status\}/);
  assert.match(detailPage, /<EvidenceValue context=\{label\}/);
  assert.doesNotMatch(detailPage, /fetch\(|WebSocket|cookies\(|headers\(/);
  assert.match(css, /\.lv-evidence-notice--restricted/);
  assert.match(css, /\.lv-evidence-value/);
  assert.doesNotMatch(legacyCss, /\.bc-chart-message/);
  assert.match(chromium, /nxt27_health_must_not_infer_online_or_offline/);
  assert.match(chromium, /nxt27_monitoring_unexpected_network/);
});

test('NXT-28 compact navigation scrolls without native bars and uses one visual theme', () => {
  const css = read('src/app/console-polish.css');
  const chromium = read('tools/verify-preview-chromium.py');
  assert.match(css, /NXT-28/);
  assert.match(css, /\.bc-console \.sidebar\s*\{\s*overflow-y: auto;/);
  assert.match(css, /\.bc-console \.sidebar::-webkit-scrollbar\s*\{ display: none;/);
  assert.match(css, /\.bc-mobile-sheet\s*\{\s*background: #fff;/);
  assert.match(css, /\.bc-mobile-sheet \.nav-item\.selected\s*\{\s*color: #fff;\s*background: #172235;/);
  assert.match(css, /\.bc-mobile-sheet::-webkit-scrollbar\s*\{ display: none;/);
  assert.match(chromium, /def check_compact_navigation\(browser\):/);
  assert.match(chromium, /check_compact_navigation\(browser\)/);
  assert.match(chromium, /nxt28_short_desktop_sidebar_must_scroll/);
  assert.match(chromium, /nxt28_short_mobile_drawer_must_scroll/);
  assert.match(chromium, /nxt28_short_mobile_escape_focus_not_restored/);
  assert.doesNotMatch(css, /\.bc-console \.sidebar\s*\{[^}]*overflow-y:\s*hidden/i);
});


test('WEB-UI-01 shares visual tokens while retaining disabled login and authorized navigation boundaries', () => {
  const theme = read('src/app/console-polish.css');
  const login = read('src/components/login-preview.tsx');
  const shell = read('src/components/console-shell.tsx');
  const table = read('src/components/device-directory.tsx');
  assert.match(theme, /--lv-control-radius:\s*8px/);
  assert.match(theme, /--lv-panel-radius:\s*12px/);
  assert.match(theme, /\.bc-login-screen\s*\{\s*background:\s*var\(--lv-canvas\)/);
  assert.match(theme, /\.bc-login-form \.login-fields button:not\(:disabled\):not\(\[aria-disabled="true"\]\)/);
  assert.match(theme, /\.bc-console \.nav-item\[aria-disabled="true"\]/);
  assert.match(theme, /\.bc-console \.directory-table-wrap \[data-slot="table-container"\]\s*\{[^}]*overflow-x:\s*auto/);
  assert.match(login, /<Input id="login-username" type="text" disabled/);
  assert.match(shell, /if \(localOwner && \(developmentEnrollment \? id !== 'enrollment' : id !== 'devices' && !\(ownerMonitoring && id==='monitoring'\)\)\)/);
  assert.match(shell, /const monitoring=localOwner&&!developmentEnrollment&&ownerMonitoring;/);
  const installer=read('tools/install-local-owner-web.mjs');
  assert.match(installer, /monitoringGate==='1' && \(!isolatedBuild \|\| process\.env\.RUNNER_ENVIRONMENT!=='github-hosted'\)/);
  const localPage=read('src/local-dev-page.tsx');
  assert.match(localPage,/independent&&!developmentEnrollment \|\| view==='enrollment'&&!developmentEnrollment \|\|\s*view==='devices'&&independent/);
  const liveProof=read('src/local-dev-proof.ts');
  assert.match(liveProof,/if \(!acceptsDailyEdge\(supplied\) \|\| env\.LANVERIQ_LOCAL_DEV_ENROLLMENT !== '1' \|\|/);
  assert.match(liveProof,/Date\.now\(\)>=expires\*1000/);
  assert.match(liveProof,/String\(uid\)!==env\.LANVERIQ_LOCAL_DEV_WEB_UID \|\| String\(gid\)!==env\.LANVERIQ_LOCAL_DEV_WEB_GID/);
  assert.match(liveProof,/return recordMatches\('enrollment-development-edge\.properties',1024,env\.LANVERIQ_LOCAL_DEV_EDGE_SHA256\) &&\s*recordMatches\('enrollment-development-launch\.properties',1024,env\.LANVERIQ_LOCAL_DEV_LAUNCH_SHA256,gid\) &&\s*recordMatches\('enrollment-development-console-ca\.crt',16384,env\.LANVERIQ_LOCAL_DEV_CA_SHA256\) &&\s*Date\.now\(\)<expires\*1000/);
  assert.match(liveProof,/constants\.O_NOFOLLOW/);
  assert.match(liveProof,/before\.uid !== 0n \|\| before\.nlink !== 1n/);
  const proxy=read('src/proxy.owner.ts');
  assert.match(proxy,/independent\?\['\/login','\/enrollment'\]:\['\/login','\/devices'\]/);
  assert.match(proxy,/independent\?acceptsDevelopmentEnrollmentPage\(proof\):acceptsDailyEdge\(proof\)/);
  assert.match(table, /const rows = isReady \? state.rows : \[\]/);
  assert.match(table, /isCanonicalUuid\(row.id\) && allowDetailNavigation/);
});


test('WEB-UI-01 login styles have one authority and design examples describe current tokens', () => {
  const legacy = read('src/app/lanveriq-bc.css');
  const theme = read('src/app/console-polish.css');
  const login = read('src/components/login-preview.tsx');
  const design = read('src/app/(console)/design-system/page.tsx');
  assert.doesNotMatch(legacy, /\.bc-login-/);
  assert.doesNotMatch(login, /bc-login-illustration|bc-login-orbit|bc-login-display/);
  assert.match(theme, /\.bc-login-frame\s*\{[^}]*grid-template-columns/);
  assert.match(login, /设备访问以服务端授权为准/);
  assert.match(design, /卡片圆角 12px · 按钮 8px/);
  assert.match(design, /Linear.*Vercel Geist.*Tailscale/);
});


test('WEB-UI-01 current Base UI controls have no legacy native-select adapter and share explicit status tokens', () => {
  const theme = read('src/app/console-polish.css');
  const legacy = read('src/app/lanveriq-bc.css');
  const globals = read('src/app/globals.css');
  assert.doesNotMatch(legacy + globals, /native-select-wrapper|\.directory-(?:select|sort) select/);
  for (const token of ['success', 'warning', 'neutral', 'unknown']) {
    assert.match(theme, new RegExp('--lv-' + token + '-ink:'));
    assert.match(theme, new RegExp('--lv-' + token + '-bg:'));
  }
  assert.match(theme, /\.health-unknown\s*\{[^}]*color: var\(--lv-unknown-ink\)/);
  assert.match(theme, /\.bc-console \.lv-select-trigger:disabled\s*\{[^}]*cursor: not-allowed/);
  assert.match(theme, /\.bc-console \.directory-clear-filters:focus-visible/);
});

test('WEB-UI-01 retired overview illustrations are absent from the live theme', () => {
  const legacy = read('src/app/lanveriq-bc.css');
  const theme = read('src/app/console-polish.css');
  for (const retired of ['.hero-artwork', '.hero-art-note', '.hero-art-core', '.hero-art-orbit-outer',
    '.bc-illustration-', '.bc-laptop-', '.bc-hero-slogan']) {
    assert.ok(!legacy.includes(retired) && !theme.includes(retired), 'retired selector: ' + retired);
  }
  const capture = read('tools/capture-visual-qa-chromium.py');
  for (const route of ['overview','devices','monitoring','alerts','enrollment','policies','reports','settings','design-system','login',
    'devices/00000000-0000-7000-8000-000000000001']) {
    assert.ok(capture.includes('"' + route + '"'), 'missing visual review route: ' + route);
  }
});

test('WEB-UI-01 detail evidence text is not overridden by a retired low-contrast color', () => {
  const globals = read('src/app/globals.css');
  const theme = read('src/app/console-polish.css');
  const capture = read('tools/capture-visual-qa-chromium.py');
  const oldRule = globals.split('\n').find(line => line.startsWith('.detail-tab-content p{'));
  assert.ok(oldRule && !oldRule.includes('color:'));
  assert.ok(theme.includes('.bc-console .detail-tab-content .lv-evidence-description { color: var(--lv-secondary); }'));
  assert.ok(capture.includes('metrics["detailTabContrast"] = tab_samples'));
});
