import { useEffect, useMemo, useState } from 'react';
import {
  App as AntApp,
  Button,
  Empty,
  Input,
  Segmented,
  Select,
  Space,
  Table,
  Tag,
  Tooltip,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import {
  DeleteOutlined,
  EditOutlined,
  PlusOutlined,
  ReloadOutlined,
  SearchOutlined,
} from '@ant-design/icons';
import { api } from '../api';
import type { AgentSummary, SaveResult, Scope } from '../types';
import type { SessionBootstrap } from '../api';
import PageHeader from '../components/PageHeader';
import AgentDrawer from '../components/AgentDrawer';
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
  const [models, setModels] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [scope, setScope] = useState<'all' | Scope>('all');
  const [projectFilter, setProjectFilter] = useState<string>('all');
  const [query, setQuery] = useState('');
  const [drawer, setDrawer] = useState<DrawerState>({ open: false });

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
    api<{ models: string[] }>('/models')
      .then((data) => setModels(data.models))
      .catch(() => setModels([]));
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
        <div className="flex items-start gap-2.5">
          <span
            className="mt-1.5 h-2 w-2 shrink-0 rounded-full"
            style={{ background: record.color || '#9aa8a1' }}
          />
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
              className={`h-1.5 w-1.5 shrink-0 rounded-full ${record.owned ? 'bg-accent' : 'bg-[#c3bba8]'}`}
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
      width: 92,
      align: 'right',
      render: (_value, record) => (
        <Space size={0}>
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

  return (
    <div>
      <PageHeader
        eyebrow="Agent studio"
        title="Agents"
        description="直接编辑 OpenCode 的 Markdown Agent。保存时自动备份、写入、reload 并校验可见性。"
        actions={
          <>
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
        models={models}
        projects={projects}
        activeProjectId={activeProjectId}
        onClose={() => setDrawer({ open: false })}
        onSaved={onSaved}
      />
    </div>
  );
}