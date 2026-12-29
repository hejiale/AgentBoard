import { useEffect, useMemo, useState } from 'react';
import {
  Alert,
  App as AntApp,
  Button,
  Empty,
  Input,
  Modal,
  Segmented,
  Select,
  Space,
  Table,
  Tag,
  Tooltip,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import {
  ApartmentOutlined,
  CloudUploadOutlined,
  DeleteOutlined,
  EditOutlined,
  ExperimentOutlined,
  ExportOutlined,
  HistoryOutlined,
  PlusOutlined,
  ReloadOutlined,
  SafetyCertificateOutlined,
  SearchOutlined,
} from '@ant-design/icons';
import { api, postJson } from '../api';
import type {
  AgentRouteEvaluation,
  AgentRoutePreview,
  AgentRouteRecord,
  AgentSummary,
  CloudBackupResult,
  GuardrailCatalog,
  SaveResult,
  Scope,
} from '../types';
import type { SessionBootstrap } from '../api';
import PageHeader from '../components/PageHeader';
import AgentDrawer from '../components/AgentDrawer';
import GlobalExportModal from '../components/GlobalExportModal';
import { agentPath, formatTime, scopeLabel, shortPath } from '../utils';

interface Props {
  session: SessionBootstrap;
  createSignal: number;
}

type DrawerState =
  | { open: false }
  | {
      open: true;
      mode: 'create' | 'edit';
      id?: string;
      scope: Scope;
      projectId?: string | null;
    };

export default function Agents({ session, createSignal }: Props) {
  const { message, modal } = AntApp.useApp();
  const [agents, setAgents] = useState<AgentSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [scope, setScope] = useState<'all' | Scope>('all');
  const [projectFilter, setProjectFilter] = useState<string>('all');
  const [query, setQuery] = useState('');
  const [drawer, setDrawer] = useState<DrawerState>({ open: false });
  const [exportingAgent, setExportingAgent] = useState<AgentSummary | null>(null);
  const [routeOpen, setRouteOpen] = useState(false);
  const [routeText, setRouteText] = useState('');
  const [routeLoading, setRouteLoading] = useState(false);
  const [routeResult, setRouteResult] = useState<AgentRoutePreview | null>(null);
  const [recentOpen, setRecentOpen] = useState(false);
  const [recentLoading, setRecentLoading] = useState(false);
  const [recentRoutes, setRecentRoutes] = useState<AgentRouteRecord[]>([]);
  const [recentWarning, setRecentWarning] = useState('');
  const [evalOpen, setEvalOpen] = useState(false);
  const [evalLoading, setEvalLoading] = useState(false);
  const [evalResult, setEvalResult] = useState<AgentRouteEvaluation | null>(null);
  const [guardOpen, setGuardOpen] = useState(false);
  const [guardLoading, setGuardLoading] = useState(false);
  const [guardrails, setGuardrails] = useState<GuardrailCatalog | null>(null);
  const [cloudBackupLoading, setCloudBackupLoading] = useState(false);

  const projects = session.projects ?? [];
  const activeProjectId = session.activeProjectId;
  const activeProject = projects.find((project) => project.id === activeProjectId);
  const hasProject = projects.length > 0;

  const load = () => {
    setLoading(true);
    api<{ agents: AgentSummary[] }>('/agents')
      .then((data) => setAgents(data.agents))
      .catch((err: Error) => message.error(err.message))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (createSignal > 0) {
      const projectScope = scope === 'project' && hasProject;
      setDrawer({
        open: true,
        mode: 'create',
        scope: projectScope ? 'project' : 'global',
        projectId: projectScope
          ? projectFilter !== 'all'
            ? projectFilter
            : activeProjectId || null
          : null,
      });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [createSignal]);

  const filtered = useMemo(() => {
    const keyword = query.trim().toLowerCase();
    return agents.filter((agent) => {
      if (scope !== 'all' && agent.scope !== scope) return false;
      if (scope === 'project' && projectFilter !== 'all' && agent.projectId !== projectFilter) {
        return false;
      }
      if (!keyword) return true;
      return (
        agent.id.toLowerCase().includes(keyword) ||
        agent.description.toLowerCase().includes(keyword) ||
        String(agent.projectName ?? '')
          .toLowerCase()
          .includes(keyword) ||
        String(agent.model ?? '')
          .toLowerCase()
          .includes(keyword)
      );
    });
  }, [agents, scope, projectFilter, query]);

  useEffect(() => {
    if (scope === 'project') {
      setProjectFilter(activeProjectId || projects[0]?.id || 'all');
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scope]);

  useEffect(() => {
    if (scope === 'project' && activeProjectId) {
      setProjectFilter(activeProjectId);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeProjectId]);

  const remove = (agent: AgentSummary) => {
    modal.confirm({
      title: `删除 ${agent.id}?`,
      content: (
        <div className="text-[13px] leading-6">
          会先备份到本地，然后删除
          <span className="ab-code mx-1">{shortPath(agent.path, 2)}</span>
          并执行 opencode reload。
        </div>
      ),
      okText: '删除',
      okButtonProps: { danger: true },
      cancelText: '取消',
      onOk: async () => {
        try {
          const params = new URLSearchParams({ scope: agent.scope });
          if (agent.projectId) params.set('projectId', agent.projectId);
          const result = await api<{ backupId: string }>(
            `/agents/${agentPath(agent.id)}?${params.toString()}`,
            { method: 'DELETE' },
          );
          message.success(`已删除，备份点 ${result.backupId}`);
          load();
        } catch (err) {
          message.error((err as Error).message);
        }
      },
    });
  };

  const onSaved = (_result: SaveResult) => {
    setDrawer({ open: false });
    load();
  };

  const columns: ColumnsType<AgentSummary> = [
    {
      title: 'Agent',
      dataIndex: 'id',
      width: 300,
      render: (_value, record) => (
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <span className="ab-code truncate text-[12.5px] font-semibold text-ink">
              {record.id}
            </span>
            <Tag
              variant="filled"
              color={record.mode === 'subagent' ? 'gold' : 'green'}
              className="!m-0 !text-[10px]"
            >
              {record.mode}
            </Tag>
            {record.skillCount > 0 && (
              <Tag variant="filled" color="blue" className="!m-0 !text-[10px]">
                {record.skillCount} skills
              </Tag>
            )}
          </div>
          <div className="mt-0.5 truncate text-[11px] text-muted" title={record.path}>
            {shortPath(record.path, 2)}
          </div>
        </div>
      ),
    },
    {
      title: '描述',
      dataIndex: 'description',
      width: 420,
      render: (value: string) => (
        <span className="whitespace-normal break-words text-[13px] leading-5 text-ink">
          {value || '—'}
        </span>
      ),
    },
    {
      title: '来源',
      dataIndex: 'scope',
      width: 170,
      render: (_value, record) => (
        <div className="flex items-center gap-2">
          <Tag
            variant="filled"
            color={record.scope === 'project' ? 'gold' : 'green'}
            className="!m-0 !text-[10px]"
          >
            {scopeLabel(record.scope)}
          </Tag>
          {record.scope === 'project' && (
            <span className="min-w-0 truncate text-[11px] text-muted" title={record.projectName ?? ''}>
              {record.projectName}
              {record.active ? ' · 当前' : ''}
            </span>
          )}
          <Tooltip title={record.owned ? '由 AgentBoard 写入' : '手写文件'}>
            <span
              className={`h-1.5 w-1.5 shrink-0 rounded-full ${record.owned ? 'bg-accent' : 'bg-[#55645c]'}`}
            />
          </Tooltip>
        </div>
      ),
    },
    {
      title: '更新',
      dataIndex: 'updatedAt',
      width: 120,
      render: (value: string) => (
        <span className="text-[11px] text-muted">{formatTime(value)}</span>
      ),
    },
    {
      title: '',
      key: 'actions',
      width: 124,
      align: 'right',
      fixed: 'right',
      render: (_value, record) => (
        <Space size={0}>
          <Tooltip title="导入 OpenCode / Codex 全局配置">
            <Button
              type="text"
              size="small"
              icon={<ExportOutlined />}
              aria-label="导入全局配置"
              onClick={() => setExportingAgent(record)}
            />
          </Tooltip>
          <Button
            type="text"
            size="small"
            icon={<EditOutlined />}
            onClick={() =>
              setDrawer({
                open: true,
                mode: 'edit',
                id: record.id,
                scope: record.scope,
                projectId: record.projectId,
              })
            }
          />
          <Button
            type="text"
            size="small"
            danger
            icon={<DeleteOutlined />}
            onClick={() => remove(record)}
          />
        </Space>
      ),
    },
  ];

  const recentColumns: ColumnsType<AgentRouteRecord> = [
    {
      title: '时间',
      dataIndex: 'at',
      width: 170,
      render: (value: string) => formatTime(value),
    },
    {
      title: '输入',
      dataIndex: 'text',
      ellipsis: true,
      render: (value: string) => (
        <span className="ab-code" title={value}>
          {value}
        </span>
      ),
    },
    {
      title: '命中',
      dataIndex: 'agent',
      width: 130,
      render: (value: string | null) =>
        value ? <span className="ab-code">{value}</span> : <Tag>未命中</Tag>,
    },
    {
      title: '原因',
      dataIndex: 'reason',
      width: 140,
      render: (value: string) => <Tag>{value}</Tag>,
    },
    {
      title: '图片',
      dataIndex: 'image',
      width: 70,
      render: (value: boolean) => (value ? '是' : '否'),
    },
  ];

  const loadRecentRoutes = async () => {
    setRecentLoading(true);
    try {
      const data = await api<{ routes: AgentRouteRecord[]; warning?: string }>(
        '/agents/routes/recent?limit=50',
      );
      setRecentRoutes(data.routes);
      setRecentWarning(data.warning ?? '');
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setRecentLoading(false);
    }
  };

  const runRouteEvaluation = async () => {
    setEvalLoading(true);
    try {
      const result = await postJson<AgentRouteEvaluation>('/agents/routes/evaluate', {
        projectId: activeProjectId || null,
      });
      setEvalResult(result);
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setEvalLoading(false);
    }
  };

  const loadGuardrails = async () => {
    setGuardLoading(true);
    try {
      const params = new URLSearchParams();
      if (activeProjectId) params.set('projectId', activeProjectId);
      const result = await api<GuardrailCatalog>(
        `/guardrails${params.toString() ? `?${params.toString()}` : ''}`,
      );
      setGuardrails(result);
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setGuardLoading(false);
    }
  };

  const runCloudBackup = async () => {
    setCloudBackupLoading(true);
    try {
      const result = await postJson<CloudBackupResult>('/cloud-backup', {});
      if (result.changed) {
        message.success(
          `云端备份完成：${result.counts.agents} 个 Agent、${result.counts.skills} 个 Skill（${result.commit}）`,
        );
      } else {
        message.success(`云端已是最新（${result.commit}）`);
      }
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setCloudBackupLoading(false);
    }
  };

  const runRoutePreview = async () => {
    const text = routeText.trim();
    if (!text) {
      message.warning('请输入一段需求描述');
      return;
    }
    setRouteLoading(true);
    try {
      const projectId =
        scope === 'project' && projectFilter !== 'all'
          ? projectFilter
          : activeProjectId || null;
      const result = await postJson<AgentRoutePreview>('/agents/route-preview', {
        text,
        projectId,
      });
      setRouteResult(result);
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setRouteLoading(false);
    }
  };

  return (
    <div>
      <PageHeader
        eyebrow="Agent studio"
        title="Agents"
        description="直接编辑 OpenCode 的 Markdown Agent。保存时自动备份、写入、reload 并校验可见性。"
        actions={
          <>
            <Button
              icon={<HistoryOutlined />}
              onClick={() => {
                setRecentOpen(true);
                void loadRecentRoutes();
              }}
            >
              最近路由
            </Button>
            <Button
              icon={<ApartmentOutlined />}
              onClick={() => {
                setRouteResult(null);
                setRouteOpen(true);
              }}
            >
              路由预览
            </Button>
            <Button
              icon={<ExperimentOutlined />}
              onClick={() => {
                setEvalOpen(true);
                void runRouteEvaluation();
              }}
            >
              路由评测
            </Button>
            <Button
              icon={<SafetyCertificateOutlined />}
              onClick={() => {
                setGuardOpen(true);
                void loadGuardrails();
              }}
            >
              护栏目录
            </Button>
            <Tooltip title="将本地 Agents 与 Skills 推送到 GitHub agentBackup 仓库">
              <Button
                icon={<CloudUploadOutlined />}
                loading={cloudBackupLoading}
                onClick={() => void runCloudBackup()}
              >
                云端备份
              </Button>
            </Tooltip>
            <Button icon={<ReloadOutlined />} onClick={load}>
              刷新
            </Button>
            <Button
              type="primary"
              icon={<PlusOutlined />}
              onClick={() => {
                const projectScope = scope === 'project' && hasProject;
                setDrawer({
                  open: true,
                  mode: 'create',
                  scope: projectScope ? 'project' : 'global',
                  projectId: projectScope
                    ? projectFilter !== 'all'
                      ? projectFilter
                      : activeProjectId || null
                    : null,
                });
              }}
            >
              新建 Agent
            </Button>
          </>
        }
      />

      <div className="ab-card rounded-xl">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-4 py-3">
          <div className="flex flex-wrap items-center gap-3">
            <Segmented
              value={scope}
              onChange={(value) => setScope(value as 'all' | Scope)}
              options={[
                { value: 'all', label: '全部' },
                { value: 'global', label: '全局' },
                { value: 'project', label: '项目级', disabled: !hasProject },
              ]}
            />
            {scope === 'project' && (
              <Select
                value={projectFilter}
                onChange={setProjectFilter}
                className="!w-[190px]"
                options={[
                  { value: 'all', label: '全部项目' },
                  ...projects.map((project) => ({
                    value: project.id,
                    label: `${project.name}${project.id === activeProjectId ? ' · 当前' : ''}`,
                  })),
                ]}
              />
            )}
            <Input
              allowClear
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              prefix={<SearchOutlined className="text-muted" />}
              placeholder="搜索 ID / 描述 / 模型"
              className="!w-[260px]"
            />
          </div>
          <div className="text-[11px] text-muted">
            {filtered.length} / {agents.length} ·{' '}
            {activeProject ? `当前项目 ${activeProject.name}` : '全局模式'}
          </div>
        </div>

        <Table<AgentSummary>
          rowKey={(record) => `${record.scope}:${record.projectId ?? 'global'}:${record.id}`}
          dataSource={filtered}
          columns={columns}
          loading={loading}
          scroll={{ x: 1120 }}
          pagination={{ pageSize: 12, hideOnSinglePage: true, showSizeChanger: false }}
          size="middle"
          locale={{
            emptyText: (
              <Empty
                image={Empty.PRESENTED_IMAGE_SIMPLE}
                description={
                  <span className="text-[12px] text-muted">
                    还没有 Agent。用模板新建一个 bw-fe，保存后会立即出现在 OpenCode 中。
                  </span>
                }
              />
            ),
          }}
        />
      </div>

      <AgentDrawer
        open={drawer.open}
        mode={drawer.open ? drawer.mode : 'create'}
        scope={drawer.open ? drawer.scope : 'global'}
        projectId={drawer.open ? drawer.projectId : undefined}
        agentId={drawer.open ? drawer.id : undefined}
        projects={projects}
        activeProjectId={activeProjectId}
        onClose={() => setDrawer({ open: false })}
        onSaved={onSaved}
      />

      <GlobalExportModal
        open={Boolean(exportingAgent)}
        kind="agent"
        itemName={exportingAgent?.id ?? ''}
        scope={exportingAgent?.scope ?? 'global'}
        projectId={exportingAgent?.projectId ?? null}
        projectName={exportingAgent?.projectName ?? null}
        sourcePath={exportingAgent?.path ?? ''}
        targets={session.globalTargets ?? []}
        onClose={() => setExportingAgent(null)}
      />

      <Modal
        open={routeOpen}
        title="路由预览"
        width={760}
        onCancel={() => setRouteOpen(false)}
        footer={
          <Space>
            <Button onClick={() => setRouteOpen(false)}>关闭</Button>
            <Button type="primary" loading={routeLoading} onClick={runRoutePreview}>
              预览
            </Button>
          </Space>
        }
      >
        <Input.TextArea
          rows={4}
          value={routeText}
          onChange={(event) => setRouteText(event.target.value)}
          placeholder="例如：根据这张 UI 图实现订单列表页面，优先用 packages/ui 和 mock 数据"
        />
        <div className="mt-2 text-[11px] text-muted">
          只读预览，不会执行任务，也不会切换 Agent。
        </div>
        {routeResult && (
          <div className="mt-4 space-y-3">
            <Alert
              type={routeResult.matched ? 'success' : 'warning'}
              showIcon
              message={
                routeResult.matched
                  ? `命中 ${routeResult.matched.agent}`
                  : '没有命中任何 Agent'
              }
              description={
                routeResult.matched?.reason ??
                '请检查 Agent 的 triggers，或补充更明确的需求描述。'
              }
            />
            <div className="space-y-2">
              {(routeResult.candidates ?? []).map((item) => {
                const state = !item.available
                  ? '当前项目不可用'
                  : item.blocked
                    ? '被拦截'
                    : item.matched
                      ? '命中'
                      : '未命中';
                const color = !item.available
                  ? 'default'
                  : item.blocked
                    ? 'orange'
                    : item.matched
                      ? 'green'
                      : 'default';
                return (
                  <div
                    key={item.agent}
                    className="rounded-lg border border-line bg-wash px-3 py-2"
                  >
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="ab-code text-[12px]">{item.agent}</span>
                      {(item.capabilities ?? []).map((capability) => (
                        <Tag key={capability} variant="filled">
                          {capability}
                        </Tag>
                      ))}
                      <Tag color={color}>{state}</Tag>
                    </div>
                    <div className="mt-1 text-[11px] text-muted">{item.label}</div>
                    <div className="mt-1 text-[11px] text-muted">{item.reason}</div>
                  </div>
                );
              })}
            </div>
            {(routeResult.conflicts ?? []).length > 0 && (
              <Alert
                type="warning"
                showIcon
                message={`检测到 ${routeResult.conflicts.length} 个路由冲突`}
                description={
                  <ul className="mb-0 pl-4">
                    {routeResult.conflicts.map((conflict) => (
                      <li key={`${conflict.prompt}:${conflict.agents.join(',')}`}>
                        「{conflict.prompt}」同时命中 {conflict.agents.join(' / ')}
                      </li>
                    ))}
                  </ul>
                }
              />
            )}
          </div>
        )}
      </Modal>

      <Modal
        open={evalOpen}
        title="路由评测"
        width={920}
        onCancel={() => setEvalOpen(false)}
        footer={
          <Space>
            <Button loading={evalLoading} onClick={runRouteEvaluation}>
              重新评测
            </Button>
            <Button type="primary" onClick={() => setEvalOpen(false)}>
              关闭
            </Button>
          </Space>
        }
      >
        <div className="mb-3 text-[11px] text-muted">
          用 agent-routes.fixtures.json 中的样例回归当前路由表；准确率低于 95% 时先调整 triggers 或 routePriority。
        </div>
        {evalResult && (
          <>
            <Alert
              type={evalResult.failed === 0 ? 'success' : 'warning'}
              showIcon
              className="mb-3"
              message={`通过 ${evalResult.passed} / ${evalResult.total} · 准确率 ${(evalResult.accuracy * 100).toFixed(1)}%`}
              description={`样例来源：${evalResult.fixturesSource} · 路由顺序：${evalResult.routes.join(' → ') || '无'}`}
            />
            <Table
              rowKey={(record, index) => `${record.text}:${index ?? 0}`}
              size="small"
              pagination={{ pageSize: 10, hideOnSinglePage: true }}
              dataSource={[...evalResult.cases].sort(
                (left, right) => Number(left.passed) - Number(right.passed),
              )}
              columns={[
                {
                  title: '样例',
                  dataIndex: 'text',
                  ellipsis: true,
                },
                {
                  title: '期望',
                  dataIndex: 'expected',
                  width: 130,
                },
                {
                  title: '实际',
                  dataIndex: 'actual',
                  width: 130,
                },
                {
                  title: '结果',
                  dataIndex: 'passed',
                  width: 90,
                  render: (passed: boolean) => (
                    <Tag color={passed ? 'green' : 'red'}>{passed ? '通过' : '失败'}</Tag>
                  ),
                },
              ]}
            />
          </>
        )}
      </Modal>

      <Modal
        open={guardOpen}
        title="护栏目录"
        width={920}
        onCancel={() => setGuardOpen(false)}
        footer={
          <Space>
            <Button loading={guardLoading} onClick={loadGuardrails}>
              刷新
            </Button>
            <Button type="primary" onClick={() => setGuardOpen(false)}>
              关闭
            </Button>
          </Space>
        }
      >
        <div className="mb-3 text-[11px] text-muted">
          可静态判断的硬规则由全局 ESLint agent-guard 在 lint 检查时叠加执行，不修改项目仓库；组件复用、主题与例外通道等判断型规则仍留在 Skill 审查。
        </div>
        {guardrails && (
          <>
            <Alert
              type={guardrails.verified ? 'success' : 'warning'}
              showIcon
              className="mb-3"
              message={
                guardrails.verified
                  ? `全局 agent-guard 已启用（解析到 ${guardrails.count} 条规则）${guardrails.enabledApps.length ? `，覆盖应用：${guardrails.enabledApps.join('、')}` : ''}`
                  : guardrails.sourceExists
                    ? '全局 agent-guard 规则源已存在，但未解析到规则'
                    : '未找到全局 agent-guard 规则源，无法确认护栏是否生效'
              }
              description={`规则源（全局）：${guardrails.source}（${guardrails.sourceExists ? '存在' : '未找到'}${guardrails.sourceHash ? ` · ${guardrails.sourceHash}` : ''}）`}
            />
            <Table
              rowKey={(record) => record.id}
              size="small"
              pagination={false}
              dataSource={guardrails.rules}
              columns={[
                {
                  title: '规则',
                  dataIndex: 'id',
                  width: 100,
                  render: (value: string) => <span className="ab-code">{value}</span>,
                },
                {
                  title: '约束',
                  dataIndex: 'title',
                },
                {
                  title: 'Skill',
                  dataIndex: 'skill',
                  width: 140,
                },
                {
                  title: '状态',
                  dataIndex: 'enforced',
                  width: 90,
                  render: (enforced: boolean) => (
                    <Tag color={enforced ? 'green' : 'default'}>
                      {enforced ? '已生效' : '未启用'}
                    </Tag>
                  ),
                },
              ]}
            />
          </>
        )}
      </Modal>

      <Modal
        open={recentOpen}
        title="最近路由"
        width={920}
        onCancel={() => setRecentOpen(false)}
        footer={
          <Space>
            <Button loading={recentLoading} onClick={loadRecentRoutes}>
              刷新
            </Button>
            <Button type="primary" onClick={() => setRecentOpen(false)}>
              关闭
            </Button>
          </Space>
        }
      >
        <div className="mb-3 text-[11px] text-muted">
          记录最近 50 次实际路由决策；只读，不会执行任务。
        </div>
        {recentWarning && (
          <Alert
            type="warning"
            showIcon
            className="mb-3"
            message="路由日志读取失败"
            description={recentWarning}
          />
        )}
        <Table<AgentRouteRecord>
          rowKey={(record, index) =>
            `${record.at}:${record.sessionID ?? ''}:${index ?? 0}`
          }
          columns={recentColumns}
          dataSource={recentRoutes}
          loading={recentLoading}
          size="small"
          pagination={{ pageSize: 10, hideOnSinglePage: true }}
          locale={{ emptyText: '还没有路由记录' }}
        />
      </Modal>
    </div>
  );
}
