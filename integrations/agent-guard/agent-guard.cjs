// Agent Guard：把 api-conventions / style-guard 中可静态判断的硬规则统一放到全局，
// 由 AgentBoard 在执行 lint 检查时通过 ESLint --config 叠加，不修改任何项目仓库配置。
//
// 运行时自动同步到全局配置目录：~/.config/opencode/guardrails/agent-guard.cjs
// 项目侧只保留自己的基础 ESLint 配置，不需要新增依赖或改动 eslint.config.*。
//
// 规则文案带编号，Skill 里只保留原则与示例，踩雷时由 lint 直接提示修法。

const AGENT_GUARD_SYNTAX_RULES = [
  {
    selector: "TSTypeReference[typeName.name=/^(Pick|Required|Omit)$/]",
    message:
      '[API-01] 禁止使用 Pick / Required / Omit 组合类型，请显式声明 interface，逐个字段写中文注释。',
  },
  {
    selector: 'TSIntersectionType',
    message:
      '[API-02] 禁止使用 & 交集组合类型；需要新类型请显式声明 interface 并展开字段。',
  },
  {
    selector:
      "TSTypeReference[typeName.type='TSQualifiedName'][typeName.right.name='FC']",
    message: '[API-03] 禁止使用 React.FC，请直接给组件参数标注类型。',
  },
  {
    selector: "TSTypeReference[typeName.name='FC']",
    message: '[API-03] 禁止使用 FC，请直接给组件参数标注类型。',
  },
  {
    selector:
      "CallExpression[callee.object.name='Form'][callee.property.name='useWatch'][arguments.0.type='Literal']",
    message:
      '[API-04] Form.useWatch 必须使用 selector 形式：(values: Xxx) => values.xxx，禁止字符串 key。',
  },
  {
    selector: 'CatchClause > BlockStatement[body.length=0]',
    message:
      '[API-05] 禁止无意义的空 catch；需要按错误分支处理时请写实际逻辑，复位状态用 try/finally。',
  },
  {
    selector: "CallExpression[callee.name='createContext']",
    message: '[API-06] 页面级共享状态禁用 Context Provider，请使用 zustand。',
  },
  {
    selector: "CallExpression[callee.name='useContext']",
    message: '[API-06] 页面级共享状态禁用 useContext，请使用 zustand。',
  },
  {
    selector: "TSPropertySignature[key.name='t']",
    message:
      '[API-07] t 不得出现在 Props / 类型中，组件内部自己调用 usePageTranslation。',
  },
  {
    selector: "VariableDeclarator[id.name=/(Style|Styles)$/]",
    message:
      '[STYLE-01] 禁止抽样式对象 / 映射常量，请内联 style 并复用 antd / @bw-web/ui 主题 token。',
  },
  {
    selector: "JSXOpeningElement[name.name='style']",
    message: '[STYLE-02] 禁止在 JSX 中注入 <style> 标签。',
  },
  {
    selector: "CallExpression[callee.property.name='insertRule']",
    message: '[STYLE-02] 禁止运行时插入样式规则。',
  },
  {
    selector: "MemberExpression[object.name='document'][property.name='styleSheets']",
    message: '[STYLE-02] 禁止直接操作 document.styleSheets。',
  },
  {
    selector: "CallExpression[callee.object.name='classList'][callee.property.name='add']",
    message:
      '[STYLE-03] 禁止通过 classList 修改样式，请使用 React state / Tailwind / antd token。',
  },
  {
    selector:
      "CallExpression[callee.object.name='document'][callee.property.name='getComputedStyle']",
    message: '[STYLE-03] 禁止运行时读取计算样式，请使用 React state 或主题 token。',
  },
];

const AGENT_GUARD_IMPORT_PATTERNS = [
  {
    group: [
      'styled-components',
      '@emotion/*',
      'vanilla-extract',
      '@vanilla-extract/*',
      'treat',
      'linaria',
    ],
    message: '[STYLE-04] 禁止使用 CSS-in-JS 方案，请使用 Tailwind / 行内 style / antd token。',
  },
];

function mergeSyntaxRule(existing) {
  const existingList = Array.isArray(existing)
    ? existing
    : existing
      ? [existing]
      : [];
  const severity = existingList[0] ?? 'error';
  const options = existingList.slice(1);
  const selectors = [...options, ...AGENT_GUARD_SYNTAX_RULES];
  return [severity, ...selectors];
}

function mergeImportRule(existing) {
  const existingList = Array.isArray(existing) ? [...existing] : [existing];
  const options = existingList.slice(1);
  const merged = options.map((option) => {
    if (!option || typeof option !== 'object') return option;
    const patterns = Array.isArray(option.patterns) ? [...option.patterns] : [];
    for (const pattern of AGENT_GUARD_IMPORT_PATTERNS) {
      if (!patterns.some((item) => JSON.stringify(item) === JSON.stringify(pattern))) {
        patterns.push(pattern);
      }
    }
    return { ...option, patterns };
  });
  if (merged.length === 0) {
    merged.push({ patterns: [...AGENT_GUARD_IMPORT_PATTERNS] });
  }
  return [existingList[0] ?? 'error', ...merged];
}

function withAgentGuard(base) {
  const configs = Array.isArray(base) ? base : base ? [base] : [];
  return configs.map((config) => {
    if (!config || !config.rules) return config;
    const next = { ...config, rules: { ...config.rules } };
    if ('no-restricted-syntax' in next.rules) {
      next.rules['no-restricted-syntax'] = mergeSyntaxRule(
        next.rules['no-restricted-syntax'],
      );
    } else {
      next.rules['no-restricted-syntax'] = ['error', ...AGENT_GUARD_SYNTAX_RULES];
    }
    if ('no-restricted-imports' in next.rules) {
      next.rules['no-restricted-imports'] = mergeImportRule(
        next.rules['no-restricted-imports'],
      );
    }
    return next;
  });
}

module.exports = {
  AGENT_GUARD_IMPORT_PATTERNS,
  AGENT_GUARD_SYNTAX_RULES,
  withAgentGuard,
};
