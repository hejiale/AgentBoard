# AgentBoard

> 本地优先的 OpenCode Agent 工作台：管理多项目 Agent / Skill / Command，做页面与接口验证，并把执行记录、接口和排查经验沉淀成本地知识库。

**当前状态：v0.3.4 可运行版本（2026-12-04 更新）**

- 侧边栏「同步」入口暂时隐藏，页面仍可通过 `#/sync` 打开；
- Agent / Skill 增加读取异常检测（`corrupted` / `validFrontmatter` 标记）；Skills 支持「尝试修复」与从备份恢复；
- 同步导入后自动校验 Skill 文件流，异常时用项目源文件重写；
- 本地开发：`dev.ps1` 后端 `--reload` + Vite HMR，`client.ps1` 检测前端源码变更后自动重建；
- 设置页支持修改数据目录，并可直接打开数据 / 日志 / OpenCode 配置目录；顶栏新增运行日志抽屉；
- 侧栏底部显示后端版本与前端构建时间，便于识别旧包；
- 打包客户端在 DLP / 安全软件环境下的读文件问题已写入[已知限制](#已知限制)。

日常操作流程见 [USAGE.md](./USAGE.md)，产品评估与路线图见 [README-PRODUCT.md](./README-PRODUCT.md)。

---

## 快速开始

```powershell
# 安装依赖（后端含 OCR / MCP）
uv sync --project backend --all-extras
pnpm --dir frontend install

# 启动桌面客户端（前端源码有更新时自动重建）
.\scripts\client.ps1          # 或双击 scripts\client.bat

# 开发模式：后端 --reload + Vite HMR :5199，自动用 Edge 打开
.\scripts\dev.ps1

# 构建前端 / 打包独立 Windows 客户端
.\scripts\build.ps1
.\scripts\build-client.ps1

# 重编译并重启客户端（日常推荐）
.\scripts\rebuild.ps1         # 或双击 scripts\rebuild.bat

# 本地检查：后端测试 + 路由 fixture + 前端构建
.\scripts\check.ps1
```

数据目录读取顺序：`AGENTBOARD_HOME` → `%LOCALAPPDATA%\AgentBoard\launcher.json`（设置页写入）→ `D:\AgentBoardData`（D 盘存在时）→ `%LOCALAPPDATA%\AgentBoard`。设置页可以修改数据目录，重启后生效。

### 独立客户端

```text
dist-client\AgentBoard\AgentBoard.exe      # 桌面窗口
dist-client\AgentBoard\AgentBoardCLI.exe   # CLI / MCP stdio 控制台
```

- 整个 `dist-client\AgentBoard\` 目录一起拷贝，不要只拷 exe；
- 双击 `AgentBoard.exe` 启动，不需要 Python / Node / 源码目录；
- `AgentBoardCLI.exe` 由客户端、脚本包装器和 OpenCode 插件调用，不要手动双击；
- 如果 8787 上已经有 AgentBoard 后端，`AgentBoard.exe` 会直接复用并只打开窗口，不会重复起后端；启动等待最长 60 秒；
- Agent / Skill / reload 仍依赖本机 `opencode` CLI；
- 构建包含 Playwright + RapidOCR，目录约 400MB；代码更新后重新执行一次 `build-client.ps1`。

---

## 功能总览

| 模块 | 状态 | 说明 |
|---|---|---|
| 概览 | 已实现 | OpenCode、项目、Agent、Skill、备份、Doctor 摘要 |
| 项目 | 已实现 | 多项目增删改、当前项目、切换后自动 reload |
| 同步 | 已实现（入口隐藏） | 扫描项目内 Agent / Skill / Command，备份后导入 AgentBoard 项目副本；`#/sync` 可访问 |
| Agents | 已实现 | 全局 / 项目级、Profile、权限、模型、Skill 关联、预览与校验 |
| Agent 路由 | 已实现 | `agent-router` 按 Profile 规则 + `routePriority` 切换 Agent；规则单源生成到 `agent-routes.json`；支持图片 OCR 分类路由、路由评测样例与护栏目录入口 |
| Skills | 已实现 | 新建、AI 生成、远程导入、编辑、删除、中文描述、异常检测与修复 |
| Prompts | 已实现（入口隐藏） | 提示词片段、OpenCode 命令、变量、版本历史、命令目录写入；与 Skills / Agents 重叠，侧栏入口暂时隐藏，`#/prompts` 可访问 |
| 调试台 | 已实现 | Edge CDP、自动登录、同源页面巡检、接口报错截图 |
| 测试用例 | 已实现 | 步骤 DSL、AI 细化、批量执行、执行记录与截图 |
| 知识库 | 已实现 | 执行经验、错误签名、备注、FTS5 检索、接口索引；`check_runs` 与 Evidence Bundle（check / test / route / 备注） |
| 历史 | 已实现 | Agent / Skill / Command / 同步导入 / 删除 Skill 的备份与回滚 |
| 环境体检 | 已实现 | OpenCode、配置目录、项目目录、Node / pnpm、Playwright、MCP |
| 市场 / Packs | 规划 | 暂未实现 |

---

## 核心机制

### 项目与主副本

每个项目登记一个本地目录，并拥有独立的项目级副本：

```text
D:\AgentBoardData\projects\<projectId>\agents\
D:\AgentBoardData\projects\<projectId>\skills\
D:\AgentBoardData\projects\<projectId>\commands\
```

- 项目级 Agent / Skill / Command 的**主副本在 AgentBoard**，不写入项目目录；
- 只有 AgentBoard 还没有副本时才做一次初始导入，启动时不会用项目目录覆盖已有主副本；
- 当前项目激活时，把该项目副本复制到 `~/.config/opencode`；切换项目时移除上一个项目的副本，被覆盖的全局文件会备份并在切走时恢复；
- 项目目录只用于标识、`opencode` cwd 和导入来源，删除项目目录不会丢失 AgentBoard 备份；
- 切换项目后自动执行 `opencode reload`。

### 项目导入（同步）

导入来源：

```text
<project>/.opencode/agents/**/*.md
<project>/skills/**/SKILL.md
<project>/.opencode/skills/**/SKILL.md
<project>/.opencode/commands/**/*.md
<project>/commands/**/*.md
```

先扫描差异，展示「新增 / 描述变更 / 描述乱码 / 仅 AgentBoard 有 / 相同」，再执行导入。Agent / Skill 只比较 frontmatter 的 `description`：描述变了就先更新描述，再由 AI 在后台重新生成正文；描述乱码或缺失时跳过，不用乱码覆盖 AgentBoard 副本。Command 仍按文件内容比较。默认只新增和覆盖；删除仅 AgentBoard 有的条目需要单独勾选。所有覆盖和删除都会先备份到 `migrations/`，项目内原文件保留。

> 侧边栏入口暂时隐藏，直接访问 `http://127.0.0.1:8787/#/sync` 即可。描述乱码通常来自 Windows 文件流异常或 DLP 加密流，见[已知限制](#已知限制)。

### OpenCode 写入契约

| 产物 | 位置 | 校验 |
|---|---|---|
| Agent | `~/.config/opencode/agents/<id>.md` | `opencode debug agents` |
| Skill | `~/.config/opencode/skills/<id>/SKILL.md` | `opencode reload` |
| Command | `~/.config/opencode/commands/<id>.md` | `opencode reload` |
| MCP | `~/.config/opencode/opencode.jsonc` → `mcp.servers` | `opencode mcp list` |
| 项目级 | AgentBoard `projects/<id>/` 备份 | 切换项目时复制到全局 |

写入流程：`备份 → 临时文件 → os.replace → opencode reload → 校验 → 失败回滚`。

V2 字段约定：使用 `agents` / `commands` / `mcp.servers`；Agent 使用 `permissions` 数组；MCP 使用 `disabled: true`；`mcp.servers` 每项使用 `type: local | remote`；Agent body 就是 system prompt。

---

## 模块说明

### Agents

- 全局 / 项目级列表、筛选、新建、编辑、删除；
- 配置 `description / mode / model / color / steps / hidden / permissions`，关联全局或同项目 Skill；
- 保存时写入 Skill 权限和 system prompt 中的「可用 Skills」区块，保存前预览 Markdown；
- 保存后执行 `opencode reload` + `opencode debug agents`，校验失败自动回滚；
- Agent Profile：`capabilities / triggers / allowPaths / denyPaths / owner / version`，存同目录 `<id>.agentboard.json`，不写入 OpenCode frontmatter；
- 保存时自动生成路由表；支持路由预览（命中 Agent、原因、拦截、冲突）和最近 50 条路由记录；
- 路由决策只由 `agent-router` 执行，`opencode-api-doctor` 只做 OCR / 诊断 / prompt 注入；
- 保存校验：路由冲突、权限冲突、高风险权限、prompt 过长、疑似敏感信息、Skill 运行时缺失。

### Skills

- 全局 / 项目级列表；本地新建 `SKILL.md`；AI 生成 / 优化正文；
- 远程导入：GitHub 目录 / 文件、原始 `SKILL.md`、zip / tar.gz；
- 编辑、删除、中文描述 `description_zh`，记录路径、来源、hash、备份；
- 读取异常检测：`corrupted` / `validFrontmatter` 标记，支持「尝试修复」、从备份或项目源恢复；
- 切换项目时同步当前项目副本到全局。

### Prompts（片段与命令）

> 侧边栏入口暂时隐藏，直接访问 `http://127.0.0.1:8787/#/prompts` 仍可使用；后端接口与既有数据保留，后续可合并进 Skills 或按需恢复入口。

- 两类 Prompt：`snippet` 支持 `{{variable}}`；`command` 对应 `/command-id`；
- 命令 frontmatter 支持 `description / agent / model / subagent`，正文可用 `$ARGUMENTS`；
- 自动提取变量、估算 tokens、保存版本历史并支持恢复；
- 命令 ID 创建后不可修改，作用域 / 项目不能移动；
- 保存命令时写入对应目录，写入前备份，写入后 reload，失败回滚；删除命令同时删除 OpenCode 命令文件。

### Browser Lab（调试台）

固定使用 Microsoft Edge（独立 profile + CDP）：

- 打开页面、自动登录；输入入口 URL 和账号密码后巡检同源链接；
- 采集 console、pageerror、4xx / 失败请求，只为接口报错页面截图；
- 截图写入所选项目，日志与报告写入 AgentBoard 数据目录；
- 报告：`logs/browser-lab/<scanId>/report.json`、`report.md`、`scan.log`。

### 测试用例

- 按项目维护名称、页面 URL、账号密码、描述、标签 / 套件、步骤 DSL；
- 支持 AI 细化执行流程、按标签筛选、批量执行、重跑失败项；
- 「立即执行」打开 Edge、自动登录、按步骤执行并写入 SQLite：
  - `test_runs`：状态、耗时、错误、页面、登录；
  - `test_run_steps`：每步动作、状态、耗时、错误；
  - `test_run_events`：console / pageerror / http / requestfailed；
  - `test_run_artifacts`：截图路径与 hash；
- 截图目录：`D:\AgentBoardData\tests\<runId>\`；密码使用 Windows DPAPI 加密。

步骤示例：

```text
goto /path
wait 800
click text=添加
fill css=#name 测试应用
assert text=创建应用成功
assert no-api-error
screenshot
```

### 本地知识库

知识库与测试执行记录共用 `agentboard.db`，完全本地。原始日志保留在执行记录表，知识库存蒸馏后的证据、引用和排查结论。

- 表：`kb_collections`、`kb_documents`、`kb_chunks`、`kb_chunks_fts`、`kb_error_signatures`、`kb_run_signatures`、`kb_annotations`、`kb_meta`、`kb_api_endpoints`、`kb_api_pages`、`kb_api_configs`、`kb_api_scan_runs`；
- 入库：执行结束自动 `index_run`，或知识库页「同步 / 重建索引」；一步一个 chunk，引用到 `run:<id>#step-<n>`；
- 蒸馏：保留 `console error/warning`、`pageerror`、`http >= 400`、`requestfailed`；从 `signStr /path`、URL 提取请求接口；
- 错误签名：URL、UUID、hex、长数字归一化，跨 run 聚合，重复同步不重复计数；
- 检索：FTS5 + trigram（中文最少 3 字符，少于 3 字符回退 `LIKE`），BM25 排序，按项目 / 来源 / 状态 / 步骤动作 / runId 过滤；
- 脱敏：JWT、Authorization、token / password / secret / signStr、cookie 写入前替换。

### 接口索引

把项目源码里的「接口定义 → API 包装 → 页面 import / store action → 路由」连起来，支持 swagger 和 service 文件两种来源，默认识别 bw-web monorepo 和单个 app，并支持网关前缀归一（`/api/base/baseUser/login → /baseUser/login`）。

默认扫描目录：`apps/*/src/api`、`apps/*/src/pages`、`apps/*/src/components`、`apps/*/src/store`、`packages/network/src/services`、`packages/network/src/swagger` 等；「接口索引」页默认只显示有关联页面的接口。

用源码重新扫描接口索引：

```powershell
.\scripts\scan-api-index.cmd --project p-fe6beebd
```

### 截图 OCR 与 api-doctor

在 OpenCode 会话里附带接口报错截图，或粘贴 curl / `Request URL` / `Status Code` 文本，`opencode-api-doctor` 插件会自动：

1. 本地 RapidOCR 识别截图，或解析文本；
2. 提取 method / path / status，处理网关前缀与 curl `--data-raw`；
3. 反查接口索引，得到页面文件和路由；
4. 查知识库相似失败、错误签名、已知修复；
5. 保存排查记录并把预检结果注入当前 prompt；
6. 由 `agent-router` 决定是否切到 `api-doctor`。

插件位置：`D:\AgentBoard\integrations\opencode-api-doctor\`；两个插件共享 `integrations\opencode-shared\runtime.mjs`（数据目录解析、路由匹配、CLI 调用，更新插件时不要漏掉该目录）；日志：`D:\AgentBoardData\logs\opencode-api-doctor.log`。自动保存未触发时，可在 OpenCode 里执行 `/ab-save`。

---

## MCP 服务

所有服务通过 stdio 启动，包装器在 `scripts\agentboard-*-mcp.cmd`，统一前缀 `ab-*`。

| 服务 | 工具 | 副作用 |
|---|---|---|
| `ab-kb` | `kb_search` / `kb_read` / `kb_outline` / `kb_sources` / `kb_run` / `kb_api_lookup` / `kb_similar_failures` / `kb_known_fix` / `kb_evidence_bundle` / `kb_ocr_screenshot` / `kb_ocr_text` / `kb_save_note` | 仅 `kb_save_note` 写入排查记录 |
| `ab-test` | `test_list_cases` / `test_get_case` / `test_list_runs` / `test_get_run` / `test_latest_run` / `test_start_run` / `test_wait_run` / `test_stop_run` | 启动真实 Edge、执行用例 |
| `ab-impact` | `impact_api` / `impact_page` / `impact_service` / `impact_test` / `impact_run` / `impact_search` | 只读 |
| `ab-checks` | `checks_list` / `checks_run` / `checks_guardrails` | 执行 `package.json` 中已有脚本；`checks_run` 返回 `checkRunId` 与结构化 `failures` |
| `ab-browser` | `browser_status` / `browser_open` / `browser_snapshot` / `browser_events` / `browser_close` | 打开共享 Edge、截图 |

安装方式：环境体检 → OpenCode 集成 → 安装缺失 MCP（安装前备份配置，已存在的服务跳过）。手动安装示例：

```powershell
opencode mcp add ab-kb --global `
  --env AGENTBOARD_HOME=D:\AgentBoardData `
  -- "D:\AgentBoard\scripts\agentboard-mcp.cmd"
opencode mcp list
```

`ab-checks` 只接受 `package.json` 中的脚本名，不接受任意 shell 命令；`checks_run` 默认超时 180 秒、最长 600 秒。每次执行写入 `check_runs`，可在 `GET /api/checks/runs`、`GET /api/evidence/bundle` 或 `kb_evidence_bundle` 中查看；`api-doctor` 保存最终记录时自动附加最近验证证据（`save-note --with-evidence`）。

Agents 页新增「路由评测」与「护栏目录」：前者用 `AgentBoardData/agent-routes.fixtures.json` 回归 `agent-routes.json` 的准确率（API：`POST /api/agents/routes/evaluate`）；后者展示 `api-conventions` / `style-guard` 对应的全局 ESLint `agent-guard` 规则与覆盖 app（API：`GET /api/guardrails`）。

全局护栏不写入项目仓库：规则源由 AgentBoard 维护在 `~/.config/opencode/guardrails/agent-guard.cjs`（源码位于 `integrations/agent-guard/`），`checks_run('lint')` 会用 ESLint `--config` 叠加 `overlay.config.cjs` 到各 app 自身配置上，项目内保持原有 `eslint.config.*` 不变。

---

## 目录结构

```text
AgentBoard/
├─ backend/
│  ├─ agentboard/
│  │  ├─ app.py                 # FastAPI 工厂 / token / 静态托管
│  │  ├─ main.py                # serve / gui / api-diagnose / save-note / api-index-scan
│  │  ├─ config.py              # 数据目录、token、项目注册
│  │  ├─ mcp_*.py               # ab-kb / ab-test / ab-impact / ab-checks / ab-browser
│  │  ├─ api/                   # system / projects / agents / prompts / history / browser / test_cases / knowledge / api_index / ocr / impact / checks / integrations
│  │  └─ services/              # opencode / skills / prompts / backup / browser / test_* / knowledge / api_index / ocr / impact / checks ...
│  ├─ tests/                    # pytest
│  └─ pyproject.toml
├─ frontend/                    # React 19 + Vite 8 + antd 6 + Tailwind 3
├─ integrations/
│  └─ opencode-api-doctor/      # 截图 / curl 自动触发 api-doctor
├─ packaging/                   # PyInstaller 入口与构建脚本
├─ scripts/                     # client / dev / build / rebuild / check / MCP 包装器
└─ README.md
```

数据目录：

```text
D:\AgentBoardData\
├─ projects/<projectId>/{agents,skills,commands}/  # 项目级主副本
├─ project-overlay.json        # 当前项目复制到全局的清单
├─ overlay-backups/            # 被项目级同名文件覆盖的全局文件
├─ skill-backups/              # Skill 删除前备份
├─ migrations/                 # 同步导入快照
├─ agent-routes.json           # Agent Profile 自动生成的路由表
├─ backups/                    # 写入前快照
├─ tests/<runId>/              # 测试执行截图
├─ logs/                       # agentboard / agent-router / api-doctor 日志
└─ agentboard.db               # 测试用例、执行记录、知识库
```

---

## 配置与依赖

主要依赖：FastAPI / Uvicorn / Pydantic / httpx / PyYAML、Playwright（Edge 自动化）、`rapidocr-onnxruntime`（本地 OCR）、`opencv-python-headless`、`mcp>=2.3.0`、pywebview（可选 GUI）。

设置页可配置：数据目录、OpenCode 配置目录、CDP 端口、默认视口，并提供打开数据 / 日志 / OpenCode 配置目录的入口；项目目录在「项目」页管理。顶栏「日志」按钮可查看 `agentboard.log`、`opencode-api-doctor.log`、`agent-router.log`。

后端 REST API 统一挂在 `/api` 下，除 `/api/session`、`/api/health` 外都需要请求头 `x-agentboard-token`。

---

## 测试

```powershell
backend\.venv\Scripts\python.exe -m pytest -q
node scripts\test-agent-router.mjs
pnpm --dir frontend build
```

当前：**154 个后端用例**、**24 个路由 fixture**，前端 `tsc -b && vite build` 通过。

覆盖范围：Agent / Skill / Command 写入、校验、回滚、项目切换与 overlay；Prompt CRUD、变量、版本恢复；测试用例与执行记录；知识库入库 / 检索 / 错误签名；接口索引；影响面与 checks；OCR；Agent Profile、路由表、路由预览与最近路由；Skills 读取异常检测与修复。

---

## 已知限制

- 知识库是关键词检索（FTS5 trigram），尚未接入向量 / hybrid；
- 接口索引是静态分析，不执行项目；动态拼接 URL、复杂依赖可能漏；
- 全局组件可能没有路由，会标为「全局组件」；
- 截图必须包含可读的接口路径 / Request URL / operationId，只有「请求失败」无法定位；
- Agent 代码修复默认 `edit: ask`，不会静默修改；
- 原始 `test_run_events` 保留原文，KB 入库时才脱敏；
- `ab-impact` 是基于接口索引和文本匹配的启发式分析；`ab-checks` 只执行 `package.json` 已有脚本；`ab-browser` 与桌面客户端共用 CDP 端口，同一时间只应有一个操作方；
- **DLP / 安全软件**：部分环境会对未签名 exe 返回加密文件流，导致打包客户端把明文 Skill 判为「修改」、页面显示乱码或接口索引只看到 0 个页面。处理方式：把 `AgentBoard.exe` 加入白名单，或改用源码 venv 运行后端 / 用 `scripts\scan-api-index.cmd` 重扫；Skills 页可对异常项执行「尝试修复」并从备份恢复。
- 当前为 Windows 单用户本地应用，依赖 Edge、DPAPI 与固定数据目录。

---

## 后续规划

| 方向 | 内容 |
|---|---|
| 知识库 | 向量 / hybrid 检索、jieba、评测集、文档 / 源码入库 |
| Agent | 行为评测、生命周期治理、权限硬边界、Skill 版本 / 影响图 |
| 接口索引 | 增量扫描、动态路由、更多框架 adapter |
| 运行闭环 | 同用例失败 → 通过时自动标记 fixed；跨用例 / 页面级验证待补 |
| 工程化 | Pack 导入导出、模型配置、MCP 管理界面、市场搜索、Dev Cockpit |

---

## 安全

- 默认本地单用户，不上云；密码 / 密钥不写入前端日志；
- 测试用例密码使用 Windows DPAPI；KB 入库前脱敏 JWT / token / password / cookie；
- Agent / Skill / Command 写入前备份，失败回滚；
- `ab-kb` / `ab-impact` 只读，仅 `kb_save_note` 允许写排查记录；
- `ab-test` 会执行真实用例，`ab-checks` 会执行项目脚本，`ab-browser` 会打开真实页面，调用前确认副作用；
- 截图 OCR 默认本地完成，不上传图片。