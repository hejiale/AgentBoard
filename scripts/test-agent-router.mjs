import { existsSync, readFileSync } from 'node:fs';
import { readFile } from 'node:fs/promises';
import { homedir } from 'node:os';
import { join } from 'node:path';

function resolveHome() {
  if (process.env.AGENTBOARD_HOME) return process.env.AGENTBOARD_HOME;
  const base = process.env.LOCALAPPDATA || process.env.APPDATA;
  if (base) {
    const launcher = join(base, 'AgentBoard', 'launcher.json');
    if (existsSync(launcher)) {
      try {
        const data = JSON.parse(readFileSync(launcher, 'utf8'));
        if (data.home) return data.home;
      } catch {
        // fall through to defaults
      }
    }
  }
  if (existsSync('D:\\')) return 'D:\\AgentBoardData';
  if (base) return join(base, 'AgentBoard');
  return join(homedir(), '.agentboard');
}

const home = resolveHome();
const routeFile =
  process.env.AGENTBOARD_AGENT_ROUTES || join(home, 'agent-routes.json');

const configs = JSON.parse(await readFile(routeFile, 'utf8'));
const routes = configs.map((config) => {
  const flags = String(config.flags || 'i').replace(/[gy]/g, '');
  return {
    agent: config.agent,
    match: new RegExp(config.match, flags),
    blockedBy: config.blockedBy
      ? new RegExp(config.blockedBy, flags)
      : undefined,
  };
});

const cases = [
  ['根据导入的UI图和需求文档画页面', 'bw-ui'],
  ['按这个设计稿还原页面', 'bw-ui'],
  ['按这个截图实现页面，用 mock 数据', 'bw-ui'],
  ['左侧菜单无法点击收起', 'bw-ui'],
  ['按钮点击没反应', 'bw-ui'],
  ['页面样式错乱', 'bw-ui'],
  ['弹窗遮挡了按钮', 'bw-ui'],
  ['首页白屏', 'bw-ui'],
  ['swagger 生成 api 文件', 'bw-api'],
  ['根据需求文档生成接口封装', 'bw-api'],
  ['接口文档', 'bw-api'],
  ['接口报错 500', 'api-doctor'],
  ['页面报错，截图如下', 'api-doctor'],
  ['OCR 截图', 'api-doctor'],
  ['curl https://example.com/api/users', 'api-doctor'],
  ['Request URL: /api/users', 'api-doctor'],
  ['Status Code: 500', 'api-doctor'],
  ['UI图实现页面，接口报错', 'api-doctor'],
  ['菜单接口报错', 'api-doctor'],
  ['整理一下需求文档', 'no-route'],
];

let failed = 0;

for (const [text, expected] of cases) {
  const hit = routes.find(
    (route) => route.match.test(text) && !route.blockedBy?.test(text),
  );
  const actual = hit?.agent || 'no-route';
  if (actual === expected) {
    console.log(`PASS  ${actual.padEnd(10)} ${text}`);
  } else {
    failed += 1;
    console.error(`FAIL  expected ${expected}, got ${actual}: ${text}`);
  }
}

if (failed > 0) {
  console.error(`\n${failed} route case(s) failed.`);
  process.exit(1);
}

console.log(`\nAll ${cases.length} route cases passed.`);