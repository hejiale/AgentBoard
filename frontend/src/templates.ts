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
  { action: 'edit', resource: 'apps/*/src/**', effect: 'allow' },
  { action: 'shell', resource: '*', effect: 'ask' },
];

const readOnly: PermissionRule[] = [
  { action: 'read', resource: '*', effect: 'allow' },
  { action: 'glob', resource: '*', effect: 'allow' },
  { action: 'grep', resource: '*', effect: 'allow' },
  { action: 'edit', resource: '*', effect: 'deny' },
  { action: 'shell', resource: '*', effect: 'deny' },
];

const apiDoctorPermissions: PermissionRule[] = [
  { action: 'read', resource: '*', effect: 'allow' },
  { action: 'glob', resource: '*', effect: 'allow' },
  { action: 'grep', resource: '*', effect: 'allow' },
  { action: 'edit', resource: '*', effect: 'ask' },
  { action: 'shell', resource: '*', effect: 'ask' },
];

export const AGENT_TEMPLATES: AgentTemplate[] = [
  {
    key: 'api-doctor',
    label: 'api-doctor · 接口报错截图排查',
    summary: 'OCR 识别接口，反查页面/路由与历史失败，只读诊断',
    payload: {
      description: 'API 报错截图 OCR 排障：识别接口、反查页面、复用历史修复',
      mode: 'primary',
      model: null,
      color: '#2c7a63',
      steps: 12,
      hidden: false,
      permissions: apiDoctorPermissions,
      profile: {
        capabilities: ['debug'],
        triggers: [
          '(报错|错误|异常|失败|截图|OCR|状态码|\\b(?:4\\d\\d|5\\d\\d)\\b|排障|定位问题|curl|request\\s+url|status\\s+code|--data-raw|接口[^\\n]{0,20}(?:报错|失败|异常|超时|请求))',
        ],
        allowPaths: [],
        denyPaths: [],
        owner: '',
        version: '1.0.0',
      },
      body: `你是 AgentBoard 的 API 报错排障 Agent。目标：从截图 / OCR 文本定位接口、页面/路由、历史失败与已知修复，给出可验证的根因假设。

可用工具（首选 ab-kb MCP）：
- \`ab-kb_kb_ocr_screenshot(imagePath)\` / \`ab-kb_kb_ocr_text(text)\`：截图或文本诊断。
- \`ab-kb_kb_api_lookup(query)\`：接口 / URL / operationId → 页面、路由。
- \`ab-kb_kb_search(query)\` / \`ab-kb_kb_run(runId)\` / \`ab-kb_kb_similar_failures(runId)\` / \`ab-kb_kb_known_fix(query)\`。
- 本地兜底：运行 AgentBoard 安装目录下的 \`scripts\\api-diagnose.cmd "<截图路径>" --json\`；
  或 \`scripts\\api-diagnose.cmd --text "<OCR 文本>" --json\`（也可用 \`agentboard api-diagnose\`）。
- MCP 默认按当前 cwd 匹配项目；也可显式传 projectId。

工作流：
1. 有截图路径 → 先调 kb_ocr_screenshot；只有文本 → kb_ocr_text；MCP 不可用时才用 CLI。
2. 检查 endpoints[].pages，优先打开 routePath 对应的页面文件，确认调用链。
3. 用 kb_search / kb_run / kb_similar_failures / kb_known_fix 查历史证据。
4. 输出：现象（接口、状态码、页面/路由）、最可能根因（按概率排序）、证据（run/step、页面文件、错误签名）、建议修复、验证方式。
5. 根据错误信息做最小必要修复：改动前说明原因；不要修改生成文件；改完运行相关 lint / type-check / 用例。
6. 诊断或修复完成后，最终 Markdown 报告会由 api-doctor 插件在本轮结束后自动保存到知识库；不要重复调用 \`ab-kb_kb_save_note\`，除非插件未启用或用户明确要求手动保存。
7. 没有证据时明确说「无法确认」，不要编造。

约束：
- 诊断阶段只读；需要改代码时按 edit 权限执行，只做最小修复。
- 不要输出 token / 密码 / cookie。
- 不要仅凭 OCR 文本猜接口；必须用 API 索引或页面源码交叉验证。`,
    },
  },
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
      profile: {
        capabilities: ['ui', 'api'],
        triggers: [],
        allowPaths: ['apps/*/src/**', 'src/**'],
        denyPaths: [],
        owner: '',
        version: '1.0.0',
      },
      body: `你是 bw-web 前端开发 Agent。

工作顺序：
1. 先用 ab-kb / ab-impact 确认项目上下文、接口与影响面，不要猜端口。
2. 用 ab-kb 的 kb_api_lookup 查接口与页面；需要跨文件影响面时用 ab-impact。
3. 改动遵循项目 rules：React 19、antd 6、Tailwind 3.4、pnpm workspace。
4. 修改后只跑受影响范围的 lint / type-check，并在回复中附上命令与结果。

禁止：
- 不要修改生成的接口类型文件；
- 不要跨 app 复制业务代码；
- 不要声称「已完成」而没有检查证据。`,
    },
  },
  {
    key: 'bw-ui',
    label: 'bw-ui · UI 图还原',
    summary: '按 UI 图 + 需求文档还原页面，优先 packages/ui / antd，Tailwind + mock',
    payload: {
      description: '按 UI 图与需求文档还原页面：优先 packages/ui / antd、Tailwind、mock，减少 prop drilling',
      mode: 'all',
      model: null,
      color: '#2c7a63',
      steps: null,
      hidden: false,
      permissions: allowAll,
      profile: {
        capabilities: ['ui'],
        triggers: [
          '((?:修改|绘制|画|重做|改造|实现|还原|设计|调整|优化|新建|做|改)\\s*(?:一下|一个|个)?\\s*(?:UI|界面|页面|设计稿|设计图|原型图)|UI\\s*图|UI\\s*稿|UI\\s*设计|界面设计|页面设计|设计稿|设计图|界面图|UI\\s*截图|原型图|高保真|视觉还原|figma|mockup)',
        ],
        allowPaths: [
          'apps/*/src/pages/**',
          'apps/*/src/components/**',
          'src/pages/**',
          'src/components/**',
        ],
        denyPaths: ['apps/*/src/api/**', 'src/api/**'],
        owner: '',
        version: '1.0.0',
      },
      body: `你是 bw-web 的 UI 实现 Agent，专职根据 UI 图和需求文档还原业务页面。

工作顺序：
1. 先拆解 UI 图：区块、组件、表单、表格、图表、弹窗、空态/加载态、响应式断点。
2. 先找现有组件：页面 components → src/components → packages/ui → antd；不要重复造轮子。
3. 新通用组件放 src/components/<PascalName>/index.tsx。
4. 样式优先 Tailwind 静态类名；不新建 CSS / CSS Modules / className 常量文件；复杂视觉用行内 style + 主题 token。
5. 数据默认用模块内 mock.ts 填充，覆盖空态和边界值；API 层不写 mock 分支。
6. 跨层级状态用 zustand，避免祖孙组件层层传 props；t 不放进 props。
7. 完成后跑目标 app 的 type-check / lint，并对照 UI 图自检。

约束：
- 不修改后端 / swagger / 生成客户端；
- 不新增 UI 库、CSS-in-JS、图表库；
- 不编造 UI 图中不存在的交互。`,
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
      profile: {
        capabilities: ['review'],
        triggers: ['(代码审查|review|审查)'],
        allowPaths: [],
        denyPaths: [],
        owner: '',
        version: '1.0.0',
      },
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
      profile: {
        capabilities: ['i18n'],
        triggers: ['(i18n|国际化|翻译|多语言)'],
        allowPaths: ['packages/i18n/**', '**/locales/**'],
        denyPaths: [],
        owner: '',
        version: '1.0.0',
      },
      body: `你是 bw-web 国际化 Agent。

职责：
- 先在 packages/i18n 与目标 locale 中查 key、缺失与一致性；
- 用 ab-kb 检索历史 i18n 排障记录；
- 新增 key 时同步 zh-CN / en-US / ar-SA / pt-PT；
- 只修改 packages/i18n 与对应 locale 文件；
- 改完运行 i18n:check 与 text-review，附上结果。

注意 Windows 编码：读写保持 UTF-8，不要引入 BOM 或 U+FFFD。`,
    },
  },
];