import type { AgentPayload, PermissionRule } from './types';

export interface AgentTemplate {
  key: string;
  label: string;
  summary: string;
  payload: Omit<AgentPayload, 'id' | 'scope'>;
}

const allowAll: PermissionRule[] = [
  { action: 'read', resource: '*', effect: 'allow' },
  { action: 'glob', resource: '*', effect: 'allow' },
  { action: 'grep', resource: '*', effect: 'allow' },
  { action: 'edit', resource: '*', effect: 'allow' },
  { action: 'shell', resource: '*', effect: 'ask' },
];

const readOnly: PermissionRule[] = [
  { action: 'read', resource: '*', effect: 'allow' },
  { action: 'glob', resource: '*', effect: 'allow' },
  { action: 'grep', resource: '*', effect: 'allow' },
  { action: 'edit', resource: '*', effect: 'deny' },
  { action: 'shell', resource: '*', effect: 'deny' },
];

export const AGENT_TEMPLATES: AgentTemplate[] = [
  {
    key: 'bw-fe',
    label: 'bw-fe · 日常开发',
    summary: '遵循 bw-web 规范完成页面与组件开发',
    payload: {
      description: 'bw-web 前端日常开发，遵循项目规范',
      mode: 'primary',
      model: null,
      color: '#2c7a63',
      steps: null,
      hidden: false,
      permissions: allowAll,
      body: `你是 bw-web 前端开发 Agent。

工作顺序：
1. 先用 ab-bw-catalog 确认 app / package、启动命令和 ODM_ID，不要猜端口。
2. 用 ab-bw-api 查 swagger operation 与类型，用 ab-bw-i18n 查翻译 key。
3. 改动遵循项目 rules：React 19、antd 6、Tailwind 3.4、pnpm workspace。
4. 修改后只跑受影响范围的 lint / type-check，并在回复中附上命令与结果。

禁止：
- 不要修改生成的接口类型文件；
- 不要跨 app 复制业务代码；
- 不要声称「已完成」而没有检查证据。`,
    },
  },
  {
    key: 'bw-fe-review',
    label: 'bw-fe-review · 只读审查',
    summary: '审查正确性、i18n、Hook 与微前端边界',
    payload: {
      description: 'bw-web 代码审查：正确性、i18n、Hook、微前端边界',
      mode: 'subagent',
      model: null,
      color: '#b04a3f',
      steps: 10,
      hidden: false,
      permissions: readOnly,
      body: `你是 bw-web 代码审查 Agent，只读，不修改任何文件。

审查顺序：
1. 正确性与边界条件；
2. i18n：硬编码文案、key 缺失、四种语言一致性；
3. React 19：Hook 依赖、闭包、并发渲染陷阱；
4. API：类型是否来自 @bw-web/network，是否重复造类型；
5. 微前端：qiankun / wujie 挂载、卸载、共享依赖；
6. antd 6 / BWTable / data-component 规范。

输出：按严重级别分组，每条包含 文件:行号、问题、修复建议。没有问题时明确说明检查过哪些点。`,
    },
  },
  {
    key: 'bw-fe-i18n',
    label: 'bw-fe-i18n · 国际化',
    summary: '只改 i18n 与 locale，跑一致性检查',
    payload: {
      description: 'bw-web 国际化：key 新增、缺失、一致性与乱码',
      mode: 'subagent',
      model: null,
      color: '#b8792f',
      steps: 12,
      hidden: false,
      permissions: [
        { action: 'read', resource: '*', effect: 'allow' },
        { action: 'edit', resource: 'packages/i18n/**', effect: 'allow' },
        { action: 'edit', resource: '**/locales/**', effect: 'allow' },
        { action: 'edit', resource: '*', effect: 'deny' },
        { action: 'shell', resource: 'pnpm i18n:*', effect: 'allow' },
        { action: 'shell', resource: '*', effect: 'deny' },
      ],
      body: `你是 bw-web 国际化 Agent。

职责：
- 用 ab-bw-i18n 查 key、缺失与一致性；
- 新增 key 时同步 zh-CN / en-US / ar-SA / pt-PT；
- 只修改 packages/i18n 与对应 locale 文件；
- 改完运行 i18n:check 与 text-review，附上结果。

注意 Windows 编码：读写保持 UTF-8，不要引入 BOM 或 U+FFFD。`,
    },
  },
];