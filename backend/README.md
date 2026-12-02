# AgentBoard backend

FastAPI + Pydantic v2 + SQLite（FTS5）本地后端，为桌面工作台、MCP 服务和 OpenCode 插件提供 API 与执行能力。

## 负责范围

- **OpenCode 适配**：发现配置目录，读写全局 / 项目级 Agent、Skill、Command、MCP 配置，调用 `opencode reload`，并用 `opencode debug agents` 校验。
- **安全写入**：写入前快照到数据目录 `backups/`，失败自动回滚；项目切换通过 overlay 备份 / 恢复全局同名文件。
- **Browser Lab**：固定使用 Microsoft Edge（独立 profile + CDP），通过 Playwright / CDP 采集 console、失败请求和截图，支持同源页面巡检。
- **测试执行**：解析步骤 DSL，打开 Edge、自动登录、执行断言，把步骤 / 事件 / 截图写入 SQLite。
- **本地知识库**：执行卡、错误签名、排查记录、FTS5 检索、接口 → 页面索引。
- **截图诊断**：RapidOCR + 接口反查 + 相似失败检索，供 `api-doctor` 插件使用。
- **MCP / CLI**：`ab-kb`、`ab-test`、`ab-impact`、`ab-checks`、`ab-browser`，以及 `api-diagnose`、`save-note`、`api-index-scan` 子命令。

## 开发

```powershell
uv sync --all-extras
uv run pytest -q
uv run python -m agentboard serve --port 8787
```

前端与完整启动方式见仓库根目录 [README.md](../README.md)。

## 目录

```text
agentboard/
├─ app.py              # FastAPI 工厂、token、静态托管
├─ main.py             # serve / gui / api-diagnose / save-note / api-index-scan
├─ cli_dispatch.py     # 冻结客户端的 MCP 子命令分发
├─ config.py           # 数据目录、token、项目注册
├─ schemas.py          # 请求模型与校验
├─ mcp_*.py            # ab-* MCP stdio 入口
├─ api/                # HTTP 路由
└─ services/           # OpenCode、浏览器、测试、知识库、索引等核心服务
tests/                 # pytest（105 个）
```

## 数据目录

默认 `%LOCALAPPDATA%\AgentBoard`，可用 `AGENTBOARD_HOME` 覆盖；`scripts/*.ps1` 默认使用 `D:\AgentBoardData`。

```text
<AGENTBOARD_HOME>/
├─ config.json
├─ token
├─ agentboard.db      # 测试用例、执行记录、知识库
├─ backups/           # 写入前快照
├─ tests/<runId>/     # 测试截图
├─ browser-profile/   # Edge 独立 profile
└─ logs/
```

## 关键约束

- 不硬编码 OpenCode 路径，优先 `opencode debug paths`；
- 只改 AgentBoard 自己拥有的条目，手写文件覆盖前必须备份并给出提醒；
- 浏览器只允许 `http` / `https`，使用独立 profile，不碰用户日常浏览器登录态；
- 生成的 Agent 必须能被 `opencode debug agents` 看到，否则自动回滚；
- 写入流程：备份 → 临时文件 → `os.replace` → `opencode reload` → 校验 → 失败回滚。