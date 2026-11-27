# AgentBoard backend

FastAPI + Pydantic v2，负责三件事：

1. **OpenCode 适配**：发现配置目录，读写 `agents/*.md`，调用 `opencode reload` 并用 `opencode debug agents` 校验。
2. **安全写入**：每次写入前快照到 `%LOCALAPPDATA%\AgentBoard\backups`，失败自动回滚。
3. **Browser Lab**：启动独立 profile 的外部 Edge / Chrome，通过 CDP + Playwright 采集 console、失败请求和截图。

## 开发

```powershell
uv sync --all-extras
uv run pytest -q
uv run python -m agentboard serve --port 8787
```

数据目录默认是 `%LOCALAPPDATA%\AgentBoard`，可用 `AGENTBOARD_HOME` 覆盖。

## 关键约束

- 不硬编码 OpenCode 路径，优先 `opencode debug paths`；
- 只改 AgentBoard 自己拥有的条目，手写文件覆盖前必须备份并给出提醒；
- 浏览器只允许 `http` / `https`，使用独立 profile，不碰用户日常浏览器登录态；
- 生成的 Agent 必须能被 `opencode debug agents` 看到，否则自动回滚。