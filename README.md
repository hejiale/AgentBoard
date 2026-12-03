# AgentBoard

> 面向 OpenCode 的本地「配置与内容工作台」：管理多项目 Agent / Skill、执行浏览器自测与测试用例，并把执行记录、接口和排查经验沉淀成本地知识库。

**当前状态：v0.3.4 可运行版本（2026-12-03，单一路由决策、最近路由记录、数据导出与可重复重建）。**

本次更新：

- Agents 增加 Agent Profile v1（capabilities / triggers / allowPaths / denyPaths / owner / version）、路由预览、自动生成 `agent-routes.json` 与定义校验；
- 路由决策收口到 `agent-router`：`opencode-api-doctor` 只做诊断与注入，不再自己切换 Agent；
- Agents 页增加“最近路由”记录，Overview 增加“一键导出数据”；
- 新增 `scripts/rebuild.ps1`：关闭客户端 → 构建 → 原子/覆盖部署 → 启动 → 健康检查；
- 启动时不再用项目目录静默覆盖 AgentBoard 主副本；
- 「同步」改为单项目、先扫描差异、可选覆盖 / 删除的导入流程；
- 顶栏常驻当前项目选择器；
- 「调试台」进入侧边栏，并支持从巡检页面创建测试用例；
- 执行记录增加重跑、查知识库、处理错误签名、复制 api-doctor 提示、影响面、跑检查；
- 测试用例支持标签 / 套件、批量执行、重跑失败；
- 环境体检增加 MCP / 插件状态与缺失 MCP 安装；
- 插件与脚本去掉部分硬编码路径，支持非 `D:\AgentBoard` 安装；
- 清理重复文件与未使用代码：移除 `config_copy.py`、`agents_copy.py` 等副本，删除后端未引用符号、前端未使用类型与 `dayjs` 依赖。

已实现：

- 多项目目录、项目级 Agent / Skill / Command 备份与切换同步；
- Agent / Skill 新建、编辑、AI 生成、远程导入、校验与回滚；
- Prompt 片段与 OpenCode 命令：变量、版本历史、命令 frontmatter、保存后写命令目录并 reload；
- Edge + CDP 浏览器调试台；
- 测试用例与步骤执行，步骤 / console / network / 截图写入 SQLite；
- 本地知识库：执行卡、错误签名、排查记录、FTS5 检索；
- 项目接口 → 调用页面 / 路由索引；
- 截图 OCR / curl 文本 → 接口 → 页面 → 诊断；
- MCP：`ab-kb`、`ab-test`、`ab-impact`、`ab-checks`、`ab-browser`；
- 全局 `api-doctor` Agent、项目级 `bw-api` / `bw-ui` Agent、`agent-router` 自动路由插件。

暂未实现：向量检索、Pack 导入导出、模型配置、Dev Cockpit、影响图、完整 MCP 管理界面（当前提供状态检查与缺失 MCP 安装）、市场搜索与版本更新。见 [后续规划](#13-后续规划)。

**日常使用**：从启动、选项目、配置 Agent / Skill、浏览器自测、测试用例、知识库到 OpenCode 排障的完整流程，见 [USAGE.md](./USAGE.md)。

---

## 快速开始

```powershell
# 安装依赖（后端含 OCR / MCP）
uv sync --project backend --all-extras
pnpm --dir frontend install

# 启动桌面客户端（首次会自动构建前端）
.\scripts\client.ps1
# 也可以双击 scripts\client.bat

# 开发模式：后端 :8787 + Vite :5199，并自动用 Edge 打开
.\scripts\dev.ps1

# 只构建前端
.\scripts\build.ps1

# 打包独立 Windows 客户端（一次构建，之后双击 exe）
.\scripts\build-client.ps1

# 重编译并重启客户端（推荐日常使用）
.\scripts\rebuild.ps1
# 也可以双击 scripts\rebuild.bat

# 本地检查：后端测试 + 路由 fixture + 前端构建
.\scripts\check.ps1
```

默认数据目录：`D:\AgentBoardData`，可用 `AGENTBOARD_HOME` 覆盖。

```powershell
# 后端测试
backend\.venv\Scripts\python.exe -m pytest -q

# 前端构建
pnpm --dir frontend build
```

### 独立客户端

```text
dist-client\AgentBoard\AgentBoard.exe
```

- 整个 `dist-client\AgentBoard\` 目录一起拷贝，不要只拷 exe；
- 双击 exe 启动，不需要 Python / Node / 源码目录；
- `AgentBoard.exe` 是桌面窗口，`AgentBoardCLI.exe` 是内置的 CLI / MCP 控制台程序；MCP 包装器在 `scripts\` 下；
- `AgentBoardCLI.exe` 由客户端、包装器和 OpenCode 插件自动调用，**不要手动双击**；直接启动桌面应用请用 `AgentBoard.exe`；
- MCP 由内置 `AgentBoardCLI.exe` 提供，不再依赖 `backend\.venv`；同时仍需本机安装 `opencode` CLI；
- 默认使用已有的 `D:\AgentBoardData`，也可设置 `AGENTBOARD_HOME`；
- 构建包含 Playwright + RapidOCR，目录约 400MB；
- 代码更新后重新运行一次 `build-client.ps1`；日常使用只需运行 exe；
- 重新构建前先关闭正在运行的客户端，避免 DLL 被占用；
- Agent / Skill / reload 相关功能仍调用本机 `opencode` CLI。

---

## 功能总览

| 模块 | 状态 | 说明 |
|---|---|---|
| 概览 | 已实现 | OpenCode / 项目 / Agent / Skill / 备份 / Doctor 摘要 |
| 项目 | 已实现 | 多项目增删改、当前项目、切换后自动 reload |
| 同步 | 已实现 | 扫描项目内 Agent / Skill / Command，备份后同步到 AgentBoard 项目副本 |
| Agents | 已实现 | 全局 / 项目级、权限、模型、Skill 关联、预览 / 保存 / 删除 |
| Agent 路由 | 已实现 | `agent-router` 按输入切换 `bw-api` / `bw-ui` / `api-doctor`；规则由 Agent Profile 自动生成到 `AgentBoardData/agent-routes.json` |
| 最近路由 | 已实现 | Agents 页查看最近 50 次实际路由决策、命中 Agent、原因、图片标记 |
| 数据导出 | 已实现 | Overview 一键导出配置、DB、项目副本和全局 OpenCode 配置为 zip |
| Skills | 已实现 | 新建、AI 生成、远程导入、编辑、删除、中文描述 |
| Prompts | 已实现 | 提示词片段、OpenCode 命令、变量、版本历史、命令目录写入 |
| 调试台 | 已实现 | Edge CDP、自动登录、同源页面巡检、接口报错截图 |
| 测试用例 | 已实现 | 步骤 DSL、AI 细化、立即执行、执行记录与截图 |
| 知识库 | 已实现 | 执行经验、错误签名、备注、FTS5 检索、接口索引 |
| 截图排障 | 已实现 | OpenCode 插件自动 OCR / 反查 / 保存；`api-doctor` Agent |
| MCP | 已实现 | `ab-kb` / `ab-test` / `ab-impact` / `ab-checks` / `ab-browser` |
| 历史 | 已实现 | Agent / Skill / Command / 同步导入 / 删除 Skill 的备份列表与一键回滚 |
| 环境体检 | 已实现 | OpenCode、配置目录、项目目录、Node / pnpm、Playwright |
| 运行闭环 | 部分实现 | 同用例通过时自动验证并标记错误签名 fixed；跨用例 / 页面级验证待补 |
| 市场 / Packs | 规划 | 见后续规划 |

---

## 1. 项目与 OpenCode 同步

每个项目登记一个本地目录，并拥有独立的项目级 Agent / Skill 备份：

```text
D:\AgentBoardData\projects\<projectId>\agents\
D:\AgentBoardData\projects\<projectId>\skills\
D:\AgentBoardData\projects\<projectId>\commands\
```

默认数据目录为 `D:\AgentBoardData`（`scripts/*.ps1`）；直接运行后端时使用 `AGENTBOARD_HOME`，未设置时回退到 `%LOCALAPPDATA%\AgentBoard`。

语义：

- 项目级 Agent / Skill / Command 的**主副本**在 AgentBoard，不写入项目目录；
- 启动时不会再用项目目录文件覆盖已有主副本；只有 AgentBoard 还没有任何副本时做一次初始导入；
- 当前项目激活时，把该项目副本复制到 `~/.config/opencode`；
- 切换项目时移除上一个项目的副本；被覆盖的同名全局文件会备份，切走时恢复；
- 项目目录只用于标识、`opencode` cwd 和导入来源，删除项目目录不会丢失 AgentBoard 备份；
- 切换项目后自动执行 `opencode reload`。

「同步」页按项目导入，先扫描差异再执行：

```text
<project>/.opencode/agents/**/*.md
<project>/skills/**/SKILL.md
<project>/.opencode/skills/**/SKILL.md
<project>/.opencode/commands/**/*.md
<project>/commands/**/*.md
```

导入前先展示差异：新增 / 修改 / 仅 AgentBoard 有 / 相同。默认只新增和覆盖，删除仅 AgentBoard 有的条目需要单独勾选；所有覆盖和删除都会先备份到 `migrations/`。项目内原文件保留。

---

## 2. Agents

- 全局 / 项目级列表与筛选；
- 新建 / 编辑 / 删除；
- 配置 `description / mode / model / color / steps / hidden / permissions`；
- 关联全局或同项目 Skill；
- 保存时自动写入 skill 权限和 system prompt 中的「可用 Skills」区块；
- 保存前预览 Markdown，保存后执行 `opencode reload` + `opencode debug agents` 校验；
- 校验失败自动回滚；
- 内置模板：`bw-fe`、`bw-ui`、`bw-fe-review`、`bw-fe-i18n`、`api-doctor`；
- Agent Profile：`capabilities / triggers / allowPaths / denyPaths / owner / version`，存 sidecar `<id>.agentboard.json`，不写入 OpenCode frontmatter；
- 保存时自动生成 `D:\AgentBoardData\agent-routes.json`；
- 校验增强：路由冲突、权限冲突、prompt 过长、疑似敏感信息、Skill 运行时缺失；路由冲突基于内置样例集，不是完整的正则交集证明；
- 路由预览：输入一段需求，显示命中 Agent、原因、是否被拦截、是否存在冲突；
- 最近路由：查看最近 50 次实际路由决策，排查“为什么切到了这个 Agent”；
- 路由决策只由 `agent-router` 执行；`opencode-api-doctor` 只做 OCR / 诊断 / prompt 注入。

---

## 3. Skills

- 全局 / 项目级列表；
- 本地新建 `SKILL.md`；
- AI 生成 / 优化正文；
- 远程导入：GitHub 目录 / 文件、原始 `SKILL.md`、zip / tar.gz；
- 编辑、删除、中文描述 `description_zh`；
- 路径与来源、hash、备份；
- 切换项目时同步当前项目副本到全局。

---

## 3.1 Prompts（片段与命令）

- 全局 / 项目级 Prompt，两类：
  - `snippet`：可复用提示词片段，支持 `{{variable}}`；
  - `command`：写入 OpenCode 命令目录的 Markdown 模板，对应 `/command-id`；
- 命令 frontmatter 支持 `description / agent / model / subagent`，正文就是 prompt 模板（可用 `$ARGUMENTS`）；
- 自动提取 `{{variable}}`、估算 tokens、保存版本历史并支持恢复；
- 命令 ID 创建后不可修改；作用域 / 项目也不能在创建后移动；
- 保存命令时：
  - 全局命令 → `~/.config/opencode/commands/<id>.md`；
  - 项目命令 → `D:\AgentBoardData\projects\<id>\commands\<id>.md`，当前项目激活时覆盖到全局；
  - 写入前备份，写入后 `opencode reload`，失败自动回滚；
- 删除命令会同时删除 OpenCode 命令文件；
- API：
```text
GET    /api/prompts               ?scope&projectId&kind&keyword
POST   /api/prompts
GET    /api/prompts/{id}
PUT    /api/prompts/{id}
DELETE /api/prompts/{id}
GET    /api/prompts/{id}/versions
POST   /api/prompts/{id}/versions/{versionId}/restore
POST   /api/prompts/{id}/apply
```

---

## 3.2 Agent 部署（v0.2）

AgentBoard 只负责配置与部署：在 Agents 页保存后，Markdown 会立即写入 OpenCode 配置并执行 reload，之后直接在 OpenCode 里调用该 Agent。

- AgentBoard 不提供独立的运行入口，也不创建 worktree / 分支；
- Agent 的权限由 Markdown frontmatter 中的 `permissions` 控制，遵循 OpenCode 的权限规则；
- `agent-router` 是唯一的 Agent 路由决策者，默认顺序为 `bw-api` → `bw-ui` → `api-doctor`；
- `opencode-api-doctor` 只做 OCR / 诊断 / prompt 注入，不再自己 `switchAgent`；
- 路由表由 Agent Profile 的 `triggers` 自动生成到 `D:\AgentBoardData\agent-routes.json`；文件缺失或非法时使用内置规则；
- Agent Profile 存在 Agent 同目录的 `<id>.agentboard.json`，不进入 OpenCode frontmatter；
- 需要执行任务时，在 OpenCode 会话里选择对应的 Agent。

---

## 4. Browser Lab（调试台）

固定使用 Microsoft Edge（独立 profile + CDP）：

- 打开页面、自动登录；
- 输入入口 URL 和账号密码后巡检同源链接；
- 采集 console、pageerror、4xx / 失败请求；
- 只为接口报错页面截图；
- 截图写入所选项目，日志与报告写入 AgentBoard 数据目录；
- 报告：`logs/browser-lab/<scanId>/report.json`、`report.md`、`scan.log`。

---

## 5. 测试用例

按项目维护用例：

- 名称、页面 URL、账号密码、描述、标签 / 套件、步骤 DSL；
- 支持 AI 细化执行流程；
- 「立即执行」会打开 Edge、自动登录、按步骤执行；
- 支持按标签筛选、批量执行当前列表、重跑失败项；
- 执行记录顶部提供重跑、查知识库、处理错误签名、复制 api-doctor 提示、影响面、跑检查；
- 执行后写入 SQLite：
  - `test_runs`：状态、耗时、错误、页面、登录；
  - `test_run_steps`：每步动作、状态、耗时、错误；
  - `test_run_events`：console / pageerror / http / requestfailed；
  - `test_run_artifacts`：截图路径与 hash；
- 截图目录：`D:\AgentBoardData\tests\<runId>\`；
- 密码使用 Windows DPAPI 加密。

支持的步骤动作：

```text
goto /path
wait 800
click text=添加
fill css=#name 测试应用
assert text=创建应用成功
assert no-api-error
screenshot
```

---

## 6. 本地知识库

知识库与测试执行记录共用 `agentboard.db`，完全本地。原始日志保留在执行记录表；知识库存蒸馏后的证据、引用和排查结论。

### 6.1 数据表

| 表 | 作用 |
|---|---|
| `kb_collections` | 每个项目一个「执行经验」集合 |
| `kb_documents` | 用例卡、执行卡、排查记录 |
| `kb_chunks` | 可检索片段，带 run / step / heading / 行号 |
| `kb_chunks_fts` | FTS5 external content，默认 trigram |
| `kb_error_signatures` | 归一化错误签名、根因、修复、状态 |
| `kb_run_signatures` | 执行 ↔ 签名关联，按 run 去重计数 |
| `kb_annotations` | 人工 / Agent 排查记录 |
| `kb_meta` | 分词器、last_sync_at |
| `kb_api_endpoints` | 项目接口索引 |
| `kb_api_pages` | 接口 → 页面 / 路由 |
| `kb_api_configs` | 每个项目的接口扫描配置 |
| `kb_api_scan_runs` | 接口扫描历史 |

### 6.2 入库规则

- 触发：测试执行结束自动 `index_run`；知识库页「同步」「重建索引」；首次启动且 KB 为空时自动回填；
- 用例卡：名称、项目、URL、账号、描述、步骤 DSL；
- 执行卡：run 元数据、全部步骤、请求接口、聚合异常信号、截图指针；
- 一步一个 chunk，引用精确到 `run:<id>#step-<n>`；
- 事件蒸馏：保留 `console error/warning`、`pageerror`、`http >= 400`、`requestfailed`；普通 log/info/debug 丢弃；
- 请求接口：从 `signStr /path`、URL 中提取路径，便于接口反查执行记录；
- 错误签名：URL、UUID、hex、长数字归一化；跨 run 聚合，重复同步不重复计数；
- 脱敏：JWT、Authorization、token/password/secret/signStr、cookie 写入 KB 前替换；
- 幂等：文档按 `content_hash` 跳过未变化内容；重建时先清空作用域再生成。

### 6.3 检索

- 默认 FTS5 + trigram，中文子串匹配（最少 3 字符）；
- 少于 3 字符回退 `LIKE`；
- 过滤：项目、集合、来源类型、执行状态、步骤动作、runId；
- 排序：BM25 + 失败 / 异常、排查记录、失败执行加权；
- 返回 `run:<id>#step-<n>` 或 `doc:<id>#Lx-Ly` 引用；
- 错误签名页：跨执行聚合次数、最近出现、涉及执行数，可记录根因 / 修复 / 状态。

### 6.4 知识库与相关 API

```text
GET  /api/kb/stats
GET  /api/kb/collections
POST /api/kb/sync                 { projectId?, full? }
GET  /api/kb/search               ?q&projectId&collectionId&sourceType&status&stepAction&runId&limit
GET  /api/kb/documents            ?projectId&sourceType&limit
GET  /api/kb/documents/{id}
GET  /api/kb/errors               ?projectId&status&kind&q&limit
PUT  /api/kb/errors/{id}          { status?, rootCause?, fix?, verifiedRunId? }
GET  /api/kb/annotations          ?runId
POST /api/kb/annotations          { runId, kind, content, author? }

POST /api/projects/sync/preview   { projectId? }
POST /api/projects/sync           { projectId?, overwrite?, prune? }
GET  /api/impact/run              ?runId
GET  /api/impact/api              ?query&projectId&method&limit
GET  /api/impact/page             ?pageFile&projectId&limit
GET  /api/impact/service          ?service&projectId&limit
GET  /api/impact/search           ?query&projectId&limit
GET  /api/impact/test             ?caseId
GET  /api/checks                  ?projectId
POST /api/checks/run              { preset, projectId?, timeoutSeconds? }
GET  /api/integrations
POST /api/integrations/mcp/install { names?: string[] }
POST /api/ocr/diagnose            { projectId?, text?, imagePath?, imageBase64?, filename? }
POST /api/ocr/save                { projectId?, markdown, title?, runId? }
POST /api/agents/route-preview    { text, projectId? }
POST /api/agents/routes/rebuild
GET  /api/agents/routes/recent    ?limit
GET  /api/export                  # 本地备份 zip
```

### 6.5 接口索引

把项目源码里的「接口定义 → API 包装 → 页面 import / store action → 路由」连起来：

```text
swagger.json
  → method / path / operationId / summary
service 文件（无 Swagger 时）
  → @request METHOD:/path
src/api/*.ts
  → service 实例 + 导出包装函数
pages + components
  → import { listApp } from '@/api'
store
  → login: async () => baseLogin(...)
  → 页面 state.login / getState().login
router
  → path: '/apps' / path={PAGE_PATHS.X} / `/${PAGE_PATHS.X}`
```

功能：

- 按项目配置扫描目录；
- 默认适配 bw-web monorepo 和单个 app；
- 单个 app 会自动向上找 `pnpm-workspace.yaml` / `packages/network`，`service / swagger` 从 workspace 根补扫；
- 支持网关前缀归一：`/api/base/baseUser/login → /baseUser/login`；
- 「接口索引」页默认只显示有关联页面的接口；可用 `withPages=false` 查全部；
- 搜索支持粘贴完整 URL / `METHOD /path?x=1`。

默认配置：

| 字段 | 默认值 |
|---|---|
| `apiDirs` | `apps/*/src/api`、`src/api` |
| `pageDirs` | `apps/*/src/pages`、`apps/*/src/components`、`src/pages`、`src/components` |
| `storeDirs` | `apps/*/src/store`、`src/store` |
| `serviceDirs` | `packages/network/src/services`、`src/services`、`src/api` |
| `swaggerDirs` | `packages/network/src/swagger`、`swagger`、`src/swagger` |
| `routerFiles` | `apps/*/src/router/*.tsx` 等 |
| `exclude` | `node_modules / dist / build / .turbo / .git …` |

API：

```text
GET  /api/kb/api-index/config     ?projectId
PUT  /api/kb/api-index/config     { projectId, config }
POST /api/kb/api-index/scan       { projectId, config?, force? }
GET  /api/kb/api-index/search     ?projectId&q&method&withPages&limit
GET  /api/kb/api-index/stats      ?projectId
```

> 如果打包客户端的接口索引显示「有接口但 0 个页面」，而之前本地编译时有数据：常见原因是安全软件 / DLP 对未签名 exe 返回加密的源码内容。客户端检测到「有页面文件但 0 关联」时会**拒绝覆盖旧索引**，自动扫描失败只会在接口索引页显示提示，不再弹错误 toast。解决方式：
> - 把 `AgentBoard.exe` 加入安全软件白名单；或
> - 用源码 venv 重新扫描：
>   ```powershell
>   .\scripts\scan-api-index.cmd --project p-fe6beebd
>   ```

---

## 7. 截图 OCR 与 api-doctor

### 7.1 使用方式

不再需要在 AgentBoard 知识库里手工上传截图。直接在 OpenCode 聊天里：

- 附带接口报错截图；或
- 粘贴 curl / `Request URL` / `Status Code` / 接口报错文本。

`opencode-api-doctor` 插件会自动：

1. 调用本地 RapidOCR 识别截图，或解析 curl / 文本；
2. 提取 method / path / status；
3. 处理网关前缀、curl `--data-raw` → POST；
4. 反查接口索引，得到页面文件和路由；
5. 查知识库相似失败、错误签名、已知修复；
6. 自动保存排查记录；
7. 把预检结果注入当前 prompt；
8. 不自己切换 Agent；由 `agent-router` 根据路由表决定是否切到 `api-doctor`；
9. 本轮执行结束后，把最终助手回复保存到知识库。

最终结论有相似 run 时挂到该 run 下，否则生成独立排查记录；自动保存未触发时可在 OpenCode 里执行 `/ab-save`。截图附件在 OCR 后会从 prompt 移除，文本模型也能处理截图。

### 7.2 自动触发插件

位置：

```text
D:\AgentBoard\integrations\opencode-api-doctor\
```

全局配置：

```jsonc
{
  "plugins": ["D:\\AgentBoard\\integrations\\opencode-api-doctor"]
}
```

日志：

```text
D:\AgentBoardData\logs\opencode-api-doctor.log
```

禁用：从 `~/.config/opencode/opencode.jsonc` 的 `plugins` 中移除该目录。

插件默认按自身文件位置定位 AgentBoard 仓库；如果 OpenCode 把插件复制到缓存目录，可设置环境变量 `AGENTBOARD_ROOT` 指向源码目录。插件代码更新后，重启 OpenCode 服务或新开一个 OpenCode 会话再验证；`opencode reload` 主要重载配置和 Agent 文件。

### 7.3 CLI

```powershell
# 截图
D:\AgentBoard\scripts\api-diagnose.cmd "D:\path\error.png" --json

# 只有文本
D:\AgentBoard\scripts\api-diagnose.cmd --text "POST /developApp/createApp 500" --json

# 指定项目；不指定时按当前 cwd / 已登记项目匹配
D:\AgentBoard\scripts\api-diagnose.cmd --text "..." --project p-ca60d5d6

# 诊断并保存预检报告（插件使用）
D:\AgentBoard\scripts\api-diagnose.cmd --text "..." --save --json

# 直接保存最终排查记录（插件自动保存最终结论时使用）
backend\.venv\Scripts\python.exe -m agentboard save-note `
  --file D:\path\final.md --project p-ca60d5d6 --json
```

### 7.4 api-doctor Agent

全局 Agent：

```text
~/.config/opencode/agents/api-doctor.md
```

- `mode: primary`
- `edit: ask`：需要改代码时确认后做最小修复
- `shell: ask`：运行 lint / type-check / 用例前确认
- 工作流：预检结果 → 页面源码 → 根因 → 最小修复 → 运行检查 → 插件自动保存最终报告
- 结论必须引用 `run:<id>#step-<n>` 或页面文件；没有证据时明确说「无法确认」

### 7.5 KB MCP（ab-kb）

最简单的安装方式：**环境体检 → OpenCode 集成 → 安装缺失 MCP**。安装前会备份 `opencode.jsonc` / `opencode.json`，已存在的服务会跳过。

手动安装：

```powershell
opencode mcp add ab-kb --global `
  --env AGENTBOARD_HOME=D:\AgentBoardData `
  -- "D:\AgentBoard\scripts\agentboard-mcp.cmd"
opencode mcp list   # ✓ ab-kb connected
```

工具：

| 工具 | 作用 |
|---|---|
| `kb_search` | 检索执行卡 / 错误 / 备注 |
| `kb_read` | 按文档 ID 读取正文 |
| `kb_outline` | 文档大纲与行号 |
| `kb_sources` | 集合与统计 |
| `kb_run` | 一次执行的完整证据 |
| `kb_api_lookup` | 接口 → 页面 / 路由 |
| `kb_similar_failures` | 按 run 的签名找相似失败 |
| `kb_known_fix` | 已知根因 / 修复 |
| `kb_ocr_screenshot` | 截图 OCR 诊断 |
| `kb_ocr_text` | 文本诊断 |
| `kb_save_note` | 保存排查记录（写操作） |

### 7.6 其他 MCP

所有服务通过 stdio 启动，包装器在 `scripts\agentboard-*-mcp.cmd`；统一前缀 `ab-*`。

| 服务 | 工具 | 副作用 |
|---|---|---|
| `ab-test` | `test_list_cases` / `test_get_case` / `test_list_runs` / `test_get_run` / `test_latest_run` / `test_start_run` / `test_wait_run` / `test_stop_run` | 启动真实 Edge、执行用例 |
| `ab-impact` | `impact_api` / `impact_page` / `impact_service` / `impact_test` / `impact_run` / `impact_search` | 只读 |
| `ab-checks` | `checks_list` / `checks_run` | 执行 `package.json` 中已有脚本 |
| `ab-browser` | `browser_status` / `browser_open` / `browser_snapshot` / `browser_events` / `browser_close` | 打开共享 Edge、截图 |

配置示例：

```jsonc
{
  "mcp": {
    "servers": {
      "ab-test": {
        "type": "local",
        "command": ["D:\\AgentBoard\\scripts\\agentboard-test-mcp.cmd"],
        "environment": { "AGENTBOARD_HOME": "D:\\AgentBoardData" }
      },
      "ab-impact": {
        "type": "local",
        "command": ["D:\\AgentBoard\\scripts\\agentboard-impact-mcp.cmd"],
        "environment": { "AGENTBOARD_HOME": "D:\\AgentBoardData" }
      },
      "ab-checks": {
        "type": "local",
        "command": ["D:\\AgentBoard\\scripts\\agentboard-checks-mcp.cmd"],
        "environment": { "AGENTBOARD_HOME": "D:\\AgentBoardData" }
      },
      "ab-browser": {
        "type": "local",
        "command": ["D:\\AgentBoard\\scripts\\agentboard-browser-mcp.cmd"],
        "environment": { "AGENTBOARD_HOME": "D:\\AgentBoardData" }
      }
    }
  }
}
```

`ab-checks` 只接受 `package.json` 中的脚本名，不接受任意 shell 命令；`checks_run` 默认超时 180 秒、最长 600 秒。

---

## 8. OpenCode 集成契约

写入位置：

| 产物 | 位置 | 校验 |
|---|---|---|
| Agent | `~/.config/opencode/agents/<id>.md` | `opencode debug agents` |
| Skill | `~/.config/opencode/skills/<id>/SKILL.md` | `opencode reload` |
| Command | `~/.config/opencode/commands/<id>.md` | `opencode reload` |
| MCP | `~/.config/opencode/opencode.jsonc` → `mcp.servers` | `opencode mcp list` |
| 项目级 | AgentBoard `projects/<id>/` 备份 | 切换项目时复制到全局 |

V2 字段约定：

- 使用 `agents`、`commands`、`mcp.servers`；
- Agent 使用 `permissions` 数组；
- MCP 使用 `disabled: true`，不是 `enabled`；
- `mcp.servers` 每个服务使用 `type: local | remote`；
- Agent body 就是 system prompt，frontmatter 只放描述字段。

写入流程：

```text
备份 → 临时文件 → os.replace → opencode reload → 校验 → 失败回滚
```

MCP 服务统一使用 `ab-*` 前缀；当前：`ab-kb`、`ab-test`、`ab-impact`、`ab-checks`、`ab-browser`。

---

## 9. 目录结构

```text
AgentBoard/
├─ backend/
│  ├─ agentboard/
│  │  ├─ app.py                 # FastAPI 工厂 / token / 静态托管
│  │  ├─ main.py                # serve / gui / api-diagnose / save-note / api-index-scan
│  │  ├─ cli_dispatch.py        # 冻结客户端的 MCP 子命令分发
│  │  ├─ config.py              # 数据目录、token、项目注册
│  │  ├─ schemas.py
│  │  ├─ mcp_kb.py              # ab-kb MCP（stdio）
│  │  ├─ mcp_test.py            # ab-test MCP
│  │  ├─ mcp_impact.py          # ab-impact MCP
│  │  ├─ mcp_checks.py          # ab-checks MCP
│  │  ├─ mcp_browser.py         # ab-browser MCP
│  │  ├─ api/                   # system / projects / agents / prompts / history / browser / test_cases / knowledge / api_index / ocr / impact / checks / integrations
│  │  ├─ services/
│  │  │  ├─ opencode.py         # 路径发现、项目 Agent / Skill / Command、reload、校验
│  │  │  ├─ agent_profiles.py   # Agent Profile、路由生成、Profile / 路由 / 敏感信息校验
│  │  │  ├─ export_data.py      # 本地备份 zip（配置 / DB / 项目 / 全局 OpenCode 配置）
│  │  │  ├─ agent_skills.py     # Agent ↔ Skill 关联、Skills 区块渲染
│  │  │  ├─ project_sync.py     # 项目配置 diff / 单向导入 / 备份
│  │  │  ├─ skills.py
│  │  │  ├─ prompts.py          # Prompt 片段 / 命令 / 版本
│  │  │  ├─ impact.py           # 影响面分析
│  │  │  ├─ checks.py           # package.json 检查
│  │  │  ├─ backup.py
│  │  │  ├─ browser.py
│  │  │  ├─ browser_urls.py     # 巡检链接归一化
│  │  │  ├─ test_cases.py
│  │  │  ├─ test_runner.py
│  │  │  ├─ test_steps.py       # 步骤 DSL 解析
│  │  │  ├─ generation_jobs.py  # 异步生成任务
│  │  │  ├─ secret_store.py     # 测试密码 DPAPI
│  │  │  ├─ knowledge.py        # 知识库
│  │  │  ├─ api_index.py        # 接口 → 页面索引
│  │  │  ├─ api_diagnose.py     # OCR 文本 → 接口 → 诊断
│  │  │  ├─ ocr.py / ocr_worker.py
│  │  │  └─ frontmatter.py
│  │  └─ assets/agentboard.ico
│  ├─ tests/                    # pytest（114 个）
│  ├─ README.md                 # 后端开发说明
│  └─ pyproject.toml
├─ frontend/
│  └─ src/                      # React 19 + Vite 8 + antd 6 + Tailwind 3
├─ integrations/
│  └─ opencode-api-doctor/      # OpenCode 插件：截图/curl 自动触发 api-doctor
├─ packaging/                   # PyInstaller 入口与构建脚本
├─ scripts/
│  ├─ client.ps1 / client.bat
│  ├─ dev.ps1 / build.ps1
│  ├─ build-client.ps1          # 打包独立 Windows 客户端
│  ├─ rebuild.ps1 / rebuild.bat # 关闭客户端、重编译、重启并健康检查
│  ├─ check.ps1                 # 后端测试 + 路由 fixture + 前端构建
│  ├─ scan-api-index.cmd        # 用源码 venv 重扫接口索引（安全软件拦截时）
│  ├─ test-agent-router.mjs     # Agent 路由 fixture 测试
│  ├─ api-diagnose.cmd
│  ├─ agentboard-mcp.cmd        # ab-kb
│  ├─ agentboard-test-mcp.cmd   # ab-test
│  ├─ agentboard-impact-mcp.cmd # ab-impact
│  ├─ agentboard-checks-mcp.cmd # ab-checks
│  └─ agentboard-browser-mcp.cmd # ab-browser
└─ README.md
```

独立客户端输出：

```text
dist-client\AgentBoard\AgentBoard.exe      # 桌面窗口
dist-client\AgentBoard\AgentBoardCLI.exe   # CLI / MCP stdio 控制台
dist-client\AgentBoard\scripts\            # MCP / api-diagnose 包装器
dist-client\AgentBoard\integrations\       # api-doctor OpenCode 插件
dist-client\AgentBoard\_internal\          # 前端静态文件、依赖、OCR 模型
```

数据目录：

```text
D:\AgentBoardData\
├─ projects/<projectId>/agents/   # 项目级 Agent 主副本 + <id>.agentboard.json
├─ projects/<projectId>/skills/   # 项目级 Skill 主副本
├─ projects/<projectId>/commands/ # 项目级 Command 主副本
├─ project-overlay.json           # 当前项目复制到全局的清单
├─ overlay-backups/               # 被项目级同名文件覆盖的全局文件
├─ skill-backups/                 # Skill 删除前备份
├─ migrations/                    # 旧项目内 Agent / Skill / Command 迁移快照
├─ agent-routes.json              # 由 Agent Profile 自动生成的路由表
├─ backups/                       # Agent / Skill / Command 写入前快照
├─ tests/<runId>/                 # 测试执行截图
├─ ocr/                           # 手工 OCR 上传截图
├─ logs/agentboard.log
├─ logs/agent-router.log
├─ logs/agent-routes.jsonl        # 最近路由决策记录
├─ logs/opencode-api-doctor.log
└─ agentboard.db                  # 测试用例、执行记录、知识库
```

---

## 10. 配置与依赖

主要依赖：

- FastAPI / Uvicorn / Pydantic / httpx / PyYAML；
- Playwright（Edge 自动化）；
- `rapidocr-onnxruntime`（本地 OCR，中文 + 英文）；
- `opencv-python-headless`（OCR；打包客户端时直接加载 `cv2.pyd`，绕过 OpenCV config loader）；
- `mcp>=2.3.0`（`ab-*` MCP 服务）；
- pywebview（可选 GUI）。

设置页：

- OpenCode 配置目录；
- CDP 端口；
- 默认视口；
- 项目目录在「项目」页管理。

---

## 11. 测试

```powershell
backend\.venv\Scripts\python.exe -m pytest -q
node scripts\test-agent-router.mjs
pnpm --dir frontend build
```

当前：**114 passed**，前端 `tsc -b && vite build` 通过，Agent 路由 20 个 fixture 通过。

测试覆盖：

- Agent / Skill / Command 写入、校验、回滚、项目切换；
- Prompt CRUD、变量、版本恢复、命令 frontmatter；
- 项目 overlay / 全局冲突恢复；
- 测试用例 CRUD、执行记录、截图；
- 知识库入库、检索、错误签名、备注；
- 接口索引扫描、网关前缀、store action、页面反查；
- 影响面路径提取、package.json 检查识别；
- OCR 文本解析、curl、保存记录；
- Agent 路由 fixture：UI 图 / UI bug / swagger / 接口报错 / 模糊输入；
- Agent Profile sidecar、路由表生成、路由预览、最近路由读取、数据导出、Profile / 权限 / 敏感信息校验。

---

## 12. 已知限制

- 知识库是关键词检索（FTS5 trigram），尚未接入向量 / hybrid；
- 接口索引是静态分析，不执行项目；动态拼接 URL、复杂依赖可能漏；
- 全局组件（如 `ModalHost.tsx`）可能没有路由，报告会标为「全局组件」；
- 截图必须包含可读的接口路径 / Request URL / operationId；只有「请求失败」无法定位；
- OCR 对 `0/O`、`5/S` 做了状态码归一化，但路径字符仍需基本清晰；
- 只有明确 `Status Code` / `HTTP 500` / `StatusCode:5oo` 才提取状态码，不会从 hex / 时间戳猜；
- Agent 代码修复默认 `edit: ask`，不会静默修改；
- 原始日志仍可能包含敏感字段；KB 入库时脱敏，但原始 `test_run_events` 保留原文；
- 部分安全软件 / DLP 会对未签名 exe 返回加密的源码内容，导致打包客户端扫描接口索引时只看到 0 个页面；客户端会保留旧索引，可把 exe 加入白名单，或用 `scripts\scan-api-index.cmd` 重扫；
- 如果在 AgentBoard 运行期间用外部编辑器修改 Agent / Skill，客户端可能短暂读到缓存或安全软件返回的异常内容，显示为乱码 / 描述为空；请在 Agents 页刷新、重新保存或从历史回滚，并把 `AgentBoard.exe` 加入安全软件白名单；
- `ab-impact` 也是基于接口索引和文本匹配的启发式分析；动态 URL、未登记用例或未映射页面可能漏报；
- `ab-checks` 只执行 `package.json` 中已有的 `lint / typecheck / type-check / build / test`，不会执行任意命令；
- `ab-browser` 与桌面客户端共用 CDP 端口和 Edge profile，同一时间只应有一个浏览器操作方；`ab-test` 同一时间只允许一个 run。

---

## 13. 后续规划

| 方向 | 内容 |
|---|---|
| 知识库 | 向量 / hybrid 检索、jieba、评测集、文档 / 源码入库 |
| Agent 绑定 | Agent 级知识库绑定 UI、工具级权限建议 |
| 接口索引 | 增量扫描（mtime + hash）、动态路由、更多框架 adapter |
| 运行闭环 | 同用例失败 → 通过时自动验证并标记 fixed（已实现）；跨用例 / 页面级验证、自动重跑待补 |
| 工程化 | Pack 导入导出、模型配置、MCP 管理界面、市场搜索、Dev Cockpit、影响图 |

---

## 14. 安全

- 默认本地单用户，不上云；
- 密码 / 密钥不写入前端日志；
- 测试用例密码使用 Windows DPAPI；
- KB 入库前脱敏 JWT / token / password / cookie；
- Agent / Skill / Command 写入前备份，失败回滚；
- `ab-kb` / `ab-impact` 只读；`ab-kb` 仅 `kb_save_note` 允许写排查记录；
- `ab-test` 会执行真实用例，`ab-checks` 会执行项目脚本，`ab-browser` 会打开真实页面；调用前确认副作用；
- 截图 OCR 默认本地完成，不上传图片。