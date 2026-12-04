# AgentBoard 产品评估与路线图（v0.3.4）

> **v0.3.4 已落地（2026-12-03）**：Agent Profile v1（sidecar JSON）、自动生成 `agent-routes.json`、路由预览与最近路由记录、Profile / 权限 / prompt / 敏感信息校验；`bw-ui` 已关联 `api-conventions` + `style-guard`；`opencode-api-doctor` 不再自己切换 Agent；Windows 客户端可通过 `scripts/rebuild.ps1` 重建并启动。
>
> **2026-12-03 补充复盘**：`bw-ui` 曾出现 Prompt 乱码 / 描述为空，但磁盘文件是合法 UTF-8；运行中的客户端读到了异常文件流。已通过 AgentBoard API 重存修复，并补充 README / USAGE 的已知限制。
>
> **产品边界（已确认）**：AgentBoard **不内置“运行开发任务”的入口**。开发任务在 OpenCode 会话里执行；AgentBoard 负责 Agent / Skill / Command 的定义、校验、部署、路由、验证与知识沉淀。
>
> 评估视角：**本地优先的 OpenCode Agent 工程化工作台**。
> 评估日期：2026-12-03　｜　对照版本：v0.3.4（当前仓库）

---

## 0. 一句话结论

**作为「OpenCode Agent 配置 / 部署 / 验证台」，AgentBoard 已经合格；作为「专业 Agent 开发平台」，还不合格。**

- 它把 Agent / Skill / Command 的写入、项目级覆盖、备份、reload 校验、回滚做得比手改 Markdown 可靠，这是最扎实的部分。
- v0.3.4 补上了 **Agent Profile v1、自动路由表、路由预览、最近路由记录、定义校验、单一路由决策和本地数据导出**，第一次让“Agent 定义”和“路由”有了结构化数据，而不是只靠 prompt 和硬编码插件。
- 但从专业 Agent 开发角度看，仍缺四块：**行为评测、生命周期治理、权限硬边界、效果观测**。现在的 Profile 是“可路由的元数据”，还不是“可度量的 Agent 契约”。
- **不加“运行开发任务”的入口是正确的边界**。下一步不该补执行器，而该补“让 Agent 改动可评测、可审计、可回滚”。

---

## 1. 先定边界：AgentBoard 做什么、不做什么

AgentBoard 不是 IDE，也不是另一个 OpenCode。它在 Agent 开发链路里的位置是：

```text
定义 Agent / Skill / Command
        ↓
校验、备份、部署、reload
        ↓
按 Profile / triggers 路由到合适的 Agent
        ↓
OpenCode 执行任务（AgentBoard 不运行）
        ↓
AgentBoard 做验证、取证、知识沉淀
```

### 1.1 应该做

| 能力 | 说明 |
|---|---|
| 定义 | Agent / Skill / Command 的可视化编辑、模板、版本与备份 |
| 部署 | 全局 / 项目级作用域，overlay 到 OpenCode，reload 校验，失败回滚 |
| 路由 | 根据输入和任务类型选择 Agent，并能解释“为什么选它” |
| 验证 | Browser Lab、测试用例、接口影响面、package.json 检查 |
| 知识 | 执行证据、错误签名、接口索引、排查记录、项目约定 |
| 治理 | Profile、权限规则、Skill 依赖、变更记录、Agent 质量指标 |

### 1.2 明确不做

| 不做 | 原因 |
|---|---|
| 启动 dev server / 运行开发任务 | 执行属于 OpenCode；AgentBoard 再做一个 runner 会分裂上下文 |
| worktree / 分支 / 多 Agent 编排 | 当前是单用户、配置与验证场景，收益低于复杂度 |
| 多 Agent 自主长跑 / swarm | 没有可靠评测和范围控制之前，长跑只会放大不可控 |
| 内置完整 IDE / 代码编辑器 | 编辑代码应在 IDE / OpenCode 里完成 |
| 云端同步 / 团队协作 / 多租户 | 本地优先是优势，不是短板 |
| 通用工作流编排器 | 只服务前端 Agent 的配置、路由、验证这一条线 |

> 这里的“不运行”指**不运行开发任务、不启动 dev server、不做 Agent 任务执行器**；Browser Lab / 测试用例的浏览器执行仍属于验证能力，保留。

---

## 2. 当前版本实际能力（v0.3.4）

### 2.1 页面与能力盘点

当前 11 个页面：

| 页面 | 状态 | 实际作用 |
|---|---|---|
| 概览 | 已实现 | OpenCode / 项目 / Agent / Skill / 备份 / Doctor 摘要 |
| 项目 | 已实现 | 多项目增删改、当前项目、切换后 reload |
| 同步 | 已实现 | 扫描项目内 Agent / Skill / Command，备份后导入 AgentBoard |
| Agents | 已实现 | 全局 / 项目级、Profile、权限、模型、Skill 关联、路由预览、保存、删除 |
| Skills | 已实现 | 新建、AI 生成、远程导入、编辑、删除、中文描述 |
| Prompts | 已实现 | 提示词片段、OpenCode 命令、变量、版本历史 |
| 调试台 | 已实现 | Edge CDP、自动登录、同源巡检、接口报错截图 |
| 测试用例 | 已实现 | 步骤 DSL、AI 细化、立即执行、批量执行、执行记录 |
| 知识库 | 已实现 | 执行经验、错误签名、备注、FTS5 检索、接口索引 |
| 历史 | 已实现 | 配置写入快照与一键回滚 |
| 环境体检 | 已实现 | OpenCode、配置目录、项目目录、Node / pnpm、Playwright、MCP |

### 2.2 当前 Agent / Skill / 插件

| 对象 | 作用域 | 角色 | 关联 Skill | 状态 |
|---|---|---|---|---|
| `api-doctor` | 全局 / 项目级 | API 报错排障 | 无 | 可用 |
| `bw-api` | 项目级（bw-monitor） | 按 swagger 生成 api 文件 | `api-conventions` | 可用 |
| `bw-ui` | 项目级（bw-monitor） | 按 UI 图 + 需求文档还原页面 | `api-conventions` + `style-guard` | 可用 |
| `agent-router` | 全局插件 | **唯一路由决策者**：按 Profile 规则选 Agent | - | 可用 |
| `opencode-api-doctor` | 全局插件 | 截图 / curl → OCR → 反查 → 注入 prompt；**不 switchAgent** | - | 可用 |

项目级 Skills 还包含：`branch-create`、`branch-sync`、`commit-push`、`conflict-resolve`、`frontend-members`、`i18n-translate`、`release-merge`、`text-review`、`yunxiao-frontend-bugs`。

MCP：`ab-kb`、`ab-test`、`ab-impact`、`ab-checks`、`ab-browser`。

### 2.3 Agent Profile v1

每个 Agent 的能力与路由元数据存在 sidecar：

```text
<AgentBoardData>/projects/<projectId>/agents/<id>.agentboard.json
```

字段：

```json
{
  "capabilities": ["ui"],
  "triggers": ["UI\\s*图|设计稿"],
  "allowPaths": ["apps/*/src/pages/**"],
  "denyPaths": ["apps/*/src/api/**"],
  "owner": "hejia",
  "version": "1.0.0"
}
```

设计选择：

- **不写入 OpenCode frontmatter**，避免 `opencode debug agents` 的 schema 兼容风险；
- Profile 跟 Agent 文件同目录，便于移动和备份；
- `triggers` 是正则字符串，兼容 Python / JS 的常用语法；
- `subagent` 不参与自动路由，避免把审查类子 Agent 切到主会话；
- UI 能力（`capabilities` 包含 `ui`）默认带 `blockedBy`：UI + 接口报错优先 `api-doctor`。

### 2.4 自动路由与路由预览

保存 / 删除 Agent、切换项目、同步项目时，会重建：

```text
D:\AgentBoardData\agent-routes.json
```

当前路由表 3 条：`bw-api` → `bw-ui` → `api-doctor`。

Agents 页新增“路由预览”：

- 输入一段需求，显示命中 Agent、原因；
- 显示其他候选是未命中、被拦截，还是当前项目不可用；
- 多个 Agent 同时命中时提示路由冲突；
- 只读，不执行任务、不切换 Agent。

Agents 页新增“最近路由”：

- 记录最近 50 次实际路由决策；
- 显示输入、命中 Agent、原因、是否带图片；
- 只读，便于排查“为什么切到了这个 Agent”。

Overview 新增“导出数据”：

- 导出 `config.json`、`agentboard.db`、`projects/`、`agent-routes.json`、全局 OpenCode `agents/skills/commands/plugins`；
- 不包含 token、浏览器 profile、截图、日志和测试产物；
- 用于本地备份 / 换机迁移。

### 2.5 校验增强

保存 / 校验 Agent 时，除 `opencode debug agents` 语法校验外，还会检查：

- 路由冲突（基于内置样例集：swagger / UI 图 / 接口报错 / UI bug / 需求文档）；
- 权限冲突（同一 `action + resource` 同时 allow / deny）；
- 高风险权限（`shell: allow *`、`edit/write: allow *`）；
- prompt 过长（超过 20,000 字符）；
- 疑似敏感信息（私钥、AWS Key、API Key、Bearer Token、密钥赋值）；
- Skill 运行时缺失（保存时严格解析，Agents 页显示 `missingSkills`）。

> 路由冲突是**样例集启发式**，不是形式化的正则交集证明；后续应扩展成真实需求评测集。

### 2.6 验证基线（本次实测）

| 项目 | 结果 |
|---|---|
| 后端测试 | **114 passed**（23 个测试文件） |
| 前端构建 | `tsc -b && vite build` 通过 |
| 前端产物 | JS 约 1.30 MB（gzip 约 403 KB），单 chunk 偏大 |
| 路由 fixture | 20 / 20 通过 |
| 最近路由记录 | `logs/agent-routes.jsonl` + Agents 页最近 50 条 |
| 数据导出 | `/api/export`，实测 zip 约 1.2 MB，包含 DB / 项目副本 / 全局配置 |
| 打包客户端 | `AgentBoard.exe` 约 16 MB，`rebuild.ps1` 已跑通并启动 |
| 路由预览实测 | 输入“根据这张 UI 图实现订单列表页面”命中 `bw-ui` |
| Agent 文件修复 | `bw-ui` 描述 119 字符 / body 5222 字符 / 2 个 Skill / `validFrontmatter=true`；备份 `20261203-193528-save-agent-cd51` |

### 2.7 本次修复的发布工程问题

- `build-client.ps1` 现在检查 `pnpm` / PyInstaller 的退出码，失败不再打印 `Done`；
- `build_client.py` 先构建到临时目录，再优先原子替换；目录被占用时回退 robocopy，并校验 `AgentBoard.exe` / `AgentBoardCLI.exe` 的 SHA256；
- 新增 `scripts/rebuild.ps1` / `rebuild.bat`：关闭客户端 → 构建 → 部署 → 启动 → `/api/health` 健康检查；
- 已实际跑通一次 `rebuild.ps1`，部署模式为 `copied-in-place`，exe 哈希校验通过，客户端已重启。

> 仍缺 CI 和产物签名；但本地“重编译 + 重启”已经从手工绕行变成一条命令。

### 2.8 数据完整性复盘：bw-ui 乱码事件

**现象**

- Agents 页打开 `bw-ui` 时，System Prompt 显示为乱码，描述为空；
- 列表里 `bodyLength` 异常，`validFrontmatter=false`；
- 但磁盘上的 `bw-ui.md` 仍是合法 UTF-8，Description 和正文都在。

**原因**

- 不是文件内容丢失，而是运行中的客户端读到了异常文件流；
- 可能触发条件：客户端运行期间用外部编辑器修改 Agent Markdown、文件缓存未刷新、或安全软件 / DLP 对未签名 exe 返回异常内容；
- 修复前该文件的 `:$DATA` 流长度与文件逻辑长度不一致，重写后才恢复一致。

**修复**

- 通过 AgentBoard API 重新保存 `bw-ui`，让客户端自己重写并截断文件流；
- 修复后：描述 119 字符、body 5222 字符、2 个 Skill、`validFrontmatter=true`；
- 生成备份 `20261203-193528-save-agent-cd51`；
- README 已知限制 / USAGE Q15 已补充“乱码时先刷新、重存、回滚、加白名单”。

**仍缺**

- 没有自动检测“文件读取异常 / corrupted body”的 guard；
- UI 在 `validFrontmatter=false` 时没有阻止保存，存在把乱码写回文件的风险；
- 没有“从备份自动恢复”的一键操作。

---

## 3. 从专业 Agent 开发角度看：合格吗？

### 3.1 评估维度

| 维度 | 合格线 | 当前状态 | 判断 |
|---|---|---|---|
| Agent 定义即代码 | 可版本化、可 review、可回滚 | Markdown + sidecar Profile + 备份/回滚 | 强 |
| 配置完整性 | 写入、校验、失败回滚 | 临时文件 + reload + debug agents + 回滚 | 强 |
| 项目隔离 | 全局 / 项目级不串味 | overlay + 项目副本 + 冲突备份 | 较强 |
| 数据完整性 | 读取异常可发现、可恢复 | 本次乱码已修复；有备份/回滚，但无自动 corrupted guard | 中偏弱 |
| Skill 组合 | 可复用、可解析、可追踪 | 关联 + Skills 区块 + 权限合并 | 中 |
| 能力元数据 | 角色、触发、可改路径、工具边界 | Profile v1：capabilities / triggers / allowPaths / denyPaths / owner / version | 中 |
| 路由 | 可解释、可测试、可覆盖 | `agent-router` 单一决策 + JSON 规则 + 路由预览 + 最近记录 + 20 个 fixture | 中偏强 |
| 权限 / 范围 | 策略可校验、越界可拦截 | allow / ask / deny + Profile 路径提示 + 风险警告；无硬拦截 | 中偏弱 |
| 评测 | 有 golden task、回归、指标 | 有路由 fixture 和定义 lint；没有 Agent 行为评测 | 弱 |
| 可观测性 | 能追溯 Agent 版本 → 会话结果 | 有路由预览 + 最近 50 条路由记录；没有指标看板 | 中偏弱 |
| 变更管理 | diff、changelog、审批 | 只有快照/回滚 | 弱 |
| 可移植性 | 换机器 / 换系统可用 | Windows + Edge + DPAPI + 固定数据目录 | 弱 |
| 发布工程 | 可重复构建、失败可发现 | `rebuild.ps1` 一键构建/部署/启动 + SHA 校验；无 CI | 中 |
| 本地备份 | 数据可导出、可恢复 | Overview 一键导出 zip（不含 token / 截图 / 日志） | 中 |
| 文档与模板 | 与当前能力一致 | README / USAGE / PRODUCT / 模板已同步，但发布前仍需检查 | 中 |

### 3.2 结论

- **作为“OpenCode Agent 配置 / 部署 / 验证台”：8.5/10，合格。** 它已经比手改 Markdown 可靠，Profile、项目级 overlay、备份、reload 校验、回滚、单一路由、最近路由和导出都是真实价值。
- **作为“专业 Agent 开发平台”：5.5/10，还不合格。** Profile v1 补上了能力、触发、路径和版本，本地发布与可观测性也有改善，但行为评测、生命周期、权限硬边界和效果度量仍然缺失。
- **当前最大的风险从“路由不可测”变成了“有定义、没效果度量”。** 现在能预览命中、能跑 fixture、能校验冲突，但还不能回答“这个 Agent 改了之后，任务成功率有没有变好”。
- **数据完整性需要单独补 guard。** `bw-ui` 事件说明“磁盘文件正确”不等于“客户端读到正确”；目前靠人工刷新 / 重存 / 备份恢复，应该做成可检测、可提示、可一键修复。

---

## 4. 目前最需要解决的问题

### P0-1：路由决策收口（单决策层已落地）

**当前状态**

- `opencode-api-doctor` 已移除 `switchAgent`，只做 OCR / 诊断 / prompt 注入；
- `agent-router` 是唯一的 `switchAgent` 决策者；
- 路由决策会写入 `logs/agent-routes.jsonl`，Agents 页可查看最近 50 条。

**剩余问题**

- 图片分类仍是文本启发式：只有图片、没有文字时保持当前 Agent；
- “UI + 接口信号混合”仍可能依赖 `blockedBy` 规则，不是附件级分类；
- 仍没有在路由预览里直接解决冲突。

**后续建议**

- 图片先分类：接口报错截图 / UI 设计图 / UI bug 截图；
- 在路由预览里跳转到对应 Agent 修改 triggers / capabilities；
- 把最近路由记录接入指标（命中率 / 误判率）。

### P0-2：没有 Agent 行为评测

**现状**

- 114 个后端测试覆盖 API / 存储 / 索引 / OCR / Profile 校验，不覆盖 Agent 行为质量。
- 20 个路由 fixture 只验证“输入 → Agent”，不验证“Agent 做得好不好”。
- 修改 body、Skill、模型后，没有一次通过率、人工干预次数、返工率等指标。

**建议（不内置运行入口）**

- 静态评测：需求文本 + 期望 Agent + 期望 Skill + 期望约束；
- 行为评测：外部 OpenCode 会话执行，结果和证据回填 AgentBoard；
- 指标：路由准确率、误判率、一次通过率、人工干预次数、返工率。

### P0-3：Profile 还没有硬边界

**现状**

- `allowPaths / denyPaths` 只是提示，没有真正阻止 Agent 越界修改。
- `shell: allow *`、`edit/write: allow *` 只有警告，没有拒绝保存或运行时拦截。
- Skill 权限为 `ask / deny` 时只提示，不改变运行时。

**建议**

- 保存时对高风险规则做阻断或二次确认；
- 运行时由 OpenCode 权限规则 + 路径范围共同约束；
- 在 Agents 页显示“当前 Agent 的权限风险等级”。

### P0-4：路由冲突没有正式优先级

**现状**

- 冲突检测基于样例集，不是完整的正则交集证明；
- 多个 Agent 同时命中时，按 capability rank + ID 排序，没有用户可配置的优先级；
- 路由预览能看到冲突，但不能在 UI 里解决冲突。

**建议**

- Profile 增加显式 `routePriority` 或“冲突处理策略”；
- 在路由预览里直接跳到对应 Agent 修改 triggers / capabilities。

### P0-5：Agent 文件读取一致性（当前实例已修复）

**现状**

- `bw-ui` 曾出现 Prompt 乱码 / 描述为空，但磁盘文件合法；
- 运行中的客户端读到了异常文件流，`validFrontmatter=false`；
- 已通过 API 重存修复，但 UI 没有 corrupted guard，仍可能把乱码写回文件；
- 没有“从备份自动恢复”的一键操作。

**建议**

- `list_agents` / `get_agent` 增加 `corrupted` 标记（frontmatter 失败或正文异常）；
- Agents 页对 corrupted Agent 显示红色警告，并禁止直接保存覆盖；
- 提供“重新读取 / 从备份恢复 / 重新保存”三个修复动作；
- doctor 增加“Agent 文件读取一致性”检查；
- 文档提示：不要在客户端运行时外部编辑 Agent Markdown；必要时加入安全软件白名单。

### P1-1：Skill 生命周期不完整

**现状**

- Agent 只记录 `scope + projectId + dir`，没有 Skill 版本 / hash / 依赖。
- Skill 内容变化后，Agent 行为会静默变化。
- 项目级 Skill 可以覆盖全局同名 Skill，但缺少“当前 Agent 实际加载了哪个版本”的可视化。
- Profile sidecar 不参与项目同步；从项目导入的 Agent 不会自动带 Profile。

**建议**

- Skill 关联记录版本 / hash；
- 增加 Skill 依赖图和变更影响；
- Profile 支持导入 / 导出，跟 Agent 一起迁移。

### P1-2：Agent 生命周期仍不完整

**现状**

- 有备份 / 回滚，但没有草稿、发布、下线、owner 审计、changelog。
- `version` 是自由文本，和备份、路由、评测结果没有关联。
- 无法回答“这个 Agent 什么时候上线、谁改的、为什么改”。

**建议**

- 增加草稿 / 发布状态；
- 保存时生成变更摘要（body / permissions / profile / triggers）；
- 版本号关联备份、路由和评测结果。

### P1-3：可观测性不足（最近路由已落地）

**当前状态**

- 路由决策写入 `logs/agent-routes.jsonl`，Agents 页可查看最近 50 条；
- 仍没有命中率 / 误判率指标；
- 仍没有 Agent 版本 → OpenCode 会话结果的关联。

**后续建议**

- 基于最近路由记录计算命中率 / 误判率；
- 增加 Agent 指标页；
- 支持导入/关联 OpenCode 会话证据。

### P1-4：并发与异步任务

**现状**

- Agent / Skill 保存是 last-write-wins，没有 expected hash / ETag；
- 双窗口或外部编辑器同时改会互相覆盖；
- AI 生成任务在内存里，15 分钟清理、无取消、重启即丢。

**建议**

- 保存时带 expected hash，冲突返回 409；
- 生成任务落库、支持取消和重试；
- 重要操作写审计日志。

### P1-5：发布工程不可重复（本地已修复）

**当前状态**

- `build-client.ps1` 已检查 `pnpm` / PyInstaller 退出码；
- `build_client.py` 先构建到临时目录，优先原子替换，目录占用时 robocopy 覆盖并校验 SHA256；
- `rebuild.ps1` 支持关闭客户端 → 构建 → 启动 → `/api/health` 检查；
- 新增 `check.ps1`：后端测试 + 路由 fixture + 前端构建；
- 已实际跑通一次 `rebuild.ps1`（`copied-in-place` + SHA 校验通过）。

**仍缺**

- 没有 CI 构建；
- 没有产物签名；
- 没有自动冒烟（目前只有本地健康检查）。

**后续建议**

- 本地 `scripts\check.ps1` 已落地（pytest + 路由 fixture + 前端构建）；
- 有条件时再上 CI。
- CI 跑后端测试 + 前端构建 + 打包冒烟。

### P1-6：项目画像仍然缺失

**现状**

- 项目只有 `name + path`；
- 没有技术栈、目录约定、可用命令、设计 token、DoD；
- Agent 仍然需要自己探索仓库，范围控制没有数据基础。

**建议**

- 增加 `project_profile`：技术栈、目录、命令、边界、DoD；
- Agent Profile 的 allowPaths 与项目画像关联；
- 把项目命令接入 checks / 验证。

### P1-7：数据与可移植性（导出已落地）

**当前状态**

- Overview 已支持一键导出 zip：配置、SQLite、项目副本、全局 OpenCode 配置；
- 不包含 token、浏览器 profile、截图、日志和测试产物；
- 仍没有自动备份 / 导入；
- Windows + Edge + DPAPI + 固定路径，换 Mac 基本不可用。

**后续建议**

- 增加定时自动备份和导入恢复；
- 路径完全配置化；
- 至少保证 macOS 上配置管理、Agent 编辑、知识库可用。

### P2：体验与工程化

- 前端单 chunk 约 1.30 MB（gzip 403 KB），没有代码分割；
- 没有前端单元测试 / 组件测试；插件测试只有路由 JSON，不是插件行为；
- 没有 Agent / Skill 变更影响图；
- 没有统一指标看板（路由准确率 / 定义合法率 / 权限风险 / 回滚成功率）。

---

## 5. 修正后的路线图（不含运行功能）

### Phase A：路由收口（1 周，P0）

> v0.3.4 已完成：单一决策层、最近路由记录。剩余：图片分类、路由优先级、冲突一键跳转修改。

| 工作项 | 交付物 | 验收 |
|---|---|---|
| 单一决策层 | 合并 `agent-router` / `opencode-api-doctor` 的切换逻辑 | 同一 prompt 只有一个最终 Agent |
| 图片分类 | 接口报错截图 / UI 设计图 / UI bug 截图 | UI 图不再误触 api-doctor |
| 路由优先级 | Profile 显式 priority 或冲突策略 | 冲突可解释、可配置 |
| 路由记录 | 最近 N 条命中记录 | UI 可查询“为什么选它” |

### Phase B：评测与治理（2–3 周，P0/P1）

| 工作项 | 交付物 | 验收 |
|---|---|---|
| 行为评测 | 外部 OpenCode 执行 + 结果回填 | 有路由准确率 / 一次通过率 |
| Profile 生命周期 | 草稿 / 发布 / 下线 / owner | 可审计 |
| 权限硬边界 | 高风险保存阻断 + 运行时范围 | 越界可拦截 |
| Skill lock | 版本 / hash / 依赖图 | 改 Skill 能看到受影响 Agent |
| 版本 diff | body / permissions / profile 变更摘要 | 可对比、可回滚、可审批 |

### Phase C：验证与项目记忆（持续，P1）

- 验收项 ↔ 测试用例 / 检查映射；
- OpenCode 会话证据导入 / 关联；
- 项目画像 + 目录 / 命令 / DoD；
- Agent 决策、组件用法、样式约定入 KB。

### Phase D：工程化收尾（持续，P1/P2）

> v0.3.4 已完成：build 脚本退出码、临时目录构建、robocopy 回退、SHA 校验、`rebuild.ps1`、`check.ps1`、一键数据导出。

- CI：后端测试 + 前端构建 + 打包冒烟；
- Agent 文件读取一致性 guard：corrupted 标记、禁止覆盖、备份恢复；
- 保存并发保护、生成任务持久化 / 取消；
- 自动备份 / 导入；
- 前端代码分割、测试；
- 跨平台支持。

---

## 6. 建议的指标

| 指标 | 现状 | 目标 |
|---|---|---|
| 路由准确率 | 20 个 fixture 通过 | > 95% |
| 路由误判率（UI → api-doctor 等） | 已有修复，但仍需样本 | < 5% |
| Agent 定义合法率 | Profile 校验已接入 | 100% |
| 高风险权限规则数 | 有警告，无统计 | 0 |
| 保存 → reload 成功耗时 | 秒级 | < 5s |
| 回滚成功率 | 有机制 | 100% |
| Agent 版本 → 结果可追溯率 | 无 | > 80% |
| 后端测试 | 114 passed | 保持并通过 CI |
| 发布工程 | `rebuild.ps1` 可重复构建 / 启动 | 可重复、失败可发现 |
| Agent 文件读取异常 | 本次 1 例，已修复 | 自动检测，0 次静默覆盖 |
| 文档与模板一致性 | 已同步 | 发布前 100% 对齐 |

---

## 7. 明确建议“现在不要做”

- **不要加“运行开发任务”的入口**；执行继续交给 OpenCode。
- 不要做 worktree / 分支 / 队列 / 多 Agent 编排。
- 不要做多 Agent 自主长跑 / swarm。
- 不要做内置 IDE / 完整代码编辑器。
- 不要做云端同步 / 团队协作 / 多租户。
- 不要做通用工作流编排器。
- 不要为了“平台感”继续扩 Profile 字段；先把行为评测和权限硬边界做实。

---

## 8. 需要拍板的 6 个问题

1. **是否合并 `agent-router` 和 `opencode-api-doctor` 的路由决策？** 建议：是；只保留一个 `switchAgent` 决策者。
2. **行为评测是否允许调用外部 OpenCode？** 建议：AgentBoard 内只做静态评测；行为评测用外部 OpenCode，结果回填。
3. **权限是否做硬拦截？** 建议：是；至少对 `shell: allow *`、`edit/write: allow *` 和明显越界路径做阻断或二次确认。
4. **`bw-ui` 是否升级为全局模板？** 建议：是；当前是项目级，换项目需要复制。
5. **是否上 CI？** 本地 `scripts\check.ps1` 已落地；建议先把 CI 接到这条检查链，再考虑产物签名。
6. **是否加 Agent 文件读取一致性 guard？** 建议：是；至少做 corrupted 标记、禁止静默覆盖、从备份一键恢复。

---

## 9. 最终判断

**合格的部分：**

- Agent / Skill / Command 的配置、项目级 overlay、备份、reload 校验、回滚；
- Agent Profile v1、自动路由表、路由预览、最近路由记录、定义校验；
- `agent-router` 单一决策层，`opencode-api-doctor` 不再自己切换 Agent；
- 测试用例、Browser Lab、接口索引、影响面、checks、知识库形成的证据链；
- 本地优先、数据不出机；Overview 一键导出本地备份；
- `rebuild.ps1` 一键重编译 / 重启 + SHA 校验；
- 本次乱码事件有备份和重存修复路径；
- `bw-ui` 角色边界清晰，`api-conventions` + `style-guard` 让类型、页面和样式规范可复用。

**不合格的部分：**

- Agent 行为评测、生命周期治理、权限硬边界、效果度量；
- 图片分类仍是文本启发式，附件级路由未做；
- Profile 的 allowPaths / denyPaths 还没有运行时硬约束；
- Skill 版本、变更影响、Agent 效果度量缺失；
- Agent 文件读取一致性没有自动 guard，仍可能静默覆盖；
- 没有 CI、产物签名；数据缺少自动备份 / 导入；
- 跨项目模板、macOS 支持缺失。

**一句话：**

> AgentBoard 现在是一个**可靠的 OpenCode Agent 配置与证据工作台**，也是一个**有 Profile 和路由的 Agent 开发雏形**；但还不是一个**可度量的 Agent 工程平台**。
> 定义、路由和本地发布已经有 v1；下一步把“行为评测”“权限硬边界”“文件读取一致性 guard”做实，再谈平台；**不要用“运行功能”掩盖“不可验证”**。