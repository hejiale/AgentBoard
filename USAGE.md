# AgentBoard 使用流程指南

> 本文只讲“日常怎么用”。功能清单、实现细节、API、目录结构见 [README.md](./README.md)；产品评估与路线图见 [README-PRODUCT.md](./README-PRODUCT.md)。

**适用版本**：v0.3.4（2026-12-04，含单一路由、Skill 异常修复、同步入口隐藏）
**默认数据目录**：`D:\AgentBoardData`，可用 `AGENTBOARD_HOME` 覆盖。

---

## 目录

- [0. 定位与入口](#0-定位与入口)
- [1. 第一次使用](#1-第一次使用)
- [2. 日常流程](#2-日常流程)
- [3. 典型场景](#3-典型场景)
- [4. 页面速查](#4-页面速查)
- [5. 数据与备份](#5-数据与备份)
- [6. 命令速查](#6-命令速查)
- [7. 每日 / 每周 checklist](#7-每日--每周-checklist)
- [8. 常见问题](#8-常见问题)
- [9. 边界与注意事项](#9-边界与注意事项)
- [附录：名词表](#附录名词表)

---

## 0. 定位与入口

AgentBoard 不是 IDE，也不是另一个 OpenCode。它做四件事：

1. **配置**：把 Agent / Skill / Command 从手写 Markdown 变成可管理、可校验、可回滚的配置；
2. **验证**：用真实 Edge 打开页面，做探索式巡检或固定测试用例，收集 console / 网络 / 截图；
3. **知识**：把执行证据沉淀到本地 SQLite，支持检索、错误签名聚合、接口 → 页面索引；
4. **闭环**：通过 OpenCode 插件和 MCP 把知识反哺给 Agent，形成“报错 → 定位 → 修复 → 回归”。

### 0.1 两个入口

| 入口 | 怎么打开 | 适合做什么 |
|---|---|---|
| 桌面客户端 | `.\scripts\client.ps1`、`scripts\client.bat`，或 `dist-client\AgentBoard\AgentBoard.exe` | 管理项目 / Agent / Skill / Prompt、浏览器巡检、测试用例、知识库、回滚 |
| OpenCode 聊天 | 正常启动 `opencode` | 通过 MCP 和 `api-doctor` 做接口排障、读知识库、跑检查、改代码 |

两个入口共用同一份数据目录和同一个 `agentboard.db`。桌面端负责“配置 + 取证”，OpenCode 负责“用证据干活”。

### 0.2 核心概念

| 概念 | 位置 | 说明 |
|---|---|---|
| 全局 | `~/.config/opencode` | 所有项目共享；`agents/`、`skills/`、`commands/` |
| 项目级 | `D:\AgentBoardData\projects\<projectId>\` | AgentBoard 是主副本，项目目录不是 |
| 项目目录 | 你登记的真实代码目录 | 只用于标识、`opencode` 的 cwd、同步来源 |
| overlay | `project-overlay.json` | 当前项目激活时把项目副本复制到全局；切走时移除并恢复被覆盖文件 |
| 知识库 | `agentboard.db` | 用例卡、执行卡、错误签名、排查记录、接口索引 |

### 0.3 一条主线

```text
启动客户端 → 概览 / 环境体检 → 项目：选当前项目
  → 同步（项目里已有配置时）/ Agents / Skills / Prompts
  → 保存：备份 → 写入 → opencode reload → 校验
  → 本地项目启动 dev server（在项目自己的终端）
  → 调试台巡检 或 测试用例执行
  → 执行结束自动入库 → 知识库检索 / 错误签名 / 接口索引
  → OpenCode：截图或 curl → api-doctor 预检 → 最小修复 → ab-checks → 回归
```

---

## 1. 第一次使用

### 1.1 安装依赖

```powershell
cd D:\AgentBoard

# 后端（含 OCR / MCP / Edge 自动化）
uv sync --project backend --all-extras

# 前端
pnpm --dir frontend install
```

只用打包客户端可跳过。

### 1.2 启动

```powershell
# 桌面客户端：首次会自动构建前端
.\scripts\client.ps1          # 或双击 scripts\client.bat

# 开发模式：后端 --reload + Vite HMR :5199，自动用 Edge 打开
.\scripts\dev.ps1

# 只构建前端 / 打包独立客户端
.\scripts\build.ps1
.\scripts\build-client.ps1

# 重编译并重启客户端（推荐）
.\scripts\rebuild.ps1         # 或双击 scripts\rebuild.bat

# 本地检查：后端测试 + 路由 fixture + 前端构建
.\scripts\check.ps1
```

独立客户端：

- 整个 `dist-client\AgentBoard\` 目录一起拷贝，不要只拷 exe；
- 日常双击 `AgentBoard.exe`；`AgentBoardCLI.exe` 由程序自动调用，不要手动双击；
- 重新构建前先关闭客户端，避免 DLL 被占用；
- 客户端固定 `127.0.0.1:8787`；如果已有后端在跑，`AgentBoard.exe` 会直接 attach 打开窗口；如果已有客户端窗口，`client.ps1` 会提示并退出。

### 1.3 环境体检

打开客户端先看两个地方：

1. **概览**：OpenCode 版本、全局配置目录、数据目录、当前项目、Agent / Skill 数量、Doctor 摘要；
2. **环境体检**：逐项检查并给出路径；
3. **顶栏「日志」**：直接查看后端、api-doctor、路由日志，可自动刷新和打开日志目录；侧边栏底部显示后端版本与前端构建时间，便于识别旧包。

常见检查项：OpenCode CLI、全局配置目录、项目目录、`opencode.jsonc`、Node / pnpm、Playwright、Microsoft Edge。有 `error` 先处理，`warn` 可以继续但要知道影响。

### 1.4 添加第一个项目

1. 左侧进入 **项目** → **添加项目**；
2. 选择本地文件夹，或手动填写路径；
3. 显示名称可留空，默认使用目录名；
4. 点击 **加入项目**。

规则：路径必须是已存在的目录；AgentBoard 只记录路径，不移动项目；第一个加入的项目自动成为当前项目；项目级副本放在当前数据目录的 `projects\<projectId>\`（默认 `D:\AgentBoardData`）。数据目录可在「设置」里修改，重启后生效。

### 1.5 导入项目内配置（同步）

如果项目里已经有 `.opencode/agents`、`skills`、`.opencode/skills`、`.opencode/commands`、`commands`，建议先导入一次。

> 侧边栏「同步」入口目前暂时隐藏。直接访问 `http://127.0.0.1:8787/#/sync`。

1. 选择要导入的项目；
2. 点击 **扫描差异**，查看新增 / 修改 / 仅 AgentBoard 有 / 相同；
3. 按需勾选「覆盖同名条目」和「删除项目已移除的条目」；
4. 点击 **执行导入**。

导入会：

- 只处理当前选中的项目；
- 先备份到 `D:\AgentBoardData\migrations\<timestamp>\`；
- Agent / Skill 按 **描述（description）** 判断是否变化，不直接比较正文；
- 描述有变化时，先更新 AgentBoard 副本里的描述，再由 AI 在后台重新生成正文；
- 描述本身乱码的条目会跳过并在页面提示，不会用乱码覆盖 AgentBoard 副本；
- Command 仍按文件内容比较并复制；
- **保留项目目录里的原文件**；
- 当前项目有变化时自动 `opencode reload`；
- 自动校验 Skill 文件流，读取异常时用项目源重写。

> 正文乱码通常来自 Windows 文件流异常：文件头部的描述还能读，正文尾部已经损坏。所以同步只信描述，正文交给 AI 重新生成；如果连描述都读不出来，就保持 AgentBoard 现有副本不变。

注意：

- 导入是“项目目录 → AgentBoard”的单向操作，不是双向同步；
- AgentBoard 副本是主副本，启动时不会再用项目文件覆盖它；
- 只有 AgentBoard 还没有任何项目副本时，首次读取才自动做一次初始导入；
- 导入后继续改配置，请在 AgentBoard 里改。

### 1.6 确认 Agent / Skill 可见

- 在 **Agents**、**Skills** 页面确认列表可见；
- 终端执行 `opencode debug agents`、`opencode mcp list`；
- 或在 OpenCode 聊天里查看 Agent 列表。

### 1.7 可选：MCP 与自动触发插件

需要 `ab-kb` / `ab-test` / `ab-impact` / `ab-checks` / `ab-browser` 时：

1. 最简单：**环境体检 → OpenCode 集成 → 安装缺失 MCP**（安装前备份配置，已存在的服务跳过）；
2. 或手动：

```powershell
opencode mcp add ab-kb --global `
  --env AGENTBOARD_HOME=D:\AgentBoardData `
  -- "D:\AgentBoard\scripts\agentboard-mcp.cmd"
opencode mcp list   # 应看到 ab-kb connected
```

包装器在 `scripts\agentboard-*-mcp.cmd`。自动触发插件在 `D:\AgentBoard\integrations\opencode-api-doctor\`，加入全局配置；插件依赖同级的 `integrations\opencode-shared\`，不要只拷贝单个插件目录：

```jsonc
{
  "plugins": [
    "D:\\AgentBoard\\integrations\\opencode-api-doctor",
    "D:\\AgentBoard\\integrations\\opencode-agent-router"
  ]
}
```

完整 MCP 配置见 [README.md 的 MCP 服务](./README.md#mcp-服务)。

---

## 2. 日常流程

### 2.1 启动与看板

启动客户端，先看 **概览**：OpenCode 是否就绪、配置 / 数据目录、当前项目、Agent / Skill 数量、最近备份、Doctor 是否有 `error`。有错误先点进 **环境体检**。右上角刷新会重新读取 OpenCode 配置。

### 2.2 选对当前项目

顶栏右侧有常驻的 **当前项目** 选择器，也可以进入 **项目** 页确认带 **当前** 标签的项目。

切换项目会：

1. 移除上一个项目复制到全局的 Agent / Skill / Command；
2. 把新项目的副本复制到 `~/.config/opencode`；
3. 被覆盖的同名全局文件备份到 `overlay-backups/`；
4. 自动执行 `opencode reload`。

项目级 overlay、测试用例、Browser Lab、知识库、接口索引、`opencode` cwd 都跟当前项目相关。切换时不要同时手工改全局同名文件。

项目内配置有变化时，先访问 `#/sync` 扫描并导入，规则见 [1.5](#15-导入项目内配置同步)。

### 2.3 管理 Agent

进入 **Agents**。

**新建**

1. 点击 **新建 Agent**，可选模板（`bw-fe`、`bw-ui`、`bw-fe-review`、`bw-fe-i18n`、`api-doctor`）；
2. 填写 Agent ID、作用域、项目、描述、关联 Skills、模式、能力、触发规则、允许 / 禁止路径、负责人 / 版本、权限规则、System Prompt；模型可从 `opencode models` 下拉选择，也可以直接输入；
3. 可用 **AI 生成 / 优化** 生成正文；
4. 点击 **校验**，预览 Markdown、目标路径、同名文件与警告；
5. 点击 **保存并应用**。

**保存后**

```text
备份 → 临时文件 → os.replace → opencode reload → opencode debug agents 校验 → 失败自动回滚
```

- 全局 Agent：写入 `~/.config/opencode/agents/<id>.md`；
- 项目级 Agent：写入 AgentBoard 项目副本；当前项目激活时同时 overlay 到全局；
- 项目未激活：只保存到 AgentBoard，提示“暂未同步到全局”。

**编辑 / 删除**：编辑会重新读取文件；删除前先备份；关联 Skill 不存在时保存会移除失效引用并提示。

**自动路由**：`agent-router` 按输入切换 Agent——接口 / swagger → `bw-api`；UI 图 / 设计稿 / UI bug → `bw-ui`；接口报错 / 截图 / OCR → `api-doctor`；UI 与接口报错同时出现时优先 `api-doctor`；只有图片没有文字时保持当前 Agent。

路由表由 Profile 的 `triggers` 生成到 `D:\AgentBoardData\agent-routes.json`；缺失或非法时使用内置规则。修改后先跑 `node scripts\test-agent-router.mjs`，再重启 OpenCode 或新开会话。

**路由预览 / 最近路由**：Agents 页可输入一段需求查看命中 Agent、原因、拦截与冲突；也可查看最近 50 次实际路由决策。两者都只读。

**导出数据**：概览页 **导出数据** 下载 zip，包含 `config.json`、`agentboard.db`、`projects/`、`agent-routes.json` 和全局 OpenCode 的 `agents / skills / commands / plugins`；不含 token、浏览器 profile、截图、日志和测试产物。

### 2.4 管理 Skill

进入 **Skills**。

**本地新建**

1. 点击 **新建 Skill**；
2. 填写目录名、显示名称、作用域、中文描述（必填）、英文描述、正文；
3. 可用 **AI 生成 / 优化**；
4. 点击 **创建 Skill**。

**从远程导入**：支持 GitHub 仓库 / 目录、原始 `SKILL.md`、zip / tar.gz；多个 `SKILL.md` 时用“远程子目录”指定。只复制静态文件，不执行脚本、不安装依赖，导入后仍需自己审查。

**编辑 / 删除**：删除前保存备份；项目级且是当前项目时，会同步移除全局副本并 reload。

**读取异常与修复**：列表出现「N 个 Skill 读取异常」时：

- 单条点 **尝试修复**，或在顶部点 **修复全部**；
- 修复候选顺序：当前文件 → 项目源 → 项目 `.opencode/skills` → 全局 Skill → 历史备份；
- 仍失败时从 **历史** 回滚，或把 `AgentBoard.exe` 加入安全软件 / DLP 白名单。

### 2.5 管理 Prompt / Command

进入 **Prompts**，分两类：

| 类型 | 用途 | 产物 |
|---|---|---|
| `snippet` | 可复用提示词片段，支持 `{{variable}}` | 只存在 AgentBoard |
| `command` | OpenCode 命令模板，对应 `/command-id` | 写入 OpenCode 命令目录 |

**片段**：填作用域、标题、描述、标签、正文；`{{path}}` 这类变量会自动提取。

**命令**：命令 ID 创建后不可修改，正文可用 `$ARGUMENTS`，可选 `agent`、`model`、`subagent`。保存时全局命令写入 `~/.config/opencode/commands/<id>.md`，项目命令写入项目副本并在当前项目激活时覆盖到全局；写入前备份，写入后 reload，失败回滚。删除命令会同时删除 OpenCode 命令文件。

**版本历史**：列表历史图标可查看每次保存的正文、时间、hash，并恢复到某个版本。

### 2.6 启动本地应用

AgentBoard 不负责启动 dev server。在项目自己的终端启动：

```powershell
pnpm dev
```

拿到地址（例如 `http://localhost:3010/orders`），后面的 Browser Lab 和测试用例都直接用这个地址。

### 2.7 Browser Lab 探索式巡检

入口：侧边栏 **验证 → 调试台**，或 `#/browser`。

适合：新功能刚做完快速看接口报错；不熟悉模块有哪些页面；只需一次性排查、不沉淀成回归。

操作：

1. 选择项目（决定报告和截图落到哪个项目）；
2. 填写入口 URL、选择视口；
3. 可选填登录账号 / 密码（两者都填才自动登录）；
4. 设置最多巡检页数；
5. 点击 **打开页面**。

流程：

```text
用 Edge 打开入口
  → 尝试自动登录（当前页表单 / 登录页 / 登录链接）
  → 遍历同源 http/https 链接
  → 采集 console、pageerror、4xx/5xx、失败请求
  → 只给出现接口报错的页面截图
```

凭据只用于本次巡检，不落盘、不写日志；巡检只访问与入口同源的页面。

产物：

| 内容 | 位置 |
|---|---|
| 报告 | `D:\AgentBoardData\logs\browser-lab\<scanId>\report.json`、`report.md`、`scan.log` |
| 截图 | `<项目目录>\.agentboard\browser-lab\<scanId>\shots\` |

页面上可看汇总、勾选“仅看异常”、展开 console / 网络 / 截图、停止巡检、打开日志或截图目录。

**和测试用例怎么选**：一次性探索用 Browser Lab；每次发版跑同一套流程、需要断言和精确步骤结果用测试用例。

### 2.8 写测试用例并执行

进入 **测试用例**。

**新建**：填所属项目、名称、页面 URL、登录账号 / 密码（密码用 Windows DPAPI 加密）、标签 / 套件、执行描述、步骤 DSL。

**AI 细化**：先写执行描述，点 **AI 细化**；AI 只收到名称、项目、URL、描述和当前步骤，不会收到账号密码。结果先经过 DSL 校验，可选择替换或追加。最多 20 步、超时 180 秒。

**步骤 DSL**：一行一个动作，`#` 开头是注释，最多 100 行。

| 动作 | 示例 | 说明 |
|---|---|---|
| `wait` | `wait 800` | 等待毫秒数 |
| `click` | `click text=添加`、`click css=.btn-primary` | 按可见文本或 CSS 选择器点击 |
| `fill` | `fill css=#name 测试应用` | 填写输入框 |
| `press` | `press Enter` | 按键 |
| `goto` | `goto /orders` | 跳转到同源地址或相对路径 |
| `assert` | `assert text=创建成功`、`assert no-api-error`、`assert no-console-error` | 断言 |
| `screenshot` | `screenshot` | 截图 |

**立即执行**：打开 Edge、自动登录、按步骤执行；同一时间只允许一个用例，可随时 **停止执行**。

**批量执行与重跑失败**：先按项目 / 标签筛选，点 **批量执行** 按列表顺序逐条执行；有失败时点 **重跑失败** 只重跑未通过项；批量执行期间不能手动执行其他用例。

**执行记录顶部 Next**：重跑、查知识库、处理错误签名、复制 api-doctor 提示、影响面、跑检查。

**执行记录看什么**：状态、耗时、页面 URL、登录结果；每步动作 / 通过失败 / 耗时 / 错误；截图；Console；网络（4xx / 5xx / requestfailed）。

**数据落在哪**：`test_cases`、`test_runs`、`test_run_steps`、`test_run_events`、`test_run_artifacts` + `D:\AgentBoardData\tests\<runId>\`；执行结束自动写入知识库。

### 2.9 知识库沉淀与检索

进入 **知识库**。执行记录结束自动入库；也可以手动 **同步** 或 **重建索引**。

**统计卡**：Documents / Chunks、Test Runs、Open Errors、Annotations。

**检索**：FTS5 + trigram，中文子串最少 3 个字符，少于 3 个字符回退 `LIKE`；支持项目、来源、执行状态过滤；命中片段带 `run:<id>#step-<n>` 或 `doc:<id>#Lx-Ly` 引用。

**错误签名**：同类错误跨执行聚合，重复同步不重复计数；显示出现次数、涉及执行数、最近出现、选择器、页面 URL；可设置状态 `open / known / fixed`、根因、修复方式，内容进入检索。

**接口索引**：

1. 选择项目；
2. 首次使用点 **配置** 确认扫描目录（默认适配 bw-web monorepo 和单 app）；
3. 点 **重新扫描**；
4. 搜索支持接口路径、完整 URL、`operationId`、`METHOD /path?x=1`；
5. 接口卡片显示调用页面文件和路由，默认只显示有关联页面的接口。

接口索引是静态分析，不执行项目；动态拼接 URL、复杂依赖可能漏。被 DLP 拦截时用源码重扫：

```powershell
.\scripts\scan-api-index.cmd --project p-fe6beebd
```

**哪些操作会写知识库**：

| 操作 | 是否写入 | 写什么 |
|---|---|---|
| 测试用例执行结束 | 自动 | 用例卡、执行卡、错误签名 |
| 知识库「同步」/「重建索引」 | 是 | 从执行记录和备注重新生成 |
| 知识库检索 / 接口索引查询 | 否 | 只读 |
| Browser Lab 巡检 | 否 | 只写报告和截图，不进知识库 |
| OpenCode 贴截图 / curl（插件） | 有足够信号时 | 预检报告；不保存图片本身 |
| api-doctor 本轮结束（插件） | 自动 | 最终排查结论 |
| OpenCode `/ab-save` | 是 | 当前会话最后一条助手回复 |
| `kb_ocr_screenshot` / `kb_search` 等 | 否 | 只读 |
| `kb_save_note` | 是 | 文字排查记录 |
| 文档里「添加排查记录」 | 是 | `kb_annotations` + 检索文档 |

知识库不保存图片二进制；执行卡只记录文件名、大小和类型。预检报告只有在匹配到接口、错误签名、相似执行或明确状态码时才自动保存。

### 2.10 在 OpenCode 里完成排障闭环

**方式 A：贴截图或报错文本**

在 OpenCode 聊天里附接口报错截图，或粘贴 curl / `Request URL` / `Status Code`。`opencode-api-doctor` 会自动：

1. RapidOCR 识别截图，或解析文本；
2. 提取 method / path / status，处理网关前缀与 `--data-raw`；
3. 反查接口索引，得到页面文件和路由；
4. 查知识库相似失败、错误签名、已知修复；
5. 有足够信号时保存预检报告，并把结果注入当前 prompt；
6. 不自己切换 Agent，由 `agent-router` 决定是否切到 `api-doctor`。

之后 `api-doctor` 读取源码、确认调用链、给出根因假设，按 `edit: ask` 做最小修复并运行检查。本轮结束后插件自动保存最终回复；没有触发时可在 OpenCode 里执行 `/ab-save`。结论必须引用 `run:<id>#step-<n>` 或页面文件；没有证据时明确说“无法确认”。

**方式 B：手动调用 MCP**

工具列表与副作用见 [README.md 的 MCP 服务](./README.md#mcp-服务)。要点：

- `ab-kb` / `ab-impact` 只读，仅 `kb_save_note` 写排查记录；
- `ab-test` 会启动真实 Edge，同一时间只允许一个 run；
- `ab-checks` 只执行 `package.json` 已有脚本；
- `ab-browser` 与桌面客户端共用 CDP 端口，同一时间只应有一个操作方。

### 2.11 回归与收尾

1. **重跑用例**：修复后回测试用例点 **立即执行**，确认通过；
2. **标记错误**：知识库 → 错误签名，改为 `fixed`，补根因和修复方式；
3. **写排查记录**：在执行记录文档里加一条根因 / 修复备注；
4. **配置回滚**：Agent / Skill / Command 改坏了，去 **历史** 找到写入前快照回滚；
5. **知识库刷新**：跑完大量用例后点 **同步**；怀疑索引坏了再点 **重建索引**；
6. **切项目**：换项目前确认当前项目已保存并 reload 成功。

---

## 3. 典型场景

### 3.1 新项目接入

```text
项目 → 添加项目 → 选目录
  → 同步（访问 #/sync，项目里已有配置时）
  → Agents / Skills 确认列表
  → 环境体检确认 Edge / Playwright
  → 调试台填入口 URL 跑一次巡检
```

### 3.2 只改一个 Agent

```text
Agents → 编辑 → 改描述 / Skills / 权限 / System Prompt
  → 校验 → 保存并应用
  → 看弹窗：是否 verified、reload 是否成功、备份点 ID
```

项目级 Agent 需确认当前项目是该 Agent 所属项目；未激活时只写入 AgentBoard。

### 3.3 页面接口报错排查

```text
Browser Lab 巡检 / 测试用例执行
  → 找到异常页面和接口
  → 知识库检索接口路径或错误文本
  → 看错误签名是否已知
  → OpenCode 贴截图或 curl
  → api-doctor 预检 + 读源码 → 最小修复
  → ab-checks 跑检查 → 重跑用例 → 标记 fixed
```

### 3.4 写一个能回归的用例

```text
测试用例 → 新增 → 填项目 / 名称 / URL / 账号密码
  → 写执行描述 → AI 细化 → 预览替换或追加 → 保存
  → 立即执行 → 根据失败步骤调整 DSL
```

建议：关键操作后加 `assert no-api-error`，关键结果加 `assert text=...`，需要留证时加 `screenshot`；不要把登录步骤写进 DSL。

### 3.5 多项目切换

```text
项目 → 点切换 → 等 reload 结果 → 确认当前项目标签 → 再改 Agent / Skill / Command
```

切换会移除上一个项目的 overlay 并备份被覆盖的全局文件；不要在两个项目之间频繁手工改全局同名文件。

### 3.6 从远程导入 Skill

```text
Skills → 从远程导入 → 填 GitHub 目录 / 原始 SKILL.md / zip / tar.gz
  → 多个 SKILL.md 时填远程子目录 → 选作用域 → 可选中文描述
  → 开始导入 → 导入后审查正文和脚本
```

### 3.7 按 UI 图实现页面

```text
导入 UI 图 + 需求文档
  → 在 OpenCode 里描述任务，agent-router 自动切到 bw-ui
  → bw-ui 加载 api-conventions / style-guard
  → 优先 packages/ui / antd，Tailwind + mock 填充
  → 在 OpenCode 里执行（AgentBoard 不运行任务）
  → 回到 AgentBoard：测试用例 / 影响面 / checks / 知识库验证
```

注意：`bw-ui` 是项目级 Agent，换项目需在对应项目创建或复制；UI 设计图和接口报错截图分开描述，避免 `api-doctor` 误判；只有图片没有文字时路由不会自动切换。

---

## 4. 页面速查

| 页面 | 入口 | 你在这里做什么 | 关键产物 |
|---|---|---|---|
| 概览 | 侧边栏 | 看 OpenCode / 项目 / Agent / Skill / 备份 / Doctor 摘要；导出数据 | 本地备份 zip |
| 项目 | 侧边栏 | 添加、编辑、移除、切换当前项目 | `projects/<id>/`、`project-overlay.json` |
| 同步 | `#/sync`（入口隐藏） | 扫描差异后，把项目内 Agent / Skill / Command 单向导入 AgentBoard | `migrations/<timestamp>/` |
| Agents | 侧边栏 | 新建 / 编辑 / 删除 Agent，关联 Skill，校验，路由预览 / 最近路由 | `agents/*.md` 或项目副本；`*.agentboard.json` |
| Skills | 侧边栏 | 新建 / AI 生成 / 远程导入 / 编辑 / 删除 / 修复读取异常 | `skills/*/SKILL.md` 或项目副本 |
| Prompts | `#/prompts`（入口隐藏） | 片段与 OpenCode 命令、变量、版本历史；与 Skills / Agents 重叠，暂不常驻侧栏 | `commands/*.md` 或项目副本 |
| 调试台 | 侧边栏「验证」 | 自动登录、同源巡检、接口报错截图、保存为测试用例 | `logs/browser-lab/<scanId>/`、项目 `.agentboard/browser-lab/` |
| 测试用例 | 侧边栏「验证」 | 新建、标签筛选、AI 细化、立即执行 / 批量执行、执行记录 | SQLite + `tests/<runId>/` |
| 知识库 | 侧边栏 | 同步 / 重建索引、检索、错误签名、接口索引、排查记录 | `agentboard.db` |
| 历史 | 侧边栏 | 查看写入快照、一键回滚 | `backups/` |
| 环境体检 | 侧边栏 | 检查 OpenCode、配置目录、项目、Node / pnpm、Playwright、Edge | 检查结果 |
| 设置 | 左下角 | OpenCode 配置目录、默认视口 | `config.json` |

> 历史页最多保留 200 个快照；Agent 的保存 / 删除有中文标签，Skill / Command 等显示原始操作名，回滚方式一致。

---

## 5. 数据与备份

### 5.1 数据目录

```text
D:\AgentBoardData\
├─ projects/<projectId>/{agents,skills,commands}/  # 项目级主副本
├─ project-overlay.json             # 当前项目复制到全局的清单
├─ overlay-backups/                 # 被项目级同名文件覆盖的全局文件
├─ skill-backups/                   # Skill 删除前备份
├─ migrations/                      # 同步导入快照
├─ agent-routes.json                # Agent Profile 生成的路由表
├─ backups/                         # 写入前快照
├─ tests/<runId>/                   # 测试执行截图
├─ logs/                            # agentboard / agent-router / api-doctor / browser-lab
├─ browser-profile/                 # 独立 Edge profile
├─ config.json                      # 设置、项目列表
├─ token                            # 本地 API token
└─ agentboard.db                    # 测试用例、执行记录、知识库
```

### 5.2 备份与恢复

- Agent / Skill / Command 写入前都会快照，失败自动回滚；
- 历史页 **回滚** 会按文件恢复到写入前状态并 reload；
- 项目级与全局同名文件冲突时，overlay 会备份全局文件，切走时恢复；
- 不要手动删除 `agentboard.db`，否则用例、执行记录和知识库一起丢；
- 项目目录删掉不会丢 AgentBoard 里的项目级配置，但会失去同步来源。

### 5.3 建议备份

```text
D:\AgentBoardData\agentboard.db
D:\AgentBoardData\projects\
D:\AgentBoardData\config.json
```

或直接用概览页 **导出数据** 生成 zip。

---

## 6. 命令速查

### 6.1 CLI

```powershell
# 启动 / 开发
.\scripts\client.ps1
.\scripts\dev.ps1

# 构建
.\scripts\build.ps1
.\scripts\build-client.ps1
.\scripts\rebuild.ps1

# 截图 / 文本诊断
D:\AgentBoard\scripts\api-diagnose.cmd "D:\path\error.png" --json
D:\AgentBoard\scripts\api-diagnose.cmd --text "POST /developApp/createApp 500" --json

# 指定项目 / 保存预检报告
D:\AgentBoard\scripts\api-diagnose.cmd --text "..." --project p-ca60d5d6
D:\AgentBoard\scripts\api-diagnose.cmd --text "..." --save --json

# 直接保存最终排查记录
backend\.venv\Scripts\python.exe -m agentboard save-note `
  --file D:\path\final.md --project p-ca60d5d6 --json

# 用源码 venv 重扫接口索引（打包客户端被安全软件拦截时）
.\scripts\scan-api-index.cmd --project p-fe6beebd
```

### 6.2 后端命令

```powershell
# 只启动 API
backend\.venv\Scripts\python.exe -m agentboard serve --port 8787

# 启动桌面窗口
backend\.venv\Scripts\python.exe -m agentboard gui --port 8787

# 后端测试
backend\.venv\Scripts\python.exe -m pytest -q
```

### 6.3 MCP 要点

- 统一前缀 `ab-*`，全部通过 stdio 启动；
- 可在 **环境体检 → OpenCode 集成 → 安装缺失 MCP** 一键安装；
- 包装器在 `scripts\agentboard-*-mcp.cmd`，`AGENTBOARD_HOME` 指向数据目录；
- `ab-checks` 只接受 `package.json` 已有脚本名，默认超时 180 秒、最长 600 秒；
- `ab-browser` 与桌面客户端共用 CDP 端口和 Edge profile。

完整 JSON 配置见 [README.md 的 MCP 服务](./README.md#mcp-服务)。

---

## 7. 每日 / 每周 checklist

**每天开始**

- [ ] 启动客户端，确认 8787 正常
- [ ] 概览确认 OpenCode 就绪、Doctor 无 error
- [ ] 项目页确认当前项目正确
- [ ] 项目内配置有变化时，访问 `#/sync` 先同步

**开发中**

- [ ] 改 Agent / Skill / Command 前先确认作用域和当前项目
- [ ] 保存前先 **校验**，看目标路径和警告
- [ ] 浏览器巡检只截接口报错页面，不把它当完整回归
- [ ] 关键流程写成测试用例，关键操作后加 `assert no-api-error`

**执行后**

- [ ] 看失败步骤、console、网络、截图
- [ ] 知识库检索相同错误，确认是否已有签名 / 修复
- [ ] 修复后重跑用例，标记错误签名 `fixed`
- [ ] 写一条排查记录（根因 / 修复）

**每周**

- [ ] 知识库同步一次
- [ ] 清理不再需要的测试用例和旧报告
- [ ] 检查历史快照，确认没有需要回滚的配置
- [ ] 关注接口索引是否因项目结构调整而漏扫

---

## 8. 常见问题

### Q1：Doctor 提示找不到 OpenCode CLI

确认终端里 `opencode --version` 可用；打包客户端确认 OpenCode 已安装并在 PATH；在 **设置** 里手动指定配置目录；重新打开客户端。

### Q2：保存 Agent 后提示 reload 失败

看弹窗里的 `opencode reload` 输出；常见原因是 frontmatter 不合法、同名文件被占用、OpenCode 正在运行冲突；保存失败会自动回滚；可在 **历史** 里确认回滚点。

### Q3：项目级 Agent 保存了但 OpenCode 里看不到

确认该项目是 **当前项目**；未激活时只保存到 AgentBoard，不会 overlay 到全局；切换项目后再看，并检查 `opencode debug agents`。

### Q4：项目目录不存在

项目记录和 AgentBoard 备份还在；重新挂载磁盘或恢复目录后编辑项目路径；目录不存在时不能切换为当前项目。

### Q5：Browser Lab 打不开 / 巡检失败

确认 Edge 已安装；CDP 端口没有被其他进程占用；关闭正在运行的共享浏览器后重试；看 `logs/browser-lab/<scanId>/scan.log`；提示“后端还是旧版本”时关闭客户端后重新运行 `scripts\client.ps1`。

### Q6：巡检没有截图

只有出现接口报错（4xx / 5xx / requestfailed）的页面才截图；截图失败会提示并写入 `scan.log`；普通 console 报错只记录事件，不一定截图。

### Q7：测试用例一直“执行中”

同一时间只允许一个用例执行；看当前步骤和错误；可点 **停止执行**；检查 Edge 是否被其他操作占用。

### Q8：自动登录失败

确认账号和密码都填了；有些系统需要先点“登录”再出现表单，工具会尝试登录页和登录链接，但不保证覆盖所有自定义登录；可在执行记录里看 `login.message`；必要时把登录步骤写进 DSL（不要把密码写进 DSL）。

### Q9：知识库搜不到

先点 **同步** 确认执行记录已入库；FTS5 trigram 中文最少 3 个字符，短词回退 `LIKE`；换更具体的关键词（接口路径、错误文本、页面 URL）；确认项目筛选没有选错。

### Q10：接口索引有接口但 0 个页面

常见于安全软件 / DLP 对未签名 exe 返回加密源码。客户端会保留旧索引；把 `AgentBoard.exe` 加入白名单，或用源码 venv 重扫：

```powershell
.\scripts\scan-api-index.cmd --project p-fe6beebd
```

### Q11：AI 生成 / 细化失败或超时

确认 OpenCode 默认模型可用；缩短描述后重试；看生成日志里的 `opencode run` 输出；测试用例 AI 细化最多 20 步、180 秒。

### Q12：命令 `/xxx` 不出现

确认命令已保存、命令 ID 正确、作用域和当前项目正确；保存后会执行 `opencode reload`；删除命令会同时删除 OpenCode 命令文件。

### Q13：切换项目后全局配置变了

这是 overlay 的预期行为：当前项目的项目级 Agent / Skill / Command 会复制到全局；上一个项目的副本会移除；被覆盖的全局同名文件会备份并在切走时恢复。不要同时手工修改全局同名文件。

### Q14：密码存在哪

测试用例密码用 Windows DPAPI 加密，存在 `agentboard.db`；Browser Lab 的账号密码只用于本次巡检，不落盘、不写日志；知识库入库前脱敏 JWT / token / password / cookie；原始 `test_run_events` 仍可能包含敏感字段，注意数据目录权限。

### Q15：Agent / Skill 打开后 Prompt 乱码 / 描述为空

通常不是文件内容丢失，而是运行中的客户端读到了缓存或安全软件返回的异常内容：

- Agents / Skills 页点 **刷新**，关闭后重新打开；
- Skill 出现「读取异常」时点 **尝试修复** 或 **修复全部**；
- 仍异常时重新保存，或去 **历史** 回滚到上一次正常版本；
- 反复出现时把 `AgentBoard.exe` 加入安全软件 / DLP 白名单；
- 尽量不要在 AgentBoard 运行期间用外部编辑器直接改 Markdown。

### Q16：同步扫描把已同步的 Skill 全部标成「修改」

通常是 DLP / 安全软件让打包客户端读到了加密文件流：项目里的 `SKILL.md` 是加密容器（比明文多 4096 字节），AgentBoard 副本是明文，两边哈希不一致。

- 重新扫描前确认没有其他程序正在写这些文件；
- 把 `AgentBoard.exe` 加入白名单，或改用 `backend\.venv` 运行后端再扫描；
- 不要直接点「执行导入」覆盖：导入会把密文容器复制进副本，AgentBoard 之后可能一直显示乱码；
- 需要核对真实差异时，用源码 venv 或受信任的 Python 读取后再比较。

---

## 9. 边界与注意事项

- 知识库是关键词检索（FTS5 trigram），还没有向量 / hybrid；
- 接口索引是静态分析，不执行项目；动态拼接 URL、复杂依赖可能漏；
- 全局组件可能没有路由，报告会标为“全局组件”；
- OCR 要求截图里有可读的接口路径 / Request URL / operationId，只有“请求失败”无法定位；
- 只有明确 `Status Code` / `HTTP 500` 才提取状态码，不会从 hex / 时间戳猜；
- Agent 代码修复默认 `edit: ask`，不会静默修改；
- `ab-impact` 是启发式分析，动态 URL、未登记用例或未映射页面可能漏报；
- `ab-checks` 只执行 `package.json` 中已有的脚本；
- `ab-browser` 与桌面客户端共用 CDP 端口和 Edge profile，同一时间只应有一个浏览器操作方；`ab-test` 同一时间只允许一个 run；
- 部分安全软件 / DLP 会影响打包客户端读取源码和 Skill，导致接口索引 0 页面、同步全部判为修改或页面乱码；优先加白或用源码 venv；
- 原始日志可能包含敏感字段；知识库入库时脱敏，但原始执行事件保留原文；
- 当前为 Windows 单用户本地应用，依赖 Edge、DPAPI 与固定数据目录。

---

## 附录：名词表

| 名词 | 含义 |
|---|---|
| 全局 Agent / Skill / Command | 写在 `~/.config/opencode` 下，所有项目共享 |
| 项目级 Agent / Skill / Command | 主副本在 `D:\AgentBoardData\projects\<id>\`，当前项目激活时 overlay 到全局 |
| overlay | 把当前项目副本复制到全局、切走时移除并恢复的机制 |
| 用例卡 | 知识库里的测试用例文档，包含名称、项目、URL、描述、步骤 DSL |
| 执行卡 | 知识库里的执行记录文档，包含 run 元数据、步骤、接口、异常信号、截图指针 |
| 错误签名 | URL、UUID、hex、长数字归一化后的错误文本，跨执行聚合 |
| 排查记录 | 人工或 Agent 写入的根因 / 修复 / 备注，存在 `kb_annotations` |
| 接口索引 | 从 Swagger / service / api / pages / router 静态分析出的“接口 → 页面 / 路由”映射 |
| 引用 | `run:<id>#step-<n>` 或 `doc:<id>#Lx-Ly`，用于把结论指回证据 |
| Browser Lab | Edge + CDP 的探索式巡检，只给接口报错页面截图 |
| api-doctor | 全局 Agent + 插件：截图 / curl → OCR / 解析 → 反查 → 预检 → 最小修复 |