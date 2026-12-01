# AgentBoard

> 面向 OpenCode 的本地「配置与内容工作台」：管理多个项目目录、全局 / 项目级 Agent 与 Skill，支持本地新建与远程导入三方 Skill，并通过 `opencode reload` 同步到本机 OpenCode。

**当前状态：v0.1 可运行版本（2026-12-01，持续补齐中）。** 方案文档仍是 v0.3；可运行代码在 `backend/` 与 `frontend/`，已覆盖桌面壳、Agent / Skill 写入与回滚闭环、多项目目录、Skill 管理，以及本地「测试执行经验知识库」v1。

---

## 0. 快速开始（v0.1）

```powershell
# 一次性安装（uv + pnpm）
uv sync --project backend --all-extras
pnpm --dir frontend install

# 启动桌面客户端（首次会自动构建前端）
.\scripts\client.ps1
# 也可以双击 scripts\client.bat

# 开发模式：后端 :8787 + Vite :5199，并自动用 Edge 打开界面
.\scripts\dev.ps1

# 只构建
.\scripts\build.ps1
```

数据目录：`D:\AgentBoardData`（`scripts/client.ps1` / `dev.ps1` 默认；可用 `AGENTBOARD_HOME` 覆盖），日志在 `logs\agentboard.log`。下文旧示例中的 `%LOCALAPPDATA%\AgentBoard` 均对应当前这个数据目录。

v0.1 已实现：

- **概览**：OpenCode 版本、配置目录、当前项目 / 项目数量、Agents / Skills / 备份数量、Doctor 体检；
- **项目目录**：维护多个本地项目，支持系统文件夹选择、编辑、移除、切换当前项目；切换后自动 `opencode reload`。旧版单一 `projectRoot` 会自动迁移为项目列表；
- **同步**：扫描所有登记项目里的 `.opencode/agents`、`skills/`、`.opencode/skills/`，备份后复制到 AgentBoard 对应项目备份；项目目录原文件保留；当前项目自动重新同步全局并 reload；
- **Agents**：读取全局与 AgentBoard 项目级备份，按作用域 / 项目筛选；创建时可选全局或某个项目；可关联全局 / 所选项目的 Skills，保存时写入 skill 权限和 system prompt 中的可用 Skills 区块；项目级内容在切换当前项目时同步到全局；
- **Skills**：读取全局与 AgentBoard 项目级备份；支持本地新建、AI 生成 / 优化 `SKILL.md` 正文、编辑、删除、远程导入（GitHub 目录 / 文件、原始 `SKILL.md`、zip / tar.gz）、中文描述（`description_zh`）、全局 / 项目级作用域；切换项目时同步当前项目副本到全局；
- **安全写入**：写入前快照到 `%LOCALAPPDATA%\AgentBoard\backups`，写入后以目标项目为 cwd 执行 `opencode reload` + `opencode debug agents` 校验，失败自动回滚；Skill 写入带重试与回滚；
- **历史**：文件级备份列表与一键回滚；
- **Browser Lab**：固定使用 Microsoft Edge（独立 profile + CDP），自动登录并巡检同源页面，采集 console / pageerror / 4xx / 失败请求；只为接口报错页面截图，截图写入所选项目，日志与报告写入 AgentBoard 数据目录；
- **测试用例**：按项目维护用例名称、页面路径、账号密码、执行描述和步骤 DSL；支持 AI 细化执行流程；点击「立即执行」会打开 Edge、自动登录、执行步骤，并把步骤、console / network 和截图写入本地 SQLite（`D:\AgentBoardData\agentboard.db`，截图存 `D:\AgentBoardData\tests\<runId>\`）；密码使用 Windows DPAPI 加密；
- **知识库 v1**：把测试用例与执行记录蒸馏成用例卡 / 执行卡 / 错误签名 / 排查记录，写入同一个 SQLite；执行结束自动入库，支持全量回填、重建索引、FTS5 中文子串检索、按项目 / 来源 / 状态过滤、错误签名聚合、人工记录根因与修复；日志入库前自动脱敏 JWT / token / password / cookie；
- **接口索引 v1**：按项目扫描 Swagger / service / `src/api` / 页面 / 路由，建立「接口 → 调用页面 → 路由」映射；知识库「接口索引」页支持按项目配置扫描目录、自动扫描、按路径 / operationId / 摘要反查页面；
- **截图 OCR 排障 v1**：OpenCode 聊天里附带接口报错截图或 curl / 接口文本时，插件自动 OCR 识别接口方法、路径、状态码，反查页面 / 路由与历史失败、错误签名；自动保存排查记录并切到 `api-doctor` Agent；提供 `ab-kb` MCP（含 `kb_save_note`）与 `scripts/api-diagnose.cmd` CLI；知识库 UI 不再提供手工截图排障 Tab；
- **设置**：OpenCode 配置目录、CDP 端口、默认视口；项目目录统一在「项目」页管理；
- **桌面客户端**：固定侧边栏 + 顶部栏，仅内容区滚动；窗口 / 任务栏使用 AgentBoard 品牌图标。

本版暂不含：Pack 导入导出、MCP 管理界面、模型配置、Agent 级知识库绑定、向量检索、Dev Cockpit 启动子应用、Playwright 用例生成、Skill 市场搜索与版本更新。这些按 README 后续阶段推进；知识库的后续方案见 [9.6](#96-后续执行计划下次从这里继续)。

> 项目模型：项目级 Agent / Skill 统一保存在 AgentBoard 的 `projects/<projectId>/` 备份中，不写入项目目录。切换当前项目时，把该项目副本复制到 `~/.config/opencode`，并移除上一个项目的副本；被覆盖的同名全局文件会备份，切走时恢复。项目目录只用于标识和 `opencode` cwd，删除项目目录不会丢失 AgentBoard 备份。

---

## 目录

- [0. 快速开始（v0.1）](#0-快速开始v01)
- [1. 产品定位](#1-产品定位)
- [2. 现状核对](#2-现状核对)
- [3. 总体架构](#3-总体架构)
- [4. 与 OpenCode 的集成契约](#4-与-opencode-的集成契约)
- [5. 功能模块](#5-功能模块)
- [6. 模型配置](#6-模型配置)
- [7. 三方 Skill 市场](#7-三方-skill-市场)
- [8. 动态生成](#8-动态生成)
- [9. 本地知识库](#9-本地知识库)
- [10. bw-web 首个 Pack](#10-bw-web-首个-pack)
- [11. 技术选型](#11-技术选型)
- [12. 目录结构](#12-目录结构)
- [13. 里程碑](#13-里程碑)
- [14. 风险与对策](#14-风险与对策)
- [15. 待确认事项](#15-待确认事项)

---

## 1. 产品定位

**AgentBoard 不是另一个 AI 聊天客户端，而是 OpenCode 的配置与内容工作台。**

OpenCode 已经是 Agent 运行时，AgentBoard 负责它周边缺失的部分：

1. 管理 MCP 服务、Agent 模式、提示词、知识库；
2. 用自然语言「生成」新的 MCP / Agent / Prompt；
3. 把内容打包成可版本化的 **Pack**；
4. 一键物化到本机 OpenCode 全局或项目配置；
5. 把 bw-web 的前端开发经验沉淀成可复用的 Pack，供其他前端项目使用。

核心闭环：

```text
描述需求 / 导入仓库
      ↓
生成或整理成 Pack
      ↓
预览 diff
      ↓
写入 OpenCode（agents / commands / skills / mcp）
      ↓
opencode reload + 校验
      ↓
可回滚
```

### 明确不做

- 不自建 Agent 运行时，不做聊天客户端；
- 不做通用代码编辑器，只编辑 Prompt / Agent / 配置；
- 不做云端多租户，v1 是本地单用户工具；
- 不自动上线未经测试的生成代码，所有生成物必须经过预览与确认。

---

## 2. 现状核对

### 2.1 项目目录

AgentBoard 维护一个**项目目录列表**：每个登记项目都有独立的项目级 Agent / Skill 备份（保存在 AgentBoard），可以在「项目」页新增、编辑、移除，并设置「当前项目」。当前项目用于：

- Agents / Skills 默认筛选与排序；
- 创建项目级内容时的默认目标；
- 决定哪一份项目备份同步到 `~/.config/opencode`；
- `opencode reload` / `opencode debug agents` 的工作目录。

首个接入项目是 `D:\bw-online\bw-web`。它原本是 v1 前端 Agent / Skill 的参考来源，现在作为普通项目目录管理。项目内原有的 `skills/` 与 `.opencode/agents` 会在升级后迁移到 AgentBoard 备份，并保留迁移快照。

该项目具备：

- pnpm 10 + Turborepo 2 的 monorepo；
- 11 个应用（`bw-cloud-main`、`bw-cloud-bm`、`bw-cloud-maintain`、`bw-monitor`、售后 V6 等）；
- React 19 / Vite 8 / Ant Design 6 / TypeScript 5.9 / Tailwind 3.4；
- 已有 10 个 OpenCode skills（`skills/`）；
- 已有 2 个 Cursor skills（`.cursor/skills/`）；
- 23KB 项目规范（`.cursor/rules/rules.mdc`）；
- 完整的 `README.md`、`apps/README.md`、`docs/*.md`（微前端、构建部署、运行时流程、技术设计）；
- 现有 `opencode.json` 注册了 `./skills`；升级后这些 Skill 会迁移到 AgentBoard 项目备份，`skills/` 目录不再由 AgentBoard 写入。

> `D:\bw-web` 是另一份旧副本（React 18 / Vite 6），不要误加入项目列表。

**升级迁移**：启动时会扫描每个项目的 `.opencode/agents`、`skills/`、`.opencode/skills/`，把内容复制到 AgentBoard 的 `projects/<id>/`，同时在 `%LOCALAPPDATA%\AgentBoard\migrations/<timestamp>/` 留一份迁移快照；项目目录里的原文件保留，方便继续在项目内维护。

### 2.2 OpenCode V2 扩展点

OpenCode V2 提供了非常适合本工具的扩展机制：

- Agent / Command / Skill 都是目录里的 Markdown 文件，直接写入即可被自动发现；
- 只有 MCP、`default_agent`、`instructions`、`references` 需要改 `opencode.jsonc`；
- `opencode reload` 可以热加载配置；
- `opencode mcp list`、`opencode debug agents`、`opencode debug config` 可以做应用后校验。

---

## 3. 总体架构

```text
┌──────────────────────────── AgentBoard.exe ────────────────────────────┐
│                                                                        │
│  React SPA (Vite)  ⇄  FastAPI (127.0.0.1 + 随机端口 + token)           │
│                              │                                         │
│        ┌─────────────────────┼─────────────────────┐                   │
│        ▼                     ▼                     ▼                   │
│  SQLite (WAL/FTS5)     Pack / Deploy Engine   Generation Engine        │
│        │                     │                     │                   │
│        ▼                     ▼                     ▼                   │
│  KB Store / Index      OpenCode Adapter       Model Registry           │
│                              │                Skill Marketplace       │
│                              │                                         │
└──────────────────────────────┬─────────────────────────────────────────┘
                               │ 写入 / 校验
                               ▼
        ~/.config/opencode/{agents,commands,skills,opencode.jsonc}
                               │
                               ▼
                     OpenCode V2 后台服务
                               │ 启动 stdio
                               ▼
                 agentboard-mcp.exe kb  ──读取──▶ SQLite 知识库
```

进程模型：

| 进程 | 作用 |
|---|---|
| `AgentBoard.exe` | pywebview 窗口 + FastAPI 本地服务 + 后台任务 |
| `agentboard-mcp.exe <name>` | 内置 MCP：kb / runtime / browser / checks / impact；被 OpenCode 以 stdio 启动，不依赖 GUI 常驻 |
| 生成的 MCP 服务 | 每个服务独立目录 + 独立 Python 虚拟环境，由 OpenCode 启动 |
| OpenCode 后台服务 | Agent 实际运行的地方 |

设计原则：

- **文件优先**：Agent / Command / Skill 直接写文件，减少配置合并风险；
- **配置最少化**：只有 MCP 等少数内容需要改 JSONC；
- **可回滚**：每次应用都有备份、manifest、校验和回滚点；
- **离线可用**：知识库 MCP 不依赖 GUI 进程。

### 3.1 开发 - 调试 - 自测闭环

这是工具真正的价值所在：让 OpenCode 不用猜命令、猜端口、猜页面、猜错误。

```text
需求 / 缺陷
  ↓
ab-bw-impact 定位 app / package / route / API / i18n / 受影响测试
  ↓
ab-bw-runtime 启动 main + 子应用，返回端口、URL、日志
  ↓
ab-bw-browser 打开页面，收集 console / network / 截图
  ↓
Agent 修改代码
  ↓
ab-bw-checks 跑受影响 lint / type-check / i18n / build / e2e
  ↓
ab-bw-browser 重新加载，验证 console / network / 视觉 / RTL
  ↓
bw-fe-verify 按 Definition of Done 给出通过 / 不通过
  ↓
证据包：命令 + 日志 + 截图 + trace + diff + 环境信息
```

核心原则：

- **Agent 不直接猜**：端口、环境、路由、API、i18n 都从 MCP 查；
- **能自动验证的，不靠口头“已完成”**：检查结果、截图、日志必须留下证据；
- **只跑受影响范围**：自测按需选择 app / 子应用组合（main + 本次改动的子应用），用依赖图 + turbo filter，避免全量启动和全仓库 lint / build；
- **人类随时可接管**：每个动作都有 UI 按钮、日志和停止入口。

---

## 4. 与 OpenCode 的集成契约

### 4.1 写入位置

| 产物 | 全局位置 | 项目级备份（AgentBoard） | 生效 / 校验 |
|---|---|---|---|
| Agent | `~/.config/opencode/agents/<id>.md` | `%LOCALAPPDATA%\AgentBoard\projects\<id>\agents\<id>.md` | 切换项目时复制到全局，`opencode debug agents`（cwd = 项目） |
| Skill | `~/.config/opencode/skills/<id>/SKILL.md` | `%LOCALAPPDATA%\AgentBoard\projects\<id>\skills\<id>/` | 切换项目时复制到全局，`opencode reload` |
| Command | `~/.config/opencode/commands/<id>.md` | 后续支持 | 命令列表 / `opencode reload` |
| MCP | `~/.config/opencode/opencode.jsonc` → `mcp.servers` | 后续支持 | `opencode mcp list` |
| 默认 Agent | 同上 → `default_agent` | 后续支持 | `opencode debug config` |
| 指令 / 参考 | 同上 → `instructions` / `references` | 后续支持 | `opencode reload` |

> 不硬编码全局路径。启动时优先用 `opencode debug paths` 获取真实目录，兼容 `XDG_CONFIG_HOME` 和 `%ProgramData%\opencode`。

**切换项目时**：AgentBoard 先把上一个项目复制到全局的 Agent / Skill 移除（如有同名全局文件则恢复备份），再把当前项目的备份复制到 `~/.config/opencode`，最后执行 `opencode reload`。因此项目级内容只在 AgentBoard 当前项目下“生效”，但物理位置是全局配置；如果绕过 AgentBoard 在别的项目启动 OpenCode，会看到当前激活项目的副本。

### 4.2 V2 字段约定

必须使用 V2 原生形态，避免写出 V1 字段：

- 是 `agents`、`commands`、`mcp.servers`，不是 V1 的 `agent`、`command`、`mcp.<name>`；
- Agent 用 `permissions` 数组，不再用 `tools` / `permission` / `prompt` / `temperature`；
- MCP 用 `disabled: true`，不是 `enabled`；
- Agent 的 Markdown body 就是 system prompt；frontmatter 只放 `description / mode / model / permissions / steps` 等；
- Command body 就是模板，支持 `$ARGUMENTS`、`$1`；
- Skill 的 ID 由目录名决定，不是 frontmatter 的 `name`；
- `mcp.servers` 中每个服务用 `type: local | remote`。

### 4.3 防污染策略

- 所有 Agent / Command / Skill 使用统一前缀，例如 `bw-*`；
- MCP 服务统一用 `ab-*` 前缀；
- 维护 `.agentboard/manifest.json`，记录哪些键 / 文件是 AgentBoard 写的、上次 hash 是多少；
- 只改自己拥有的条目，不碰用户手写的内容；
- 每次应用前备份，应用后校验，失败自动回滚。

### 4.4 MCP 写入策略

1. 新增优先调用 `opencode mcp add --global`，比直接改 JSON 更安全；
2. 删除、`disabled`、`timeout`、`cwd`、`codemode` 等 CLI 不覆盖的字段，使用自研 **JSONC Patch** 模块做最小文本替换；
3. JSONC Patch 必须保留注释、尾逗号、CRLF、中文；用测试用例覆盖空文件、无 `mcp` 块、嵌套对象等场景；
4. 写入流程：备份 → 临时文件 → `os.replace` → `opencode reload` → `opencode mcp list` 校验 → 失败回滚。

---

## 5. 功能模块

### 5.1 Pack 中心

Pack 是 AgentBoard 的核心抽象：一个可导入、导出、版本化的内容包。

```text
packs/bw-web/
  pack.yaml              # 名称、版本、适用项目、依赖
  agents/*.md            # 直接对应 OpenCode agent
  commands/*.md          # 直接对应 OpenCode command
  skills/*/SKILL.md      # 直接对应 OpenCode skill
  prompts/*.md           # 提示词片段 / 模板
  mcp/*.yaml             # MCP 模板，支持变量
  kb/sources.yaml        # 知识库来源
  instructions/*.md      # 项目级指令
```

能力：

- 内置 Pack + 用户自建 Pack；
- 导入现有仓库资产（`.cursor/rules`、`.cursor/skills`、`skills/`、`docs/`）；
- 导出 zip 给同事，或提交到 Git；
- 安装 / 升级 / 回滚；
- 冲突检测：用户改过的文件不静默覆盖，给三方 diff。

### 5.2 MCP 管理器

- 本地 / 远程 MCP 的增删改查；
- 模板市场：filesystem、git、context7、Playwright、Chrome DevTools、KB 等；
- 环境变量与密钥管理：密钥进 Windows Credential Manager，配置里只写引用；
- 生成 MCP 时使用 `mcp_codegen` 角色绑定的模型，支持临时覆盖；
- 连通性测试：用 Python MCP client 连接，列出 tools / resources / prompts；
- 工具权限建议：OpenCode 的 MCP 工具名是 `<server>_<tool>`，可生成推荐的 `permissions`；
- 状态展示：已连接 / 待 OAuth / 失败 / 已禁用；
- OAuth 登录交给 OpenCode 的 `/mcps` 或 `opencode mcp auth`，AgentBoard 不重复实现。

### 5.3 Agent Studio

- 表单化编辑：名称、描述、模式（primary / subagent / all）、模型、权限、步数、颜色；
- 作用域：全局 / 项目级；项目级从已登记项目中选择目标目录，编辑时锁定项目，避免静默搬移；
- 关联 Skills：全局 Agent 只能关联全局 Skill；项目级 Agent 可关联全局 + 本项目的 Skill，保存时合并 `skill` 权限并在 system prompt 末尾维护「可用 Skills」区块；
- 列表支持按全部 / 全局 / 项目级筛选，并优先展示当前项目的项目级 Agent；
- 模型选择来自「模型配置」，并实时校验该模型在 OpenCode 是否可用（后续）；
- Markdown 实时预览；
- 权限构建器：只读、可编辑、可执行命令、禁止外部目录等；
- 从自然语言生成 Agent（后续）；
- 校验：模型是否存在、权限 action 是否合法、引用的 skill / command 是否存在、是否误用 V1 字段；
- 保存到 AgentBoard 项目备份；如果该项目就是当前项目，立即同步到全局并以项目为 cwd 执行 reload + `opencode debug agents`，失败自动回滚；
- 试跑：可选调用 `opencode run --agent <id> --format json`，在指定目录跑一个最小任务（后续）；
- 版本与 diff（后续）。

### 5.4 提示词库

按用途分四类：

- System Prompt 片段；
- Slash Command；
- Skill；
- 项目 Instructions。

能力：

- 变量、片段组合、token 估算；
- 引用关系：哪些 Agent / Command 在用这个片段，改动前提示影响面；
- 版本、diff、回滚；
- 导出为 OpenCode 的 command / skill / instructions；
- 从 Cursor rules 转换：按标题拆成多个规则片段，避免一个 23KB 的规则文件全部塞进上下文。

### 5.5 本地知识库

**当前 v1 先落「测试执行经验」：** 用例卡、执行卡、错误签名与排查记录自动汇入，FTS5 关键词检索 + 引用；项目文档 / 源码入库、向量检索与 KB MCP 按 [9.6](#96-后续执行计划下次从这里继续) 推进。

**默认完全本地，不需要云端。** 索引、原文快照、向量都放在本机 SQLite，离线也能用；只有从市场导入 Skill 或主动开启云同步时才会联网。云端同步 / 团队共享是可选能力，不是 v1 的前提。

- 多来源：本地目录、Git 仓库、单文件、URL；
- 多集合：每个项目一个「执行经验」集合；文档 / 个人笔记集合后续再加，不接入 `frontend-common`；
- 增量同步：按 git commit + mtime + hash；
- 解析：Markdown / MDX / 文本 / JSON / YAML / TS/TSX（可选 tree-sitter）；
- 分块：按标题 + 代码块边界，保留 `path / heading / line_start / line_end`；
- 中文检索：v1 用 FTS5 trigram（子串匹配）；后续可加 jieba 预分词；
- 向量检索：本地 ONNX（fastembed，模型随安装包内置），默认 hybrid（BM25 + 向量 + RRF）；
- 零模型兜底：未配置或加载失败时自动退回纯关键词检索；
- 检索测试页：输入 query，展示命中片段、来源、分数；
- 作为 MCP 暴露给 OpenCode：`kb_search`、`kb_read`、`kb_outline`、`kb_sources`；
- 返回带引用的结果，Agent 可以给出 `docs/xxx.md:42` 这样的出处。

**为什么用 MCP 而不是只靠 OpenCode 的 `references`？**

`references` 适合把目录挂给 Agent 自己读；KB MCP 提供的是「检索 + 排序 + 引用 + 跨项目复用」，更适合大仓库和规范类知识。

### 5.6 部署与回滚中心

- 选择 Pack + 目标（全局 / 某个项目）；
- 生成 staging 目录；
- 展示文件级 diff + 配置级 diff；
- 冲突处理：覆盖 / 跳过 / 另存新名字；
- 应用后自动 `opencode reload`；
- 校验 Agent 是否可见、MCP 是否连接；
- 部署历史 + 一键回滚；
- 备份目录：`%LOCALAPPDATA%\AgentBoard\backups\<timestamp>\`。

### 5.7 Doctor / 设置

- OpenCode 是否安装、版本、服务状态；
- 全局 / 项目配置路径；
- 配置解析是否成功；
- MCP 连接状态；
- 重复 Agent / Skill ID（同一作用域 / 项目内）；
- 权限冲突；
- 模型列表、模型与 OpenCode 的同步状态；
- Skill 来源、版本、hash 与冲突；
- 生成器 / embedding 的 provider 配置；
- Node / pnpm 版本、`pnpm install` 状态；
- 端口占用、API base URL 连通性；
- Chrome / Edge、CDP 端口、云效 profile 状态；
- E2E 配置、测试账号、feature flag 状态。

### 5.8 页面结构

| 页面 | 状态 | 核心操作 |
|---|---|---|
| 概览 | 已实现 | OpenCode 状态、当前项目、Agents / Skills / 备份数量、Doctor 摘要、快捷入口 |
| 项目 | 已实现 | 多项目目录增删改、系统文件夹选择、当前项目、切换后自动 reload |
| 同步 | 已实现 | 扫描所有项目目录，把项目内 Agent / Skill 备份后同步到对应 AgentBoard 项目备份 |
| Agents | 已实现 | 全局 / 项目级列表与筛选、创建 / 编辑 / 删除、权限编辑、模型校验 |
| Skills | 已实现 | 全局 / 项目级列表、本地新建、AI 生成正文、编辑、删除、远程导入、中文描述、路径与来源 |
| 调试台 | 已实现 | Edge + CDP、自动登录、同源页面巡检、接口报错截图、日志写入 AgentBoard 数据目录 |
| 测试用例 | 已实现（v1） | 按项目维护用例、步骤 DSL、AI 细化、立即执行、SQLite 执行记录 |
| 知识库 | 已实现（v1） | 执行记录入库、来源 / 状态过滤、FTS5 检索、错误签名、根因 / 修复记录、重建索引 |
| 接口索引 | 已实现（v1） | 按项目扫描接口与调用页面、配置 globs、自动扫描、反查路由 |
| 截图排障 | 已实现（v1） | OpenCode 插件自动 OCR / 反查页面 / 保存记录；api-doctor Agent |
| 历史 | 已实现 | 备份列表、一键回滚 |
| 环境体检 | 已实现 | OpenCode、配置目录、项目目录、Node / pnpm、Playwright |
| 运行 | 规划 | App / 子应用启动、端口、日志、环境切换、API 连通性 |
| 自测 | 规划 | lint / type-check / i18n / build / e2e、视觉、RTL、a11y、性能 |
| 影响 | 规划 | 路由图、依赖图、diff 影响面、API / i18n 使用关系 |
| 踩坑 | 规划 | 错误知识库、已知问题、修复记录 |
| MCP | 规划 | 服务列表、模板市场、测试、状态、权限建议 |
| 模型 | 规划 | Provider、自定义模型、能力探测、角色绑定、同步 OpenCode |
| 市场 | 部分实现 | 已支持单条远程导入；市场搜索、精选索引、版本更新待实现 |
| Prompts | 规划 | 片段、命令、技能、组合、版本 |
| 知识库 | 已实现（v1） | 来源、集合、同步、检索测试、统计；向量模型、KB MCP 待后续 |
| Packs | 规划 | 安装、导入、导出、升级、差异 |
| 部署 | 规划 | 目标选择、diff、应用、历史、回滚 |
| 设置 | 已实现 | OpenCode 配置目录、CDP 端口、视口、日志与诊断入口 |

### 5.9 本地开发运行时（Dev Cockpit）

目标：把「起服务、找端口、看日志、切环境」变成结构化工具，而不是让 Agent 猜。

- 启动：复用现有 `pnpm dev:bw-cloud [apps]` / `dev:bw-cloud:test`，不重造；
- 按需启动：只起本次改动涉及的 main + 子应用组合，不默认拉起全部 11 个应用；
- App 选择：main 必选，子应用多选；记住上次组合；
- 端口：从 Vite 输出 / `vite.config` / `.env` 解析，检测冲突，展示实际端口；
- 就绪：等待 ready 日志或轮询 URL，返回可访问地址；
- 日志：ring buffer，按 app 分组，错误高亮；支持搜索、复制、导出；
- 停止 / 重启：Windows 下杀进程树，避免残留；
- 环境：dev / test / pre-prod / prod / intranet；
  - 读取各 app `.env.*`，展示实际 API base URL、ODM_ID、缺失变量；
  - dev 直连 `10.0.10.x`，test 走 `/bw-api` 代理，不能只靠切 mode 猜；
- 微前端：main + 子应用组合、standalone / integrated 两种模式；
- 连通性：检测 API base URL、npm registry、Chrome 调试端口；
- 暴露为 `ab-bw-runtime` MCP，只允许执行白名单脚本。

### 5.10 浏览器调试与自测（Browser Lab）

目标：让 Agent 能「看到」页面，而不是只看代码。

- 浏览器：外部 Chrome / Edge + 独立 profile + CDP；或 Python Playwright；
- 自动巡检：输入入口 URL 与登录账号密码；入口页没有登录表单时会跟随登录链接或尝试 `/login`，登录后再遍历同源链接；日志与报告保存到 AgentBoard 数据目录的 `logs/browser-lab/<scanId>/`（`report.json` / `report.md` / `scan.log`），截图保存到所选项目的 `.agentboard/browser-lab/<scanId>/shots/`；仅接口报错的页面保存截图；
- 页面：打开 URL、点击、输入、等待、刷新；
- 观测：console、未捕获异常、失败请求、慢请求、HMR 错误、source map 堆栈；
- 截图：全页 / 元素 / 视口；DOM 快照；
- 多语言：zh-CN / en-US / ar-SA / pt-PT；RTL 布局、长文本溢出；
- 视觉：截图 diff，阈值可配；
- 可访问性：axe-core 注入，输出 critical / serious；
- 性能：Core Web Vitals、路由加载时间、资源大小；Lighthouse 可选；
- 测试：录制操作 → 生成 Playwright 用例；运行 `test:e2e` / `test:e2e:local` / `test:e2e:real`；
- 证据：截图、trace、console / network 日志、环境信息；
- 暴露为 `ab-bw-browser` MCP。

不建议 v1 内嵌浏览器预览：外部 Chrome 更接近真实环境，也方便复用云效登录态。

### 5.11 质量门禁与任务编排（Quality Gates）

- 检查项：lint、type-check、i18n:check、check:vite-config、build:test、e2e；
- 只跑受影响：`turbo --filter=...[base]` + 依赖图；
- 结构化解析：ESLint JSON、tsc、Vite overlay、Playwright JSON report；
- 结果：文件 / 行 / 规则 / 严重级别 / 修复建议；
- 任务：超时、取消、退出码、日志、产物；
- Definition of Done：见 10.13；
- 运行历史：谁触发、命令、耗时、结果、证据；
- 暴露为 `ab-bw-checks` MCP，只允许白名单脚本。

### 5.12 影响面与项目地图（Impact Graph）

- 图：app → package → route → page → API → i18n module → test；
- 输入：pnpm workspace、turbo graph、import graph、router config、swagger、locale 目录、e2e specs；
- 工具：
  - `analyze_diff(files)`：改动影响哪些 app / package / 测试；
  - `find_route(url)`：URL → app → page → 依赖；
  - `why_file(path)`：文件属于哪个 app / package，被谁引用；
  - `api_usage(operationId)`：哪些页面 / 文件在用；
  - `i18n_usage(key)`：哪些文件在用；
- 价值：Agent 不用全仓库搜索，也不会改错 app；
- 暴露为 `ab-bw-impact` MCP。

### 5.13 错误与踩坑知识库（Error KB）

- 知识库中的一个特殊集合：症状、根因、修复、涉及文件、验证方式、标签；
- 按错误消息 / 堆栈 / 关键字检索；
- 修复后可选记录（需确认），形成团队经验；
- 预置 bw-web 常见坑：
  - PowerShell 5.1 读写中文导致乱码 / BOM / U+FFFD；
  - Vite / React Compiler 配置；
  - qiankun / wujie 挂载、卸载、共享 React；
  - antd 6 API 变化；
  - React 19 Hook / 编译器；
  - Windows 文件名大小写；
  - Node / pnpm 版本；
  - `pnpm generate:local` 未执行；
  - dev 直连 API vs test `/bw-api` 代理；
  - 端口冲突；
  - turbo 缓存误判。
- 通过 `kb_search(collection="errors")` 或 `search_error` 暴露。

### 5.14 测试数据与登录态（Test Data & Session）

前端调试很大一部分时间卡在登录、租户、权限、数据上。

- 测试账号 / 角色 / 租户（本地加密存储）；
- 登录自动化：打开页面、填账号、保存 cookie / localStorage；
- 会话复用与重置；
- feature flag / ODM / 租户切换；
- Mock 场景：正常、空数据、慢、4xx / 5xx；
- 数据准备 / 清理脚本；
- 云效调试 Chrome profile 管理；
- 后期再做成 `ab-bw-testdata` MCP，默认只读、敏感操作需确认。

这一块安全要求最高：密钥进 keyring，不写配置，不进日志。

---

## 6. 模型配置

### 6.1 解决什么问题

AgentBoard 的生成能力（Agent 生成、MCP 生成、Prompt 生成）需要模型；生成的 Agent 又要在 OpenCode 里能真正运行。因此模型配置分两层：

| 层 | 用途 | 存储 |
|---|---|---|
| AgentBoard 生成层 | 用哪个模型来「生成」Agent / MCP / Prompt | AgentBoard SQLite + keyring |
| OpenCode 运行层 | 生成的 Agent 引用哪个 `provider/model` | OpenCode `providers` 配置 |

两者可以复用同一个 provider，也可以分开。关键是：**生成时选的模型，必须在 OpenCode 里也存在，否则生成的 Agent 跑不起来。**

### 6.2 Provider 管理

- 预设：OpenAI、Anthropic、Google、DeepSeek、通义千问、Moonshot、智谱、OpenRouter、SiliconFlow、Azure、Bedrock、Vertex；
- 本地：Ollama、LM Studio、vLLM；
- 自定义：任意 OpenAI 兼容网关（OneAPI、LiteLLM、公司内部网关等）；
- 字段：provider ID、显示名、base URL、runtime package、API Key、headers、代理、超时；
- 探测：`GET /v1/models` 拉模型列表，或手动录入 model ID；
- 从 OpenCode 导入：读取现有 `providers` / `opencode models`，避免重复配置。

自定义 provider 示例：

```jsonc
{
  "providers": {
    "my-gateway": {
      "name": "My Gateway",
      "package": "@opencode/ai/providers/openai-compatible",
      "settings": {
        "baseURL": "https://llm.example.com/v1",
        "apiKey": "{file:~/.agentboard/secrets/my-gateway.key}"
      },
      "models": {
        "coder-v2": {
          "modelID": "upstream/coder-v2",
          "name": "Coder V2",
          "capabilities": { "tools": true, "input": ["text"], "output": ["text"] },
          "limit": { "context": 200000, "output": 32000 }
        }
      }
    }
  }
}
```

### 6.3 自定义模型

每个模型记录：

- `modelID`（真正发给 API 的名字）与显示名；
- 上下文 / 输出上限；
- 能力：tools / vision / reasoning / structured output；
- 变体（如 `#high`、`#fast`）；
- 价格（可选，用于成本估算）。

重点不是「能填一个模型名」，而是**能力探测**：

- 是否支持 tool calling（生成 Agent / MCP 关键）；
- 是否支持 JSON / structured output（规格先行关键）；
- 实际上下文长度；
- 首 token 延迟与可用性。

模型列表里同时显示两个状态：`AgentBoard 可用`、`OpenCode 可用`。

### 6.4 Embedding 模型

向量模型单独作为一类模型管理：

- v1 只支持本地 fastembed（ONNX），模型随安装包内置，不依赖网络；
- 字段：维度、最大输入 token、query / passage 前缀、归一化方式；
- 模型随安装包放到 `%LOCALAPPDATA%\AgentBoard\models\`，首次启动直接可用；
- 与知识库集合绑定：一个集合同一时间只用一个 embedding 模型；
- 换模型必须重建索引，旧向量表保留到新索引完成；
- 远程 embedding 暂不做，后续如有需要再作为高级选项。

默认内置：

| 模型 | 维度 | 体积 | 语言 | 适用 |
|---|---|---|---|---|
| `BAAI/bge-small-zh-v1.5` | 512 | ~90MB | 中文 | 默认，适合 bw-web 文档 |

其他本地模型（多语、代码）作为可选下载：

| 模型 | 维度 | 体积 | 语言 | 适用 |
|---|---|---|---|---|
| `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | 384 | ~220MB | 多语 | 中英混合文档 |
| `jinaai/jina-embeddings-v2-base-code` | 768 | ~640MB | 多语 + 代码 | 代码 / 文档混合 |
| `intfloat/multilingual-e5-large` | 1024 | ~2.2GB | 多语 | 质量更高，但较重 |

### 6.5 角色绑定

不要让用户每次生成都选模型。按用途绑定默认模型：

| 角色 | 用途 |
|---|---|
| `agent_generation` | 自然语言 → Agent |
| `mcp_codegen` | 自然语言 → MCP 代码 |
| `prompt_generation` | 自然语言 → 提示词 |
| `review` | 生成结果自检 / 二次审查 |
| `embedding` | 知识库向量化 |
| `summary` | 标题、摘要等轻量任务 |

支持 fallback 链，例如：主模型失败 → 备用模型；结构化输出失败 → 支持 JSON 的模型。

### 6.6 与 OpenCode 同步

- 每个 provider / model 有「同步到 OpenCode」开关；
- 同步时写入 `providers.<id>`，保留用户已有配置；
- 写入后 `opencode reload` + `opencode models` 校验；
- 生成 Agent 时，如果引用的模型在目标作用域（全局 / 项目）的 OpenCode 中不存在，直接阻止保存，并提示「先同步模型」；
- 也支持反向操作：从 OpenCode 导入模型，作为 AgentBoard 的生成模型。

### 6.7 测试与健康检查

- 连接测试：拉模型列表；
- 对话测试：一次最小 completion；
- 工具测试：让模型调用一个 echo 工具；
- JSON 测试：要求返回固定 schema；
- 记录延迟、错误、最近一次成功时间；
- 失败时不影响已保存配置，只标记状态。

### 6.8 生成时怎么用

```text
选择任务（生成 Agent / 生成 MCP / 生成 Prompt）
  ↓
显示将要使用的模型（可临时覆盖）
  ↓
检索知识库 → 组装上下文
  ↓
调用模型（流式）
  ↓
结构化解析 + 校验
  ↓
预览 / 测试 / 保存
```

这样「配置 MCP 和 Agent 时通过它来创建」就是显式的：每个生成任务都能看到用的哪个 provider / model，以及为什么选它。

---

## 7. 三方 Skill 市场

### 7.1 目标

不是自己从零写一个市场，而是做一个 **聚合器**：把公开的 Skill 来源接进来，统一搜索、预览、审查、导入、更新。

**当前已实现最小导入闭环**：本地新建 Skill + 单条远程导入。支持 GitHub 仓库 / `tree` 目录 / `blob` 文件、原始 `SKILL.md`、`.zip` / `.tar.gz`；市场搜索、精选索引、版本更新与批量导入仍待实现。

### 7.2 数据源

| 来源 | 状态 | 说明 |
|---|---|---|
| GitHub | 已支持 | 仓库根目录、`/tree/<分支>/<目录>`、`/blob/<分支>/<文件>`；整仓有多个 SKILL.md 时需指定子目录 |
| 原始地址 | 已支持 | `SKILL.md` 原始文件 URL，或 zip / tar.gz 压缩包 |
| 本地新建 | 已支持 | 表单创建 `SKILL.md`，可选全局 / 项目级 |
| AgentBoard 精选索引 | 规划 | 维护静态 JSON，随版本更新；可离线缓存 |
| OpenCode HTTP Catalog | 规划 | 按 `index.json` 浏览 / 导入 |
| skills.sh | 规划 | 链接导入；其 API 需要 Vercel OIDC，不作为默认搜索后端 |

> 设计上不依赖单一市场。市场不可用时，GitHub / 手动导入仍然可用。

### 7.3 搜索与浏览

规划中：关键词搜索、来源 / 许可证 / 审计状态过滤、详情预览、一键加入待安装。

### 7.4 导入流程

当前实现的流程：

```text
粘贴 GitHub 仓库 / 目录 / SKILL.md / zip 地址
  ↓
下载（上限 25MB）
  ↓
解压 + 路径穿越 / 符号链接 / 文件数 / 解压体积校验
  ↓
定位 SKILL.md（多个时要求指定子目录）
  ↓
选择全局或项目级 + 可选中文描述
  ↓
复制到 AgentBoard 的 projects/<id>/skills/<id>/
  ↓
如果项目是当前项目，再同步到 ~/.config/opencode/skills/<id>/
  ↓
opencode reload + 列表校验，失败删除新目录
```

当前限制 / 待补：

- 不支持覆盖已有 Skill；更新前需要先移除或另起目录；
- 未记录上游 commit / hash，后续版本检测待实现；
- 市场搜索、批量导入、许可证确认 UI 仍待实现；
- 第三方 Skill 的 `autoinvoke` 与 `skill` 权限建议仍待实现。

> 本地新建支持「AI 生成 / 优化正文」：调用 `opencode run`，使用 OpenCode 当前的默认模型生成 Markdown 正文。

### 7.5 安全与信任

Skill 本质是「给 Agent 的指令 + 可能附带脚本」，是供应链风险，不是普通文档。

当前实现：

- 导入时**不执行**任何脚本、不自动安装依赖；
- 下载上限 25MB，解压后上限 40MB，最多 800 个文件；
- 拒绝路径穿越、绝对路径、盘符路径；符号链接直接跳过；
- 检测到 `.sh` / `.ps1` / `.py` / `.js` / `.exe` 等脚本或可执行文件时给出提示；
- 只复制到目标 `skills/` 目录，不改动 OpenCode 的 JSON / JSONC 配置；

规划中：

- 静态扫描：`curl | bash`、`eval`、base64 解码执行、读取密钥路径、批量删除、外发网络请求、`child_process` 等；
- 展示风险等级；高风险必须二次确认；
- 展示许可证，非宽松许可证需要明确接受；
- 记录来源 URL、commit / 版本、文件 hash；
- 更新时先 diff，禁止静默覆盖；
- 支持「锁定版本」，避免上游改动影响现有 Agent；
- 与 OpenCode 的 `skill` 权限配合，敏感 Skill 默认 `ask` / `deny`。

### 7.6 兼容性

- 校验 frontmatter 是否符合 OpenCode V2；
- 识别 Claude Code / Cursor 专有字段并提示；
- 检查依赖的脚本运行时（Node / Python / shell）；
- 检查 skill ID 冲突；
- 提供「转换为 AgentBoard 兼容格式」的预览，但不静默改写。

---

## 8. 动态生成

不要做成「一句话直接生成代码然后上线」，而是 **规格先行 + 模板 + 测试 + 人工确认**。

```text
自然语言描述
   ↓
检索知识库（bw-web 规范、现有 skills、命令）
   ↓
生成结构化 Spec（JSON）
   ↓
人工确认 Spec
   ↓
模板化生成代码 / Markdown
   ↓
静态检查 + 沙箱测试
   ↓
展示 diff / 工具列表
   ↓
安装 + 注册 + 记录回滚点
```

### 8.1 MCP 生成器

按可靠性从高到低提供四种模式：

1. **OpenAPI / Swagger → MCP**（最适合 bw-web）
   - 输入 swagger 地址或 JSON；
   - 选择需要的接口；
   - 生成只读的 FastMCP 服务；
   - 自动生成参数 schema、错误处理、示例。
2. **本地数据源 → MCP**
   - i18n 字典、组件目录、CSV、SQLite；
   - 生成查询工具，例如 `lookup_i18n_key`、`list_components`。
3. **HTTP 包装 → MCP**
   - 用户给几个接口，生成查询工具；
   - 默认只读，写操作必须显式勾选。
4. **自由生成 FastMCP 代码**（高级）
   - 适合前面几种覆盖不了的场景；
   - 必须经过代码预览、依赖锁定、测试、人工确认。

生成的服务结构：

```text
%LOCALAPPDATA%\AgentBoard\servers\<slug>\<version>\
  pyproject.toml
  server.py
  tools/
  tests/
  README.md
  .env.example
```

- 用 `uv` 建独立环境并锁依赖；
- 用 `pytest` 跑工具级测试；
- 用 MCP client 实际启动服务，验证 `list_tools` 和至少一次调用；
- 注册命令指向该环境的 Python，例如 `.venv\Scripts\python.exe`；
- 测试不通过不允许启用；
- 生成的服务默认加只读权限建议。

### 8.2 Agent 生成器

输入示例：

> 生成一个 bw-web 前端代码审查 Agent，只读，重点检查 i18n key、React Hook 依赖、微前端边界和 antd 使用规范，使用 sonnet。

输出：

- 合法 frontmatter；
- system prompt；
- 推荐 permissions；
- 引用的 skills / commands；
- 预览 + 校验 + 试跑。

校验项：

- `mode` 合法；
- 模型在 `opencode models` 中存在；
- 权限 action 合法；
- 引用的 skill / command 存在；
- 不出现 V1 字段；
- 高风险权限（shell 全开、edit 全开）给出警告。

### 8.3 Prompt 生成器

- 自然语言 → 结构化提示词；
- 自动带变量说明；
- 自动检查是否与现有片段重复；
- 生成后可以直接挂到某个 Agent 或导出为 Command。

---

## 9. 本地知识库

### 9.1 存储位置：本地优先

| 内容 | 位置 |
|---|---|
| 元数据、来源、文档快照、FTS5 索引 | `%LOCALAPPDATA%\AgentBoard\agentboard.db` |
| 向量索引 | 同一个 SQLite（sqlite-vec），按模型 / 维度 / 分块版本分表 |
| 本地 embedding 模型 | `%LOCALAPPDATA%\AgentBoard\models\` |
| 原始文件 | 不复制整个仓库；文档内容按需快照入库，保留原路径与 hash |

向量表按 `embedding_model_id + dim + chunk_version` 版本化，换模型不会覆盖旧表；新索引构建完成前，旧索引仍然可用。

结论：**不需要云端，默认零网络也能用。**

什么时候会联网：

- 从 GitHub / 市场导入 Skill：只拉取公开内容；
- 主动开启云同步 / 备份（后续可选）。

知识库的索引、向量化和检索全部在本地完成，不需要网络。

可选同步方式（v1 不做成默认）：

- 导出 Pack / KB 快照 zip，放 Git / OneDrive / Syncthing；
- 团队共享只共享 Pack 与索引，不共享个人会话；
- 后续如果要多人实时共享，再加一个轻量同步服务。

### 9.2 索引流程

> v1 已实现「源数据 → 蒸馏 → 分块 → FTS5 trigram」这一段；jieba 预分词与 embedding 属于后续阶段，见 [9.6](#96-后续执行计划下次从这里继续)。

```text
来源配置 + 选择 embedding 模型
  ↓
扫描（排除 node_modules / dist / .turbo）
  ↓
解析（Markdown / 代码 / 配置）
  ↓
按标题 + 代码块分块（受模型 token 上限约束）
  ↓
jieba 预分词 → FTS5
  ↓
批量 embedding → sqlite-vec（失败自动降级为 FTS-only）
  ↓
增量更新（mtime + hash + git commit）
```

### 9.3 检索策略

> v1 默认 `keyword`（FTS5 trigram，短查询回退 LIKE）；以下是目标形态，vector / hybrid / rerank 按 9.6 分阶段落地。

三种模式，默认 hybrid：

| 模式 | 依赖 | 场景 |
|---|---|---|
| keyword | FTS5 + jieba | 零模型、离线兜底、精确术语 |
| vector | embedding 模型 + sqlite-vec | 语义相近、换一种说法 |
| hybrid（默认） | 两者都有 | 日常检索 |

hybrid 流程：

```text
query
  ├─ jieba 分词 → FTS5 BM25 → top 30
  └─ query embedding → sqlite-vec → top 30
        ↓
     RRF 融合（k=60）
        ↓
     可选 rerank（bge-reranker-base）→ top 8
        ↓
     去重 + 相邻块合并 + 引用
```

关键约束：

- 默认模型 `BAAI/bge-small-zh-v1.5` 最大输入约 512 token，分块控制在 300–450 token，留出标题和上下文；用模型自带 tokenizer 计数，不用字符数估算；
- 查询侧与文档侧的前缀按模型要求处理（例如 E5 的 `query:` / `passage:`）；
- 向量先归一化，使用余弦相似度；
- 小集合（< 2 万 chunk）如果 sqlite-vec 在目标机器加载失败，用 NumPy 暴力检索兜底；
- 换模型必须重建索引，后台任务进行，旧索引继续服务直到新索引完成；
- 过滤：集合、路径 glob、文档类型、标签；
- 评测：准备 30 条 bw-web 真实问题，比较 keyword / vector / hybrid 的 recall@5 与 MRR，不靠感觉调参。

### 9.4 KB MCP 工具

| 工具 | 作用 |
|---|---|
| `kb_search` | 检索，支持 `mode=keyword / vector / hybrid`，返回片段、来源、行号、分数 |
| `kb_read` | 按文档路径读取指定区间 |
| `kb_outline` | 返回文档大纲 |
| `kb_sources` | 列出集合与来源 |

实现约束：

- 独立 stdio 进程，只读打开 SQLite；
- 日志写 stderr / 文件，绝不写 stdout（避免破坏 MCP 协议）；
- 即使 AgentBoard 主程序没开也能工作；
- hybrid 模式在 MCP 进程内懒加载本地 embedding 模型，首次查询会慢 1–3 秒，内存增加约 200–400MB；
- 模型加载失败或超时，自动降级为 keyword，不阻塞查询；
- 返回内容标记为「资料」，防止把文档里的指令当成系统指令执行。

### 9.5 v1 已实现（2026-12-01）

> 代码位置：`backend/agentboard/services/knowledge.py`、`backend/agentboard/api/knowledge.py`、`frontend/src/pages/Knowledge.tsx`。数据与测试执行记录共用 `agentboard.db`，不另起数据库。

**数据表**

| 表 | 作用 |
|---|---|
| `kb_collections` | 每个项目一个「执行经验」集合 |
| `kb_documents` | 用例卡、执行卡、排查记录；保留 `source_ref` 回指 `tc-*` / `run-*` |
| `kb_chunks` | 可检索片段，带 `run_id / step_index / step_action / heading / line_*` |
| `kb_chunks_fts` | FTS5 external content，默认 `tokenize='trigram'` |
| `kb_error_signatures` | 归一化错误签名、根因、修复、状态 |
| `kb_run_signatures` | 执行 ↔ 签名关联，按 run 去重计数 |
| `kb_annotations` | 人工确认的根因 / 修复 / 备注 |
| `kb_meta` | 分词器、last_sync_at 等元信息 |

**入库规则**

- 触发：每次测试执行结束后由 `TestCaseRunner` 自动调用 `index_run`；知识库页支持「同步」「重建索引」；首次启动且 KB 为空时自动回填。
- 用例卡：名称、项目、URL、账号、描述、步骤 DSL。
- 执行卡：run 元数据、全部步骤（一步一个 chunk，引用能精确到 `#step-N`）、聚合后的异常信号、截图指针。
- 事件蒸馏：保留 `console error/warning`、`pageerror`、`http >= 400`、`requestfailed`；普通 `log/info/debug` 丢弃，warning 按签名聚合并保留次数。
- 错误签名：URL、UUID、hex、长数字归一化；同一签名跨 run 聚合，重复同步不会重复计数。
- 脱敏：JWT、`Authorization`、`token/password/secret/signStr`、cookie 在写入 KB 前替换为 `<jwt>` / `<redacted>`。
- 幂等：文档按 `content_hash` 跳过未变化内容；重建时先清空当前作用域再生成。

**检索**

- 默认 `keyword`：FTS5 + trigram，中文按子串命中（最少 3 个字符）。
- 查询少于 3 个字符时退回 `LIKE`，避免 trigram 限制。
- 过滤：项目、集合、来源类型、执行状态、步骤动作、runId。
- 排序：BM25 基础分 + 业务加权（失败 / 异常、排查记录、失败执行）。
- 返回：片段、来源、标题、`run:<id>#step-<n>` 或 `doc:<id>#Lx-Ly` 引用、分数。
- 错误签名页：跨执行聚合次数、最近出现时间、涉及执行数，可记录根因 / 修复 / 状态。
- 文档抽屉：原始蒸馏内容、来源与页面 URL、已有排查记录；执行卡可直接「添加排查记录」。

**API**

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
```

**当前限制**

- 还没有 KB MCP，Agent 不能直接调用；也没有 Agent ↔ 知识库绑定。
- 还没有向量检索；纯中文 2 字查询只能走 `LIKE`。
- 历史 `pageerror` 可能仍是 `[object Object]`；已修复浏览器侧序列化，但旧 run 需要重新执行才会产生完整堆栈。
- 原始 `test_run_events` 仍可能包含 token；脱敏只发生在 KB 入库时。后续可把脱敏前移到事件写入。

### 9.6 后续执行计划（下次从这里继续）

> 目标：先让 Agent 能「检索证据 + 引用」，再让知识库能「复用修复经验」，最后才上向量检索。

#### Phase 2：KB MCP + Agent 绑定（优先）

> 2026-12-01 更新：KB MCP（`ab-kb`，11 个工具，含写操作 `kb_save_note`）和 `api-doctor` 已完成，见 9.9。剩余：Agent 级知识库绑定 UI、工具级权限建议、评测集。

1. **新增内置 MCP 进程**
   - 新文件：`backend/agentboard/mcp_kb.py`（或 `backend/agentboard/mcp/kb.py`），入口 `agentboard-mcp`。
   - 用官方 `mcp` Python SDK，stdio；只读打开 `agentboard.db`（`mode=ro` + `PRAGMA query_only=ON`）。
   - 项目解析：OpenCode 以项目目录为 cwd 启动 MCP，读取 `config.json` 的 `projects[].path` 反查 `projectId`；显式 `projectId` 优先。
   - 日志只写 stderr / 文件，绝不写 stdout。
   - 工具：
     | 工具 | 作用 |
     |---|---|
     | `kb_search` | 检索，支持 projectId / sourceType / status / stepAction / runId |
     | `kb_read` | 按 documentId 或 runId 读取区间 |
     | `kb_outline` | 文档大纲 |
     | `kb_sources` | 当前可用集合与统计 |
     | `kb_run` | 一次执行的完整证据 |
     | `kb_similar_failures` | 按错误签名找历史相似失败 |
     | `kb_known_fix` | 按签名 / 关键词查已知根因与修复 |
   - 写操作（根因 / 修复 / 状态）仍只走 AgentBoard UI/API，MCP 默认只读。

2. **注册到 `opencode.jsonc`**
   - 优先 `opencode mcp add --global`；补字段用现有 JSONC Patch，保留注释 / 尾逗号 / CRLF / 中文。
   - 目标结构：
     ```jsonc
     {
       "mcp": {
         "servers": {
           "ab-kb": {
             "type": "local",
             "command": ["agentboard-mcp", "kb"],
             "environment": { "AGENTBOARD_HOME": "D:\\AgentBoardData" }
           }
         }
       }
     }
     ```
   - 写入流程沿用：备份 → 临时文件 → `os.replace` → `opencode reload` → `opencode mcp list` 校验 → 失败回滚。
   - 工具名按 OpenCode 约定为 `ab-kb_kb_search` 等；权限规则以 `opencode debug config` 的实际 action 为准，再补到 Agent 权限建议里。

3. **Agent ↔ 知识库绑定**
   - `schemas.py` 新增 `KbBinding { collectionId, projectId? }`，`AgentPayload / AgentDetail` 增加 `kb` 字段。
   - 新服务 `backend/agentboard/services/agent_knowledge.py`，仿照 `agent_skills.py`：
     - `<!-- agentboard:kb:start {...} --> ... <!-- agentboard:kb:end -->` 受管区块；
     - `render_kb_block` / `parse_kb_block` / `resolve_kb_bindings`；
     - 保存 Agent 时写入可用集合、默认项目、工具使用约定与引用格式；
     - 不把 KB 绑定写进 OpenCode frontmatter（避免自定义字段污染）。
   - Agents 页面编辑抽屉增加「知识库」多选；全局 Agent 可绑定全局集合，项目级 Agent 可绑定本项目集合。
   - 推荐 prompt 片段：
     ```md
     ## 可用知识库
     - `执行经验`（项目：bw-web）

     > 排查测试失败时，先调用 `ab-kb_kb_similar_failures`，再用 `ab-kb_kb_search` 找证据。
     > 结论必须引用 `run:<id>#step-<n>`；不要输出日志里的 token / 密码 / cookie。
     ```
   - 权限：只读工具放行；写工具仅 `kb_save_note`，由 Agent/插件判断是否保存。

4. **新增 `test-doctor` Agent 模板**
   - 工作流：读取失败 run → 查相似失败 → 查同 URL / 同步骤 / 同签名 → 输出「现象 / 最可能根因 / 证据引用 / 建议修复 / 需要补的日志」。
   - 人工确认后，在 AgentBoard 记录根因 / 修复，形成下一条可复用经验。

5. **验收**
   - `opencode mcp list` 能看到 `ab-kb`。
   - Agent 能调用 `ab-kb_kb_similar_failures`，返回带 `runId + stepIndex` 的结果。
   - Agent 输出中的引用可在 AgentBoard 知识库中定位到同一 run / 步骤。
   - Agent 保存后 `opencode debug agents` 可见，KB 区块可 round-trip（保存两次不重复）。

#### Phase 3：修复经验闭环

- 失败 → 通过关联：同一用例 / 同一签名后出现 passed run 时，标记「疑似验证通过」，但默认需人工确认才把签名改成 `fixed`。
- 新增 `verified_run_id` 写入与展示；错误签名页显示「已修复 · 验证 run」。
- 查询增强：`kb_case_timeline(caseId)`、`kb_similar_failures(runId)`、`kb_known_fix(signature)`。
- 评测集：准备 20–30 条真实问题（例如「应用创建成功断言超时」「React Router warning 是什么」），记录 keyword 的 recall@5 / MRR 基线。
- 验收：同类失败能复用历史修复；评测脚本可重复运行。

#### Phase 4：向量与 hybrid

- 依赖：`fastembed` + `sqlite-vec`（可选安装；加载失败自动降级 keyword）。
- 向量表按 `embedding_model_id + dim + chunk_version` 版本化；换模型不覆盖旧表。
- 默认模型 `BAAI/bge-small-zh-v1.5`；分块按 300–450 token，使用模型 tokenizer 计数。
- 检索：FTS top 30 + 向量 top 30 → RRF（k=60）→ 可选 rerank → top 8。
- 上线条件：评测集上 hybrid 明显优于 keyword；否则继续只用 FTS。
- 短查询补强：可选 jieba 预分词 + `unicode61` 辅助表，解决 2 字中文查询。

#### Phase 5：项目文档 / 源码入库

- 新增 `docs` / `source` 集合，来源支持本地目录、单文件、URL、Git 仓库。
- 排除 `node_modules / dist / .turbo`；Markdown 按标题 + 代码块分块，代码文件按符号 / 行窗口分块。
- 保留 `path / heading / line_start / line_end`，支持 `kb_read` 精确回读。
- 与执行经验共用检索与 MCP；集合级过滤避免把源码噪音带进测试排障。

#### 下次开始执行时的检查清单

1. `uv add --project backend "mcp>=1.9"`，确认 `agentboard-mcp` 入口可启动。
2. 先写 `mcp_kb.py` 的纯函数层（复用 `KnowledgeStore`），补单元测试，再接 stdio。
3. 用 `opencode mcp add --global` 注册并跑 `opencode mcp list`；确认工具名与权限 action。
4. 再做 Agent 绑定受管区块 + Agents 页面多选；补 round-trip 测试。
5. 最后写 `test-doctor` 模板，用现有 9 条执行记录做一次真实排障演练。
6. 每次改完跑：`backend/.venv/Scripts/python.exe -m pytest`、`pnpm --dir frontend build`。

**默认决策（如无新的要求，按此执行）**

- KB MCP 只读；写操作只在 AgentBoard UI / API。
- v1 保持 FTS5 keyword；向量检索必须先用评测集证明收益。
- 知识库按项目隔离，默认只检索当前项目 + 全局来源。
- 原始日志与 KB 分离；KB 可随时重建，不成为唯一数据源。

### 9.7 项目接口 → 页面索引（已实现 v1，2026-12-01）

> 代码位置：`backend/agentboard/services/api_index.py`、`backend/agentboard/api/api_index.py`、`frontend/src/pages/Knowledge.tsx`（「接口索引」Tab）。

**解决什么问题**

排查接口报错时，通常只有一个接口路径 / operationId / 响应截图，不知道它对应哪个页面、哪个路由。接口索引把项目源码里的「接口定义 → API 包装函数 → 页面 import → 路由」连起来，选中项目后自动扫描，之后按接口反查页面。

**按项目配置**（保存在 `kb_api_configs`，不写项目源码）

| 字段 | 默认值 | 作用 |
|---|---|---|
| `enabled` | `true` | 是否启用 |
| `autoScan` | `true` | 进入项目时自动扫描 |
| `apiDirs` | `apps/*/src/api`、`src/api` | API 包装函数目录 |
| `pageDirs` | `apps/*/src/pages`、`apps/*/src/components`、`src/pages`、`src/components` | 页面 / 组件目录 |
| `storeDirs` | `apps/*/src/store`、`src/store` | 解析 store action（login / logout…）到接口，精确归到使用该 action 的页面 |
| `serviceDirs` | `packages/network/src/services`、`src/services`、`src/api` | 无 Swagger 时的 service 定义 |
| `swaggerDirs` | `packages/network/src/swagger`、`swagger`、`src/swagger` | OpenAPI / Swagger JSON |
| `routerFiles` | `apps/*/src/router/*.tsx` 等 | 路由文件，用于映射 URL |
| `exclude` | `node_modules / dist / build / .turbo / .git …` | 排除目录 |

默认配置覆盖 bw-web monorepo；单项目可改成 `src/api`、`src/pages`、`src/router`。每个字段支持多行 glob。

如果登记的是 monorepo 里的单个 app（例如 `D:\bw-online\bw-web\apps\bw-developer-center`），扫描器会向上找到 `pnpm-workspace.yaml` / `packages/network` 作为 workspace 根：`api / pages / router` 仍按项目根解析，`service / swagger` 自动从 workspace 根补扫。

**扫描流程**

```text
swagger.json
  → 接口 method / path / operationId / summary
service 文件（无 Swagger 时）
  → 解析 @request METHOD:/path
src/api/*.ts
  → 识别 service 实例（developAppApi）
  → 识别导出包装函数（createApp / listApp …）
pages + components
  → 解析 import { listApp } from '@/api'
  → 组件间接调用向上归到页面
store
  → login: async () => baseLogin(...)
  → 页面 state.login / getState().login → 精确归到使用该 action 的页面
router
  → path: '/apps' / path={PAGE_PATHS.X} / `/${PAGE_PATHS.X}`
  → 页面文件 → 路由
  ↓
kb_api_endpoints / kb_api_pages
```

**UI / API**

- 知识库 →「接口索引」：
  - 选择项目后首次进入自动扫描（`autoScan` 且当前无索引 / 超过 10 分钟）；
  - 「配置」修改扫描目录；「重新扫描」随时刷新；
  - 搜索接口路径 / operationId / 摘要，按 GET / POST 等过滤；支持直接粘贴完整 URL 或 `GET /path?x=1`，会自动去掉 host、query 与 `/api` / `/bw-api` 前缀；
  - 结果展示接口、摘要、service、调用页面文件、路由、置信度（直接调用 / 间接引用）。列表默认只显示有关联页面的接口；需要看全部时传 `withPages=false`。
- API：
  ```text
  GET  /api/kb/api-index/config     ?projectId
  PUT  /api/kb/api-index/config     { projectId, config }
  POST /api/kb/api-index/scan       { projectId, config?, force? }
  GET  /api/kb/api-index/search     ?projectId&q&method&limit
  GET  /api/kb/api-index/stats      ?projectId
  ```

**当前限制与后续**

- 纯静态分析，不执行项目；依赖 `@/api` 等 import 约定，动态拼接 URL 可能漏。
- 全局组件（如 ModalHost）可能只归到组件文件，未强行归到触发它的页面。
- bw-web 约 1200 个页面/组件文件，热缓存扫描约 4 秒；首次冷启动可能更慢。
- 后续可加：
  - 增量扫描（mtime + hash），避免每次全量；
  - 把 `test_run_events` 里的实际 HTTP URL 与静态索引合并，按 run / step 直接落到页面；
  - 截图 OCR 或剪贴板粘贴接口路径，自动归一化成 `METHOD path` 后反查；
  - KB MCP 增加 `kb_api_lookup` 工具，让 Agent 排查接口报错时直接反查页面。

### 9.8 截图 OCR 排障 + api-doctor（已实现 v1，2026-12-01）

> 代码位置：`backend/agentboard/services/ocr.py`、`ocr_worker.py`、`api_diagnose.py`、`backend/agentboard/api/ocr.py`、`backend/agentboard/mcp_kb.py`、`scripts/api-diagnose.cmd`、`integrations/opencode-api-doctor/`。**知识库 UI 不再提供手工「截图排障」Tab，改由 OpenCode 聊天自动触发。**

**解决什么问题**

用户只有一张接口报错截图：不知道是哪个接口、属于哪个页面、历史上有没有修过。v1 把「截图 → 本地 OCR → 接口 / 状态码 → API 索引页面 → 知识库失败 / 修复」串起来，输出可复制的排查报告。

**流程**

```text
OpenCode 聊天（截图附件 / curl / 接口报错文本）
  ↓ opencode-api-doctor 插件 prompt hook
RapidOCR（本地 ONNX，中文 + 英文）
  ↓ 提取 Request Method / URL / Path / Status Code / error 行
  ↓ curl：优先取 curl URL；--data-raw 视为 POST
  ↓ 网关前缀：/api/base/baseUser/login → /baseUser/login
候选接口
  ↓ API 索引（projectId / cwd）
接口 + 页面文件 + 路由 + 置信度
  ↓ 知识库（当前项目优先，跨项目兜底）
相似失败 run / step + 错误签名 + 已确认根因 / 修复
  ↓ 自动保存排查记录 + 注入预检结果
自动切换到 api-doctor Agent
  ↓
诊断 / 最小修复 / 运行检查 / 再次保存
```

**OpenCode 自动触发插件**

- 位置：`integrations/opencode-api-doctor/`，全局配置 `plugins` 加载：
  ```jsonc
  {
    "plugins": ["D:\\AgentBoard\\integrations\\opencode-api-doctor"]
  }
  ```
- 触发条件：
  - 聊天附带图片附件（PNG / JPEG / WebP / GIF / data URL）；
  - 文本包含 `curl`、`Request URL`、`Status Code`、`--data-raw`、`GET /path` 或「接口报错 / 失败 / 超时」。
- 动作：
  1. 调用 `api-diagnose --save` 做 OCR / 接口反查 / 历史检索；
  2. 把诊断块注入当前 prompt；
  3. 从 prompt 移除原始图片，文本模型也能处理截图；
  4. 自动保存排查记录到知识库；
  5. 调用 `ctx.session.switchAgent` 切到 `api-doctor`。
- 日志：`D:\AgentBoardData\logs\opencode-api-doctor.log`。
- 禁用：从 `~/.config/opencode/opencode.jsonc` 的 `plugins` 移除该目录。

**CLI**

```powershell
# 截图
D:\AgentBoard\scripts\api-diagnose.cmd "D:\path\error.png" --json

# 只有文本
D:\AgentBoard\scripts\api-diagnose.cmd --text "POST /developApp/createApp 500" --json

# 指定项目；不指定时按当前 cwd / 已登记项目匹配，再退回当前项目
D:\AgentBoard\scripts\api-diagnose.cmd --text "..." --project p-ca60d5d6

# 诊断并保存排查记录（插件使用）
D:\AgentBoard\scripts\api-diagnose.cmd --text "..." --save --json
```

CLI 默认读取 `AGENTBOARD_HOME`；wrapper 未设置时默认 `D:\AgentBoardData`。

**api-doctor Agent**

- 已创建全局 Agent：`C:\Users\hejia\.config\opencode\agents\api-doctor.md`
- 模式：`primary`；`edit: ask`（最小修复前确认）；`shell: ask`（运行检查前确认）
- 工作流：预检结果 → 阅读页面源码 → 根因 → 最小修复 → 运行 lint / type-check / 用例 → 保存报告
- 要求：结论必须引用 `run:<id>#step-<n>` 或页面文件；没有证据时明确说「无法确认」
- 插件已自动保存时不会重复保存；需要补记时用 `ab-kb_kb_save_note`

**API**

```text
POST /api/kb/ocr/diagnose
{
  "projectId": "p-ca60d5d6",
  "imageBase64": "data:image/png;base64,...",   // 或 imagePath
  "filename": "error.png",
  "text": "POST /developApp/createApp 500"       // 或直接给 OCR 文本
}
```

**依赖与降级**

- OCR：`rapidocr-onnxruntime`（PP-OCR ONNX 模型，本地离线）。
- 如果 backend venv 没有该依赖，会尝试用系统 Python 的 `ocr_worker.py` 兜底；
- 都不可用时返回 HTTP 503，并提示安装命令，不影响知识库其他功能。
- OCR 结果会脱敏（JWT / token / password / cookie）后再进入诊断和报告。

**当前限制**

- 截图必须包含可读的接口路径 / Request URL / operationId；只有一句「请求失败」无法定位接口。
- OCR 对 `0/O`、`5/S` 等易混字符做了状态码归一化，但路径中的字符仍需基本清晰。
- 只有明确出现 `Status Code` / `HTTP 500` / `StatusCode:5oo` 时才提取状态码，不会从 hex / 时间戳里猜。
- 全局组件（如 `ModalHost.tsx`）可能没有路由，报告会标为「全局组件」，需要结合调用页面判断触发入口。
- 还没有把 OCR 结果自动写成排查记录；后续可在 UI 增加「保存为 KB 排查记录」。

**后续可接**

- KB MCP 已接入（见 9.9）；后续补工具级权限与 per-agent 知识库绑定。
- 截图里同时包含响应体时，提取错误码 / message 并检索错误签名。
- OpenCode 插件已自动保存；Agent 可用 `kb_save_note` 补记。
- 用视觉模型做兜底识别（保留本地 OCR 为首选，避免上传截图）。

### 9.9 KB MCP + api-doctor 接入（已实现 v1，2026-12-01）

**MCP 进程**

- 入口：`agentboard-mcp`（`python -m agentboard.mcp_kb`），stdio，只读。
- 包装脚本：`scripts/agentboard-mcp.cmd`，默认 `AGENTBOARD_HOME=D:\AgentBoardData`。
- 项目解析：显式 `projectId` → `AGENTBOARD_PROJECT_ID` → 当前 cwd 匹配已登记项目 → 当前项目。
- 日志只写 stderr；stdout 保留给 MCP 协议。

**工具**

| 工具 | 作用 |
|---|---|
| `kb_search` | 检索执行卡 / 错误 / 备注，支持 projectId / sourceType / status / stepAction / runId |
| `kb_read` | 按文档 ID 读取正文，可指定 startLine / endLine |
| `kb_outline` | 文档分块大纲与行号 |
| `kb_sources` | 当前项目集合与统计 |
| `kb_run` | 一次执行的完整证据（步骤、异常、请求接口、截图） |
| `kb_api_lookup` | 接口路径 / operationId / URL → 页面与路由 |
| `kb_similar_failures` | 按 run 的错误签名找相似失败 |
| `kb_known_fix` | 查已确认根因 / 修复（文本或签名 hash） |
| `kb_ocr_screenshot` | 截图 OCR → 接口 → 页面 / 历史失败诊断 |
| `kb_ocr_text` | 只有文本时的同款诊断 |
| `kb_save_note` | **写操作**：把排查报告保存为知识库备注；可关联 run |

**注册到 OpenCode**

```powershell
opencode mcp add ab-kb --global `
  --env AGENTBOARD_HOME=D:\AgentBoardData `
  -- "D:\AgentBoard\scripts\agentboard-mcp.cmd" kb
opencode mcp list   # ✓ ab-kb connected
```

配置写入 `~/.config/opencode/opencode.jsonc` 的 `mcp.servers.ab-kb`。工具名在 OpenCode 中为 `ab-kb_kb_*`。

**api-doctor Agent**

- 已更新为优先使用 `ab-kb_*` MCP 工具；CLI / 插件作为兜底。
- `edit: ask`（最小修复前确认）；`shell: ask`（运行检查前确认）。
- 推荐流程：
  ```text
  kb_ocr_screenshot / kb_ocr_text
    → kb_api_lookup
    → kb_search / kb_run / kb_similar_failures / kb_known_fix
    → 页面源码确认 → 最小修复 → 运行检查
    → kb_save_note（插件已保存时跳过）
  ```

**OCR 结果保存为排查记录**

- OpenCode 插件调用 `api-diagnose --save`：有接口 / 状态码 / 相似失败时自动保存。
- 行为：如果诊断里有相似执行记录，自动关联到第一条 run；否则保存为独立 `annotation` 文档。
- Agent 也可调用 `ab-kb_kb_save_note` 补充保存。
- API：`POST /api/kb/ocr/save { projectId, markdown, runId?, title? }`。
- 保存后的文档会进入知识库检索，可在「检索」Tab 搜到。

**验收**

- `opencode mcp list` 显示 `ab-kb connected`。
- MCP 客户端可列出 11 个工具并成功调用 `kb_api_lookup` / `kb_ocr_text` / `kb_similar_failures` / `kb_save_note`。
- 在 OpenCode 聊天粘贴 curl 或图片：插件自动 OCR、反查页面、注入预检、切到 api-doctor、保存排查记录。
- 截图 OCR 得到 `POST /developApp/createApp`、HTTP 500，并反查页面 + 相似失败。
- `api-doctor` 已通过 `opencode debug agents` 校验。

---

## 10. bw-web 首个 Pack

### 10.1 导入源

- `README.md`、`apps/README.md`
- `docs/*.md`（微前端、构建部署、运行时流程、技术设计）
- `.cursor/rules/rules.mdc`（按章节拆分）
- `skills/*/SKILL.md`（已有 10 个 OpenCode skills）
- `.cursor/skills/*`（2 个 Cursor skills）
- `packages/*/README.md`、`packages/network`、`packages/vite-config`
- `pnpm-workspace.yaml`、`turbo.json`、根 `package.json` 命令
- `apps/*/.env.*`（只索引 key / base URL，脱敏）
- `apps/*/e2e/**`、`playwright.config.*`（已有 e2e 的应用）
- `packages/network/swagger.config.json`、`packages/network/src/swagger/**`
- `scripts/dev-bw-cloud.mjs`、`scripts/check-vite-config.mjs`
- `.cursorignore` / `.gitignore`（用于排除）

**不索引**：`node_modules`、`dist`、`.turbo`、生成目录、locale 全量字典（改用 i18n MCP 查询）。

### 10.2 生成的 Agents

| Agent | 模式 | 用途 |
|---|---|---|
| `bw-fe` | primary | bw-web 日常前端开发，遵循项目规范 |
| `bw-fe-plan` | primary | 需求分析、影响面分析，不改代码 |
| `bw-fe-review` | subagent | 代码审查：正确性、i18n、Hook、微前端边界、可访问性 |
| `bw-fe-i18n` | subagent | 翻译 key、locale 一致性、编码问题 |
| `bw-fe-api` | subagent | `@bw-web/network`、Swagger 生成、请求封装 |
| `bw-fe-micro` | subagent | qiankun / wujie 微前端集成与联调 |

权限建议：

- review：`edit` 全禁，`shell` 默认 deny（必要时 ask），`read` 全开；
- i18n：`edit` 只允许 `packages/i18n/**` 和 locale 目录；
- api：`edit` 只允许 `packages/network/**`；
- dev：`edit` 全开，危险 shell 命令 ask / deny。

> 完整 Agent 菜单和优先级见 10.8；第一批建议见 10.9。

### 10.3 生成的 Commands

- `/bw:page <name>`：按项目结构创建页面；
- `/bw:api <service>`：生成 / 更新 API 服务；
- `/bw:i18n`：检查并修复翻译键；
- `/bw:review`：跑 lint / type-check 并审查 diff；
- `/bw:impact <change>`：分析会影响哪些 app / package；
- `/bw:dev <apps>`：启动 main + 指定子应用，返回端口和 URL；
- `/bw:debug <url|bug>`：打开页面，收集 console / network / 截图；
- `/bw:check`：跑受影响 lint / type-check / i18n / build；
- `/bw:test <flow>`：生成或运行 Playwright 用例；
- `/bw:verify`：按 Definition of Done 给出通过 / 不通过；
- `/bw:bug <id>`：从云效读取缺陷，复现 → 修复 → 验证；
- `/bw:release`：构建与发布前检查。

### 10.4 生成的 Skills

- `bw-web-conventions`：从 `rules.mdc` 拆出的通用规范；
- `bw-react`：React / Hook / 组件规范；
- `bw-i18n`：i18n 规范；
- `bw-api`：API 封装规范；
- `bw-micro-frontend`：微前端运行时与联调；
- 保留并纳入现有 `skills/` 下的能力（branch、commit、conflict、release 等）。

> 现有 `skills/` 直接导入并记录来源 / 版本 / hash，不要复制成两份；新增 skill 只补 `rules.mdc` 和 docs 里缺的部分。

### 10.5 MCP 服务清单

先明确边界：**MCP 负责“查”和“算”，Skill / Command 负责“改”。** `branch-create`、`commit-push`、`release-merge` 这类有副作用的流程继续留在 Skill 里，不要包成 MCP。

| 优先级 | MCP | 数据源 | 核心工具 | 价值 | 实现方式 |
|---|---|---|---|---|---|
| P0 | `ab-bw-kb` | docs、README、rules.mdc、skills、package README | `kb_search`、`kb_read`、`kb_outline`、`kb_sources` | 项目知识、规范、微前端 / 发布流程 | 内置 KB MCP + 本地向量 |
| P0 | `ab-bw-catalog` | apps/README、apps/*/package.json、packages/*、pnpm-workspace、turbo、.env、vite config、swagger.config | `list_apps`、`get_app`、`list_packages`、`get_package`、`find_by_odm`、`get_commands`、`get_dev_combo`、`get_i18n_module` | 11 个 app / 11 个 package 的目录、端口、ODM_ID、命令 | 本地索引 |
| P0 | `ab-bw-i18n` | packages/i18n locales、consistency baseline、i18n / text-review 脚本 | `search_keys`、`get_key`、`list_modules`、`find_missing`、`check_consistency`、`lookup_translation` | 2000+ 个 locale 文件、4 种语言 | 本地索引 + 复用脚本 |
| P0 | `ab-bw-api` | swagger.config、src/swagger 基准、data-contracts、生成流程文档 | `list_modules`、`search_operations`、`get_operation`、`get_contract`、`suggest_wrapper` | 接口接入、类型复用、按 api-conventions 生成封装 | OpenAPI → MCP |
| P1 | `ab-bw-impact` | pnpm workspace、turbo graph、router、swagger、locales、e2e | `analyze_diff`、`find_route`、`why_file`、`api_usage`、`i18n_usage` | 影响面、路由图、精确上下文 | 依赖图 + 索引 |
| P1 | `ab-bw-runtime` | package scripts、`.env.*`、vite config、`dev-bw-cloud.mjs` | `start_dev`、`stop_dev`、`dev_status`、`get_logs`、`get_url`、`get_env`、`check_api` | 起服务、端口、日志、环境 | 白名单命令 + 进程管理 |
| P1 | `ab-bw-browser` | 外部 Chrome / Edge CDP、Playwright | `open`、`click`、`fill`、`screenshot`、`get_console`、`get_network`、`set_locale`、`run_axe` | 页面调试、自测、RTL、a11y | Python Playwright + CDP |
| P1 | `ab-bw-checks` | package scripts、turbo、eslint / tsc / playwright reports | `run_checks`、`affected`、`run_e2e`、`get_report` | 质量门禁、只跑受影响 | 白名单命令 + 解析 |
| P1 | `ab-bw-bugs` | 云效 skill 的 `query.mjs --json` | `list_frontend_bugs`、`get_bug`、`search_bugs`、`summarize_by_assignee` | 前端缺陷盘点、上线范围 | 包一层现有脚本，只读 |
| P1 | `ab-bw-components` | packages/ui、dumi、tailwind preset、BWTable / data-component 规范 | `list_components`、`get_component`、`search_components`、`get_tokens`、`get_pattern` | 复用 UI、统一 antd / BWTable 用法 | TS AST + 文档索引 |
| P1 | `ab-bw-release` | branch / release / conflict / commit skills、jenkins-pipelines、发布文档 | `check_branch_name`、`list_branches`、`release_plan`、`release_report`、`check_conflicts` | 发布前检查、分支卫生 | 只读包装；写操作仍走 Skill |
| P2 | `ab-bw-jenkins` | Jenkins API / jenkins-pipelines | `list_builds`、`get_build`、`get_logs` | CI 状态、构建失败定位 | API 包装 |
| P2 | `ab-bw-gitlab` | GitLab API | `list_mrs`、`get_mr`、`get_diff`、`list_approvals` | MR / 提交查询 | API 包装，只读 |
| P2 | `ab-bw-testdata` | 测试账号、cookie / localStorage、feature flags | `list_accounts`、`login`、`seed`、`reset`、`set_flag` | 登录态、测试数据 | 本地加密存储 |

补充：

- **先不单独建 repo MCP**：OpenCode 自带 `read` / `glob` / `grep`，够用；等需要 pnpm workspace 依赖图时再加 `ab-bw-repo`。
- `filesystem` / `git` / `context7` 作为通用补充，分别限制在 bw-web 仓库、只读、查第三方文档。
- `ab-bw-bugs`、`ab-bw-release` 依赖调试 Chrome / 云效登录；`ab-bw-browser`、`ab-bw-testdata` 也依赖浏览器会话；P0 的四个 MCP 不依赖浏览器。
- Playwright / Chrome DevTools 的官方 MCP 是 Node 实现，属于第三方工具，不算我们的后端；若要求全 Python，可以用 Playwright Python 生成自有浏览器 MCP。

### 10.6 作用域建议

- **全局**：通用前端 Agent、Commands、Skills、KB MCP；
- **项目级**：bw-web 专属的 `AGENTS.md` / `instructions`，避免在别的项目误触发。

### 10.7 导入流程

```text
选择仓库路径 (D:\bw-online\bw-web)
  ↓
扫描可导入资产
  ↓
生成 Pack 预览（Agents / Commands / Skills / MCP / KB）
  ↓
选择应用范围（全局 / 项目）
  ↓
diff + 确认
  ↓
应用 + opencode reload + 校验
  ↓
建立知识库索引
```

### 10.8 Agent 清单

在 10.2 的默认 Agent 基础上，完整菜单如下。建议先启用 P0，P1 按需加。

| 优先级 | Agent | 模式 | 职责 | 依赖 MCP | 复用 Skill | 建议权限 |
|---|---|---|---|---|---|---|
| P0 | `bw-fe` | primary | 日常功能开发、页面 / 组件、按规范落地 | `ab-bw-kb`、`ab-bw-catalog`、`ab-bw-api`、`ab-bw-i18n`、`ab-bw-impact`、`ab-bw-runtime`、`ab-bw-checks` | `api-conventions`、`commit-push` | edit 允许；shell 危险命令 ask；external_directory ask |
| P0 | `bw-fe-plan` | primary | 需求拆解、影响面、改动清单，不改代码 | `ab-bw-kb`、`ab-bw-catalog`、`ab-bw-api`、`ab-bw-impact` | — | edit deny；shell deny / ask |
| P0 | `bw-fe-review` | subagent | diff 审查：正确性、i18n、Hook、API 类型、微前端边界 | `ab-bw-kb`、`ab-bw-catalog`、`ab-bw-checks` | `api-conventions`、`text-review` | edit deny；shell deny |
| P0 | `bw-fe-i18n` | subagent | key 新增 / 修复、缺失、一致性、乱码 | `ab-bw-i18n`、`ab-bw-kb`、`ab-bw-checks` | `i18n-translate`、`text-review` | edit 仅 i18n / locale；shell 检查命令 allow |
| P0 | `bw-fe-api` | subagent | swagger 契约、api 封装、请求层 | `ab-bw-api`、`ab-bw-catalog`、`ab-bw-checks` | `api-conventions` | edit 仅 packages/network 和 src/api |
| P1 | `bw-fe-debug` | subagent | 复现、定位、修复：console / network / 截图 / 堆栈 | `ab-bw-impact`、`ab-bw-runtime`、`ab-bw-browser`、`ab-bw-kb` | — | edit 允许；shell 危险命令 ask |
| P1 | `bw-fe-test` | subagent | Playwright 验证、视觉 / RTL / a11y、测试生成 | `ab-bw-browser`、`ab-bw-checks`、`ab-bw-kb` | — | edit 仅测试文件；shell 测试命令 allow |
| P1 | `bw-fe-verify` | subagent | 只读交付验证：按 Definition of Done 跑检查、核对证据 | `ab-bw-checks`、`ab-bw-browser`、`ab-bw-impact` | — | edit deny；shell 检查命令 allow |
| P1 | `bw-fe-micro` | subagent | qiankun / wujie、主 / 子应用、路由、沙箱 | `ab-bw-kb`、`ab-bw-catalog`、`ab-bw-runtime` | — | edit 限 app shell / 配置 |
| P1 | `bw-fe-ui` | subagent | antd / BWTable / data-component / Tailwind | `ab-bw-components`、`ab-bw-kb`、`ab-bw-browser` | UI docs | edit 限 packages/ui 和页面 |
| P1 | `bw-fe-bug` | subagent | 云效缺陷定位、复现、修复、验证 | `ab-bw-bugs`、`ab-bw-kb`、`ab-bw-catalog`、`ab-bw-runtime`、`ab-bw-browser`、`ab-bw-checks` | `yunxiao-frontend-bugs` | edit 允许；云效只读 |
| P1 | `bw-fe-release` | subagent | 分支 / 发布检查、冲突预检 | `ab-bw-release`、`ab-bw-checks`、git | `branch-create`、`branch-sync`、`release-merge`、`conflict-resolve`、`commit-push` | edit deny；shell ask |

说明：

- `bw-fe` 是默认入口；`bw-fe-plan` 是手动切换的只读 primary；其他 subagent 由它们按需拉起，避免用户面对一堆入口。
- `bw-fe-review`、`bw-fe-plan`、`bw-fe-verify` 保持只读，适合用便宜 / 快的模型跑多次。
- `bw-fe-i18n`、`bw-fe-api` 用权限收窄到具体目录，比「全仓库可写」安全。
- `bw-fe-debug` / `bw-fe-test` / `bw-fe-verify` 组成「调试 → 自测 → 交付验证」三件套。
- `bw-fe-release` 只做检查和报告；真正的合并、推送仍由对应 Skill 在明确确认后执行。

### 10.9 建议的第一批组合

第一批只建 **4 个 MCP + 5 个 Agent**：

```text
MCP：
  ab-bw-kb
  ab-bw-catalog
  ab-bw-i18n
  ab-bw-api

Agent：
  bw-fe
  bw-fe-plan
  bw-fe-review
  bw-fe-i18n
  bw-fe-api
```

理由：

- 全部是只读或低风险，不会自动改仓库、改配置；
- 数据都在 bw-web 仓库里，不依赖云效 / Jenkins 登录；
- 覆盖日常最高频的问题：这个 app 怎么启动、ODM_ID 是多少、i18n key 在哪、接口类型是什么、项目规范是什么；
- KB 先用 FTS5 + jieba 就能工作，向量索引可以后补；
- 5 个 Agent 正好对应「开发 / 规划 / 审查 / 国际化 / 接口」五条主线。

落地顺序建议：

1. `ab-bw-kb` + `ab-bw-catalog` + `bw-fe` + `bw-fe-plan`
2. `ab-bw-i18n` + `bw-fe-i18n` + `bw-fe-review`
3. `ab-bw-api` + `bw-fe-api`

第二批：

- `ab-bw-runtime` + `ab-bw-checks` + `bw-fe-debug` + `bw-fe-verify`
- `ab-bw-browser` + `bw-fe-test`
- `ab-bw-impact` + 增强 `bw-fe-plan`
- `ab-bw-bugs` + `bw-fe-bug`
- `ab-bw-components` + `bw-fe-ui`
- `ab-bw-release` + `bw-fe-release`
- `bw-fe-micro`

第三批：

- `ab-bw-jenkins`、`ab-bw-gitlab`
- `ab-bw-repo`（pnpm workspace 依赖图）
- 更细的 UI / 设计规范 MCP

### 10.10 第一批 Agent 的创建描述

可以直接粘到 AgentBoard 的「自然语言生成 Agent」里：

| Agent | 描述 |
|---|---|
| `bw-fe` | 你是 bw-web 前端开发 Agent。先用 ab-bw-catalog 确认 app / package 和命令，用 ab-bw-api 查 swagger 契约，用 ab-bw-i18n 查翻译 key；遵循 api-conventions 和项目 rules，改动后跑 lint / type-check。 |
| `bw-fe-plan` | 你是 bw-web 需求分析 Agent。只读，使用 ab-bw-catalog 定位 app / package，使用 ab-bw-api 和 ab-bw-kb 评估影响面，输出改动清单、风险和验证步骤，不修改文件。 |
| `bw-fe-review` | 你是 bw-web 代码审查 Agent。只读，审查 diff 的正确性、i18n、React Hook、API 类型、微前端边界和 antd / BWTable 规范，按严重级别输出问题。 |
| `bw-fe-i18n` | 你是 bw-web 国际化 Agent。使用 ab-bw-i18n 查 key、缺失和一致性，只修改 packages/i18n 和对应 locale 文件，改完跑 i18n:check 和 text-review。 |
| `bw-fe-api` | 你是 bw-web 接口接入 Agent。使用 ab-bw-api 查 swagger operation 和类型，只修改 packages/network 和 src/api，按 api-conventions 生成最小封装，不重复造类型。 |
| `bw-fe-debug` | 你是 bw-web 调试 Agent。先用 ab-bw-impact 定位页面和文件，必要时用 ab-bw-runtime 启动 main + 子应用，用 ab-bw-browser 打开页面并收集 console / network / 截图；定位根因后做最小修复，修完重新验证。 |
| `bw-fe-test` | 你是 bw-web 自测 Agent。根据改动和页面生成 / 运行 Playwright 用例，检查 console、network、视觉、RTL、a11y；输出证据和失败原因。 |
| `bw-fe-verify` | 你是 bw-web 交付验证 Agent。只读，按 Definition of Done 跑受影响检查，核对证据，输出通过 / 不通过和阻塞项，不改代码。 |

### 10.11 Definition of Done

对 bw-web 的改动，「完成」至少包括：

| 层级 | 检查 | 工具 | 是否必须 |
|---|---|---|---|
| 范围 | 只覆盖本次改动涉及的 app / 子应用组合，按需选择，不全量跑 | `ab-bw-impact` | 必须 |
| 静态 | lint / type-check / i18n:check / check:vite-config（只跑受影响包） | `ab-bw-checks` | 必须 |
| 构建 | 受影响 app 的 build:test | `ab-bw-checks` | 必须 |
| 运行时 | dev server 正常启动，页面可打开 | `ab-bw-runtime` | 必须 |
| 控制台 | 无未捕获异常；新增 error 为 0 | `ab-bw-browser` | 必须 |
| 网络 | 关键接口无 4xx / 5xx；契约不匹配要报告 | `ab-bw-browser` + `ab-bw-api` | 必须 |
| 国际化 | 新增 key 四种语言齐全；无乱码 | `ab-bw-i18n` + text-review | 必须 |
| 视觉 | 关键页面截图；zh / en / ar / pt；RTL 与长文本 | `ab-bw-browser` | 建议 |
| 可访问性 | axe critical = 0 | `ab-bw-browser` | 建议 |
| 性能 | 路由加载 / bundle 不超预算 | `ab-bw-browser` | 建议 |
| 测试 | 受影响 e2e / 新增用例通过 | `ab-bw-checks` | 视改动 |
| 证据 | 命令、日志、截图、trace、diff | 运行历史 | 必须 |

Agent 不允许只说「已完成」；必须附上证据，或者明确说明哪项没跑、为什么。

自测范围默认取「改动 diff → 受影响 app / 子应用」，用户可手动加减；没有改动的子应用不启动、不截图、不跑 e2e。

### 10.12 一个完整的调试自测闭环

以「修复 `bw-cloud-bm` 列表页某个报错」为例：

```text
1. bw-fe-bug / bw-fe-debug 从云效或用户描述拿到 URL 和现象
2. ab-bw-impact.find_route(url) → app=bw-cloud-bm, page=..., api=..., i18n=...
3. ab-bw-runtime.start_dev(["bm"]) → main + bm，返回端口 / URL
4. ab-bw-browser.open(url) → console 报错、失败请求、截图
5. Agent 定位源码 → 修改
6. ab-bw-checks.run_checks(["bm"]) → lint / type-check / i18n
7. ab-bw-browser.reload + get_console + get_network → 确认错误消失
8. ab-bw-test 生成 / 运行该页面的 Playwright 用例
9. bw-fe-verify 按 DoD 输出通过 / 不通过
10. 证据包：日志 + 截图 + trace + diff + 环境
```

这个闭环跑通后，OpenCode 不需要猜端口、猜环境、猜页面、猜是否修好。

---

## 11. 技术选型

| 层 | 选择 | 理由 |
|---|---|---|
| 桌面壳 | **pywebview + WebView2** | 运行时是 Python，不是 Electron / Tauri；Windows 自带 WebView2 |
| 前端 | React 19 + Vite 8 + antd 6 + Tailwind 3 + Zustand + TanStack Query | 对齐 bw-web 技术栈，团队熟悉 |
| 编辑器 | Monaco 或 CodeMirror 6 | Prompt / Markdown / diff |
| 后端 | Python 3.12 + FastAPI + Pydantic v2 | 轻量、类型清晰、易打包 |
| 存储 | SQLite（WAL）+ FTS5 + Alembic | 单机零运维；默认本地，不依赖云端 |
| 中文分词 | jieba | 解决 FTS5 中文不分词 |
| 向量检索 | sqlite-vec + fastembed（ONNX Runtime） | 本地 hybrid；sqlite-vec 提供 win_amd64 wheel，失败用 NumPy 兜底 |
| Embedding | `BAAI/bge-small-zh-v1.5`（默认，~90MB，随安装包内置） | 中文优先、完全离线、可切换到其他本地模型 |
| MCP | 官方 Python `mcp` SDK / FastMCP | 生成服务和 KB 服务统一技术栈 |
| 模型适配 | OpenAI-compatible / Anthropic / Google SDK 薄适配层 | 覆盖主流 provider 与自定义网关 |
| 流式输出 | SSE（sse-starlette） | 生成过程实时展示 |
| 运行时 | `subprocess` + `psutil` + Windows 进程树清理 | 管理 dev server、端口、日志、停止 / 重启 |
| 浏览器 | Playwright（Python）+ Chrome / Edge CDP | 外部浏览器、真实登录态、console / network / 截图 |
| 视觉 / a11y | Pillow + NumPy + axe-core | 截图 diff、RTL / 长文本、可访问性 |
| 检查解析 | ESLint JSON / tsc / Vite overlay / Playwright JSON | 结构化错误、文件行号、规则 |
| 影响面 | pnpm workspace + turbo graph + tree-sitter | app / package / route / API / i18n / test 关系 |
| 性能 | Performance API + Lighthouse（可选） | Core Web Vitals、路由加载、资源大小 |
| Skill 市场 | GitHub API + 静态索引 + HTTP catalog + httpx 缓存 | 多源聚合，不依赖单一市场 |
| 安全扫描 | 自研规则 + 可选 Semgrep | Skill / 生成代码静态检查 |
| 密钥 | keyring（Windows Credential Manager） | 不把密钥写进配置 |
| 文件监听 | watchfiles | KB 增量同步 |
| 打包 | PyInstaller onedir + Inno Setup | 启动快、杀软误报少；两个入口：GUI + MCP |
| 测试 | pytest + ruff + mypy + Playwright | 后端、生成器、UI 全覆盖 |

### 桌面壳对比

| 方案 | 结论 |
|---|---|
| pywebview + FastAPI | ✅ 推荐，唯一运行时是 Python |
| Electron + Python sidecar | 成熟，但多一套 Node 运行时，违背「非前端用 Python」 |
| Tauri + Python sidecar | 体积小，但引入 Rust 工具链 |
| Flet / NiceGUI | 全 Python，但 UI 自由度和生态弱于 React |

### 密钥策略

- 密钥进 Windows Credential Manager；
- 配置文件只写 `{env:...}` 或 `{file:...}` 引用；
- 对不支持变量替换的字段，用 `agentboard-mcp launch` 注入环境变量后再启动真实命令；
- 日志全程脱敏。

---

## 12. 目录结构

```text
AgentBoard/
├─ frontend/                    # React 19 + Vite 8 + antd 6 + Tailwind 3
│  ├─ src/
│  │  ├─ components/            # Shell / AgentDrawer / SkillDrawer / SettingsDrawer / PageHeader / StatCard
│  │  ├─ pages/                 # Overview / Projects / Sync / Agents / Skills / BrowserLab / TestCases / Knowledge / Doctor / History
│  │  ├─ routes.ts              # 路由 key
│  │  ├─ api.ts                 # 本地 API + token
│  │  ├─ types.ts               # 与后端对齐的类型
│  │  ├─ templates.ts           # bw-fe / bw-fe-review / bw-fe-i18n 模板
│  │  ├─ utils.ts
│  │  └─ styles.css
│  ├─ public/mark.svg           # 侧边栏 / favicon 品牌图标
│  ├─ vite.config.ts            # /api -> 127.0.0.1:8787
│  └─ package.json
├─ backend/
│  ├─ agentboard/
│  │  ├─ app.py                 # FastAPI 工厂、token、静态托管
│  │  ├─ main.py                # serve / gui 入口；窗口 / 任务栏图标与 AppUserModelID
│  │  ├─ config.py              # %LOCALAPPDATA%\AgentBoard、token、多项目注册表
│  │  ├─ schemas.py             # Agent / Skill / 项目 / 设置 / 浏览器请求模型
│  │  ├─ api/                   # system / projects / agents / history / browser / test-cases / kb / api-index / ocr
│  │  ├─ mcp_kb.py              # ab-kb MCP：只读知识库 / 接口索引 / OCR 工具
│  │  ├─ assets/agentboard.ico  # Windows 客户端图标
│  │  └─ services/
│  │     ├─ opencode.py         # 路径发现、多项目 Agent / Skill、reload、校验
│  │     ├─ skills.py           # Skill 新建 / 远程下载 / 解压安全校验
│  │     ├─ backup.py           # 快照、manifest、回滚
│  │     ├─ browser.py          # Edge + CDP + Playwright
│  │     ├─ test_cases.py       # 测试用例 / 执行记录 SQLite
│  │     ├─ test_runner.py      # 用例执行与 KB 自动入库
│  │     ├─ knowledge.py        # 知识库：蒸馏、脱敏、FTS5、错误签名、备注
│  │     ├─ api_index.py        # 项目接口 → 调用页面 / 路由索引
│  │     ├─ api_diagnose.py     # 截图 OCR 文本 → 接口 → 页面 / 历史失败诊断
│  │     ├─ ocr.py              # RapidOCR 封装与可选依赖降级
│  │     └─ frontmatter.py      # YAML frontmatter 读写
│  ├─ tests/                    # pytest（agents / skills / projects / backup / browser / tests / kb）
│  └─ pyproject.toml
├─ integrations/                 # OpenCode 插件（api-doctor 自动触发）
│  └─ opencode-api-doctor/       # 截图/curl → OCR → 诊断 → 保存 → 切 Agent
├─ scripts/                     # client.ps1 / client.bat / dev.ps1 / build.ps1 / api-diagnose.cmd / agentboard-mcp.cmd
├─ .gitignore
└─ README.md
```

后续阶段会在 `backend/agentboard/` 下继续增加 `mcp_kb.py`（内置 KB MCP），并在 `services/` 下增加 `runtime/`、`checks/`、`impact/`，在根目录增加 `packs/` 与 `packaging/`。

数据目录（当前默认 `D:\AgentBoardData`，可用 `AGENTBOARD_HOME` 覆盖）：

```text
projects/<projectId>/agents/      # 项目级 Agent 主副本
projects/<projectId>/skills/      # 项目级 Skill 主副本
project-overlay.json              # 当前项目复制到全局的清单
overlay-backups/                  # 被项目级同名文件覆盖的全局文件
skill-backups/                    # 删除全局 / 项目级 Skill 前的目录备份
migrations/                       # 旧项目内 Agent / Skill 的迁移快照
backups/                          # Agent / Skill 写入前的备份与回滚点
tests/<runId>/                    # 测试执行截图
agentboard.db                     # 测试用例、执行记录、知识库（FTS5）
logs/agentboard.log
```

Python 依赖统一用 `uv` 管理，锁 `uv.lock`。

---

## 13. 里程碑

| 阶段 | 内容 | 验收标准 |
|---|---|---|
| **Phase 0**（3–5 天） | 技术验证：pywebview + FastAPI 起窗口；写一个 Agent / Command / Skill；用 CLI 加一个 MCP；配置一个自定义 provider 并同步到 OpenCode；使用内置 `bge-small-zh-v1.5` 验证 sqlite-vec；**启动 main + bm 并用 Playwright 打开页面拿到 console**；回滚成功 | 全局配置可被安全修改并恢复；自定义模型在 `opencode models` 中可见；本地向量检索跑通；浏览器能拿到 console / 页面截图 |
| **Phase 0.5**（已完成） | 多项目目录、AgentBoard 项目级备份、切换项目全局切换、Skill 本地新建 / 远程导入、固定布局、桌面图标 | 项目可增删改 / 切换并自动 reload；项目级内容不写入项目目录；Skill 可从 GitHub / zip 导入并写入目标作用域 |
| **Phase 1**（3 周） | v0.1 基础设施：Pack 模型、Agent / Command / Skill 管理、MCP 增删改查与测试、模型配置 v1（provider / 自定义模型 / Embedding / 角色绑定 / 同步 OpenCode）、bw-web 导入、diff / apply / rollback、Doctor | 导入 bw-web，一键应用，`opencode debug agents` + `mcp list` 通过，可回滚 |
| **Phase 2.0**（已完成 2026-12-01） | 测试执行经验知识库 v1 + 项目接口 → 页面索引 v1 + 截图 OCR 排障 v1：用例卡 / 执行卡 / 错误签名 / 排查记录，自动入库与回填、脱敏、FTS5 trigram、知识库页、检索 API；按项目扫描接口与调用页面；RapidOCR + api-doctor Agent + ab-kb MCP + OCR 记录保存 | 已有执行记录可回填；搜索失败步骤能返回 `run:<id>#step-<n>` 引用；接口路径能反查到页面 / 路由；截图能识别接口并生成排查报告 |
| **Phase 2**（4 周） | v0.2 精确上下文：知识库后续（KB MCP、Agent 绑定、失败→通过验证、评测集、hybrid 向量检索）、`ab-bw-catalog`、`ab-bw-i18n`、`ab-bw-api`、`ab-bw-impact`；第一批 5 个 Agent | KB MCP 可被 Agent 调用并带引用；hybrid 在评测集上优于纯 FTS；能查到 app / ODM / i18n key / 接口类型 / 影响面 |
| **Phase 3**（4 周） | v0.3 开发 / 调试 / 自测：Dev Cockpit（启动 / 端口 / 日志 / 环境）、`ab-bw-checks`、Browser Lab、`bw-fe-debug` / `bw-fe-test` / `bw-fe-verify`、Definition of Done | 走通一次完整闭环：起 main + 子应用 → 打开页面 → 复现错误 → 修复 → 跑检查 → 重新验证 → 产出证据包 |
| **Phase 4**（3 周） | v0.4 经验闭环：Error KB、云效缺陷闭环、组件目录、视觉 / RTL / a11y / 性能、发布检查 | 一个云效缺陷可以从读取、复现、修复到验证闭环；关键页面有截图 / RTL / a11y 证据 |
| **Phase 5**（3 周） | v0.5 生成与市场：Agent 生成、Prompt 生成、OpenAPI → MCP、数据源 → MCP、Skill 市场 | 从一句话生成一个可用 Agent；从 Swagger 生成一个可测试的只读 MCP；能从市场导入 Skill |
| **Phase 6**（1–2 周） | 打包、安装器、首次启动引导、日志、错误上报（本地）、文档 | 干净 Windows 机器安装即用 |

粗略 4–5 个月（1 人 + AI 辅助）；Phase 1–3 约 11–12 周，已经覆盖日常开发 / 调试 / 自测。不含 bw-web 内部评审和权限申请。

> 如果更看重「生成 Agent / MCP」，可以把 Phase 5 提前；但日常使用频率最高的是 Phase 3 的调试 / 自测闭环，建议不要把它排到最后。

---

## 14. 风险与对策

| 风险 | 对策 |
|---|---|
| OpenCode V2 字段 / CLI 变化 | 隔离 `opencode` adapter；锁定验证版本；用 `opencode debug` 做契约测试 |
| 改坏 `opencode.jsonc` | CLI 优先；JSONC Patch 单测；备份；`reload` 校验；失败自动回滚 |
| 全局配置冲突 | `ab-*` / `bw-*` 命名空间；manifest + hash；冲突时三方 diff |
| 项目级全局切换被外部会话看到 | 明确说明这是 AgentBoard 的“当前项目”语义；切换只由 AgentBoard 触发；同名全局文件备份并在切走时恢复 |
| 切换项目中断 / 全局副本残留 | overlay manifest + 启动时 reconcile；切换前保留替换备份；失败回滚上一个项目 |
| 项目目录删除导致配置丢失 | 项目级 Agent / Skill 以 AgentBoard `projects/<id>/` 为主副本；项目目录只作为路径 / cwd |
| 旧项目内配置同步 | 同步前写入 `%LOCALAPPDATA%\AgentBoard\migrations/<timestamp>/`；项目目录原文件保留 |
| 生成的 MCP 不安全 | 规格先行；代码预览；静态检查；沙箱测试；默认只读；不自动启用 |
| dev server 进程残留 / 端口冲突 | 端口映射 + 就绪检测；Windows 杀进程树；启动前检查端口；禁止任意 shell |
| 浏览器登录态 / 云效 profile 不稳定 | 独立 Chrome profile；启动前健康检查；登录失效时明确提示，不盲目重试 |
| E2E 不稳定 / 视觉误报 | 重试 + trace；截图阈值；固定 viewport / locale；失败保留证据 |
| 测试数据 / 账号泄露 | keyring 存储；本地 only；日志脱敏；敏感操作二次确认 |
| 微前端 standalone 与 integrated 差异 | 两种模式都支持；默认 integrated，可切 standalone；记录启动组合 |
| Agent 误判「已完成」 | Definition of Done 门禁；必须附命令、日志、截图、trace；bw-fe-verify 只读复核 |
| 浏览器检查耗时 / 卡死 | 超时 / 取消；只跑关键页面；缓存静态资源；失败降级为静态检查 |
| 自定义模型能力不一致 | capabilities 探测；生成前校验 tools / JSON；fallback 链；失败不写入 |
| 第三方 Skill 供应链风险 | 导入不执行脚本；静态扫描；默认 `autoinvoke: false` + `skill: ask`；hash 锁定；更新先 diff |
| 市场 API 鉴权 / 不稳定 | 多源聚合；内置精选索引可离线；GitHub / 手动导入兜底 |
| 模型密钥与成本 | keyring；按角色限额；记录 token / 成本；支持本地模型 |
| 中文 KB 检索差 | jieba 预分词 + FTS5；hybrid 向量检索；30 条评测集回归 |
| OCR 误识别接口 / 状态码 | 状态码 `o/0`、`S/5` 归一化；路径必须与 API 索引匹配；无匹配时提示手动粘贴接口路径 |
| 向量模型体积 / 内存 | 默认 `bge-small-zh-v1.5`（~90MB）随安装包内置；MCP 懒加载；失败降级 FTS |
| 换 embedding 模型需重建索引 | 向量表按模型 / 维度 / 分块版本化；后台重建；旧索引继续服务 |
| sqlite-vec 兼容性 | 使用 win_amd64 wheel；小集合用 NumPy 暴力检索兜底 |
| 安装包体积 | 默认内置模型约 +90MB；安装器说明中标注；后续可按需切换本地模型 |
| 大仓库索引慢 / 占空间 | 排除 node_modules / dist / .turbo；增量；后台任务；大小上限 |
| 密钥泄露 | keyring；配置只写引用；日志脱敏 |
| Windows 路径 / 编码 | `pathlib` + UTF-8；CRLF 测试；bw-web 本身有 Windows 大小写规范 |
| 两份 bw-web 混淆 | 以 `D:\bw-online\bw-web` 为准，路径可配置 |

---

## 15. 决策与待确认

### 已确认

| 项 | 结论 |
|---|---|
| 目标仓库 | `D:\bw-online\bw-web`，作为首个登记项目 |
| 项目模型 | 维护多个项目目录；项目级 Agent / Skill 统一备份在 AgentBoard，切换当前项目时同步到全局并移除上一份；项目删除不影响备份 |
| 桌面壳 | pywebview + FastAPI（已实现；窗口 / 任务栏使用 AgentBoard 图标） |
| 知识库存储 | 本地 SQLite，默认不上云 |
| 知识库集合 | v1 只建 `bw-web` 一个集合 |
| 向量模型 | 随安装包内置，v1 不做远程 embedding |
| 浏览器形态 | 固定 Microsoft Edge + 独立 profile + CDP；不提供浏览器切换，v1 不做内嵌 WebView2 预览 |
| 自测浏览器 | Microsoft Edge（固定）；不再配置 Chrome / 可执行文件路径 |
| 自测范围 | 按需选择 app / 子应用组合，只启动和验证本次改动涉及的部分，不全量跑所有子项目 |

### 待确认

1. **打包**：是否需要 Windows 安装包 / 自动更新？是否继续直接用 `client.bat` 启动开发版？
2. **向量模型**：默认 `BAAI/bge-small-zh-v1.5`（~90MB）是否可以？是否需要支持切换到其他本地模型？
3. **模型**：优先支持哪些 provider？是否需要 Ollama / LM Studio / 公司内部网关 / Azure？生成模型是否默认复用 OpenCode 已连接的模型？
4. **测试账号 / E2E**：是否有稳定的 dev / test 账号、租户和权限矩阵？先接 `bw-cloud-developer-config` 现有 e2e，还是给所有 app 生成 smoke test？
5. **DoD 严格度**：哪些必须卡？console error、网络 4xx、视觉 diff、a11y、性能。是否允许工具自动启动 dev server / 占用端口？
6. **Skill 市场**：数据源按「内置精选 + GitHub + OpenCode Catalog + 手动导入」优先，`skills.sh` 只做链接导入；第三方 Skill 默认不自动调用 + `skill: ask` + 静态扫描。是否接受？
7. **落地顺序**：是否按「基础设施 → 精确上下文 → 开发/调试/自测 → 经验闭环 → 生成/市场 → 打包」推进？

---

## 下一步

当前已跑通的最小闭环：

> 多项目目录 → 项目级 Agent / Skill 备份在 AgentBoard → 本地新建 / 远程导入 → 切换项目时同步到全局 → reload + 校验 → 备份 / 回滚。

接下来优先补：

1. MCP 管理（全局 / 项目级、模板、测试、权限建议）；
2. Skill 市场（搜索、预览、静态扫描、版本 / hash、更新）；
3. Agent / Skill 的作用域迁移与项目间复制；
4. 模型配置与 Agent 生成；
5. 知识库与 Agent / Browser Lab 的进一步闭环（KB MCP、Agent 绑定、失败→通过验证）。