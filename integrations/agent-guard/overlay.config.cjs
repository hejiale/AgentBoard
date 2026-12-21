// 全局护栏 overlay：AgentBoard 执行 lint 检查时通过 --config 加载，
// 在项目自身 ESLint 配置上叠加全局 agent-guard 规则。
// 环境变量：
//   AGENTBOARD_BASE_ESLINT_CONFIG  项目内 eslint.config.* 的绝对路径
//   AGENTBOARD_GUARD_SOURCE        全局 agent-guard.cjs 的绝对路径（默认同目录）
const path = require('node:path');

const basePath = process.env.AGENTBOARD_BASE_ESLINT_CONFIG;
const guardPath =
  process.env.AGENTBOARD_GUARD_SOURCE || path.join(__dirname, 'agent-guard.cjs');

if (!basePath) {
  throw new Error('AGENTBOARD_BASE_ESLINT_CONFIG is required');
}

const guard = require(guardPath);
const loaded = require(basePath);
const base = Array.isArray(loaded)
  ? loaded
  : loaded && Array.isArray(loaded.default)
    ? loaded.default
    : loaded;

module.exports = guard.withAgentGuard(base);
