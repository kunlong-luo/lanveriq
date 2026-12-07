import ts from 'typescript-ast';
import { existsSync, readFileSync, realpathSync, readdirSync, statSync } from 'node:fs';
import { dirname, extname, isAbsolute, join, relative, resolve, sep } from 'node:path';

/**
 * Verify the transitive IMPORT GRAPH from normal Next.js routes and shared
 * components. A simple grep of src/app misses app -> helper -> staged auth.
 *
 * Uses the already locked, mature TypeScript compiler parser instead of a
 * hand-rolled JavaScript import regex. It does not execute application code,
 * fetch data, emit files, or mount any authentication/UI route.
 */
const SOURCE_EXTENSIONS = ['.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs'];
const ASSET_EXTENSIONS = new Set(['.css', '.scss', '.sass', '.less', '.svg',
  '.png', '.jpg', '.jpeg', '.webp', '.woff', '.woff2', '.ico']);

function within(path, parent) {
  return path === parent || path.startsWith(parent + sep);
}

// Only these four exact dev-suffix entry points are excluded as roots.
 // If a normal entry imports one, protectedModule still rejects the graph.
const ownerEntries = new Set([
  'src/app/layout.owner.tsx',
  'src/app/(auth)/login/page.owner.tsx',
  'src/app/(console)/devices/page.owner.tsx',
  'src/app/(console)/enrollment/page.owner.tsx',
]);
function protectedModule(rel) {
  const path = rel.replaceAll('\\', '/');
  return ownerEntries.has(path) || path === 'src/local-dev-page.tsx' ||
    path === 'src/local-dev-proof.ts' || path === 'src/proxy.owner.ts' ||
    path === 'src/lib/staged-console-auth.ts' ||
    path === 'src/lib/staged-console-read.ts' ||
    path === 'src/lib/staged-monitoring-feed.ts' ||
    path === 'src/staged-realtime-monitoring.tsx' ||
    path === 'src/lib/staged-enrollment.ts' ||
    path === 'src/staged-enrollment-panel.tsx' ||
    path === 'src/staged-console-workspace.tsx' ||
    path === 'src/staged-console-route-boundary.tsx' ||
    path === 'src/synthetic-only-auth-probe.tsx' ||
    path === 'src/synthetic-only-multi-admin-probe.tsx' ||
    path === 'src/synthetic-only-auth-probe.test.tsx' ||
    path.startsWith('src/lib/.generated-contract/') ||
    path.startsWith('src/.generated-contract/');
}

function localSpecifier(specifier) {
  return specifier.startsWith('.') || specifier.startsWith('@/') ||
    specifier.startsWith('src/');
}

function resolveLocalModule(root, source, specifier) {
  const src = resolve(root, 'src');
  const base = specifier.startsWith('@/')
    ? resolve(src, specifier.slice(2))
    : specifier.startsWith('src/')
      ? resolve(root, specifier)
      : resolve(dirname(source), specifier);

  if (!within(base, src)) {
    throw new Error('Next.js runtime import escaped the source tree');
  }
  const directExtension = extname(base).toLowerCase();
  if (ASSET_EXTENSIONS.has(directExtension)) return null;
  const candidates = directExtension
    ? [base]
    : [...SOURCE_EXTENSIONS.map(x => base + x),
       ...SOURCE_EXTENSIONS.map(x => join(base, 'index' + x))];

  for (const candidate of candidates) {
    if (!existsSync(candidate)) continue;
    const real = realpathSync(candidate);
    if (!within(real, src)) {
      throw new Error('Next.js runtime import escaped the source tree via symlink');
    }
    if (statSync(real).isFile()) return real;
  }
  throw new Error('Unresolved local Next.js runtime import: ' +
    relative(root, source).replaceAll('\\', '/'));
}

function importSpecifiers(source) {
  const document = ts.createSourceFile('runtime.tsx', source, ts.ScriptTarget.Latest,
    true, ts.ScriptKind.TSX);
  const found = [];
  function literal(node) {
    return node && (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node))
      ? node.text : null;
  }
  function visit(node) {
    if ((ts.isImportDeclaration(node) || ts.isExportDeclaration(node)) &&
        node.moduleSpecifier) {
      const value = literal(node.moduleSpecifier);
      if (value === null) throw new Error('Unsupported non-literal module specifier');
      found.push(value);
    } else if (ts.isImportEqualsDeclaration(node) &&
               ts.isExternalModuleReference(node.moduleReference)) {
      const value = literal(node.moduleReference.expression);
      if (value === null) throw new Error('Unsupported imported module reference');
      found.push(value);
    } else if (ts.isCallExpression(node) &&
               (node.expression.kind === ts.SyntaxKind.ImportKeyword ||
                (ts.isIdentifier(node.expression) &&
                 node.expression.text === 'require'))) {
      const value = node.arguments.length === 1 ? literal(node.arguments[0]) : null;
      if (value === null) {
        // Dynamic import/require can hide a protected runtime module. Refuse
        // non-literal module loading rather than trying to guess its target.
        throw new Error('Computed import/require is forbidden in Next.js runtime');
      }
      found.push(value);
    } else if (ts.isImportTypeNode(node)) {
      const argument = node.argument;
      if (ts.isLiteralTypeNode(argument)) {
        const value = literal(argument.literal);
        if (value !== null) found.push(value);
      }
    }
    ts.forEachChild(node, visit);
  }
  visit(document);
  return found;
}

function entries(folder) {
  const collected = [];
  function walk(dir) {
    if (!existsSync(dir)) return;
    for (const item of readdirSync(dir, { withFileTypes: true })) {
      const path = join(dir, item.name);
      if (item.isSymbolicLink()) {
        throw new Error('Symlink forbidden in checked Next.js runtime source');
      }
      if (item.isDirectory()) walk(path);
      else if (SOURCE_EXTENSIONS.includes(extname(item.name))) collected.push(path);
    }
  }
  walk(folder);
  return collected;
}

export function verifyRuntimeIsolation(root) {
  const project = realpathSync(resolve(root));
  const src = resolve(project, 'src');
  if (!existsSync(src)) throw new Error('Missing Next.js source tree');
  const roots = [join(src, 'app'), join(src, 'components')];
  for (const folder of roots) {
    if (!existsSync(folder) || !statSync(folder).isDirectory()) {
      throw new Error('Missing Next.js runtime entry folder');
    }
  }
  const seen = new Set();
  const visit = (file, stack) => {
    const rel = relative(project, file).replaceAll('\\', '/');
    if (protectedModule(rel)) {
      throw new Error('Protected staged Console module reachable from normal route: ' +
        [...stack, rel].join(' -> '));
    }
    if (seen.has(file)) return;
    seen.add(file);
    const source = readFileSync(file, 'utf8');
    for (const imported of importSpecifiers(source)) {
      if (!localSpecifier(imported)) continue;
      const resolved = resolveLocalModule(project, file, imported);
      if (resolved) visit(resolved, [...stack, rel]);
    }
  };
  const starts = roots.flatMap(entries).filter(file =>
    !ownerEntries.has(relative(project, file).replaceAll('\\', '/')));
  for (const start of starts) visit(realpathSync(start), []);
  return { checkedEntries: starts.length, checkedModules: seen.size };
}

/**
 * Check resolved TypeScript root coverage using the existing locked TS AST
 * parser. The actual project compiler still runs via pnpm typecheck/build.
 * Owner-only routes and tests must remain typechecked even though the
 * runtime import-graph gate keeps them out of ordinary preview routes.
 */
export function verifyTypeScriptCoverage(root) {
  const project = realpathSync(resolve(root));
  const configPath = join(project, 'tsconfig.json');
  const raw = ts.readConfigFile(configPath, ts.sys.readFile);
  if (raw.error) throw new Error('Cannot read canonical Next.js tsconfig');
  const parsed = ts.parseJsonConfigFileContent(raw.config, ts.sys, project, {}, configPath);
  if (parsed.errors.length) throw new Error('Invalid canonical Next.js tsconfig');
  const options = parsed.options;
  if (options.strict !== true || options.noEmit !== true ||
      options.isolatedModules !== true || options.noCheck === true ||
      options.allowJs === true || options.strictNullChecks === false ||
      options.noImplicitAny === false) {
    throw new Error('Canonical Next.js strict typecheck options weakened');
  }
  if (JSON.stringify(options.paths) !== JSON.stringify({ '@/*': ['./src/*'] })) {
    throw new Error('Canonical Next.js source alias changed');
  }
  const required = ['next-env.d.ts', 'next.config.ts', 'src/**/*.ts', 'src/**/*.tsx',
    '.next/types/**/*.ts', '.next/dev/types/**/*.ts'];
  if (!required.every(pattern => raw.config.include?.includes(pattern))) {
    throw new Error('Canonical Next.js typecheck include patterns missing');
  }
  const roots = new Set(parsed.fileNames.map(file => resolve(file)));
  const sourceFiles = ts.sys.readDirectory(join(project, 'src'), ['.ts', '.tsx']);
  if (!sourceFiles.length || !existsSync(join(project, 'next.config.ts'))) {
    throw new Error('Canonical Next.js typecheck source missing');
  }
  const requiredFiles = [...sourceFiles, join(project, 'next.config.ts')];
  const nextEnv = join(project, 'next-env.d.ts');
  if (existsSync(nextEnv)) requiredFiles.push(nextEnv);
  for (const folder of ['.next/types', '.next/dev/types']) {
    requiredFiles.push(...ts.sys.readDirectory(join(project, folder), ['.ts', '.tsx']));
  }
  const missing = requiredFiles.filter(file => !roots.has(resolve(file)));
  if (missing.length) {
    throw new Error('Next.js typecheck omits required roots: ' +
      missing.map(file => relative(project, file).replaceAll('\\', '/')).sort().join(', '));
  }
  for (const folder of ['.generated-contract', 'contract-check']) {
    if ([...roots].some(file => within(file, join(project, folder)))) {
      throw new Error('Generated contract roots must stay in the separate contract typecheck');
    }
  }
  return { checkedSources: sourceFiles.length, checkedRoots: roots.size };
}

