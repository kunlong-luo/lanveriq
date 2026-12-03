import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { documentationRequirements, verifyDocumentationBaseline,
  verifyLocalDocumentationLinks, verifyRepositoryLayout,
  requiredRepositoryPaths, conciseLivePages,
  verifyNoRetiredSnapshotLinks, verifyAllDocumentationLinks, verifyTrackedPathPolicy,
  verifyTrackedRepositoryPaths, verifyRetiredToolReferences, verifyTrackedToolReferences } from './verify-documentation-baseline.mjs';

function fixture(t) {
  const root = mkdtempSync(join(tmpdir(), 'lanveriq-docs-current-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const write = (file, text) => {
    const absolute = join(root, file);
    mkdirSync(dirname(absolute), { recursive: true });
    writeFileSync(absolute, text, 'utf8');
  };
  for (const record of documentationRequirements) {
    write(record.path, record.required.join('\n'));
  }
  return { root, write };
}

test('accepts the canonical documented stack and migration boundary', t => {
  const { root } = fixture(t);
  assert.equal(verifyDocumentationBaseline(root), true);
});

test('rejects missing authoritative documentation rather than skipping it', t => {
  const { root } = fixture(t);
  rmSync(join(root, 'docs/development/technology.md'));
  assert.throws(() => verifyDocumentationBaseline(root), /Current documentation missing/);
});

test('rejects stale status and missing canonical UI tokens', t => {
  const { root, write } = fixture(t);
  write('docs/development/frontend-design-system.md', '2026-11-08 B+C purple #6A5BFF Vite');
  assert.throws(() => verifyDocumentationBaseline(root), /Current documentation drift/);
});

test('rejects duplicate obsolete Vite directory guidance', t => {
  const { root, write } = fixture(t);
  const record = documentationRequirements.find(r => r.path === 'docs/development/standards.md');
  assert.ok(record);
  write(record.path, record.required.join('\n') +
    '\n- `apps/web/`：历史 React/Vite 候选，仅供参考\n');
  assert.throws(() => verifyDocumentationBaseline(root), /Obsolete active guidance/);
});

test('rejects old Vite acceptance matrix after source removal', t => {
  const { root, write } = fixture(t);
  const record = documentationRequirements.find(r => r.path.includes('nextjs-nxt02-manual'));
  assert.ok(record);
  write(record.path, record.required.join('\n') +
    '\n| Regression | Original apps/web preview | Old Vite routes still build independently |\n');
  assert.throws(() => verifyDocumentationBaseline(root), /Obsolete active guidance/);
});

test('checks the actual checked-in documentation without network access', () => {
  const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
  assert.equal(verifyDocumentationBaseline(root), true);
});

test('current four-app tree has no retired Web/Maven subtree or chronology-sized README', () => {
  const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
  assert.equal(verifyRepositoryLayout(root), true);
});

test('layout guard refuses a duplicate Web, missing canonical runtime and bloated README', t => {
  const root = mkdtempSync(join(tmpdir(), 'lanveriq-repository-layout-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  function write(path, contents = '') {
    const file = join(root, path);
    mkdirSync(dirname(file), { recursive: true });
    writeFileSync(file, contents, 'utf8');
  }
  for (const path of requiredRepositoryPaths) write(path, 'reviewed');
  const entries = [
    'README.md', 'README.zh.md', 'docs/README.md',
    'apps/web/README.md', 'apps/server/README.md',
    'apps/agent/README.md', 'apps/desktop/README.md',
  ];
  const map = [
    'apps/web/', 'apps/server/', 'apps/agent/', 'apps/desktop/',
    'deploy/caddy/', 'deploy/network/', 'deploy/rustdesk/',
    'deploy/rustdesk-synthetic/', 'docs/', '.github/workflows/',
  ];
  for (const path of entries) write(path, 'v0.1 NOT RELEASE READY\n' + map.join(' '));
  for (const { path } of conciseLivePages) write(path, 'v0.1 NOT RELEASE READY\n');
  assert.equal(verifyRepositoryLayout(root), true);
  write('apps/web-next/package.json', 'obsolete');
  assert.throws(() => verifyRepositoryLayout(root),
    /Retired duplicate\/obsolete repository path/);
  rmSync(join(root, 'apps/web-next'), { recursive: true });
  rmSync(join(root, 'apps/server/build.gradle'));
  assert.throws(() => verifyRepositoryLayout(root), /Required canonical repository path missing/);
  write('apps/server/build.gradle', 'reviewed');
  write('README.md', 'v0.1 NOT RELEASE READY\n' +
    Array.from({ length: 145 }, () => map.join(' ')).join('\n'));
  assert.throws(() => verifyRepositoryLayout(root),
    /README grew into outdated chronology/);
  write('README.md', 'v0.1 NOT RELEASE READY\n' + map.join(' '));
  write('docs/CURRENT_STATUS.md',
    'v0.1 NOT RELEASE READY\n' + 'Historical transcript\n'.repeat(80));
  assert.throws(() => verifyRepositoryLayout(root),
    /LIVE documentation expanded into a duplicate CI log/);
  write('docs/CURRENT_STATUS.md',
    'v0.1 NOT RELEASE READY\n## L2B-99: repeated old acceptance transcript\n');
  assert.throws(() => verifyRepositoryLayout(root),
    /Historical milestone transcript reintroduced into LIVE document/);
  write('docs/CURRENT_STATUS.md', 'v0.1 NOT RELEASE READY\n');
  write('docs/planning/release-gap-register.md',
    'v0.1 NOT RELEASE READY\n**2026-11-24 G-05 redundant status**');
  assert.throws(() => verifyRepositoryLayout(root),
    /Historical milestone transcript reintroduced into LIVE document/);
  write('docs/planning/release-gap-register.md', 'v0.1 NOT RELEASE READY\n');
  write('docs/governance/documentation-index-snapshot-2026-11-21.md',
    'duplicate historical docs homepage');
  assert.throws(() => verifyRepositoryLayout(root),
    /Retired duplicate\/obsolete repository path/);
});

test('rejects obsolete no-code contribution instructions', t => {
  const { root, write } = fixture(t);
  const record = documentationRequirements.find(x => x.path === 'CONTRIBUTING.md');
  assert.ok(record);
  write(record.path, record.required.join('\n') +
    '\nThe repository has not yet shipped functioning code.\n');
  assert.throws(() => verifyDocumentationBaseline(root),
    /Obsolete active guidance reintroduced/);
});

test('rejects missing release gate register', t => {
  const { root } = fixture(t);
  rmSync(join(root, 'docs/planning/release-gap-register.md'));
  assert.throws(() => verifyDocumentationBaseline(root),
    /Current documentation missing/);
});

test('rejects broken links in newly active engineering rules', t => {
  const { root, write } = fixture(t);
  write('docs/governance/engineering-playbook.md',
    '[missing release gate](../planning/gap-does-not-exist.md)');
  assert.throws(() => verifyLocalDocumentationLinks(root,
    ['docs/governance/engineering-playbook.md']),
    /Broken local documentation link/);
});

test('reports all distinct broken local links across documents in one run', t => {
  const { root, write } = fixture(t);
  write('docs/testing/one.md', '[a](missing-one.md) [a again](missing-one.md)');
  write('docs/testing/two.md', '[b](missing-two.md)');
  assert.throws(() => verifyLocalDocumentationLinks(root,
    ['docs/testing/two.md', 'docs/testing/one.md', 'docs/testing/absent.md']), error => {
    assert.match(error.message, /one\.md -> missing-one\.md/);
    assert.match(error.message, /two\.md -> missing-two\.md/);
    assert.match(error.message, /Documentation link source missing: docs\/testing\/absent\.md/);
    assert.equal(error.message.split('one.md -> missing-one.md').length, 2);
    return true;
  });
});

test('current documentation index and two READMEs resolve all relative links', () => {
  const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
  assert.equal(verifyLocalDocumentationLinks(root), true);
});

test('rejects an archived or current document link after path relocation', t => {
  const { root, write } = fixture(t);
  write('docs/CURRENT_STATUS.md', '[missing](does-not-exist.md)');
  assert.throws(() => verifyLocalDocumentationLinks(root, ['docs/CURRENT_STATUS.md']),
    /Broken local documentation link/);
});

test('allows external citations and existing local files without network requests', t => {
  const { root, write } = fixture(t);
  write('docs/CURRENT_STATUS.md',
    '[GitHub CI](https://github.com/example/example/actions/runs/1) ' +
    '[status](../docs/README.md)');
  assert.equal(verifyLocalDocumentationLinks(root, ['docs/CURRENT_STATUS.md']), true);
});

test('all current docs are free of live relative links to archived duplicate snapshots', () => {
  const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
  assert.equal(verifyNoRetiredSnapshotLinks(root), true);
});

test('rejects nested documentation links to retired duplicate AGENTS and old index', t => {
  const { root, write } = fixture(t);
  for (const source of ['README.md', 'README.zh.md', 'AGENTS.md', 'CHANGELOG.md']) {
    write(source, 'v0.1 NOT RELEASE READY');
  }
  write('docs/security/references/notes.md',
    '[old AGENTS](../../governance/archive/AGENTS-pre-consolidation-2026-11-22.md)');
  assert.throws(() => verifyNoRetiredSnapshotLinks(root),
    /Retired historical snapshot linked as a live file/);
  write('docs/security/references/notes.md',
    '[old docs index](../../governance/documentation-index-snapshot-2026-11-21.md)');
  assert.throws(() => verifyNoRetiredSnapshotLinks(root),
    /Retired historical snapshot linked as a live file/);
  write('docs/security/references/notes.md',
    '[old plan](../../planning/v0.1-implementation-sequence.md)');
  assert.throws(() => verifyNoRetiredSnapshotLinks(root),
    /Retired historical snapshot linked as a live file/);
  write('docs/security/references/notes.md',
    '[immutable old docs index](https://github.com/kunlong-luo/lanveriq/blob/80a74373/docs/governance/documentation-index-snapshot-2026-11-21.md)');
  assert.equal(verifyNoRetiredSnapshotLinks(root), true);
});


test('recursive link check includes historical Markdown outside curated entry points', t => {
  const { root, write } = fixture(t);
  write('docs/testing/dated-evidence.md',
    '[valid](../architecture/adrs/0008-nextjs-app-router-console.md)\n');
  assert.equal(verifyAllDocumentationLinks(root), true);
  write('docs/testing/dated-evidence.md', '[removed](../development/deleted-snapshot.md)\n');
  assert.throws(() => verifyAllDocumentationLinks(root), /Broken local documentation link/);
});

test('all three superseded planning files are rejected if restored in the live tree', t => {
  const root = mkdtempSync(join(tmpdir(), 'lanveriq-retired-planning-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  function write(path, contents = 'v0.1 NOT RELEASE READY') {
    const file = join(root, path);
    mkdirSync(dirname(file), { recursive: true });
    writeFileSync(file, contents, 'utf8');
  }
  for (const path of requiredRepositoryPaths) write(path);
  const directoryNames = [
    'apps/web/', 'apps/server/', 'apps/agent/', 'apps/desktop/',
    'deploy/caddy/', 'deploy/network/', 'deploy/rustdesk/',
    'deploy/rustdesk-synthetic/', 'docs/', '.github/workflows/',
  ];
  for (const path of ['README.md', 'README.zh.md', 'docs/README.md',
    'apps/web/README.md', 'apps/server/README.md', 'apps/agent/README.md',
    'apps/desktop/README.md']) write(path, 'v0.1 NOT RELEASE READY\n' + directoryNames.join(' '));
  for (const { path } of conciseLivePages) write(path);
  assert.equal(verifyRepositoryLayout(root), true);
  for (const old of ["docs/planning/backlog.md","docs/planning/roadmap.md","docs/planning/v0.1-batched-delivery-plan-2026-11-08.md"]) {
    write(old, 'obsolete historical plan');
    assert.throws(() => verifyRepositoryLayout(root),
      /Retired duplicate\/obsolete repository path/);
    rmSync(join(root, old));
  }
  assert.equal(verifyRepositoryLayout(root), true);
});

test('all three historical plans must use pinned Git links, not retired live relative links', t => {
  const { root, write } = fixture(t);
  for (const p of ['README.md', 'README.zh.md', 'AGENTS.md', 'CHANGELOG.md']) {
    write(p, 'v0.1 NOT RELEASE READY');
  }
  for (const p of ["docs/planning/backlog.md","docs/planning/roadmap.md","docs/planning/v0.1-batched-delivery-plan-2026-11-08.md"]) {
    write('docs/security/references/notes.md',
      '[obsolete](../../planning/' + p.split('/').at(-1) + ')');
    assert.throws(() => verifyNoRetiredSnapshotLinks(root),
      /Retired historical snapshot linked as a live file/);
  }
  write('docs/security/references/notes.md',
    '[pinned original](https://github.com/kunlong-luo/lanveriq/blob/cea6cfd4/docs/planning/roadmap.md)');
  assert.equal(verifyNoRetiredSnapshotLinks(root), true);
});


test('tracked repository path registry matches the real Git index', () => {
  const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
  assert.equal(verifyTrackedRepositoryPaths(root), true);
});

test('new directories and documents require exact recorded purpose and decision', () => {
  const registry = {
    schemaVersion: 1, baselineSha: 'a'.repeat(40),
    existing: { directories: ['apps', 'apps/web', 'docs'],
      rootFiles: ['README.md'], documents: ['docs/README.md'] },
    additions: [],
  };
  const paths = ['README.md', 'apps/web/package.json', 'docs/README.md'];
  assert.equal(verifyTrackedPathPolicy(paths, registry), true);
  // Existing directories do not require an entry for every source file.
  assert.equal(verifyTrackedPathPolicy([...paths, 'apps/web/new.ts'], registry), true);
  assert.throws(() => verifyTrackedPathPolicy([...paths, 'apps/web/extra/new.ts'], registry),
    /Unregistered directory/);
  assert.throws(() => verifyTrackedPathPolicy([...paths, 'docs/duplicate.md'], registry),
    /Unregistered document/);
  assert.throws(() => verifyTrackedPathPolicy([...paths, 'notes.txt'], registry),
    /Unregistered root-file/);
  const item = { kind: 'directory', path: 'apps/web/extra',
    purpose: 'A separate domain module with justified ownership',
    authority: 'docs/README.md', decision: 'Maintainer reviewed the scope and approved this directory' };
  const next = { ...registry, additions: [item] };
  assert.equal(verifyTrackedPathPolicy([...paths, 'apps/web/extra/new.ts'], next), true);
  assert.throws(() => verifyTrackedPathPolicy(paths, next), /Stale registered directory/);
  for (const invalid of [{ ...item, purpose: '' }, { ...item, decision: '' },
                         { ...item, authority: 'docs/missing.md' }]) {
    assert.throws(() => verifyTrackedPathPolicy([...paths, 'apps/web/extra/new.ts'],
      { ...registry, additions: [invalid] }), /requires purpose/);
  }
  assert.throws(() => verifyTrackedPathPolicy([...paths, 'apps/web/extra/new.ts'],
    { ...registry, additions: [{ ...item, path: 'apps/web/*' }] }), /Invalid or duplicate registered path/);
  const outside = { ...item, kind: 'document', path: 'apps/web/random.md' };
  assert.throws(() => verifyTrackedPathPolicy([...paths, outside.path],
    { ...registry, additions: [outside] }), /Project documents belong/);
  const doc = { ...item, kind: 'document', path: 'docs/unique.md' };
  assert.equal(verifyTrackedPathPolicy([...paths, doc.path],
    { ...registry, additions: [doc] }), true);
  assert.throws(() => verifyTrackedPathPolicy([...paths, doc.path],
    { ...registry, additions: [doc, doc] }), /Invalid or duplicate registered path/);
});


test('native Next dynamic and catch-all routes are exact paths, not inventory wildcards', () => {
  const registry = { schemaVersion: 1, baselineSha: 'a'.repeat(40),
    existing: { directories: ['apps', 'apps/web', 'apps/web/src', 'apps/web/src/app',
      'apps/web/src/app/(console)', 'apps/web/src/app/(console)/[id]'],
      rootFiles: ['README.md'], documents: [] }, additions: [] };
  const files = ['README.md', 'apps/web/src/app/(console)/[id]/page.tsx'];
  assert.equal(verifyTrackedPathPolicy(files, registry), true);
  for (const path of ['apps/web/src/app/(console)/[...slug]', 'apps/web/src/app/(console)/[[...slug]]']) {
    const entry = { kind: 'directory', path, authority: 'README.md',
      purpose: 'A justified framework-native routing segment',
      decision: 'Authorized route scope in the existing application' };
    assert.equal(verifyTrackedPathPolicy([...files, path + '/page.tsx'],
      { ...registry, additions: [entry] }), true);
  }
  assert.throws(() => verifyTrackedPathPolicy([...files, 'apps/web/src/app/[a-z]*/page.tsx'], registry),
    /Invalid or duplicate tracked path/);
  assert.throws(() => verifyTrackedPathPolicy([...files, 'apps/web/[wildcard]/test.ts'], registry),
    /Invalid or duplicate tracked path/);
  const bad = { kind: 'document', path: 'docs/RandomNotes.md', authority: 'README.md',
    purpose: 'A meaningful independent report of the observed behavior',
    decision: 'Authorized task with independent evidence' };
  assert.throws(() => verifyTrackedPathPolicy([...files, bad.path], {
    ...registry, existing: { ...registry.existing, directories: [...registry.existing.directories, 'docs'] },
    additions: [bad] }), /must use kebab-case/);
});

test('rejects retired shared-tool references in executable source, not historical Markdown', t => {
  const { root, write } = fixture(t);
  const source = 'apps/server/tools/test-local-renewal-chain.py';
  const workflow = '.github/workflows/server-postgres18-integration.yml';
  const history = 'docs/historical.md';
  write(source, 'helper = "tools/local-owner-renewal.py"');
  write(workflow, 'run: python3 tools/pg_backup_evidence.py');
  write(workflow, 'run: python3 apps/server/tools/verify-synthetic-console-browser.py');
  assert.throws(() => verifyRetiredToolReferences(root, [source, workflow]), /Retired tool reference in tracked source/);
  write(workflow, 'run: python3 tools/verify-synthetic-console-browser.py');
  assert.equal(verifyRetiredToolReferences(root, [source, workflow]), true);
  write(workflow, 'run: python3 tools/pg_backup_evidence.py');
  write(history, 'apps/web/tools/local-owner-renewal.py');
  assert.equal(verifyRetiredToolReferences(root, [source, workflow, history]), true);
  write(source, 'helper = "web/tools/local-owner-renewal.py"');
  assert.throws(() => verifyRetiredToolReferences(root, [source, workflow, history]),
    /Retired tool reference in tracked source/);
  write(source, 'helper = "tools/local-owner-renewal.py"');
  write(workflow, 'run: python3 apps/server/tools/pg_backup_evidence.py');
  assert.throws(() => verifyRetiredToolReferences(root, [source, workflow, history]),
    /Retired tool reference in tracked source/);
});

test('reports every retired executable reference file without source contents', t => {
  const { root, write } = fixture(t);
  const a = 'tools/fixture-a.py', b = 'tools/fixture-b.sh';
  write(a, 'private-marker apps/server/tools/verify-synthetic-console-browser.py');
  write(b, 'private-marker apps/web/tools/local-owner-renewal.py');
  assert.throws(() => verifyRetiredToolReferences(root, [b, a]), error => {
    assert.match(error.message, /tools\/fixture-a\.py/);
    assert.match(error.message, /tools\/fixture-b\.sh/);
    assert.doesNotMatch(error.message, /private-marker/);
    return true;
  });
});

test('rejects the retired recovery entrypoint and accepts the shared path', t => {
  const { root, write } = fixture(t);
  const workflow = '.github/workflows/linux-batch-a-caddy-pg18-acceptance.yml';
  write(workflow, 'run: bash apps/server/tools/verify-pg18-cross-runner-recovery.sh');
  assert.throws(() => verifyRetiredToolReferences(root, [workflow]),
    /Retired tool reference in tracked source/);
  write(workflow, 'run: bash tools/verify-pg18-cross-runner-recovery.sh');
  assert.equal(verifyRetiredToolReferences(root, [workflow]), true);
});

test('rejects retired cross-application TLS and session entrypoints', t => {
  const { root, write } = fixture(t);
  const file = '.github/workflows/console-https-synthetic.yml';
  for (const name of ['verify-agent-upstream-tls.sh', 'verify-synthetic-console-session.sh']) {
    write(file, 'run: bash apps/server/tools/' + name);
    assert.throws(() => verifyRetiredToolReferences(root, [file]), /Retired tool reference in tracked source/);
    write(file, 'run: bash tools/' + name);
    assert.equal(verifyRetiredToolReferences(root, [file]), true);
  }
});

test('rejects retired second persistent database initializer references', t => {
  const { root, write } = fixture(t);
  const file = '.github/workflows/server-unit.yml';
  write(file, 'run: bash apps/server/tools/setup-local-enrollment-postgres.sh');
  assert.throws(() => verifyRetiredToolReferences(root, [file]), /Retired tool reference in tracked source/);
  write(file, 'run: bash apps/server/tools/setup-local-postgres.sh');
  assert.equal(verifyRetiredToolReferences(root, [file]), true);
});

test('checks all tracked executable references in the real repository', () => {
  const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
  assert.equal(verifyTrackedToolReferences(root), true);
});
