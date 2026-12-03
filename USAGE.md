# AgentBoard 使用流程指南

> 本文只讲“日常怎么用”。功能清单、实现细节、API 和目录结构见 [README.md](./README.md)。

**适用版本**：v0.3.4（2026-12-03，含单一路由决策、最近路由、数据导出与一键重建）  
**默认数据目录**：`D:\AgentBoardData`，可用 `AGENTBOARD_HOME` 覆盖。

---

## 目录

- [0. 先理解 AgentBoard 的定位](#0-先理解-agentboard-的定位)
- [1. 第一次使用](#1-第一次使用)
- [2. 日常主线流程](#2-日常主线流程)
- [3. 典型场景](#3-典型场景)
- [4. 页面速查](#4-页面速查)
- [5. 数据与产物](#5-数据与产物)
- [6. MCP / CLI 速查](#6-mcp--cli-速查)
- [7. 每日 / 每周 checklist](#7-每日--每周-checklist)
- [8. 常见问题](#8-常见问题)
- [9. 边界与注意事项](#9-边界与注意事项)
- [附录：名词表](#附录名词表)

---

## 0. 先理解 AgentBoard 的定位

AgentBoard 不是 IDE，也不是另一个 OpenCode。它做四件事：

1. **配置层**：把 OpenCode 的 Agent / Skill / Command 从“手写 Markdown 文件”变成可管理、可校验、可回滚的配置。
2. **验证层**：用真实 Edge 打开项目页面，做探索式巡检或可重复的测试用例，收集 console、网络和截图。
3. **知识层**：把测试执行证据沉淀到本地 SQLite，支持检索、错误签名聚合、接口 → 页面索引。
4. **闭环层**：通过 OpenCode 插件和 MCP，把知识库反向提供给 Agent，形成“报错 → 定位 → 修复 → 回归”的闭环。

### 0.1 两个使用入口

| 入口 | 怎么打开 | 适合做什么 |
|---|---|---|
| 桌面客户端 | `.\scripts\client.ps1`、`scripts\client.bat`，或 `dist-client\AgentBoard\AgentBoard.exe` | 管理项目 / Agent / Skill / Prompt、浏览器巡检、测试用例、知识库、回滚 |
| OpenCode 聊天 | 正常启动 `opencode` | 让 Agent 通过 MCP 和 `api-doctor` 做接口排障、读知识库、跑检查、改代码 |

两个入口共用同一份数据目录和同一个 `agentboard.db`。桌面端负责“配置 + 取证”，OpenCode 负责“用证据干活”。

### 0.2 四个核心概念

| 概念 | 位置 | 说明 |
|---|---|---|
| 全局 | `~/.config/opencode` | 所有项目共享。Agents 在 `agents/`，Skills 在 `skills/`，命令在 `commands/` |
| 项目级 | `D:\AgentBoardData\projects\<projectId>\` | AgentBoard 是主副本；项目目录不是主副本 |
| 项目目录 | 你登记的真实代码目录 | 只用于标识、`opencode` 的 cwd、同步来源；删掉项目目录不会丢 AgentBoard 备份 |
| overlay | `D:\AgentBoardData\project-overlay.json` | 当前项目激活时，把项目副本复制到全局；切走时移除并恢复被覆盖的全局文件 |
| 知识库 | `D:\AgentBoardData\agentboard.db` | 存用例卡、执行卡、错误签名、排查记录、接口索引；原始日志仍在执行记录表 |

### 0.3 一条主线

```text
启动客户端
   │
   ▼
概览 / 环境体检 ──► 有问题先去「环境体检」
   │
   ▼
项目：选当前项目
   │
   ├─ 项目里已有 Agent / Skill / Command？──►「同步」复制到 AgentBoard 项目备份
   │
   └─ 需要新增 / 修改配置？──► Agents / Skills / Prompts
                                   │
                                   └─ 保存 → 备份 → 写入 → opencode reload → 校验
   │
   ▼
本地项目启动 dev server（在项目自己的终端）
   │
   ├─ 探索式自测 ──► 调试台 Browser Lab：自动登录 + 同源巡检 + 接口报错截图
   │
   └─ 固定回归   ──► 测试用例：立即执行 → 步骤 / console / network / 截图
                          │
                          └─ 执行结束自动入库
                                 │
                                 ▼
                              知识库：检索 / 错误签名 / 接口索引 / 排查记录
                                 │
                                 ▼
                    OpenCode：截图或 curl → api-doctor 预检
                                 │
                                 ▼
                    读页面源码 → 根因 → 最小修复 → ab-checks → 回归
```

---

## 1. 第一次使用

第一次只需要把“依赖、客户端、OpenCode、项目”四件事接好。之后每天直接看第 2 节。

### 1.1 安装依赖

在源码目录执行：

```powershell
cd D:\AgentBoard

# 后端（含 OCR / MCP / Edge 自动化）
uv sync --project backend --all-extras

# 前端
pnpm --dir frontend install
```

如果只用打包好的客户端，可以跳过这一步。

### 1.2 启动

```powershell
# 桌面客户端：首次会自动构建前端
.\scripts\client.ps1
# 或双击 scripts\client.bat

# 开发模式：后端 :8787 + Vite :5199，自动用 Edge 打开
.\scripts\dev.ps1

# 只构建前端
.\scripts\build.ps1

# 打包独立 Windows 客户端
.\scripts\build-client.ps1

# 重编译并重启客户端（推荐）
.\scripts\rebuild.ps1
# 或双击 scripts\rebuild.bat
```

独立客户端：

```text
dist-client\AgentBoard\AgentBoard.exe
```

注意：

- 整个 `dist-client\AgentBoard\` 目录一起拷贝，不要只拷 exe；
- 日常使用只需双击 exe；
- 重新构建前先关闭正在运行的客户端，避免 DLL 被占用；
- 默认使用 `D:\AgentBoardData`，也可设置 `AGENTBOARD_HOME`；
- 客户端固定使用 `127.0.0.1:8787`。如果 8787 已有实例，`client.ps1` 会提示“已在运行”并退出。

### 1.3 环境体检

打开客户端后，先看两个地方：

1. **概览**：OpenCode 版本、全局配置目录、数据目录、当前项目、Agent / Skill 数量、Doctor 摘要。
2. **环境体检**：逐项检查并给出具体路径。

常见检查项：

| 检查 | 说明 |
|---|---|
| OpenCode CLI | 找不到 `opencode` 时，Agent / Skill 的写入和 reload 都不可用 |
| 全局配置目录 | 应能通过 `opencode debug paths` 发现，或手动指定 |
| 项目目录 | 当前项目路径是否存在 |
| `opencode.jsonc` | 配置文件是否存在、是否可读 |
| Node / pnpm | 项目前端构建与脚本执行需要 |
| Playwright | Browser Lab 和测试用例依赖 |
| Microsoft Edge | 固定使用系统 Edge，独立 profile + CDP |

有 `error` 先处理；`warn` 可以继续用，但要知道影响。

### 1.4 添加第一个项目

1. 左侧进入 **项目**。
2. 点击 **添加项目**。
3. 选择本地文件夹，或手动填写路径。
4. 显示名称可留空，默认使用目录名。
5. 点击 **加入项目**。

规则：

- 路径必须是本机已存在的目录；
- AgentBoard 只记录路径，不移动、不复制项目；
- 第一个加入的项目会自动成为当前项目；
- 项目级 Agent / Skill 的主副本会放在 `D:\AgentBoardData\projects\<projectId>\`。

### 1.5 首次导入项目内配置

如果项目里已经有 `.opencode/agents`、`skills`、`.opencode/skills`、`.opencode/commands`、`commands`，建议先导入一次。

1. 左侧进入 **同步**。
2. 选择要导入的项目。
3. 点击 **扫描差异**，查看新增 / 修改 / 仅 AgentBoard 有的条目。
4. 按需勾选「覆盖同名条目」和「删除项目已移除的条目」。
5. 点击 **执行导入**。

导入会：

- 只处理当前选中的项目；
- 先备份到 `D:\AgentBoardData\migrations\<timestamp>\`；
- 再复制到 AgentBoard 的对应项目副本；
- **保留项目目录里的原文件**；
- 当前项目有变化时自动执行 `opencode reload`。

注意：

- 导入是“项目目录 → AgentBoard”的单向操作，不是双向同步；
- AgentBoard 副本是主副本，启动时不会再自动用项目文件覆盖它；
- 只有 AgentBoard 还没有任何项目副本时，首次读取才会自动做一次初始导入；
- 导入后要继续修改，请在 AgentBoard 里改，不要依赖项目目录里的旧文件。

### 1.6 确认 Agent / Skill 可见

- 在 **Agents**、**Skills** 页面确认列表里能看到。
- 在终端执行：

```powershell
opencode debug agents
opencode mcp list
```

- 或在 OpenCode 聊天里看 Agent 列表。

### 1.7 可选：配置 MCP 与自动触发插件

如果要用 OpenCode 里的 `ab-kb` / `ab-test` / `ab-impact` / `ab-checks` / `ab-browser`，需要把 MCP 服务加进 `~/.config/opencode/opencode.jsonc`。

最简单的方式：**环境体检 → OpenCode 集成 → 安装缺失 MCP**。安装前会备份 `opencode.jsonc` / `opencode.json`，已存在的服务会跳过。

也可以手动执行：

```powershell
opencode mcp add ab-kb --global `
  --env AGENTBOARD_HOME=D:\AgentBoardData `
  -- "D:\AgentBoard\scripts\agentboard-mcp.cmd"

opencode mcp list   # 应看到 ✓ ab-kb connected
```

其余服务同理，包装器在：

```text
scripts\agentboard-mcp.cmd          # ab-kb
scripts\agentboard-test-mcp.cmd     # ab-test
scripts\agentboard-impact-mcp.cmd   # ab-impact
scripts\agentboard-checks-mcp.cmd   # ab-checks
scripts\agentboard-browser-mcp.cmd  # ab-browser
```

自动触发插件位置：

```text
D:\AgentBoard\integrations\opencode-api-doctor\
```

在全局配置里加入：

```jsonc
{
  "plugins": ["D:\\AgentBoard\\integrations\\opencode-api-doctor"]
}
```

完整配置示例见 [README.md 第 7.5 / 7.6 节](./README.md#75-kb-mcpab-kb)。

---

## 2. 日常主线流程

下面是一次完整的“从打开工具到回归通过”的推荐顺序。不是每一步每天都必须做，按需跳过。

### 2.1 第 1 步：启动与看板

启动客户端，先看 **概览**：

- OpenCode 是否就绪、版本号；
- 全局配置目录、数据目录是否正确；
- 当前项目是哪一个；
- Agent / Skill 数量；
- 最近备份；
- Doctor 是否有 `error`。

如果 Doctor 有错误，先点进 **环境体检** 处理。右上角的刷新按钮会重新读取 OpenCode 配置。

### 2.2 第 2 步：选对当前项目

顶栏右侧有常驻的 **当前项目** 选择器，也可以进入 **项目** 页确认带 **当前** 标签的项目。切换时会提示会重新加载页面。

切换项目会发生：

1. 移除上一个项目复制到全局的 Agent / Skill / Command；
2. 把新项目的副本复制到 `~/.config/opencode`；
3. 被覆盖的同名全局文件会备份到 `overlay-backups/`；
4. 自动执行 `opencode reload`。

为什么必须选对：

- 项目级 Agent / Skill / Command 的 overlay 按“当前项目”生效；
- 测试用例、Browser Lab、知识库、接口索引都按项目过滤；
- `opencode` 的 cwd 也会跟当前项目相关。

注意：不要在切换项目的同时手动改 `~/.config/opencode` 里的同名文件，容易和 overlay 打架。

### 2.3 第 3 步：按需同步

以下情况需要回 **同步** 页导入一次：

- 项目里新增或修改了 `.opencode/agents` / `skills` / `commands`；
- 从别的机器或同事那里拿到了新的项目内配置；
- 刚从旧的单项目模式迁移过来；
- 项目目录里的配置和 AgentBoard 里的项目副本明显不一致。

先 **扫描差异** 再 **执行导入**；默认只新增和覆盖，删除 AgentBoard 独有条目需要单独勾选。导入会先备份，不会删除项目目录里的原文件。

### 2.4 第 4 步：管理 Agent

进入 **Agents**。

#### 新建

1. 点击 **新建 Agent**。
2. 可选：从模板开始（`bw-fe`、`bw-ui`、`bw-fe-review`、`bw-fe-i18n`、`api-doctor`）。
3. 填写：
   - **Agent ID**：小写字母、数字、`-`、`_`、`/`、`.`，不能以 `/` 开头；
   - **作用域**：全局或项目级；
   - **项目目录**：项目级时选择；
   - **描述**：一句话说明职责；
   - **关联 Skills**：可多选；
   - **模式**：`primary` / `subagent` / `all`；
   - **能力**：`ui` / `api` / `debug` / `test` / `review` / `i18n` / `release`；
   - **触发规则**：每行一个正则，用于生成 `agent-routes.json`；
   - **允许 / 禁止路径**：每行一个 glob，作为权限和范围提示；
   - **负责人 / 版本**：便于变更追踪；
   - **权限规则**：`action` + `resource` + `effect`（allow / ask / deny）；
   - **System Prompt**：Markdown 正文。
4. 点击 **AI 生成 / 优化** 可根据描述和关联 Skills 生成正文。生成复用本机 OpenCode 的 `plan` agent 和当前模型；生成过程可在“查看”里看原始输出。
5. 点击 **校验**：预览将写入的 Markdown、目标路径、是否有同名文件、警告。
6. 点击 **保存并应用**。

#### 保存后发生什么

```text
备份 → 临时文件 → os.replace → opencode reload → opencode debug agents 校验 → 失败自动回滚
```

结果：

- 全局 Agent：写入 `~/.config/opencode/agents/<id>.md`；
- 项目级 Agent：写入 AgentBoard 项目副本；如果该项目是当前项目，同时 overlay 到全局；
- 项目未激活：只保存到 AgentBoard，提示“暂未同步到全局”。

#### 编辑 / 删除

- 编辑会重新读取当前文件；
- 删除前会先备份；
- 关联的 Skill 不存在时，保存会移除失效引用并提示。

#### 自动路由

`agent-router` 插件会根据输入自动切换当前 Agent：

- 接口 / swagger 任务 → `bw-api`；
- UI 图 / 设计稿 / 页面 UI / UI bug → `bw-ui`；
- 接口报错 / 截图 / OCR → `api-doctor`；
- 同时出现 UI 和接口报错时，优先 `api-doctor`；
- 只有图片、没有文字时保持当前 Agent。

路由表由 Agent Profile 的 `triggers` 自动生成到 `D:\AgentBoardData\agent-routes.json`；文件缺失或非法时使用内置规则。修改后先跑 `node scripts\test-agent-router.mjs`，再重启 OpenCode 或新开会话生效。

#### 路由预览

Agents 页点击 **路由预览**，输入一段需求，例如“根据这张 UI 图实现订单列表页面”：

- 显示命中的 Agent、命中原因；
- 显示其他候选 Agent 是未命中、被拦截，还是当前项目不可用；
- 有多个 Agent 同时命中时，直接提示路由冲突。

预览只读，不会执行任务，也不会切换 Agent。

#### 最近路由

Agents 页点击 **最近路由**，查看最近 50 次实际路由决策：

- 时间、输入、命中 Agent、原因；
- 是否带图片；
- 用于排查“为什么切到了这个 Agent”。

#### 导出数据

概览页点击 **导出数据**，下载本地备份 zip：

- 包含 `config.json`、`agentboard.db`、`projects/`、`agent-routes.json`；
- 包含全局 OpenCode 的 `agents / skills / commands / plugins`；
- 不包含 token、浏览器 profile、截图、日志和测试产物。

适合换机迁移或手动备份。

### 2.5 第 5 步：管理 Skill

进入 **Skills**。

#### 本地新建

1. 点击 **新建 Skill**。
2. 填写：
   - **目录名**：对应 `skills/<目录名>/SKILL.md`；
   - **显示名称**：可留空，使用目录名；
   - **作用域**：全局 / 项目级；
   - **中文描述**：必填，AgentBoard 列表展示和 Agent 判断是否调用都会用；
   - **英文描述**：可选，OpenCode 的 `description`；
   - **SKILL.md 正文**。
3. 可用 **AI 生成 / 优化** 根据中文描述生成正文。
4. 点击 **创建 Skill**。

#### 从远程导入

1. 点击 **从远程导入**。
2. 支持：
   - GitHub 仓库 / 目录；
   - 原始 `SKILL.md` 地址；
   - zip / tar.gz；
   - 仓库里多个 `SKILL.md` 时，用“远程子目录”指定。
3. 可选填写本地目录名和中文描述。
4. 点击 **开始导入**。

安全说明：只复制 Skill 目录下的静态文件，不执行脚本、不安装依赖。导入后仍需自己审查。

#### 编辑 / 删除

- 编辑：修改描述、正文等；
- 删除：先保存删除备份，再从对应目录删除；项目级且是当前项目时，会同步移除全局副本并 reload。

### 2.6 第 6 步：管理 Prompt / Command

进入 **Prompts**。这里有两类：

| 类型 | 用途 | 产物 |
|---|---|---|
| `snippet` | 可复用提示词片段，支持 `{{variable}}` | 只存在 AgentBoard |
| `command` | OpenCode 命令模板，对应 `/command-id` | 写入 OpenCode 命令目录 |

#### 新建片段

1. 点击 **新增 Prompt**。
2. 作用域选全局或项目级。
3. 类型选 **片段**。
4. 填写标题、描述、标签、正文。
5. 正文里的 `{{path}}` 这类变量会自动提取并展示。
6. 保存。

#### 新建命令

1. 类型选 **OpenCode 命令**。
2. 填写 **命令 ID**，例如 `team/review`，对应 `/team/review`。创建后不可修改。
3. 正文可用 `$ARGUMENTS`。
4. 可选配置 `agent`、`model`、`subagent`。
5. 保存时会：
   - 全局命令 → `~/.config/opencode/commands/<id>.md`；
   - 项目命令 → `D:\AgentBoardData\projects\<id>\commands\<id>.md`，当前项目激活时覆盖到全局；
   - 写入前备份，写入后 `opencode reload`，失败回滚。
6. 删除命令会同时删除 OpenCode 命令文件。

#### 版本历史

列表里点击历史图标：

- 查看每次保存的正文、时间、hash；
- 点击 **恢复** 回到某个版本。

### 2.7 第 7 步：启动本地应用

AgentBoard 不负责启动项目的 dev server。请在项目自己的终端里启动，例如：

```powershell
pnpm dev
# 或只启动本次改动的子应用
```

拿到可访问地址，例如 `http://localhost:3010/orders`。后面的 Browser Lab 和测试用例都直接用这个地址。

### 2.8 第 8 步：Browser Lab 探索式巡检

入口：侧边栏 **验证 → 调试台**，也可以从 **概览 → 三步开始 → 用 Edge 自测** 进入，或访问 `#/browser`。

适合场景：

- 新功能刚做完，想快速看有没有明显的接口报错；
- 不熟悉一个模块有哪些页面，想让工具自己爬一遍；
- 只需要一次性排查，不打算沉淀成回归用例。

#### 操作

1. 选择 **项目**（决定报告和截图落到哪个项目）。
2. 填写入口 **URL**。
3. 选择视口，例如 `1440 × 900`。
4. 可选填写 **登录账号 / 密码**。两者都填才会自动登录；留空则跳过。
5. 设置 **最多巡检页数**。
6. 点击 **打开页面**。

#### 它会做什么

```text
用 Edge 打开入口
  → 尝试自动登录（当前页表单 / 登录页 / 登录链接）
  → 遍历同源 http/https 链接
  → 采集 console、pageerror、4xx/5xx、失败请求
  → 只给出现接口报错的页面截图
```

凭据只用于本次巡检，不落盘、不写日志。巡检只访问与入口同源的页面。

#### 结果在哪

| 内容 | 位置 |
|---|---|
| 报告 | `D:\AgentBoardData\logs\browser-lab\<scanId>\report.json`、`report.md`、`scan.log` |
| 截图 | `<项目目录>\.agentboard\browser-lab\<scanId>\shots\` |

页面上可以：

- 看“已巡检 / 异常页面 / 接口异常 / Console error”汇总；
- 勾选 **仅看异常**；
- 展开某个页面，看 console、网络事件和截图；
- 停止巡检；
- 打开日志目录 / 截图目录。

#### 和测试用例怎么选

| 需求 | 用哪个 |
|---|---|
| 一次性探索、不知道有哪些页面 | Browser Lab |
| 需要每次发版都跑同一套流程 | 测试用例 |
| 需要断言“创建成功”“没有接口报错” | 测试用例 |
| 需要精确到某一步的通过 / 失败和截图 | 测试用例 |

### 2.9 第 9 步：写测试用例并执行

进入 **测试用例**。

#### 新建用例

1. 点击 **新增用例**。
2. 填写：
   - **所属项目**；
   - **用例名称**；
   - **本地路径 / 页面 URL**；
   - **登录账号 / 密码**（可选；密码用 Windows DPAPI 加密保存）；
   - **标签 / 套件**（可选，逗号分隔）；
   - **执行描述**：自然语言描述要验证什么；
   - **执行流程**：步骤 DSL。

#### AI 细化

1. 先写执行描述。
2. 点击 **AI 细化**。
3. AI 只收到名称、项目、URL、描述和当前步骤，**不会收到账号密码**。
4. 生成结果会先经过 DSL 校验，不支持的步骤会被过滤并给出警告。
5. 在预览里选择 **替换执行流程** 或 **追加到末尾**。

AI 细化使用 `opencode run --format json --agent plan`，提示词要求最多 20 步，超时 180 秒。超时可以缩短描述后重试。

#### 步骤 DSL

一行一个动作，`#` 开头是注释，最多 100 行。

| 动作 | 示例 | 说明 |
|---|---|---|
| `wait` | `wait 800` | 等待毫秒数 |
| `click` | `click text=添加`、`click css=.btn-primary` | 按可见文本或 CSS 选择器点击 |
| `fill` | `fill css=#name 测试应用` | 填写输入框 |
| `press` | `press Enter` | 按键 |
| `goto` | `goto /orders` | 跳转到同源地址或相对路径 |
| `assert` | `assert text=创建成功`、`assert no-api-error`、`assert no-console-error` | 断言 |
| `screenshot` | `screenshot` | 截图 |

示例：

```text
# 页面打开并自动登录后，从这里开始
wait 800
click text=订单管理
wait 500
assert no-api-error
screenshot
```

#### 立即执行

1. 在列表里点击 **立即执行**。
2. 会打开 Edge、自动登录、按步骤执行。
3. 同一时间只允许一个用例在跑。
4. 执行记录抽屉会自动刷新，可以随时 **停止执行**。

#### 批量执行与重跑失败

1. 先用项目 / 标签筛选列表。
2. 点击 **批量执行**，按列表顺序逐条执行。
3. 结果会显示为通过 / 失败标签；有失败时点 **重跑失败** 只重跑未通过项。
4. 批量执行期间不能同时手动执行其他用例。

#### 执行记录里的下一步

失败或通过后，执行记录顶部会显示 **Next** 操作条：

- **重跑**：重新执行当前用例；
- **查知识库**：用失败信息、页面 URL、接口路径打开知识库检索；
- **处理错误签名**：打开错误签名 Tab 并带入当前关键词；
- **复制 api-doctor 提示**：生成包含 runId、失败步骤和网络事件的文本，粘贴到 OpenCode；
- **影响面**：调用 `ab-impact` 的等价分析，查看相关接口、页面和相似失败；
- **跑检查**：读取项目 `package.json` 脚本，运行 lint / typecheck / build / test。

#### 执行记录里看什么

- 状态、耗时、页面 URL、登录结果；
- 每一步的动作、通过 / 失败 / 跳过、耗时、错误；
- 截图；
- Console（console / pageerror）；
- 网络（4xx / 5xx / requestfailed）。

#### 数据落在哪

| 内容 | 位置 / 表 |
|---|---|
| 用例 | `test_cases` |
| 执行 | `test_runs` |
| 步骤 | `test_run_steps` |
| 事件 | `test_run_events` |
| 截图 | `test_run_artifacts` + `D:\AgentBoardData\tests\<runId>\` |

执行结束后会自动写入知识库。

### 2.10 第 10 步：知识库沉淀与检索

进入 **知识库**。执行记录结束会自动入库；也可以手动 **同步** 或 **重建索引**。

#### 统计卡

- Documents / Chunks：文档数和可检索片段数；
- Test Runs：执行数、分词器、上次同步时间；
- Open Errors：未标记为已知 / 已修复的错误签名；
- Annotations：人工或 Agent 写入的根因、修复、备注。

#### 检索

- 默认 FTS5 + trigram，中文子串匹配，最少 3 个字符；
- 少于 3 个字符回退 `LIKE`；
- 过滤：项目、来源（执行记录 / 测试用例 / 排查记录）、执行状态；
- 命中片段带引用：
  - `run:<id>#step-<n>`：执行记录的第 n 步；
  - `doc:<id>#Lx-Ly`：文档行号。
- 点击命中项打开文档抽屉，看完整证据和排查记录。

#### 错误签名

- 同一类错误跨执行聚合，重复同步不会重复计数；
- 显示出现次数、涉及执行数、最近出现、选择器、页面 URL；
- 点击编辑可以设置：
  - 状态：`open` / `known` / `fixed`；
  - 根因；
  - 修复方式。
- 这些内容会进入检索。

#### 接口索引

1. 先选择一个项目。
2. 首次使用点 **配置**，确认扫描目录（默认已适配 bw-web monorepo 和单 app）。
3. 点 **重新扫描**。
4. 搜索框可以粘贴：
   - 接口路径，如 `/developApp/createApp`；
   - 完整 URL；
   - `operationId`；
   - `METHOD /path?x=1`。
5. 每个接口卡片会显示调用它的页面文件和路由；默认只显示有关联页面的接口。

接口索引是静态分析，不执行项目。动态拼接 URL、复杂依赖可能漏。

#### 写排查记录

打开一条执行记录文档，点击 **添加排查记录**：

- 类型：根因 / 修复方式 / 备注；
- 内容会写入 `kb_annotations`，并进入检索。

#### 哪些操作会写知识库

这是最容易误解的地方：**“查询”本身通常不写知识库，只有明确保存或自动入库才写。**

| 操作 | 是否写入 | 写什么 |
|---|---|---|
| 测试用例执行结束 | 自动 | 用例卡、执行卡、错误签名 |
| 知识库「同步」/「重建索引」 | 是 | 从 `test_cases` / `test_runs` / `kb_annotations` 重新生成 |
| 知识库页面「检索」 | 否 | 只读 |
| 知识库页面「接口索引」查询 | 否 | 只读 |
| Browser Lab 巡检 | 否 | 只写报告和截图文件，不写知识库 |
| OpenCode 里贴截图 / curl，插件触发 | 有足够信号时自动 | 一条预检报告；不保存图片本身 |
| api-doctor 本轮执行结束（插件） | 自动 | 最终排查结论；有相似 run 时挂到该 run 下 |
| OpenCode 里执行 `/ab-save` | 是 | 当前会话最后一条助手回复 |
| `ab-kb` 的 `kb_ocr_screenshot` / `kb_ocr_text` / `kb_search` / `kb_api_lookup` | 否 | 只读 |
| `ab-kb` 的 `kb_save_note` | 是 | 文字排查记录 |
| CLI `api-diagnose --save` | 有足够信号时 | 文字排查记录；不带 `--save` 不写 |
| 知识库文档里「添加排查记录」 | 是 | `kb_annotations` + 检索文档 |

补充：

- 知识库**不保存图片二进制**。测试执行卡里的“截图与产物”只记录文件名、大小和类型；Browser Lab 的截图连索引都不会进。
- 插件保存的排查记录如果有相似执行记录，会挂到那条 run 下；没有相似 run 时，会生成一条独立的「截图排查」文档。
- 预检报告只有在匹配到接口、错误签名、相似执行记录或明确状态码时才自动保存；纯聊天或无法识别的文本不会写。
- 插件会先保存一份预检报告，执行结束后再保存最终结论；最终结论才是根因 / 修复的主要载体。修复确认后，仍建议手动补充一条根因 / 修复记录。

### 2.11 第 11 步：在 OpenCode 里完成排障闭环

这是 AgentBoard 区别于普通测试工具的核心。

#### 方式 A：直接贴截图或报错文本

在 OpenCode 聊天里：

- 附带接口报错截图；或
- 粘贴 curl / `Request URL` / `Status Code` / 接口报错文本。

`opencode-api-doctor` 插件会自动：

1. 调用本地 RapidOCR 识别截图，或解析 curl / 文本；
2. 提取 method / path / status；
3. 处理网关前缀、`--data-raw` → POST；
4. 反查接口索引，得到页面文件和路由；
5. 查知识库相似失败、错误签名、已知修复；
6. 有足够信号时自动保存预检报告；
7. 把预检结果注入当前 prompt；
8. 不自己切换 Agent；由 `agent-router` 根据路由表决定是否切到 `api-doctor`。

截图附件在 OCR 后会从 prompt 移除，文本模型也能处理截图。

之后 `api-doctor` 会：

```text
读预检结果 → 打开页面源码 → 确认调用链 → 给出根因假设
  → 按 edit: ask 做最小修复 → 运行相关检查 → 插件保存最终报告
```

本轮执行结束后，插件会自动把**最终助手回复**写入知识库：

- 预检找到相似 run 时，最终结论挂到该 run 下；
- 没有相似 run 时，生成一条独立的排查记录；
- 最终结论不足 80 字、不像完整排查结论、和预检内容重复、或同一会话已保存过时会跳过；
- 如果自动保存没触发，可以在 OpenCode 里执行 `/ab-save` 手动保存当前会话最后一条回复。

插件代码更新后，重启 OpenCode 服务或新开一个会话再验证；`opencode reload` 主要重载配置和 Agent 文件。

结论必须引用 `run:<id>#step-<n>` 或页面文件；没有证据时明确说“无法确认”。

#### 方式 B：手动调用 MCP

| 服务 | 工具 | 典型用途 |
|---|---|---|
| `ab-kb` | `kb_search` / `kb_read` / `kb_outline` / `kb_sources` / `kb_run` / `kb_api_lookup` / `kb_similar_failures` / `kb_known_fix` / `kb_ocr_screenshot` / `kb_ocr_text` / `kb_save_note` | 查历史证据、反查接口、保存排查记录 |
| `ab-impact` | `impact_api` / `impact_page` / `impact_service` / `impact_test` / `impact_run` / `impact_search` | 改接口前评估影响面 |
| `ab-checks` | `checks_list` / `checks_run` | 跑 `package.json` 里已有的 lint / typecheck / build / test |
| `ab-test` | `test_list_cases` / `test_get_case` / `test_list_runs` / `test_get_run` / `test_latest_run` / `test_start_run` / `test_wait_run` / `test_stop_run` | 在 OpenCode 里直接跑测试用例 |
| `ab-browser` | `browser_status` / `browser_open` / `browser_snapshot` / `browser_events` / `browser_close` | 手动打开共享 Edge、截图、读事件 |

副作用提醒：

- `ab-kb` / `ab-impact` 只读；`ab-kb` 仅 `kb_save_note` 写排查记录；
- `ab-test` 会启动真实 Edge 执行用例，同一时间只允许一个 run；
- `ab-checks` 会执行项目脚本；
- `ab-browser` 会打开真实页面，和桌面客户端共用 CDP 端口，同一时间只应有一个操作方。

### 2.12 第 12 步：回归与收尾

1. **重跑用例**：修复后回到 **测试用例**，点 **立即执行**，确认状态变为“通过”。
2. **标记错误**：回到 **知识库 → 错误签名**，把对应签名改为 `fixed`，补上根因和修复方式。
3. **写排查记录**：在执行记录文档里加一条“根因 / 修复”备注，方便下次检索。
4. **配置回滚**：如果 Agent / Skill / Command 改坏了，去 **历史** 找到写入前的快照回滚；回滚后会 reload。
5. **知识库刷新**：如果刚跑完很多用例，点 **同步**；怀疑索引坏了再点 **重建索引**。
6. **切项目**：换项目前先确认当前项目已保存并 reload 成功。

---

## 3. 典型场景

### 3.1 新项目 5 分钟接入

```text
项目 → 添加项目 → 选目录
  → 同步（如果项目里已有配置）
  → Agents / Skills 确认列表
  → 环境体检确认 Edge / Playwright
  → 调试台填入口 URL 跑一次巡检
```

### 3.2 只改一个 Agent

```text
Agents → 编辑 → 改描述 / Skills / 权限 / System Prompt
  → 校验 → 保存并应用
  → 看弹窗：是否 verified、是否 reload 成功、备份点 ID
```

如果目标是项目级 Agent：

- 确认当前项目是该 Agent 所属项目；
- 保存后才会 overlay 到全局；
- 项目未激活时只写入 AgentBoard。

### 3.3 页面接口报错排查

```text
Browser Lab 巡检 / 测试用例执行
  → 找到异常页面和接口
  → 知识库检索接口路径或错误文本
  → 看错误签名是否已知
  → 在 OpenCode 里贴截图或 curl
  → api-doctor 预检 + 读源码
  → 最小修复
  → ab-checks 跑检查
  → 重跑用例
  → 标记 fixed
```

### 3.4 写一个能回归的用例

```text
测试用例 → 新增
  → 填项目 / 名称 / URL / 账号密码
  → 写执行描述
  → AI 细化
  → 预览，替换或追加
  → 保存
  → 立即执行
  → 根据失败步骤调整 DSL
```

建议：

- 关键操作后加 `assert no-api-error`；
- 关键结果加 `assert text=...`；
- 需要留证时加 `screenshot`；
- 不要把登录步骤写进 DSL，系统会先自动登录。

### 3.5 多项目切换

```text
项目 → 点切换
  → 等 reload 结果
  → 确认当前项目标签
  → 再改 Agent / Skill / Command
```

切换会移除上一个项目的 overlay，并备份被覆盖的全局文件。不要在两个项目之间频繁手工改全局同名文件。

### 3.6 从远程导入 Skill

```text
Skills → 从远程导入
  → 填 GitHub 目录 / 原始 SKILL.md / zip / tar.gz
  → 多个 SKILL.md 时填远程子目录
  → 选作用域
  → 可选中文描述
  → 开始导入
  → 导入后自己审查正文和脚本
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

注意：

- `bw-ui` 当前是 bw-monitor 项目级 Agent；换项目时需要在对应项目创建或复制；
- UI 设计图和接口报错截图要分开描述，避免 `api-doctor` 误判；
- 如果输入只有图片没有文字，路由不会自动切换。

---

## 4. 页面速查

| 页面 | 入口 | 你在这里做什么 | 关键产物 |
|---|---|---|---|
| 概览 | 侧边栏 | 看 OpenCode / 项目 / Agent / Skill / 备份 / Doctor 摘要；导出数据 | 本地备份 zip |
| 项目 | 侧边栏 | 添加、编辑、移除、切换当前项目 | `projects/<id>/`、`project-overlay.json` |
| 同步 | 侧边栏 | 扫描差异后，把项目内 Agent / Skill / Command 单向导入 AgentBoard | `migrations/<timestamp>/` |
| Agents | 侧边栏 | 新建 / 编辑 / 删除 Agent，关联 Skill，校验，路由预览 / 最近路由 | `~/.config/opencode/agents/*.md` 或项目副本；`agents/*.agentboard.json` |
| Skills | 侧边栏 | 新建 / AI 生成 / 远程导入 / 编辑 / 删除 Skill | `~/.config/opencode/skills/*/SKILL.md` 或项目副本 |
| Prompts | 侧边栏 | 片段与 OpenCode 命令、变量、版本历史 | `~/.config/opencode/commands/*.md` 或项目副本 |
| 调试台 | 侧边栏「验证」或概览 → 用 Edge 自测 | 自动登录、同源巡检、接口报错截图、保存为测试用例 | `logs/browser-lab/<scanId>/`、项目 `.agentboard/browser-lab/` |
| 测试用例 | 侧边栏「验证」 | 新建用例、标签筛选、AI 细化、立即执行 / 批量执行、看执行记录 | SQLite + `tests/<runId>/` |
| 知识库 | 侧边栏 | 同步 / 重建索引、检索、错误签名、接口索引、排查记录 | `agentboard.db` |
| 历史 | 侧边栏 | 查看写入快照、一键回滚 | `backups/` |
| 环境体检 | 侧边栏 | 检查 OpenCode、配置目录、项目、Node / pnpm、Playwright、Edge | 检查结果 |
| 设置 | 左下角 | OpenCode 配置目录、默认视口 | `config.json` |

> 历史页最多保留 200 个快照；Agent 的保存 / 删除有中文标签，Skill / Command 等会显示原始操作名，但回滚方式一致。

---

## 5. 数据与产物

### 5.1 数据目录

默认 `D:\AgentBoardData`，可用 `AGENTBOARD_HOME` 覆盖。

```text
D:\AgentBoardData\
├─ projects/<projectId>/agents/     # 项目级 Agent 主副本 + <id>.agentboard.json
├─ projects/<projectId>/skills/     # 项目级 Skill 主副本
├─ projects/<projectId>/commands/   # 项目级 Command 主副本
├─ project-overlay.json             # 当前项目复制到全局的清单
├─ overlay-backups/                 # 被项目级同名文件覆盖的全局文件
├─ skill-backups/                   # Skill 删除前备份
├─ migrations/                      # 旧项目内配置迁移快照
├─ agent-routes.json                # 由 Agent Profile 自动生成的路由表
├─ backups/                         # Agent / Skill / Command 写入前快照
├─ tests/<runId>/                   # 测试执行截图
├─ logs/agentboard.log              # 后端日志
├─ logs/agent-router.log            # 路由文本日志
├─ logs/agent-routes.jsonl          # 最近路由决策记录
├─ logs/opencode-api-doctor.log     # 插件日志
├─ logs/browser-lab/<scanId>/       # 巡检报告、scan.log
├─ browser-profile/                 # 独立 Edge profile
├─ config.json                      # 设置、项目列表
├─ token                            # 本地 API token
└─ agentboard.db                    # 测试用例、执行记录、知识库
```

### 5.2 备份与恢复

- Agent / Skill / Command 写入前都会快照；失败自动回滚；
- 历史页点 **回滚** 会按文件恢复到写入前状态，并 reload；
- 项目级与全局同名文件冲突时，overlay 会备份全局文件，切走时恢复；
- 不要手动删除 `agentboard.db`，否则用例、执行记录和知识库一起丢；
- 项目目录删掉不会丢 AgentBoard 里的项目级配置，但会失去同步来源。

### 5.3 建议备份

如果只想备份“工作成果”，优先备份：

```text
D:\AgentBoardData\agentboard.db
D:\AgentBoardData\projects\
D:\AgentBoardData\config.json
```

---

## 6. MCP / CLI 速查

### 6.1 CLI

```powershell
# 启动客户端
.\scripts\client.ps1
.\scripts\dev.ps1

# 构建
.\scripts\build.ps1
.\scripts\build-client.ps1

# 截图 / 文本诊断
D:\AgentBoard\scripts\api-diagnose.cmd "D:\path\error.png" --json
D:\AgentBoard\scripts\api-diagnose.cmd --text "POST /developApp/createApp 500" --json

# 指定项目
D:\AgentBoard\scripts\api-diagnose.cmd --text "..." --project p-ca60d5d6

# 诊断并保存预检报告（插件使用）
D:\AgentBoard\scripts\api-diagnose.cmd --text "..." --save --json

# 直接保存一份最终排查记录（插件自动保存最终结论时使用）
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

### 6.3 MCP 配置要点

- 统一前缀 `ab-*`；
- 可在 **环境体检 → OpenCode 集成 → 安装缺失 MCP** 一键安装，安装前会备份全局配置；
- 全部通过 stdio 启动，包装器在 `scripts\agentboard-*-mcp.cmd`；
- 环境变量 `AGENTBOARD_HOME` 指向数据目录；
- `ab-checks` 只接受 `package.json` 中已有的脚本名，不接受任意 shell 命令；
- `checks_run` 默认超时 180 秒，最长 600 秒；
- `ab-browser` 与桌面客户端共用 CDP 端口和 Edge profile。

完整 JSON 配置见 [README.md 第 7.6 节](./README.md#76-其他-mcp)。

---

## 7. 每日 / 每周 checklist

### 每天开始

- [ ] 启动客户端，确认 8787 正常
- [ ] 概览确认 OpenCode 就绪、Doctor 无 error
- [ ] 项目页确认当前项目正确
- [ ] 如果项目内配置有变化，先同步

### 开发中

- [ ] 改 Agent / Skill / Command 前先确认作用域和当前项目
- [ ] 保存前先 **校验**，看目标路径和警告
- [ ] 浏览器巡检只截接口报错页面，不把它当完整回归
- [ ] 关键流程写成测试用例，关键操作后加 `assert no-api-error`

### 执行后

- [ ] 看执行记录的失败步骤、console、网络、截图
- [ ] 知识库检索相同错误，确认是否已有签名 / 修复
- [ ] 修复后重跑用例
- [ ] 标记错误签名 `fixed`
- [ ] 写一条排查记录（根因 / 修复）

### 每周

- [ ] 知识库同步一次
- [ ] 清理不再需要的测试用例和旧报告
- [ ] 检查历史快照，确认没有需要回滚的配置
- [ ] 关注接口索引是否因项目结构调整而漏扫

---

## 8. 常见问题

### Q1：Doctor 提示找不到 OpenCode CLI

- 确认终端里 `opencode --version` 可用；
- 如果是打包客户端，确认 OpenCode 已安装并在 PATH 中；
- 在 **设置** 里手动指定 OpenCode 配置目录；
- 重新打开客户端。

### Q2：保存 Agent 后提示 reload 失败

- 先看弹窗里的 `opencode reload` 输出；
- 常见原因是 frontmatter 不合法、同名文件被占用、OpenCode 正在运行冲突；
- 保存失败会自动回滚；
- 修复后可以在 **历史** 里确认回滚点。

### Q3：项目级 Agent 保存了但 OpenCode 里看不到

- 确认该项目是 **当前项目**；
- 项目未激活时只保存到 AgentBoard，不会 overlay 到全局；
- 切换项目后再看；
- 检查 `opencode debug agents`。

### Q4：项目目录不存在

- 项目记录还在，AgentBoard 备份也还在；
- 重新挂载磁盘或恢复目录后，编辑项目路径；
- 目录不存在时不能切换为当前项目。

### Q5：Browser Lab 打不开 / 巡检失败

- 确认 Edge 已安装；
- 确认 CDP 端口没有被其他进程占用；
- 关闭正在运行的共享浏览器后再试；
- 看 `D:\AgentBoardData\logs\browser-lab\<scanId>\scan.log`；
- 如果页面提示“后端还是旧版本”，关闭客户端后重新运行 `scripts\client.ps1`。

### Q6：巡检没有截图

- 只有出现接口报错（4xx / 5xx / requestfailed）的页面才截图；
- 如果页面有网络问题但截图失败，展开页面会提示“截图失败”，去 `scan.log` 看原因；
- 普通 console 报错不一定触发截图，但会记录在事件里。

### Q7：测试用例一直“执行中”

- 同一时间只允许一个用例执行；
- 看执行记录里的当前步骤和错误；
- 可以点 **停止执行**；
- 检查 Edge 是否被其他操作占用。

### Q8：自动登录失败

- 确认账号和密码都填了；
- 有些系统需要先点“登录”再出现表单，工具会尝试登录页和登录链接，但不保证覆盖所有自定义登录；
- 可以在执行记录里看 `login.message`；
- 必要时把登录步骤写进 DSL（但不要把密码写进 DSL）。

### Q9：知识库搜不到

- 先点 **同步**，确认执行记录已入库；
- FTS5 trigram 中文最少 3 个字符，短词会回退 `LIKE`；
- 换更具体的关键词，例如接口路径、错误文本、页面 URL；
- 确认项目筛选没有选错。

### Q10：接口索引有接口但 0 个页面

- 常见于安全软件 / DLP 对未签名 exe 返回加密源码；
- 客户端会保留旧索引，不会覆盖；
- 把 `AgentBoard.exe` 加入白名单；
- 或用源码 venv 重扫：

```powershell
.\scripts\scan-api-index.cmd --project p-fe6beebd
```

### Q11：AI 生成 / 细化失败或超时

- 确认 OpenCode 的默认模型可用；
- 缩短描述后重试；
- 看生成日志里的 `opencode run` 输出；
- 测试用例 AI 细化最多 20 步、180 秒。

### Q12：命令 `/xxx` 不出现

- 确认命令已保存，且命令 ID 正确；
- 确认作用域和当前项目；
- 保存后会执行 `opencode reload`；
- 删除命令会同时删除 OpenCode 命令文件。

### Q13：切换项目后全局配置变了

这是 overlay 的预期行为：

- 当前项目的项目级 Agent / Skill / Command 会复制到全局；
- 上一个项目的副本会移除；
- 被覆盖的全局同名文件会备份，切走时恢复；
- 不要同时手工修改全局同名文件。

### Q14：密码存在哪

- 测试用例密码用 Windows DPAPI 加密，存在 `agentboard.db`；
- Browser Lab 的账号密码只用于本次巡检，不落盘、不写日志；
- 知识库入库前会脱敏 JWT / token / password / cookie；
- 原始 `test_run_events` 仍可能包含敏感字段，注意数据目录权限。

### Q15：Agent 打开后 Prompt 乱码 / 描述为空

通常不是文件内容丢失，而是运行中的客户端读到了缓存或安全软件返回的异常内容：

- 先在 Agents 页点 **刷新**，关闭后重新打开 Agent；
- 仍异常时，用 Agents 页重新保存，或去 **历史** 回滚到上一次正常版本；
- 如果反复出现，把 `AgentBoard.exe` 加入安全软件 / DLP 白名单；
- 尽量不要在 AgentBoard 运行期间用外部编辑器直接改 Agent Markdown。

---

## 9. 边界与注意事项

- 知识库是关键词检索（FTS5 trigram），还没有向量 / hybrid；
- 接口索引是静态分析，不执行项目；动态拼接 URL、复杂依赖可能漏；
- 全局组件可能没有路由，报告会标为“全局组件”；
- OCR 要求截图里有可读的接口路径 / Request URL / operationId；只有“请求失败”无法定位；
- OCR 对 `0/O`、`5/S` 做了状态码归一化，路径字符仍需基本清晰；
- 只有明确 `Status Code` / `HTTP 500` 才提取状态码，不会从 hex / 时间戳猜；
- Agent 代码修复默认 `edit: ask`，不会静默修改；
- `ab-impact` 是启发式分析，动态 URL、未登记用例或未映射页面可能漏报；
- `ab-checks` 只执行 `package.json` 中已有的脚本；
- `ab-browser` 与桌面客户端共用 CDP 端口和 Edge profile，同一时间只应有一个浏览器操作方；
- `ab-test` 同一时间只允许一个 run；
- 部分安全软件 / DLP 会影响打包客户端读取源码，导致接口索引 0 页面；
- 原始日志可能包含敏感字段；知识库入库时脱敏，但原始执行事件保留原文。

---

## 附录：名词表

| 名词 | 含义 |
|---|---|
| 全局 Agent / Skill / Command | 写在 `~/.config/opencode` 下，所有项目共享 |
| 项目级 Agent / Skill / Command | 主副本在 `D:\AgentBoardData\projects\<id>\`，当前项目激活时 overlay 到全局 |
| overlay | 把当前项目副本复制到全局、切走时移除并恢复的机制 |
| 用例卡 | 知识库里的测试用例文档，包含名称、项目、URL、账号、描述、步骤 DSL |
| 执行卡 | 知识库里的执行记录文档，包含 run 元数据、步骤、接口、异常信号、截图指针 |
| 错误签名 | URL、UUID、hex、长数字归一化后的错误文本，跨执行聚合 |
| 排查记录 | 人工或 Agent 写入的根因 / 修复 / 备注，存在 `kb_annotations` |
| 接口索引 | 从 Swagger / service / api / pages / router 静态分析出的“接口 → 页面 / 路由”映射 |
| 引用 | `run:<id>#step-<n>` 或 `doc:<id>#Lx-Ly`，用于把结论指回证据 |
| Browser Lab | Edge + CDP 的探索式巡检，只给接口报错页面截图 |
| api-doctor | 全局 Agent + 插件：截图 / curl → OCR / 解析 → 反查 → 预检 → 最小修复 |