# AgentBoard 产品评估与路线图

> **评估对象**：本地优先的 OpenCode Agent 工程化工作台
> **评估日期**：2026-12-04　｜　**对照版本**：v0.3.4（当前仓库）

**本次更新（2026-12-04）**

- 侧边栏「同步」入口暂时隐藏，页面保留在 `#/sync`；
- Skill 读取异常新增检测与修复：`corrupted` / `validFrontmatter` 标记、单条「尝试修复」、列表「修复全部」、从备份 / 项目源恢复；
- 同步导入后自动校验 Skill 文件流，异常时用项目源重写；
- 本地开发回环优化：`dev.ps1` 后端 `--reload`、`client.ps1` 检测前端源码变更、数据目录可在设置页切换、顶栏运行日志抽屉、Agent 模型下拉；
- 后端测试增至 **121 个**；
- DLP / 安全软件导致打包客户端读到加密文件流的问题，已在产品内增加提示和修复路径。

---

## 0. 一句话结论

**作为「OpenCode Agent 配置 / 部署 / 验证台」，AgentBoard 已经合格；作为「专业 Agent 开发平台」，还不合格。**

- 把 Agent / Skill / Command 的写入、项目级覆盖、备份、reload 校验、回滚做得比手改 Markdown 可靠，这是最扎实的部分；
- Agent Profile、自动路由表、路由预览、最近路由、定义校验、本地数据导出，让“Agent 定义”和“路由”第一次有了结构化数据；
- 仍缺四块：**行为评测、生命周期治理、权限硬边界、效果观测**。Profile 目前是“可路由的元数据”，还不是“可度量的 Agent 契约”；
- 不加“运行开发任务”的入口是正确的边界。下一步应让 Agent 改动**可评测、可审计、可回滚**，而不是再补一个执行器。

---

## 1. 边界：做什么、不做什么

AgentBoard 不是 IDE，也不是另一个 OpenCode。它在 Agent 开发链路里的位置：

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
| 启动 dev server / 运行开发任务 | 执行属于 OpenCode；再做一个 runner 会分裂上下文 |
| worktree / 分支 / 多 Agent 编排 | 当前是单用户、配置与验证场景，收益低于复杂度 |
| 多 Agent 自主长跑 / swarm | 没有可靠评测和范围控制之前，长跑只会放大不可控 |
| 内置完整 IDE / 代码编辑器 | 编辑代码应在 IDE / OpenCode 里完成 |
| 云端同步 / 团队协作 / 多租户 | 本地优先是优势，不是短板 |
| 通用工作流编排器 | 只服务前端 Agent 的配置、路由、验证这一条线 |

> “不运行”指不运行开发任务、不启动 dev server、不做 Agent 任务执行器；Browser Lab / 测试用例的浏览器执行仍属于验证能力。

---

## 2. 当前能力（v0.3.4）

### 2.1 页面

当前 11 个页面，侧边栏显示 9 个（「同步」「Prompts」入口暂时隐藏，可分别通过 `#/sync`、`#/prompts` 访问）：

| 页面 | 作用 |
|---|---|
| 概览 | OpenCode / 项目 / Agent / Skill / 备份 / Doctor 摘要，导出数据 |
| 项目 | 多项目增删改、当前项目、切换后 reload |
| 同步 | 扫描项目内 Agent / Skill / Command，备份后导入 AgentBoard |
| Agents | 全局 / 项目级、Profile、权限、模型、Skill 关联、路由预览、保存、删除 |
| Skills | 新建、AI 生成、远程导入、编辑、删除、中文描述、异常检测与修复 |
| Prompts | 提示词片段、OpenCode 命令、变量、版本历史 |
| 调试台 | Edge CDP、自动登录、同源巡检、接口报错截图 |
| 测试用例 | 步骤 DSL、AI 细化、立即执行、批量执行、执行记录 |
| 知识库 | 执行经验、错误签名、备注、FTS5 检索、接口索引 |
| 历史 | 配置写入快照与一键回滚 |
| 环境体检 | OpenCode、配置目录、项目目录、Node / pnpm、Playwright、MCP |

### 2.2 Agent / Skill / 插件

| 对象 | 作用域 | 角色 | 关联 Skill | 状态 |
|---|---|---|---|---|
| `api-doctor` | 全局 / 项目级 | API 报错排障 | 无 | 可用 |
| `bw-api` | 项目级（bw-web） | 按 swagger 生成 api 文件 | `api-conventions` | 可用 |
| `bw-ui` | 项目级（bw-web） | 按 UI 图 + 需求文档还原页面 | `api-conventions` + `style-guard` | 可用 |
| `agent-router` | 全局插件 | 唯一路由决策者 | - | 可用 |
| `opencode-api-doctor` | 全局插件 | 截图 / curl → OCR → 反查 → 注入 prompt；不 switchAgent | - | 可用 |

项目级 Skills 还包括：`branch-create`、`branch-sync`、`commit-push`、`conflict-resolve`、`frontend-members`、`i18n-translate`、`release-merge`、`text-review`、`yunxiao-frontend-bugs`。

MCP：`ab-kb`、`ab-test`、`ab-impact`、`ab-checks`、`ab-browser`。

### 2.3 Agent Profile 与路由

Profile 存在 Agent 同目录的 `<id>.agentboard.json`，不写入 OpenCode frontmatter：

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

- `triggers` 是正则字符串，保存 / 删除 Agent、切换项目、同步项目时重建 `agent-routes.json`；
- `subagent` 不参与自动路由；UI 能力默认带 `blockedBy`，UI + 接口报错优先 `api-doctor`；
- Agents 页支持路由预览和最近 50 条路由记录，只读、不执行任务。

### 2.4 校验与数据完整性

保存 Agent 时，除 `opencode debug agents` 语法校验外，还会检查：

- 路由冲突（基于内置样例集，不是形式化的正则交集证明）；
- 权限冲突（同一 `action + resource` 同时 allow / deny）、高风险权限；
- prompt 过长（> 20,000 字符）、疑似敏感信息；
- Skill 运行时缺失。

读取侧新增：

- Agent / Skill 返回 `corrupted` / `validFrontmatter` 标记；
- Skills 页对异常项显示警告，支持单条「尝试修复」和「修复全部」；
- 修复候选顺序：当前文件 → 项目源 → 项目 `.opencode/skills` → 全局 Skill → 历史备份；
- 同步导入后自动校验 Skill 文件流，异常时用项目源重写。

### 2.5 验证基线（2026-12-04）

| 项目 | 结果 |
|---|---|
| 后端测试 | **121 个用例**（其中 1 个 Windows 文件锁用例首次失败、重跑通过） |
| 前端构建 | `tsc -b && vite build` 通过 |
| 前端产物 | JS 约 1.30 MB（gzip 约 405 KB），单 chunk 偏大 |
| 路由 fixture | 20 / 20 通过 |
| 打包客户端 | `AgentBoard.exe` 约 16 MB，`rebuild.ps1` 可重复构建 / 启动 |
| 数据导出 | `/api/export`，包含 DB / 项目副本 / 全局配置 |

---

## 3. 评估

| 维度 | 合格线 | 当前状态 | 判断 |
|---|---|---|---|
| Agent 定义即代码 | 可版本化、可 review、可回滚 | Markdown + sidecar Profile + 备份/回滚 | 强 |
| 配置完整性 | 写入、校验、失败回滚 | 临时文件 + reload + debug agents + 回滚 | 强 |
| 项目隔离 | 全局 / 项目级不串味 | overlay + 项目副本 + 冲突备份 | 较强 |
| 数据完整性 | 读取异常可发现、可恢复 | 已加 corrupted 检测 + 修复；Agent 尚无修复入口 | 中 |
| Skill 组合 | 可复用、可解析、可追踪 | 关联 + Skills 区块 + 权限合并 | 中 |
| 能力元数据 | 角色、触发、可改路径、工具边界 | Profile v1 | 中 |
| 路由 | 可解释、可测试、可覆盖 | 单一决策 + JSON 规则 + 预览 + 最近记录 + 20 fixture | 中偏强 |
| 权限 / 范围 | 策略可校验、越界可拦截 | allow / ask / deny + 路径提示 + 风险警告；无硬拦截 | 中偏弱 |
| 评测 | 有 golden task、回归、指标 | 只有路由 fixture 和定义 lint | 弱 |
| 可观测性 | 能追溯版本 → 会话结果 | 路由预览 + 最近 50 条；无指标看板 | 中偏弱 |
| 变更管理 | diff、changelog、审批 | 只有快照 / 回滚 | 弱 |
| 可移植性 | 换机器 / 换系统可用 | Windows + Edge + DPAPI + 固定数据目录 | 弱 |
| 发布工程 | 可重复构建、失败可发现 | `rebuild.ps1` + SHA 校验；无 CI | 中 |
| 本地备份 | 数据可导出、可恢复 | 一键导出 zip；无定时备份 | 中 |
| 文档 | 与当前能力一致 | README / USAGE / PRODUCT 已同步 | 中 |

**结论**

- 作为“OpenCode Agent 配置 / 部署 / 验证台”：**8.5/10，合格**；
- 作为“专业 Agent 开发平台”：**5.5/10，还不合格**；
- 最大风险从“路由不可测”变成“有定义、没效果度量”；
- 数据完整性已从“人工重存”升级为“可检测、可修复”，下一步应覆盖 Agent 并提供一键恢复。

---

## 4. 主要问题

### P0-1：缺少 Agent 行为评测

- 121 个后端测试覆盖 API / 存储 / 索引 / OCR / Profile 校验，不覆盖 Agent 行为质量；
- 20 个路由 fixture 只验证“输入 → Agent”，不验证“Agent 做得好不好”；
- 修改 body、Skill、模型后，没有一次通过率、人工干预次数、返工率等指标。

建议：静态评测（需求文本 + 期望 Agent / Skill / 约束）；行为评测在外部 OpenCode 执行后回填证据；指标包括路由准确率、误判率、一次通过率、返工率。

### P0-2：Profile 没有硬边界

- `allowPaths / denyPaths` 只是提示，没有阻止越界修改；
- `shell: allow *`、`edit/write: allow *` 只有警告，没有拒绝保存或运行时拦截；
- Skill 权限为 `ask / deny` 时只提示，不改变运行时。

建议：保存时对高风险规则阻断或二次确认；运行时由 OpenCode 权限规则 + 路径范围共同约束；Agents 页显示权限风险等级。

### P0-3：路由冲突没有正式优先级

- 冲突检测基于样例集，不是完整的正则交集证明；
- 多 Agent 同时命中时按 capability rank + ID 排序，没有用户可配置的优先级；
- 路由预览能看到冲突，但不能在 UI 里解决冲突。

建议：Profile 增加显式 `routePriority` 或冲突策略；预览里直接跳到对应 Agent 修改 triggers / capabilities。

### P1-1：Skill / Agent 生命周期不完整

- Agent 只记录 `scope + projectId + dir`，没有 Skill 版本 / hash / 依赖；
- Skill 内容变化后 Agent 行为会静默变化；
- 项目级 Skill 覆盖全局同名 Skill 时，看不到“当前 Agent 实际加载了哪个版本”；
- Profile 不参与项目同步，导入的 Agent 不会自动带 Profile；
- 有备份 / 回滚，但没有草稿、发布、下线、owner 审计、changelog。

建议：Skill 关联记录版本 / hash，增加依赖图与变更影响；Profile 支持导入 / 导出；Agent 增加草稿 / 发布状态和变更摘要。

### P1-2：可观测性不足

- 有最近 50 条路由记录，但没有命中率 / 误判率指标；
- 没有 Agent 版本 → OpenCode 会话结果的关联。

建议：基于路由记录计算指标，增加 Agent 指标页，支持导入 / 关联会话证据。

### P1-3：并发与可移植性

- Agent / Skill 保存是 last-write-wins，没有 expected hash / ETag；
- 双窗口或外部编辑器同时改会互相覆盖；
- AI 生成任务在内存里，15 分钟清理、无取消、重启即丢；
- Windows + Edge + DPAPI + 固定路径，换 Mac 基本不可用。

建议：保存带 expected hash，冲突返回 409；生成任务落库并支持取消；路径配置化，至少保证 macOS 上配置管理、Agent 编辑、知识库可用。

### P1-4：DLP / 安全软件兼容

部分环境会对未签名 exe 返回加密文件流，导致：

- 同步预览把明文 Skill 全部判为「修改」；
- Skills / Agents 页面显示乱码；
- 接口索引只看到 0 个页面。

当前处理：客户端保留旧索引、Skills 支持检测与修复、文档提示加白；根治仍需把 `AgentBoard.exe` 加入白名单，或用源码 venv 运行后端。

---

## 5. 路线图

### Phase A：评测与治理（P0）

| 工作项 | 交付物 | 验收 |
|---|---|---|
| 行为评测 | 外部 OpenCode 执行 + 结果回填 | 有路由准确率 / 一次通过率 |
| 权限硬边界 | 高风险保存阻断 + 运行时范围 | 越界可拦截 |
| 路由优先级 | Profile 显式 priority / 冲突策略 | 冲突可解释、可配置 |
| 图片分类 | 接口报错截图 / UI 设计图 / UI bug 截图 | UI 图不再误触 api-doctor |

### Phase B：生命周期与可观测性（P1）

| 工作项 | 交付物 | 验收 |
|---|---|---|
| Skill lock | 版本 / hash / 依赖图 | 改 Skill 能看到受影响 Agent |
| 版本 diff | body / permissions / profile 变更摘要 | 可对比、可回滚、可审批 |
| Agent 生命周期 | 草稿 / 发布 / 下线 / owner | 可审计 |
| 指标 | 路由准确率 / 误判率 / 定义合法率 | 有看板 |

### Phase C：验证与项目记忆（持续）

- 验收项 ↔ 测试用例 / 检查映射；
- OpenCode 会话证据导入 / 关联；
- 项目画像：技术栈、目录、命令、边界、DoD；
- Agent 决策、组件用法、样式约定入 KB。

### Phase D：工程化收尾（持续）

- CI：后端测试 + 前端构建 + 打包冒烟；
- Agent 文件读取一致性：Agent 级修复、一键从备份恢复；
- 保存并发保护、生成任务持久化 / 取消；
- 自动备份 / 导入；
- 前端代码分割、测试；
- 跨平台支持。

---

## 6. 建议指标

| 指标 | 现状 | 目标 |
|---|---|---|
| 路由准确率 | 20 个 fixture 通过 | > 95% |
| 路由误判率 | 有修复，样本仍不足 | < 5% |
| Agent 定义合法率 | Profile 校验已接入 | 100% |
| 高风险权限规则数 | 有警告，无统计 | 0 |
| 保存 → reload 成功耗时 | 秒级 | < 5s |
| 回滚成功率 | 有机制 | 100% |
| Agent 版本 → 结果可追溯率 | 无 | > 80% |
| 后端测试 | 121 个 | 保持并通过 CI |
| Agent / Skill 读取异常 | 已有检测与修复 | 0 次静默覆盖 |
| 文档与模板一致性 | 已同步 | 发布前 100% 对齐 |

---

## 7. 现在不要做

- 不要加“运行开发任务”的入口，执行继续交给 OpenCode；
- 不要做 worktree / 分支 / 队列 / 多 Agent 编排；
- 不要做多 Agent 自主长跑 / swarm；
- 不要做内置 IDE / 完整代码编辑器；
- 不要做云端同步 / 团队协作 / 多租户；
- 不要做通用工作流编排器；
- 不要为了“平台感”继续扩 Profile 字段，先把行为评测和权限硬边界做实。

---

## 8. 需要拍板的问题

1. **行为评测是否允许调用外部 OpenCode？** 建议：AgentBoard 内只做静态评测，行为评测用外部 OpenCode，结果回填。
2. **权限是否做硬拦截？** 建议：是，至少对 `shell: allow *`、`edit/write: allow *` 和明显越界路径阻断或二次确认。
3. **`bw-ui` 是否升级为全局模板？** 建议：是，当前是项目级，换项目需要复制。
4. **是否上 CI？** 建议：先把 `scripts\check.ps1` 接进 CI，再考虑产物签名。
5. **Agent 读取异常是否补一键恢复？** 建议：是，Skills 已有修复，Agent 至少做 corrupted 标记 + 从备份恢复。

---

## 9. 最终判断

**合格的部分**

- Agent / Skill / Command 的配置、项目级 overlay、备份、reload 校验、回滚；
- Agent Profile、自动路由表、路由预览、最近路由、定义校验；
- `agent-router` 单一决策层，`opencode-api-doctor` 不再自己切换 Agent；
- 测试用例、Browser Lab、接口索引、影响面、checks、知识库形成的证据链；
- 本地优先、数据不出机，一键导出本地备份；
- `rebuild.ps1` 一键重编译 / 重启 + SHA 校验；
- Skills 读取异常可检测、可修复、可回溯。

**不合格的部分**

- Agent 行为评测、生命周期治理、权限硬边界、效果度量；
- 图片分类仍是文本启发式，附件级路由未做；
- Profile 的 allowPaths / denyPaths 没有运行时硬约束；
- Skill 版本、变更影响、Agent 效果度量缺失；
- Agent 读取异常仍缺少一键恢复；
- 没有 CI、产物签名；数据缺少自动备份 / 导入；
- 跨项目模板、macOS 支持缺失。

**一句话**

> AgentBoard 现在是一个**可靠的 OpenCode Agent 配置与证据工作台**，也是一个**有 Profile 和路由的 Agent 开发雏形**；但还不是一个**可度量的 Agent 工程平台**。定义、路由和本地发布已有 v1，下一步把“行为评测”“权限硬边界”“生命周期治理”做实，再谈平台。