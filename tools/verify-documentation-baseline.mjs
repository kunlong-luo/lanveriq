import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { dirname, join, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

/**
 * NXT-25: lightweight source-only check of CURRENT documentation contracts.
 * Historical Vite/NXT-01 to NXT-23 evidence may still mention the old paths;
 * only authoritative active sections below are guarded.
 * No external network, credentials, browser or device accesses.
 */
export const documentationRequirements = [
  {
    path: 'AGENTS.md',
    required: ['# Lanveriq — AI agent rules (CURRENT)', 'v0.1 NOT RELEASE READY',
      'docs/governance/engineering-playbook.md', 'default-OFF'],
    forbidden: [/D0-approved V0\.1 architecture \(not yet compiled, deployed or tested\)/i],
  },
  {
    path: 'CONTRIBUTING.md',
    required: ['# Contributing', 'v0.1 NOT RELEASE READY',
      'docs/governance/engineering-playbook.md', 'real synthetic CI'],
    forbidden: [/has not yet shipped functioning code/i,
      /only Rust\/Java\/React unit tests/],
  },
  {
    path: 'SECURITY.md',
    required: ['# Lanveriq security policy', 'v0.1 NOT RELEASE READY',
      'docs/security/fido-trust-boundaries.md'],
    forbidden: [/^Unit-only CI does not replace/m],
  },
  {
    path: 'docs/governance/engineering-playbook.md',
    required: ['ACTIVE', 'Pop!_OS 24.04', 'CURRENT_STATUS',
      'NOT RELEASE READY'],
    forbidden: [],
  },
  {
    path: 'docs/governance/archive/README.md',
    required: ['HISTORICAL INDEX', '80a743739b32333881b926c0f63e953299ad1ba7',
      'AGENTS-pre-consolidation-2026-11-22.md',
      'documentation-index-snapshot-2026-11-21.md',
      'v0.1 NOT RELEASE READY'],
    forbidden: [],
  },
  {
    path: 'docs/governance/document-lifecycle.md',
    required: ['ACTIVE', 'LIVE-GAP', 'HISTORICAL', 'docs-governance workflow'],
    forbidden: [],
  },
  {
    path: 'docs/planning/release-gap-register.md',
    required: ['LIVE-GAP', 'v0.1 NOT RELEASE READY',
      'G-01', 'G-02', 'G-03', 'G-04', 'G-05', 'G-06', 'G-07', 'G-08', 'OPEN'],
    forbidden: [],
  },
  {
    path: 'docs/planning/definition-of-done.md',
    required: ['Definition of Done', 'v0.1 NOT RELEASE READY',
      'CURRENT_STATUS', 'release-gap register'],
    forbidden: [],
  },
  {
    path: 'docs/security/fido-trust-boundaries.md',
    required: ['FIDO MDS', 'C16', 'NOT RELEASE READY', 'UntrustedSourceEvidence'],
    forbidden: [],
  },
  {
    path: 'docs/architecture/adrs/README.md',
    required: ['ADR', '0008', '0009', 'Supersedes', 'NOT RELEASE READY'],
    forbidden: [],
  },
  {
    path: 'docs/governance/documentation-audit-2026-11-22.md',
    required: ['整改', 'AGENTS', 'CONTRIBUTING',
      'NOT RELEASE READY', 'docs-governance workflow'],
    forbidden: [],
  },
  {
    path: 'docs/development/standards.md',
    required: ['apps/web/', 'Next.js 16.4.5', 'NXT-24', '旧 Vite'],
    forbidden: [/^- `apps\/web\/`：历史 React\/Vite 候选/m],
  },
  {
    path: 'docs/development/technology.md',
    required: ['| Web 控制台 |', '`apps/web` 是唯一 Next.js 主前端', 'NXT-24'],
    forbidden: [/\| Web 控制台 \|[^\n]*`apps\/web` Vite/],
  },
  {
    path: 'docs/development/frontend-design-system.md',
    required: ['2026-11-21 唯一现行 UI 规范', 'console-polish.css', '#F5F7FA', '#172235', '#4D5FC9', 'Base UI React 1.9.0'],
    forbidden: [/^\| v0\.1 \| React\/Vite/m],
  },
  {
    path: 'docs/development/nextjs-single-ui-consolidation-2026-11-21.md',
    required: ['NXT-23 / NXT-24', 'NXT-24', 'web-unit.yml', 'verify-single-ui.mjs'],
    forbidden: [/^1\. Reintroduction of `apps\/web` as a second executable frontend\./m],
  },
  {
    path: 'docs/architecture/adrs/0008-nextjs-app-router-console.md',
    required: ['Current interpretation (NXT-24', 'apps/web', 'NXT-23'],
    forbidden: [],
  },
  {
    path: 'docs/testing/nextjs-nxt02-manual.md',
    required: ['Current NXT-24 browser status', '44876019297'],
    forbidden: [/\| Regression \| Original apps\/web preview \| Old Vite routes still build/],
  },
  {
    path: 'docs/operations/release.md',
    required: ['2026-11-21 现行发布边界', 'apps/web', 'CURRENT_STATUS.md'],
    forbidden: [],
  },
  {
    path: 'docs/README.md',
    required: ['2026-11-21 current Web baseline', 'nextjs-path-rename-nxt24-2026-11-21.md',
      'CURRENT_STATUS.md', 'v0.1 NOT RELEASE READY'],
    forbidden: [],
  },
  {
    path: 'docs/CURRENT_STATUS.md',
    required: ['v0.1 NOT RELEASE READY', 'D4-C10', 'NXT-28', 'Pop!_OS 24.04',
      '2368163e588e6e94f74a748bdc6e162b9c4c6b9a', '生产联网', 'main'],
    forbidden: [/^\*\*发布状态：v0\.1 RELEASE READY/m],
  },
];

export function verifyDocumentationBaseline(root) {
  for (const { path, required, forbidden } of documentationRequirements) {
    let contents;
    try { contents = readFileSync(join(root, path), 'utf8'); }
    catch { throw new Error('Current documentation missing: ' + path); }
    for (const item of required) {
      if (!contents.includes(item)) {
        throw new Error('Current documentation drift: ' + path + ' missing ' + item);
      }
    }
    for (const pattern of forbidden) {
      if (pattern.test(contents)) {
        throw new Error('Obsolete active guidance reintroduced: ' + path);
      }
    }
  }
  return true;
}

/**
 * Documentation relocation guard. Verify relative Markdown links in the two
 * canonical entry points, both root READMEs and the immutable old-index
 * snapshot. No browsing, HTTP or content rewriting; external URLs are skipped.
 * New paths MUST remain within the repository and exist as real files.
 */
export const documentationLinkEntries = [
  'docs/README.md', 'docs/CURRENT_STATUS.md',
  'README.md', 'README.zh.md',
  'docs/governance/repository-layout-audit-2026-11-24.md',
  'docs/governance/archive/README.md',
  'docs/planning/project-scorecard.md',
  'apps/web/README.md',
  'apps/server/README.md',
  'apps/agent/README.md',
  'apps/desktop/README.md',
  'AGENTS.md',
  'CONTRIBUTING.md',
  'SECURITY.md',
  'docs/governance/engineering-playbook.md',
  'docs/governance/document-lifecycle.md',
  'docs/governance/documentation-audit-2026-11-22.md',
  'docs/planning/release-gap-register.md',
  'docs/planning/definition-of-done.md',
  'docs/security/fido-trust-boundaries.md',
  'docs/architecture/adrs/README.md',
];

export const requiredRepositoryPaths = [
  'apps/web/package.json',
  'apps/server/build.gradle',
  'apps/server/tools/verify-generated-openapi.py',
  'apps/web/tools/verify-route-contract.mjs',
  'tools/verify-documentation-baseline.mjs',
  'apps/agent/Cargo.toml',
  'apps/desktop/Cargo.toml',
  'apps/desktop/Cargo.lock.sha256',
  'deploy/caddy/Caddyfile.reference',
  'deploy/network/verify_dual_access.py',
  'deploy/rustdesk/client-release-lock.json',
  'deploy/rustdesk-synthetic/verify_rd2_release_boundary.py',
  '.github/workflows/docs-governance.yml',
  'docs/governance/repository-layout-audit-2026-11-24.md',
  'docs/governance/archive/README.md',
  'docs/planning/project-scorecard.md',
];

export const retiredRepositoryPaths = [
  'apps/desktop/src-tauri',
  'apps/desktop/gpui-candidate',
  'apps/desktop/package.json',
  'apps/desktop/pnpm-lock.yaml',
  'apps/desktop/vite.config.ts',
  'apps/web-next',
  'apps/web-old',
  'apps/web-legacy',
  'apps/web-vite',
  'apps/server/pom.xml',
  'apps/server/mvnw',
  'pom.xml',
  'mvnw',
  'apps/server/contract-client-check',
  'apps/web/scripts',
  'apps/server/scripts',
  'apps/server/config/acceptance/upstream-mtls.yml',
  'apps/server/config/application-local.example.yml',
  'docs/development/backend-gradle-reference.md',
  'docs/development/pagevela-reference.md',
  'docs/governance/documentation-index-snapshot-2026-11-21.md',
  'docs/governance/archive/AGENTS-pre-consolidation-2026-11-22.md',
  'docs/planning/v0.1-implementation-sequence.md',
  'docs/planning/backlog.md',
  'docs/planning/roadmap.md',
  'docs/planning/v0.1-batched-delivery-plan-2026-11-08.md',
];

const conciseEntrypoints = [
  'README.md', 'README.zh.md', 'docs/README.md',
  'apps/web/README.md', 'apps/server/README.md',
  'apps/agent/README.md', 'apps/desktop/README.md',
];

// Governance invariant: a LIVE document is not a rolling, 10 KB CI transcript.
// Complete historical evidence belongs in immutable dated reports or Git history.
// Do not impose these limits on dated/security reports with unique failure data.
export const conciseLivePages = [
  { path: 'docs/CURRENT_STATUS.md', maxLines: 65, maxBytes: 8000,
    forbidden: /^## L2B-\d+:/m },
  { path: 'docs/planning/release-gap-register.md', maxLines: 55, maxBytes: 7500,
    forbidden: /^\*\*20\d\d-\d\d-\d\d G-05/m },
  { path: 'docs/planning/project-scorecard.md', maxLines: 55, maxBytes: 5500,
    forbidden: /^\*\*20\d\d-\d\d-\d\d L2B-/m },
];

// Exact tracked-path inventory; no network or filesystem traversal into private,
// ignored, build or dependency directories. The baseline is historical, not a
// claim of approval for every old path. New entries need a recorded decision.
export const repositoryPathRegistry = 'docs/governance/repository-paths.json';
const isDocument = path => path.startsWith('docs/') || /\.(md|mdx|rst|adoc)$/i.test(path);
const safePath = path => typeof path === 'string' && path.length > 0 &&
  !/[\\*?{}\x00-\x1f]/.test(path) &&
  path.split('/').every(part => part !== '' && part !== '.' && part !== '..' &&
    (!/[\[\]]/.test(part) || (path.startsWith('apps/web/src/app/') &&
      /^(?:\[(?:\.\.\.)?[A-Za-z_][A-Za-z0-9_-]*\]|\[\[\.\.\.[A-Za-z_][A-Za-z0-9_-]*\]\])$/.test(part))));
const inventoryKinds = { directory: 'directories', 'root-file': 'rootFiles', document: 'documents' };

export function verifyTrackedPathPolicy(paths, registry) {
  if (!Array.isArray(paths) || !registry || registry.schemaVersion !== 1 ||
      !/^[0-9a-f]{40}$/.test(registry.baselineSha ?? '') ||
      !registry.existing || !Array.isArray(registry.additions)) {
    throw new Error('Invalid repository path registry');
  }
  const files = new Set();
  const directories = new Set();
  for (const path of paths) {
    if (!safePath(path) || files.has(path)) throw new Error('Invalid or duplicate tracked path: ' + path);
    files.add(path);
    const parts = path.split('/');
    for (let i = 1; i < parts.length; i++) directories.add(parts.slice(0, i).join('/'));
  }
  const actual = {
    directories,
    rootFiles: new Set(paths.filter(path => !path.includes('/'))),
    documents: new Set(paths.filter(path => path.includes('/') && isDocument(path))),
  };
  const declared = { directories: new Set(), rootFiles: new Set(), documents: new Set() };
  function register(kind, path) {
    const group = inventoryKinds[kind];
    if (!group || !safePath(path) || declared[group].has(path)) {
      throw new Error('Invalid or duplicate registered path: ' + path);
    }
    if (!actual[group].has(path)) throw new Error('Stale registered ' + kind + ': ' + path);
    declared[group].add(path);
  }
  for (const [kind, group] of Object.entries(inventoryKinds)) {
    if (!Array.isArray(registry.existing[group])) throw new Error('Invalid baseline path list: ' + group);
    for (const path of registry.existing[group]) register(kind, path);
  }
  for (const entry of registry.additions) {
    if (!entry || typeof entry.purpose !== 'string' || entry.purpose.trim().length < 12 ||
        typeof entry.decision !== 'string' || entry.decision.trim().length < 12 ||
        !safePath(entry.authority) || entry.authority === entry.path ||
        !files.has(entry.authority) || !/\.md$/i.test(entry.authority)) {
      throw new Error('New path requires purpose, existing authority and decision: ' + entry?.path);
    }
    if (!safePath(entry.path)) throw new Error('Invalid or duplicate registered path: ' + entry.path);
    if (entry.kind === 'document' && /\.md$/i.test(entry.path) &&
        !/^(?:README\.md|[a-z0-9]+(?:-[a-z0-9]+)*\.md)$/.test(entry.path.split('/').at(-1))) {
      throw new Error('New Markdown document must use kebab-case or README.md: ' + entry.path);
    }
    if (entry.kind === 'document' && !entry.path.startsWith('docs/') &&
        !entry.path.endsWith('/README.md')) {
      throw new Error('Project documents belong under docs/ or a component README: ' + entry.path);
    }
    register(entry.kind, entry.path);
  }
  for (const [kind, group] of Object.entries(inventoryKinds)) {
    for (const path of actual[group]) {
      if (!declared[group].has(path)) throw new Error('Unregistered ' + kind + ': ' + path);
    }
  }
  return true;
}

export function verifyTrackedRepositoryPaths(root) {
  const raw = execFileSync('git', ['ls-files', '-z', '--cached'], {
    cwd: root, encoding: 'utf8', maxBuffer: 8 * 1024 * 1024,
  });
  const paths = raw.split('\0').filter(Boolean);
  const registry = JSON.parse(readFileSync(join(root, repositoryPathRegistry), 'utf8'));
  return verifyTrackedPathPolicy(paths, registry);
}

export function verifyRepositoryLayout(root) {
  for (const path of requiredRepositoryPaths) {
    if (!existsSync(join(root, path))) {
      throw new Error('Required canonical repository path missing: ' + path);
    }
  }
  for (const path of retiredRepositoryPaths) {
    if (existsSync(join(root, path))) {
      throw new Error('Retired duplicate/obsolete repository path reintroduced: ' + path);
    }
  }
  for (const path of conciseEntrypoints) {
    const contents = readFileSync(join(root, path), 'utf8');
    if (contents.split('\n').length > 140) {
      throw new Error('README grew into outdated chronology: ' + path);
    }
    if (!contents.includes('v0.1 NOT RELEASE READY')) {
      throw new Error('README omits default-deny release truth: ' + path);
    }
  }
  for (const { path, maxLines, maxBytes, forbidden } of conciseLivePages) {
    const text = readFileSync(join(root, path), 'utf8');
    if (text.split('\n').length > maxLines || Buffer.byteLength(text, 'utf8') > maxBytes) {
      throw new Error('LIVE documentation expanded into a duplicate CI log: ' + path);
    }
    if (forbidden.test(text)) {
      throw new Error('Historical milestone transcript reintroduced into LIVE document: ' + path);
    }
    if (!text.includes('v0.1 NOT RELEASE READY')) {
      throw new Error('LIVE document lost default-OFF release boundary: ' + path);
    }
  }
  for (const path of ['README.md', 'README.zh.md']) {
    const contents = readFileSync(join(root, path), 'utf8');
    for (const key of ['apps/web/', 'apps/server/', 'apps/agent/',
                       'apps/desktop/', 'deploy/caddy/', 'deploy/network/',
                       'deploy/rustdesk/', 'deploy/rustdesk-synthetic/',
                       'docs/', '.github/workflows/']) {
      if (!contents.includes(key)) {
        throw new Error('Root README missing directory purpose: ' + key);
      }
    }
  }
  return true;
}

export function verifyLocalDocumentationLinks(root, entries = documentationLinkEntries) {
  const rootPath = resolve(root);
  const failures = new Set();
  for (const path of entries) {
    const file = resolve(rootPath, path);
    if (!existsSync(file)) {
      failures.add('Documentation link source missing: ' + path);
      continue;
    }
    const contents = readFileSync(file, 'utf8');
    for (const match of contents.matchAll(/\]\(([^)]+)\)/g)) {
      const raw = match[1].trim();
      const reference = raw.split('#', 1)[0];
      if (!reference || /^(?:[a-z][a-z\d+.-]*:|\/)/i.test(reference)) continue;
      const target = resolve(dirname(file), reference);
      if ((!target.startsWith(rootPath + sep) && target !== rootPath)
          || !existsSync(target)) {
        failures.add('Broken local documentation link: ' + path + ' -> ' + raw);
      }
    }
  }
  if (failures.size) throw new Error([...failures].sort().join('\n'));
  return true;
}

/**
 * Scan ALL documentation Markdown files for links back to the retired,
 * duplicated long-form index/AGENTS snapshots. Current guidance links to the
 * immutable Git SHA or the lightweight archive README instead. The source
 * guard itself has no network, file deletion or external dependencies.
 */
/** Scan every tracked Markdown page under docs/, including dated reports.
 * This is a local-path integrity check, not a claim about historical accuracy,
 * heading fragments, external URLs or production approval.
 */
export function verifyAllDocumentationLinks(root) {
  const rootPath = resolve(root);
  const paths = [];
  const walk = dir => {
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      const next = join(dir, entry.name);
      if (entry.isDirectory()) walk(next);
      else if (entry.isFile() && entry.name.endsWith('.md')) {
        paths.push(next.slice(rootPath.length + 1));
      }
    }
  };
  walk(join(rootPath, 'docs'));
  return verifyLocalDocumentationLinks(rootPath, paths);
}

export function verifyNoRetiredSnapshotLinks(root) {
  const repoRoot = resolve(root);
  const docsRoot = join(repoRoot, 'docs');
  const retired = new Set([
    resolve(repoRoot, 'apps/server/config/application-local.example.yml'),
    resolve(repoRoot, 'docs/development/backend-gradle-reference.md'),
    resolve(repoRoot, 'docs/governance/documentation-index-snapshot-2026-11-21.md'),
    resolve(repoRoot, 'docs/governance/archive/AGENTS-pre-consolidation-2026-11-22.md'),
    resolve(repoRoot, 'docs/planning/v0.1-implementation-sequence.md'),
    resolve(repoRoot, 'docs/planning/backlog.md'),
    resolve(repoRoot, 'docs/planning/roadmap.md'),
    resolve(repoRoot, 'docs/planning/v0.1-batched-delivery-plan-2026-11-08.md'),
  ]);
  const files = [
    join(repoRoot, 'README.md'), join(repoRoot, 'README.zh.md'),
    join(repoRoot, 'AGENTS.md'), join(repoRoot, 'CHANGELOG.md'),
  ];
  const walk = dir => {
    for (const item of readdirSync(dir, { withFileTypes: true })) {
      const next = join(dir, item.name);
      if (item.isDirectory()) walk(next);
      else if (item.isFile() && item.name.endsWith('.md')) files.push(next);
    }
  };
  walk(docsRoot);
  for (const file of files) {
    const source = readFileSync(file, 'utf8');
    for (const match of source.matchAll(/\]\(([^)]+)\)/g)) {
      const raw = match[1].trim().split('#', 1)[0];
      if (!raw || /^(?:[a-z][a-z\d+.-]*:|\/)/i.test(raw)) continue;
      if (retired.has(resolve(dirname(file), raw))) {
        throw new Error('Retired historical snapshot linked as a live file: ' +
                        file + ' -> ' + raw);
      }
    }
  }
  return true;
}

// Scan tracked executable/configuration source, not archived prose. Keep exact
// old path aliases for cross-app relative imports as well as repository paths.
// Only file names are reported, never matching source contents.
export const retiredToolReferences = [
  /(?:apps\/)?server\/tools\/setup-local-enrollment-postgres\.sh/,
  /(?:apps\/)?server\/tools\/verify-(?:agent-upstream-tls|synthetic-console-session)\.sh/,
  /(?:apps\/)?server\/tools\/verify-pg18-cross-runner-recovery\.sh/,
  /(?:apps\/)?server\/tools\/(?:verify-synthetic-(?:rust-chain|console)-browser|test_verify_synthetic_static_boundary)\.py/,
  /(?:apps\/)?server\/tools\/(?:pg_backup_evidence|test_pg_backup_evidence)\.py/,
  /(?:apps\/)?web\/tools\/(?:local-owner-(?:heartbeat|renewal)|test_local_owner_(?:heartbeat|renewal))\.py/,
];

export function verifyRetiredToolReferences(root, paths) {
  const failures = new Set();
  for (const path of paths) {
    if (path === 'tools/verify-documentation-baseline.mjs' ||
        path === 'tools/test_verify_documentation_baseline.mjs') continue;
    if (!/\.(?:py|sh|bash|ya?ml|mjs|cjs|js|ts|tsx|java|gradle|kts|json|toml|rs|ps1)$/.test(path)) continue;
    const source = readFileSync(join(root, path), 'utf8');
    if (retiredToolReferences.some(pattern => pattern.test(source))) {
      failures.add('Retired tool reference in tracked source: ' + path);
    }
  }
  if (failures.size) throw new Error([...failures].sort().join('\n'));
  return true;
}

export function verifyTrackedToolReferences(root) {
  const raw = execFileSync('git', ['ls-files', '-z', '--cached'], {
    cwd: root, encoding: 'utf8', maxBuffer: 16 * 1024 * 1024,
  });
  return verifyRetiredToolReferences(root, raw.split('\0').filter(Boolean));
}

const here = fileURLToPath(import.meta.url);
if (process.argv[1] && resolve(process.argv[1]) === here) {
  const root = resolve(dirname(here), '..');
  verifyDocumentationBaseline(root);
  verifyLocalDocumentationLinks(root);
  verifyAllDocumentationLinks(root);
  verifyRepositoryLayout(root);
  verifyTrackedRepositoryPaths(root);
  verifyTrackedToolReferences(root);
  verifyNoRetiredSnapshotLinks(root);
  console.log('PASS: canonical documents, ALL docs local links, release boundaries and directory inventory verified');
}
