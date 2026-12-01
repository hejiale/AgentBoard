import { useEffect, useMemo, useState } from 'react';
import {
  App as AntApp,
  Button,
  Drawer,
  Empty,
  Form,
  Input,
  Modal,
  Popconfirm,
  Select,
  Space,
  Switch,
  Table,
  Tag,
  Tooltip,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import {
  DeleteOutlined,
  EditOutlined,
  HistoryOutlined,
  PlusOutlined,
  ReloadOutlined,
} from '@ant-design/icons';
import type { SessionBootstrap } from '../api';
import { api, postJson, putJson } from '../api';
import type { PromptEntry, PromptPayload, PromptVersion } from '../types';
import PageHeader from '../components/PageHeader';
import { formatTime } from '../utils';

interface Props {
  session: SessionBootstrap;
}

const VARIABLE_RE = /\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}/g;

function variablesOf(body: string): string[] {
  const values = Array.from(body.matchAll(VARIABLE_RE)).map((match) => match[1]);
  return Array.from(new Set(values));
}

function tokensOf(body: string): number {
  const cjk = (body.match(/[\u4e00-\u9fff]/g) || []).length;
  const words = (body.match(/[A-Za-z0-9_]+/g) || []).length;
  return Math.max(1, cjk + words);
}

const KIND_COLOR: Record<string, string> = {
  snippet: 'blue',
  command: 'green',
};

export default function Prompts({ session }: Props) {
  const { message } = AntApp.useApp();
  const [form] = Form.useForm<PromptPayload>();
  const [prompts, setPrompts] = useState<PromptEntry[]>([]);
  const [loading, setLoading] = useState(false);
  const [scopeFilter, setScopeFilter] = useState('all');
  const [projectFilter, setProjectFilter] = useState(session.activeProjectId || 'all');
  const [kindFilter, setKindFilter] = useState('all');
  const [keyword, setKeyword] = useState('');
  const [editorOpen, setEditorOpen] = useState(false);
  const [editing, setEditing] = useState<PromptEntry | null>(null);
  const [saving, setSaving] = useState(false);
  const [versionsOpen, setVersionsOpen] = useState(false);
  const [versionsEntry, setVersionsEntry] = useState<PromptEntry | null>(null);
  const [versions, setVersions] = useState<PromptVersion[]>([]);

  const formScope = Form.useWatch('scope', form) || 'global';
  const formKind = Form.useWatch('kind', form) || 'snippet';
  const formBody = Form.useWatch('body', form) || '';
  const variables = useMemo(() => variablesOf(formBody), [formBody]);
  const tokenCount = useMemo(() => tokensOf(formBody), [formBody]);

  const projectNames = useMemo(() => {
    const map = new Map<string, string>();
    session.projects.forEach((project) => map.set(project.id, project.name));
    return map;
  }, [session.projects]);

  const load = () => {
    setLoading(true);
    const params = new URLSearchParams();
    if (scopeFilter !== 'all') params.set('scope', scopeFilter);
    if (scopeFilter === 'project' && projectFilter !== 'all') {
      params.set('projectId', projectFilter);
    }
    if (kindFilter !== 'all') params.set('kind', kindFilter);
    if (keyword.trim()) params.set('keyword', keyword.trim());
    api<{ prompts: PromptEntry[] }>(`/prompts?${params.toString()}`)
      .then((data) => setPrompts(data.prompts))
      .catch((err: Error) => message.error(err.message))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scopeFilter, projectFilter, kindFilter]);

  const openCreate = () => {
    setEditing(null);
    form.resetFields();
    form.setFieldsValue({
      scope: 'global',
      projectId: session.activeProjectId || null,
      kind: 'snippet',
      commandId: '',
      title: '',
      description: '',
      body: '',
      tags: '',
      meta: { agent: '', model: '', subagent: false },
    });
    setEditorOpen(true);
  };

  const openEdit = async (record: PromptEntry) => {
    try {
      const data = await api<{ prompt: PromptEntry }>(`/prompts/${record.id}`);
      const prompt = data.prompt;
      setEditing(prompt);
      form.setFieldsValue({
        scope: prompt.scope,
        projectId: prompt.projectId || session.activeProjectId || null,
        kind: prompt.kind,
        commandId: prompt.commandId,
        title: prompt.title,
        description: prompt.description,
        body: prompt.body || '',
        tags: prompt.tags,
        meta: {
          agent: prompt.meta?.agent || '',
          model: prompt.meta?.model || '',
          subagent: Boolean(prompt.meta?.subagent),
        },
      });
      setEditorOpen(true);
    } catch (err) {
      message.error((err as Error).message);
    }
  };

  const save = async () => {
    const values = await form.validateFields();
    const payload: PromptPayload = {
      ...values,
      projectId: values.scope === 'project' ? values.projectId : null,
      commandId: values.kind === 'command' ? values.commandId : null,
      meta: values.kind === 'command' ? values.meta : {},
    };
    setSaving(true);
    try {
      if (editing) {
        await putJson(`/prompts/${editing.id}`, payload);
        message.success('Prompt 已更新');
      } else {
        await postJson('/prompts', payload);
        message.success('Prompt 已创建');
      }
      setEditorOpen(false);
      load();
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setSaving(false);
    }
  };

  const remove = async (record: PromptEntry) => {
    try {
      await api(`/prompts/${record.id}`, { method: 'DELETE' });
      message.success('Prompt 已删除');
      load();
    } catch (err) {
      message.error((err as Error).message);
    }
  };

  const openVersions = async (record: PromptEntry) => {
    setVersionsEntry(record);
    setVersionsOpen(true);
    try {
      const data = await api<{ versions: PromptVersion[] }>(
        `/prompts/${record.id}/versions`,
      );
      setVersions(data.versions);
    } catch (err) {
      setVersions([]);
      message.error((err as Error).message);
    }
  };

  const restore = async (version: PromptVersion) => {
    if (!versionsEntry) return;
    try {
      await postJson(`/prompts/${versionsEntry.id}/versions/${version.id}/restore`, {});
      message.success('已恢复该版本');
      setVersionsOpen(false);
      load();
    } catch (err) {
      message.error((err as Error).message);
    }
  };

  const columns: ColumnsType<PromptEntry> = [
    {
      title: 'Prompt',
      dataIndex: 'title',
      render: (_value, record) => (
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[13px] font-semibold">{record.title}</span>
            <Tag
              variant="filled"
              color={KIND_COLOR[record.kind] ?? 'default'}
              className="!m-0 !text-[10px]"
            >
              {record.kind === 'command' ? '命令' : '片段'}
            </Tag>
          </div>
          <div className="mt-0.5 truncate text-[11px] text-muted" title={record.description}>
            {record.description || '—'}
          </div>
        </div>
      ),
    },
    {
      title: '作用域',
      key: 'scope',
      width: 130,
      render: (_value, record) => (
        <Tag variant="filled" className="!m-0">
          {record.scope === 'global'
            ? '全局'
            : `项目 · ${projectNames.get(record.projectId) ?? record.projectId}`}
        </Tag>
      ),
    },
    {
      title: '命令 ID',
      dataIndex: 'commandId',
      width: 180,
      render: (value: string) =>
        value ? <span className="ab-code text-[11px]">{value}</span> : '—',
    },
    {
      title: '变量',
      dataIndex: 'variables',
      width: 140,
      render: (value: string[]) =>
        value.length ? (
          <div className="flex flex-wrap gap-1">
            {value.slice(0, 4).map((item) => (
              <Tag key={item} className="!m-0 !text-[10px]">
                {item}
              </Tag>
            ))}
          </div>
        ) : (
          '—'
        ),
    },
    {
      title: 'Tokens',
      dataIndex: 'tokens',
      width: 80,
      render: (value: number) => <span className="ab-code text-[11px]">{value}</span>,
    },
    {
      title: '更新时间',
      dataIndex: 'updatedAt',
      width: 120,
      render: (value: string) => (
        <span className="ab-code text-[10px] text-muted">{formatTime(value)}</span>
      ),
    },
    {
      title: '',
      key: 'actions',
      width: 130,
      align: 'right',
      render: (_value, record) => (
        <Space size={2}>
          <Tooltip title="版本">
            <Button
              size="small"
              type="text"
              icon={<HistoryOutlined />}
              onClick={() => openVersions(record)}
            />
          </Tooltip>
          <Tooltip title="编辑">
            <Button
              size="small"
              type="text"
              icon={<EditOutlined />}
              onClick={() => openEdit(record)}
            />
          </Tooltip>
          <Popconfirm
            title="删除这个 Prompt？"
            description={record.kind === 'command' ? '对应 OpenCode 命令也会删除。' : '仅删除片段。'}
            okText="删除"
            cancelText="取消"
            okButtonProps={{ danger: true }}
            onConfirm={() => remove(record)}
          >
            <Button size="small" type="text" danger icon={<DeleteOutlined />} />
          </Popconfirm>
        </Space>
      ),
    },
  ];

  return (
    <div>
      <PageHeader
        eyebrow="Prompts"
        title="提示词与命令"
        description="管理可复用提示词片段和 OpenCode 命令模板；命令保存后会写入 OpenCode 并 reload。"
        actions={
          <>
            <Button icon={<ReloadOutlined />} onClick={load} loading={loading}>
              刷新
            </Button>
            <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
              新增 Prompt
            </Button>
          </>
        }
      />

      <div className="ab-card mb-4 flex flex-wrap items-center gap-3 rounded-xl px-4 py-3">
        <Select
          value={scopeFilter}
          onChange={setScopeFilter}
          className="min-w-[140px]"
          options={[
            { value: 'all', label: '全部作用域' },
            { value: 'global', label: '全局' },
            { value: 'project', label: '项目级' },
          ]}
        />
        {scopeFilter === 'project' && (
          <Select
            value={projectFilter}
            onChange={setProjectFilter}
            className="min-w-[200px]"
            options={[
              { value: 'all', label: '全部项目' },
              ...session.projects.map((project) => ({
                value: project.id,
                label: project.name,
              })),
            ]}
          />
        )}
        <Select
          value={kindFilter}
          onChange={setKindFilter}
          className="min-w-[130px]"
          options={[
            { value: 'all', label: '全部类型' },
            { value: 'snippet', label: '片段' },
            { value: 'command', label: '命令' },
          ]}
        />
        <Input.Search
          value={keyword}
          onChange={(event) => setKeyword(event.target.value)}
          onSearch={load}
          placeholder="搜索标题 / 正文 / 标签"
          allowClear
          className="max-w-[320px]"
        />
        <span className="text-[11px] text-muted">共 {prompts.length} 条</span>
      </div>

      <div className="ab-card rounded-xl px-3">
        {prompts.length === 0 && !loading ? (
          <Empty
            className="py-12"
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description={
              <span className="text-[12px] text-muted">
                还没有 Prompt。先建一个可复用的接口排查片段或 OpenCode 命令。
              </span>
            }
          >
            <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
              新增第一个 Prompt
            </Button>
          </Empty>
        ) : (
          <Table<PromptEntry>
            rowKey="id"
            dataSource={prompts}
            columns={columns}
            loading={loading}
            pagination={false}
            size="middle"
            tableLayout="auto"
          />
        )}
      </div>

      <Drawer
        title={editing ? '编辑 Prompt' : '新增 Prompt'}
        open={editorOpen}
        onClose={() => setEditorOpen(false)}
        width={760}
        destroyOnHidden
        extra={
          <Button type="primary" loading={saving} onClick={save}>
            保存
          </Button>
        }
      >
        <Form form={form} layout="vertical" className="mt-2">
          <div className="grid grid-cols-2 gap-3">
            <Form.Item label="作用域" name="scope" rules={[{ required: true }]}>
              <Select
                disabled={Boolean(editing)}
                options={[
                  { value: 'global', label: '全局' },
                  { value: 'project', label: '项目级' },
                ]}
              />
            </Form.Item>
            {formScope === 'project' && (
              <Form.Item
                label="项目"
                name="projectId"
                rules={[{ required: true, message: '请选择项目' }]}
              >
                <Select
                  disabled={Boolean(editing)}
                  options={session.projects.map((project) => ({
                    value: project.id,
                    label: project.name,
                  }))}
                />
              </Form.Item>
            )}
          </div>

          <div className="grid grid-cols-2 gap-3">
            <Form.Item label="类型" name="kind" rules={[{ required: true }]}>
              <Select
                disabled={Boolean(editing)}
                options={[
                  { value: 'snippet', label: '片段' },
                  { value: 'command', label: 'OpenCode 命令' },
                ]}
              />
            </Form.Item>
            {formKind === 'command' && (
              <Form.Item
                label="命令 ID"
                name="commandId"
                rules={[{ required: true, message: '请填写命令 ID' }]}
                extra="例如 team/review；对应 /team/review"
              >
                <Input disabled={Boolean(editing)} placeholder="team/review" />
              </Form.Item>
            )}
          </div>

          <Form.Item label="标题" name="title" rules={[{ required: true }]}>
            <Input maxLength={200} />
          </Form.Item>
          <Form.Item label="描述" name="description">
            <Input maxLength={2000} placeholder="会写入命令 frontmatter" />
          </Form.Item>
          <Form.Item label="标签" name="tags">
            <Input placeholder="api,debug,review" />
          </Form.Item>

          <Form.Item label="正文" name="body" rules={[{ required: true }]}>
            <Input.TextArea
              rows={12}
              className="ab-code"
              placeholder={
                formKind === 'command'
                  ? 'Review $ARGUMENTS. Report bugs first.'
                  : '检查 {{path}} 的响应，并引用 run:<id>#step-<n>。'
              }
            />
          </Form.Item>

          <div className="mb-3 flex flex-wrap items-center gap-2 text-[11px] text-muted">
            <span>变量：</span>
            {variables.length ? (
              variables.map((item) => (
                <Tag key={item} className="!m-0 !text-[10px]">
                  {`{{${item}}}`}
                </Tag>
              ))
            ) : (
              <span>无</span>
            )}
            <span className="ml-auto">约 {tokenCount} tokens</span>
          </div>

          {formKind === 'command' && (
            <div className="rounded-lg border border-line bg-[#f8f5ec] p-3">
              <div className="mono-label mb-2 text-[9px] text-muted">命令元数据</div>
              <div className="grid grid-cols-2 gap-3">
                <Form.Item label="Agent" name={['meta', 'agent']} className="!mb-2">
                  <Input placeholder="plan / general" />
                </Form.Item>
                <Form.Item label="Model" name={['meta', 'model']} className="!mb-2">
                  <Input placeholder="provider/model#variant" />
                </Form.Item>
              </div>
              <Form.Item
                label="后台子会话"
                name={['meta', 'subagent']}
                valuePropName="checked"
                className="!mb-0"
              >
                <Switch />
              </Form.Item>
            </div>
          )}
        </Form>
      </Drawer>

      <Modal
        title={`版本历史${versionsEntry ? ` · ${versionsEntry.title}` : ''}`}
        open={versionsOpen}
        onCancel={() => setVersionsOpen(false)}
        footer={null}
        width={720}
        destroyOnHidden
      >
        {versions.length === 0 ? (
          <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="没有版本记录" />
        ) : (
          <div className="max-h-[520px] space-y-2 overflow-auto">
            {versions.map((version) => (
              <div key={version.id} className="rounded-lg border border-line bg-white/60 p-3">
                <div className="flex flex-wrap items-center gap-2">
                  <Tag className="!m-0 !text-[10px]">{version.note || 'update'}</Tag>
                  <span className="ab-code text-[10px] text-muted">
                    {formatTime(version.createdAt)} · {version.hash.slice(0, 8)}
                  </span>
                  <Button
                    size="small"
                    className="ml-auto"
                    onClick={() => restore(version)}
                  >
                    恢复
                  </Button>
                </div>
                <pre className="ab-code mt-2 max-h-[160px] overflow-auto whitespace-pre-wrap text-[11px]">
                  {version.body}
                </pre>
              </div>
            ))}
          </div>
        )}
      </Modal>
    </div>
  );
}