import { useEffect, useState } from 'react';
import {
  App as AntApp,
  Button,
  Empty,
  Form,
  Input,
  Modal,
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
  FolderOpenOutlined,
  PlusOutlined,
  ReloadOutlined,
} from '@ant-design/icons';
import { api, postJson, putJson } from '../api';
import type { SessionBootstrap } from '../api';
import type { ProjectItem, ProjectsState } from '../types';
import PageHeader from '../components/PageHeader';
import { shortPath } from '../utils';

interface Props {
  session: SessionBootstrap;
  onChanged: () => void;
}

type EditorState =
  | { open: false }
  | { open: true; mode: 'create' | 'edit'; project?: ProjectItem };

export default function Projects({ session, onChanged }: Props) {
  const { message, modal } = AntApp.useApp();
  const [projects, setProjects] = useState<ProjectItem[]>(session.projects ?? []);
  const [activeId, setActiveId] = useState(session.activeProjectId ?? '');
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [switching, setSwitching] = useState(false);
  const [picking, setPicking] = useState(false);
  const [editor, setEditor] = useState<EditorState>({ open: false });
  const [form] = Form.useForm();

  const applyState = (state: ProjectsState) => {
    setProjects(state.projects);
    setActiveId(state.activeProjectId);
  };

  const load = () => {
    setLoading(true);
    api<ProjectsState>('/projects')
      .then(applyState)
      .catch((err: Error) => message.error(err.message))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const openCreate = () => {
    setEditor({ open: true, mode: 'create' });
    form.resetFields();
  };

  const openEdit = (project: ProjectItem) => {
    setEditor({ open: true, mode: 'edit', project });
    form.setFieldsValue({ name: project.name, path: project.path });
  };

  const pickFolder = async () => {
    setPicking(true);
    try {
      const result = await postJson<{ path: string }>('/projects/pick', {});
      if (!result.path) return;
      form.setFieldsValue({ path: result.path });
      if (!form.getFieldValue('name')) {
        const parts = result.path.split(/[\\/]/).filter(Boolean);
        form.setFieldsValue({ name: parts[parts.length - 1] ?? '' });
      }
    } catch (err) {
      message.warning(`${(err as Error).message}。可以直接手动填写路径。`);
    } finally {
      setPicking(false);
    }
  };

  const save = async () => {
    const values = await form.validateFields();
    setSaving(true);
    try {
      if (editor.open && editor.mode === 'edit' && editor.project) {
        const state = await putJson<ProjectsState>(`/projects/${editor.project.id}`, {
          name: values.name ?? '',
          path: values.path,
        });
        applyState(state);
        message.success('项目已更新');
      } else {
        const state = await postJson<ProjectsState>('/projects', {
          name: values.name ?? '',
          path: values.path,
        });
        applyState(state);
        message.success('项目已加入');
      }
      setEditor({ open: false });
      onChanged();
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setSaving(false);
    }
  };

  const activate = async (projectId: string) => {
    if (!projectId || projectId === activeId) return;
    setSwitching(true);
    try {
      const state = await postJson<
        ProjectsState & { reload?: { ok: boolean; output: string } }
      >('/projects/active', { projectId });
      applyState(state);
      const project = state.projects.find((item) => item.id === projectId);
      if (state.reload?.ok) {
        message.success(`当前项目已切换为 ${project?.name ?? projectId}，OpenCode 已 reload`);
      } else {
        message.warning(
          `当前项目已切换，但 opencode reload 未成功：${state.reload?.output ?? '未知原因'}`,
        );
      }
      onChanged();
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setSwitching(false);
    }
  };

  const remove = (project: ProjectItem) => {
    modal.confirm({
      title: `从列表移除 ${project.name}？`,
      content: (
        <div className="text-[13px] leading-6">
          只移除 AgentBoard 里的项目记录，
          <span className="ab-code mx-1 break-all">{project.path}</span>
          下的文件不会被删除。
        </div>
      ),
      okText: '移除',
      okButtonProps: { danger: true },
      cancelText: '取消',
      onOk: async () => {
        try {
          const state = await api<ProjectsState>(`/projects/${project.id}`, {
            method: 'DELETE',
          });
          applyState(state);
          message.success('已从列表移除');
          onChanged();
        } catch (err) {
          message.error((err as Error).message);
        }
      },
    });
  };

  const columns: ColumnsType<ProjectItem> = [
    {
      title: '项目',
      dataIndex: 'name',
      width: 240,
      render: (_value, record) => (
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <span className="truncate text-[13px] font-semibold">{record.name}</span>
            {record.active && (
              <Tag variant="filled" color="green" className="!m-0 !text-[10px]">
                当前
              </Tag>
            )}
          </div>
          <div className="ab-code mt-0.5 truncate text-[10px] text-muted">{record.id}</div>
        </div>
      ),
    },
    {
      title: '目录',
      dataIndex: 'path',
      render: (_value, record) => (
        <div className="min-w-0">
          <div className="ab-code break-all text-[11px]" title={record.path}>
            {record.path}
          </div>
          {!record.exists && (
            <div className="mt-1 text-[11px] text-danger">目录不存在，请编辑或移除</div>
          )}
        </div>
      ),
    },
    {
      title: '状态',
      dataIndex: 'exists',
      width: 110,
      render: (value: boolean) =>
        value ? (
          <Tag variant="filled" color="green" className="!m-0">
            可用
          </Tag>
        ) : (
          <Tag variant="filled" color="red" className="!m-0">
            缺失
          </Tag>
        ),
    },
    {
      title: '加入时间',
      dataIndex: 'addedAt',
      width: 170,
      render: (value: string) => <span className="ab-code text-[11px] text-muted">{value}</span>,
    },
    {
      title: '',
      key: 'actions',
      width: 100,
      align: 'right',
      render: (_value, record) => (
        <Space size={0}>
          <Tooltip title="编辑">
            <Button
              type="text"
              size="small"
              icon={<EditOutlined />}
              onClick={() => openEdit(record)}
            />
          </Tooltip>
          <Tooltip title="从列表移除（不删文件）">
            <Button
              type="text"
              size="small"
              danger
              icon={<DeleteOutlined />}
              onClick={() => remove(record)}
            />
          </Tooltip>
        </Space>
      ),
    },
  ];

  const active = projects.find((project) => project.id === activeId);

  return (
    <div>
      <PageHeader
        eyebrow="Projects"
        title="项目目录"
        description="管理多个本地项目。项目级 Agent / Skill 保存在各自项目目录里；切换当前项目后，Agents 和 Skills 会优先展示该项目的内容。"
        actions={
          <>
            <Button icon={<ReloadOutlined />} onClick={load}>
              刷新
            </Button>
            <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
              添加项目
            </Button>
          </>
        }
      />

      <div className="ab-card mb-5 flex flex-wrap items-center justify-between gap-3 rounded-xl px-5 py-4">
        <div>
          <div className="mono-label text-[9px] text-muted">Current project</div>
          <div className="mt-1 text-[15px] font-semibold">
            {active ? active.name : '未选择项目'}
          </div>
          <div className="ab-code mt-1 break-all text-[11px] text-muted">
            {active ? active.path : '添加项目后，项目级 Agent / Skill 才可用。'}
          </div>
        </div>
        <div className="text-[11px] leading-6 text-muted">
          <div>全局配置始终生效；项目级配置按项目目录隔离。</div>
          <div>切换项目不需要重新应用配置，OpenCode 会按运行目录加载对应的 .opencode。</div>
        </div>
      </div>

      <div className="ab-card rounded-xl">
        {projects.length > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-4 py-3">
            <div className="flex flex-wrap items-center gap-3">
              <span className="mono-label text-[9px] text-muted">当前项目</span>
              <Select
                value={activeId || undefined}
                onChange={activate}
                loading={switching}
                className="!w-[240px]"
                placeholder="选择当前项目"
                options={projects.map((project) => ({
                  value: project.id,
                  label: `${project.name}${project.id === activeId ? ' · 当前' : ''}`,
                  disabled: !project.exists,
                }))}
              />
            </div>
            <span className="text-[11px] text-muted">切换后自动执行 opencode reload</span>
          </div>
        )}
        {projects.length === 0 && !loading ? (
          <Empty
            className="py-12"
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description={
              <span className="text-[12px] text-muted">
                还没有项目。添加一个本地目录后，就能在 Agents / Skills 里选择项目级作用域。
              </span>
            }
          >
            <Button type="primary" icon={<FolderOpenOutlined />} onClick={openCreate}>
              选择项目文件夹
            </Button>
          </Empty>
        ) : (
          <Table<ProjectItem>
            rowKey="id"
            dataSource={projects}
            columns={columns}
            loading={loading}
            pagination={false}
            size="middle"
            scroll={{ x: 900 }}
          />
        )}
      </div>

      <Modal
        title={editor.open && editor.mode === 'edit' ? '编辑项目' : '添加项目'}
        open={editor.open}
        onCancel={() => setEditor({ open: false })}
        onOk={save}
        okText={editor.open && editor.mode === 'edit' ? '保存' : '加入项目'}
        cancelText="取消"
        confirmLoading={saving}
        destroyOnHidden
      >
        <Form form={form} layout="vertical" className="mt-4">
          <Form.Item
            label="项目目录"
            name="path"
            rules={[{ required: true, message: '请选择或填写项目目录' }]}
            extra="必须是本机已存在的文件夹；AgentBoard 只会记录路径，不会移动或复制项目。"
          >
            <Input
              placeholder="例如 D:\work\my-project"
              addonAfter={
                <Button
                  type="link"
                  size="small"
                  loading={picking}
                  onClick={pickFolder}
                  className="!px-0"
                >
                  <FolderOpenOutlined /> 选择文件夹
                </Button>
              }
            />
          </Form.Item>
          <Form.Item label="显示名称" name="name" extra={`留空则使用目录名；例如 ${shortPath('D:\\work\\my-project', 1)}`}>
            <Input placeholder="例如 my-project" maxLength={80} />
          </Form.Item>
          <div className="rounded-lg border border-line bg-white/60 px-3 py-2.5 text-[11px] leading-6 text-muted">
            项目级 Agent 写到 <span className="ab-code">&lt;项目&gt;/.opencode/agents</span>；
            Skill 优先写到 <span className="ab-code">&lt;项目&gt;/skills</span>，不存在时用
            <span className="ab-code"> .opencode/skills</span>。
          </div>
        </Form>
      </Modal>
    </div>
  );
}