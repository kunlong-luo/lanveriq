import assert from 'node:assert/strict';
import test from 'node:test';
import { mkdtempSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import ts from 'typescript-ast';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { verifyRuntimeIsolation, verifyTypeScriptCoverage } from './verify-runtime-isolation.mjs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

// Synthetic files are created in a disposable tree, never inside the real
// checked-in App Router; tests do not execute imported code or use network.
function fixture(t) {
  const root = mkdtempSync(join(tmpdir(), 'lanveriq-route-graph-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  for (const sub of ['src/app', 'src/components', 'src/lib',
                     'src/lib/.generated-contract']) {
    mkdirSync(join(root, sub), { recursive: true });
  }
  const write = (path, body) => {
    const absolute = join(root, path);
    mkdirSync(join(absolute, '..'), { recursive: true });
    writeFileSync(absolute, body, 'utf8');
  };
  write('src/app/page.tsx', `import { Preview } from '@/components/preview';
export default function Page(){return Preview()}`);
  write('src/components/preview.tsx', `export function Preview(){return null}`);
  write('src/lib/staged-console-auth.ts', `export const secret = 1`);
  write('src/lib/staged-console-read.ts', `export const read = 1`);
  write('src/staged-console-workspace.tsx', `export const Workspace = 1`);
  write('src/staged-console-route-boundary.tsx', `export const Boundary = 1`);
  return { root, write };
}

test('ordinary route can follow safe reexports, alias and relative modules', t => {
  const {root, write} = fixture(t);
  write('src/lib/format.ts', `export const harmless = 'staged-console-auth'; // comment only`);
  write('src/components/preview.tsx', `import { harmless } from '../lib/format';
export function Preview(){return harmless.length}`);
  const result = verifyRuntimeIsolation(root);
  assert.ok(result.checkedEntries >= 2);
  assert.ok(result.checkedModules >= 3);
});

test('detects direct import of staged authentication from app', t => {
  const {root, write} = fixture(t);
  write('src/app/page.tsx', `import { secret } from '../lib/staged-console-auth';
export default function Page(){return secret}`);
  assert.throws(() => verifyRuntimeIsolation(root),
    /Protected staged Console module reachable/);
});

test('detects transitive alias imports through an innocent library', t => {
  const {root, write} = fixture(t);
  write('src/lib/relay.ts', `import { read } from '@/lib/staged-console-read';
export const relay = read`);
  write('src/components/preview.tsx', `export { relay as Preview } from '../lib/relay'`);
  assert.throws(() => verifyRuntimeIsolation(root),
    /components\/preview\.tsx.*lib\/relay\.ts.*staged-console-read/);
});

test('detects namespace reexports to the staged product-shaped UI', t => {
  const {root, write} = fixture(t);
  write('src/lib/relay.ts', `export * from '../staged-console-workspace'`);
  write('src/app/page.tsx', `export { Workspace as default } from '../lib/relay'`);
  assert.throws(() => verifyRuntimeIsolation(root),
    /Protected staged Console module reachable/);
});

test('blocks transitive import of new session-checked multi-route boundary', t => {
  const {root, write} = fixture(t);
  write('src/components/preview.tsx', `export { Boundary as Preview } from '../staged-console-route-boundary'`);
  assert.throws(() => verifyRuntimeIsolation(root),
    /Protected staged Console module reachable/);
});

test('detects import type, import() type and literal dynamic import', t => {
  const samples = [
    `import type { secret } from '@/lib/staged-console-auth';`,
    `type Payload = import('@/lib/staged-console-read').read;`,
    `export const load = () => import('../lib/staged-console-read');`,
    `const active = require('../lib/staged-console-auth');`,
  ];
  for (const source of samples) {
    const { root, write } = fixture(t);
    write('src/app/page.tsx', source);
    assert.throws(() => verifyRuntimeIsolation(root),
      /Protected staged Console module reachable/);
  }
});

test('detects source-generated API contract imports via reexport chain', t => {
  const {root, write} = fixture(t);
  write('src/lib/.generated-contract/types.ts', `export type Device = string`);
  write('src/lib/relay.ts', `export type {Device} from './.generated-contract/types'`);
  write('src/components/preview.tsx', `import type {Device} from '../lib/relay';
export function Preview(){const value: Device = 'x'; return value}`);
  assert.throws(() => verifyRuntimeIsolation(root),
    /Protected staged Console module reachable/);
});

test('rejects computed dynamic import or require, not just known strings', t => {
  for (const code of [
    `const target = '../lib/staged-console-read'; import(target)`,
    `const target = '../lib/staged-console-auth'; require(target)`,
  ]) {
    const {root, write} = fixture(t);
    write('src/app/page.tsx', code);
    assert.throws(() => verifyRuntimeIsolation(root),
      /Computed import\/require is forbidden/);
  }
});

test('fails closed on unresolved local imports and path escapes', t => {
  for (const code of [
    `import './unknown'`,
    `import '../../other-code.ts'`,
  ]) {
    const {root, write} = fixture(t);
    write('src/app/page.tsx', code);
    assert.throws(() => verifyRuntimeIsolation(root),
      /Unresolved local|escaped the source tree/);
  }
});

test('CSS side-effect and installed external package imports remain permitted', t => {
  const {root, write} = fixture(t);
  write('src/app/page.tsx', `import 'next/link';
import './globals.css';
import { Preview } from '@/components/preview';
export default function Page(){ return Preview() }`);
  assert.doesNotThrow(() => verifyRuntimeIsolation(root));
});

test('no source code is executed: dangerous module body is never evaluated', t => {
  const {root, write} = fixture(t);
  write('src/lib/malicious.ts', `throw new Error('import body executed');`);
  write('src/components/preview.tsx', `import '../lib/malicious';
export function Preview(){return null}`);
  assert.doesNotThrow(() => verifyRuntimeIsolation(root));
});

test('development-only suffix is not a normal entry but cannot be imported by one', t => {
  const {root, write} = fixture(t);
  write('src/app/(auth)/login/page.owner.tsx', "export { Boundary as default } from '@/staged-console-route-boundary'");
  assert.doesNotThrow(() => verifyRuntimeIsolation(root));
  write('src/app/page.tsx', "export { default } from './(auth)/login/page.owner.tsx'");
  assert.throws(() => verifyRuntimeIsolation(root), /Protected staged Console module reachable/);
});

test('arbitrary other owner suffixes are not exempt from isolation', t => {
  const {root, write} = fixture(t);
  write('src/app/unknown/page.owner.tsx', "export { Boundary as default } from '@/staged-console-route-boundary'");
  assert.throws(() => verifyRuntimeIsolation(root), /Protected staged Console module reachable/);
});

test('normal routes cannot reach the staged enrollment write panel or transport', t => {
  for (const target of ['staged-enrollment-panel.tsx','lib/staged-enrollment.ts']) {
    const {root,write}=fixture(t);
    write('src/'+target,'export const staged=1');
    write('src/app/page.tsx', 'export {staged} from \'@/'+target+'\'');
    assert.throws(()=>verifyRuntimeIsolation(root),/Protected staged Console module reachable/);
  }
});

function typecheckFixture(t) {
  const {root, write} = fixture(t);
  const config = {
    compilerOptions: {
      strict: true, noEmit: true, isolatedModules: true,
      module: 'esnext', moduleResolution: 'bundler', jsx: 'react-jsx',
      paths: { '@/*': ['./src/*'] },
    },
    include: ['next-env.d.ts', 'next.config.ts', 'src/**/*.ts', 'src/**/*.tsx',
      '.next/types/**/*.ts', '.next/dev/types/**/*.ts'],
    exclude: ['node_modules'],
  };
  const save = () => write('tsconfig.json', JSON.stringify(config));
  write('next.config.ts', 'export default {}');
  write('next-env.d.ts', 'export {}');
  write('src/app/page.owner.tsx', 'export default function Owner(){return null}');
  write('src/isolated.test.ts', 'export {}');
  write('.next/types/routes.d.ts', 'export {}');
  write('.next/dev/types/routes.d.ts', 'export {}');
  write('.generated-contract/client.ts', 'export {}');
  save();
  return {root, config, save};
}

test('typecheck covers owner routes, tests, Next config and generated declarations', t => {
  const {root} = typecheckFixture(t);
  const result = verifyTypeScriptCoverage(root);
  assert.ok(result.checkedSources >= 4);
  assert.ok(result.checkedRoots >= result.checkedSources + 4);
});

test('typecheck rejects excluded owner routes, tests and generated declarations', t => {
  for (const excluded of ['src/**/*.owner.tsx', 'src/**/*.test.ts',
      'next.config.ts', '.next/dev/types/**']) {
    const {root, config, save} = typecheckFixture(t);
    config.exclude.push(excluded);
    save();
    assert.throws(() => verifyTypeScriptCoverage(root), /omits required roots/);
  }
});

test('typecheck rejects weakened options, aliases and mixed contract roots', t => {
  for (const [key, value] of [['strict', false], ['noEmit', false],
      ['noCheck', true], ['strictNullChecks', false], ['noImplicitAny', false]]) {
    const {root, config, save} = typecheckFixture(t);
    config.compilerOptions[key] = value;
    save();
    assert.throws(() => verifyTypeScriptCoverage(root), /strict typecheck options weakened/);
  }
  const {root, config, save} = typecheckFixture(t);
  config.compilerOptions.paths = {'@/*': ['./other/*']};
  save();
  assert.throws(() => verifyTypeScriptCoverage(root), /source alias changed/);
  config.compilerOptions.paths = {'@/*': ['./src/*']};
  config.include.push('.generated-contract/**/*.ts');
  save();
  assert.throws(() => verifyTypeScriptCoverage(root), /separate contract typecheck/);
});

test('real canonical Next.js typecheck covers source roots', () => {
  const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
  const result = verifyTypeScriptCoverage(root);
  assert.ok(result.checkedSources > 0);
});

test('generated contract inherits shared compiler policy without mixing source roots', t => {
  const {root, write} = fixture(t);
  write('.generated-contract/client.ts', 'export {}');
  const project = resolve(dirname(fileURLToPath(import.meta.url)), '..');
  for (const name of ['tsconfig.json', 'tsconfig.contract.json', 'contract-check/tsconfig.generated.json']) {
    write(name, readFileSync(join(project, name), 'utf8'));
  }
  const configPath = join(root, 'contract-check/tsconfig.generated.json');
  const raw = ts.readConfigFile(configPath, ts.sys.readFile);
  assert.equal(raw.error, undefined);
  assert.equal(raw.config.extends, '../tsconfig.json');
  const parsed = ts.parseJsonConfigFileContent(raw.config, ts.sys, dirname(configPath), {}, configPath);
  assert.deepEqual(parsed.errors, []);
  assert.deepEqual(parsed.fileNames.map(file => resolve(file)), [join(root, '.generated-contract/client.ts')]);
  const options = parsed.options;
  assert.equal(options.strict, true);
  assert.equal(options.noEmit, true);
  assert.equal(options.isolatedModules, true);
  assert.equal(options.target, ts.ScriptTarget.ES2023);
  assert.equal(options.moduleResolution, ts.ModuleResolutionKind.Bundler);
  assert.equal(options.skipLibCheck, false);
  assert.equal(options.incremental, false);
  assert.deepEqual(options.types, ['react']);
  assert.deepEqual(options.paths, {});
  assert.deepEqual(options.plugins, []);
  assert.deepEqual(options.lib, ['lib.es2023.d.ts', 'lib.dom.d.ts', 'lib.dom.iterable.d.ts']);
  assert.ok(!Object.hasOwn(raw.config.compilerOptions, 'strict'));
  assert.ok(!Object.hasOwn(raw.config.compilerOptions, 'target'));
});
