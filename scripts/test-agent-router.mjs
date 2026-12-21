import { existsSync, mkdtempSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const scriptDir = dirname(fileURLToPath(import.meta.url));
const root = resolve(scriptDir, '..');
const runtime = await import(
  pathToFileURL(join(root, 'integrations', 'opencode-shared', 'runtime.mjs')).href
);
const {
  agentboardPaths,
  compileRoutes,
  createRouteStore,
  evaluateRouteTable,
  matchRoute,
  resolveHome,
} = runtime;

let failed = 0;
let passed = 0;

function check(name, condition, detail = '') {
  if (condition) {
    passed += 1;
    console.log(`PASS  ${name}${detail ? `  ${detail}` : ''}`);
  } else {
    failed += 1;
    console.error(`FAIL  ${name}${detail ? `  ${detail}` : ''}`);
  }
}

function testHomeResolution() {
  const temp = mkdtempSync(join(tmpdir(), 'agentboard-home-test-'));
  try {
    const launcherBase = join(temp, 'localappdata');
    const launcherDir = join(launcherBase, 'AgentBoard');
    mkdirSync(launcherDir, { recursive: true });
    const customHome = join(temp, 'custom-home');
    writeFileSync(join(launcherDir, 'launcher.json'), JSON.stringify({ home: customHome }));

    const env = {
      LOCALAPPDATA: launcherBase,
      USERPROFILE: join(temp, 'profile'),
    };

    // launcher.json must win over D:\AgentBoardData (the original bug).
    const fromLauncher = resolveHome(env, {
      isDirectory: () => true,
      existsSync: (path) => existsSync(path),
    });
    check(
      'home: launcher.json beats D:\\AgentBoardData',
      fromLauncher.toLowerCase() === resolve(customHome).toLowerCase(),
      fromLauncher,
    );

    const explicit = resolveHome(
      { ...env, AGENTBOARD_HOME: join(temp, 'explicit-home') },
      { isDirectory: () => true, existsSync: (path) => existsSync(path) },
    );
    check(
      'home: AGENTBOARD_HOME wins over launcher.json',
      explicit.toLowerCase() === resolve(join(temp, 'explicit-home')).toLowerCase(),
      explicit,
    );

    const fromD = resolveHome(
      { USERPROFILE: join(temp, 'profile'), LOCALAPPDATA: join(temp, 'other-appdata') },
      { isDirectory: (path) => path === 'D:\\' || path === 'D:/', existsSync: () => false },
    );
    check(
      'home: D:\\AgentBoardData used when no env/launcher',
      fromD.toLowerCase() === resolve('D:\\AgentBoardData').toLowerCase(),
      fromD,
    );

    const fromLocal = resolveHome(
      { USERPROFILE: join(temp, 'profile'), LOCALAPPDATA: launcherBase },
      { isDirectory: () => false, existsSync: () => false },
    );
    const expectedLocal = resolve(join(launcherBase, 'AgentBoard'));
    check(
      'home: LOCALAPPDATA\\AgentBoard fallback',
      fromLocal.toLowerCase() === expectedLocal.toLowerCase(),
      fromLocal,
    );

    const fallback = resolveHome(
      { USERPROFILE: join(temp, 'profile') },
      { isDirectory: () => false, existsSync: () => false },
    );
    check(
      'home: .agentboard fallback',
      fallback.toLowerCase() === resolve(join(temp, 'profile', '.agentboard')).toLowerCase(),
      fallback,
    );
  } finally {
    rmSync(temp, { recursive: true, force: true });
  }
}

function testSyntheticRouteSemantics() {
  const routes = compileRoutes([
    {
      agent: 'api-doctor',
      label: 'api',
      match: '(?:\\b(?:4\\d\\d|5\\d\\d)\\b|接口报错)',
      flags: 'i',
    },
    {
      agent: 'bw-ui',
      label: 'ui',
      match: '(?:UI\\s*图|页面)',
      flags: 'i',
      blockedBy: '接口报错|\\b(?:4\\d\\d|5\\d\\d)\\b',
    },
  ]);

  // JavaScript RegExp treats CJK as non-word characters, so \b matches
  // between "报" and "500"; Python must agree via re.ASCII.
  check('route semantics: \\b matches CJK boundary', matchRoute(routes, '报500')?.agent === 'api-doctor');
  check(
    'route semantics: blockedBy prefers api-doctor',
    matchRoute(routes, 'UI 图实现页面，接口报错')?.agent === 'api-doctor',
  );
  check('route semantics: UI route still matches', matchRoute(routes, '按 UI 图实现页面')?.agent === 'bw-ui');
  check('route semantics: no-route stays empty', matchRoute(routes, '整理需求文档') === undefined);
}

function testProductionWiring() {
  const pluginFiles = [
    join(root, 'integrations', 'opencode-agent-router', 'index.ts'),
    join(root, 'integrations', 'opencode-api-doctor', 'index.ts'),
  ];
  for (const file of pluginFiles) {
    const source = readFileSync(file, 'utf8');
    const name = file.replace(`${root}\\`, '').replace(`${root}/`, '');
    check(`${name} imports shared runtime`, source.includes('"../opencode-shared/runtime.mjs"'));
    check(
      `${name} has no duplicated home/route helpers`,
      !source.includes('function resolveHome') &&
        !source.includes('function compileRoutes') &&
        !source.includes('function materializeImage'),
    );
  }
}

async function testRouteFixtures() {
  const paths = agentboardPaths();
  let configs;
  try {
    configs = JSON.parse(readFileSync(paths.routeFile, 'utf8'));
  } catch (error) {
    check('route file readable', false, `${paths.routeFile}: ${String(error)}`);
    return;
  }
  let rawFixtures;
  try {
    rawFixtures = JSON.parse(readFileSync(paths.routeFixturesFile, 'utf8'));
  } catch (error) {
    check('route fixtures readable', false, `${paths.routeFixturesFile}: ${String(error)}`);
    return;
  }
  const routes = compileRoutes(configs);
  const fixtures = (Array.isArray(rawFixtures) ? rawFixtures : rawFixtures.fixtures || [])
    .map((item) =>
      Array.isArray(item)
        ? { text: String(item[0] || ''), expected: String(item[1] || 'no-route') }
        : { text: String(item?.text || ''), expected: String(item?.expected || 'no-route') },
    )
    .filter((item) => item.text);
  if (fixtures.length === 0) {
    check('route fixtures non-empty', false, paths.routeFixturesFile);
    return;
  }
  for (const result of evaluateRouteTable(routes, fixtures)) {
    check(
      `${result.actual.padEnd(10)} ${result.text}`,
      result.passed,
      result.passed ? '' : `expected ${result.expected}, got ${result.actual}`,
    );
  }

  // Exercise the shared hot-reload store against a temp route table.
  const temp = mkdtempSync(join(tmpdir(), 'agentboard-route-store-'));
  try {
    const routeFile = join(temp, 'agent-routes.json');
    writeFileSync(
      routeFile,
      JSON.stringify([{ agent: 'first', match: 'alpha', flags: 'i' }]),
      'utf8',
    );
    const store = createRouteStore({ routeFile });
    check('route store: initial match', (await store.routeAgentForText('alpha')) === 'first');
    writeFileSync(
      routeFile,
      JSON.stringify([{ agent: 'second', match: 'alpha', flags: 'i' }]),
      'utf8',
    );
    check('route store: hot reload', (await store.routeAgentForText('alpha')) === 'second');
  } finally {
    rmSync(temp, { recursive: true, force: true });
  }
}

testHomeResolution();
testSyntheticRouteSemantics();
testProductionWiring();
await testRouteFixtures();

if (failed > 0) {
  console.error(`\n${failed} check(s) failed, ${passed} passed.`);
  process.exit(1);
}
console.log(`\nAll ${passed} route/runtime checks passed.`);
