import { useEffect, useMemo, useState } from 'react';
import {
  Alert,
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
  Spin,
  Table,
  Tag,
  Tooltip,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import {
  DeleteOutlined,
  EditOutlined,
  ExperimentOutlined,
  PlusOutlined,
  PlayCircleOutlined,
  ReloadOutlined,
  RobotOutlined,
} from '@ant-design/icons';
import type { SessionBootstrap } from '../api';
import { api, postJson, putJson } from '../api';
import type {
  TestCaseDetail,
  TestCaseList,
  TestCaseSaveResult,
  TestCaseSummary,
  TestRun,
  TestRunStatus,
} from '../types';
import PageHeader from '../components/PageHeader';
import { useGenerationJob } from '../hooks/useGenerationJob';

interface Props {
  session: SessionBootstrap;
}

interface EditorState {
  open: boolean;
  loading: boolean;
  case: TestCaseDetail | null;
}

interface RefinePreview {
  open: boolean;
  steps: string;
  warnings: string[];
}

const STEP_TEMPLATE = `# 页面打开并自动登录后，从这里开始
wait 800
assert no-api-error
screenshot`;

function formatTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString('zh-CN', { hour12: false });
}

function formatDuration(ms: number | null | undefined): string {
  if (ms == null) return '—';
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(1)} s`;
}

const RUN_STATUS_LABEL: Record<TestRunStatus, string> = {
  running: '执行中',
  passed: '通过',
  failed: '失败',
  error: '异常',
  cancelled: '已停止',
};

const RUN_STATUS_COLOR: Record<TestRunStatus, string> = {
  running: 'processing',
  passed: 'green',
  failed: 'red',
  error: 'red',
  cancelled: 'default',
};

function EventList({
  title,
  events,
  empty,
}: {
  title: string;
  events: TestRun['events'];
  empty: string;
}) {
  return (
    <div className="overflow-hidden rounded-lg border border-line bg-white/60">
      <div className="border-b border-line px-3 py-2 text-[11.5px] font-medium">{title}</div>
      <div className="max-h-[260px] overflow-auto">
        {events.length === 0 ? (
          <div className="px-3 py-6 text-center text-[11px] text-muted">{empty}</div>
        ) : (
          events.map((event, index) => (
            <div
              key={`${event.at}-${index}`}
              className="flex items-start gap-2 border-b border-line/70 px-3 py-1.5 text-[11px] last:border-b-0"
            >
              <span
                className={`mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full ${
                  event.level === 'error'
                    ? 'bg-danger'
                    : event.level === 'warning'
                      ? 'bg-amber'
                      : 'bg-accent'
                }`}
              />
              <span className="min-w-0 flex-1 break-words">{event.text}</span>
            </div>
          ))
        )}
      </div>
    </div>
  );
}

export default function TestCases({ session }: Props) {
  const { message } = AntApp.useApp();
  const [form] = Form.useForm();
  const [cases, setCases] = useState<TestCaseSummary[]>([]);
  const [loading, setLoading] = useState(false);
  const [projectFilter, setProjectFilter] = useState(
    session.activeProjectId || 'all',
  );
  const [keyword, setKeyword] = useState('');
  const [editor, setEditor] = useState<EditorState>({
    open: false,
    loading: false,
    case: null,
  });
  const [saving, setSaving] = useState(false);
  const [refinePreview, setRefinePreview] = useState<RefinePreview>({
    open: false,
    steps: '',
    warnings: [],
  });
  const [run, setRun] = useState<TestRun | null>(null);
  const [runOpen, setRunOpen] = useState(false);
  const [runningCaseId, setRunningCaseId] = useState<string | null>(null);
  const [stopping, setStopping] = useState(false);

  const projectNames = useMemo(() => {
    const map = new Map<string, string>();
    session.projects.forEach((project) => map.set(project.id, project.name));
    return map;
  }, [session.projects]);

  const load = () => {
    setLoading(true);
    const query =
      projectFilter === 'all' ? '' : `?projectId=${encodeURIComponent(projectFilter)}`;
    api<TestCaseList>(`/test-cases${query}`)
      .then((data) => setCases(data.cases))
      .catch((err: Error) => message.error(err.message))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectFilter]);

  useEffect(() => {
    if (!run || run.status !== 'running') return;
    const timer = window.setInterval(async () => {
      try {
        const data = await api<TestRun>(`/test-cases/runs/${run.id}`);
        setRun(data);
        if (data.status !== 'running') {
          setRunningCaseId(null);
          if (data.status === 'passed') {
            message.success('测试用例执行通过');
          } else if (data.status === 'failed') {
            message.warning('测试用例执行失败，请查看执行记录');
          } else if (data.status === 'error') {
            message.error(data.error || '测试用例执行异常');
          } else {
            message.info(RUN_STATUS_LABEL[data.status]);
          }
        }
      } catch (err) {
        setRunningCaseId(null);
        message.error((err as Error).message);
      }
    }, 1000);
    return () => window.clearInterval(timer);
  }, [run?.id, run?.status, message]);

  const refine = useGenerationJob({
    kind: 'test_case',
    onDone: (job) => {
      const steps = (job.markdown || '').trim();
      if (!steps) {
        message.warning('AI 没有返回可执行步骤，请调整描述后重试');
        return;
      }
      setRefinePreview({
        open: true,
        steps,
        warnings: job.warnings ?? [],
      });
    },
    onError: (text) => message.error(text),
  });

  const defaultProjectId = () =>
    projectFilter !== 'all'
      ? projectFilter
      : session.activeProjectId || session.projects[0]?.id || '';

  const openCreate = () => {
    refine.reset();
    setEditor({ open: true, loading: false, case: null });
    form.resetFields();
    form.setFieldsValue({
      projectId: defaultProjectId(),
      steps: STEP_TEMPLATE,
    });
  };

  const openEdit = async (record: TestCaseSummary) => {
    refine.reset();
    setEditor({ open: true, loading: true, case: null });
    form.resetFields();
    form.setFieldsValue({
      projectId: record.projectId,
      name: record.name,
      url: record.url,
      username: record.username,
      password: '',
      description: '',
      steps: '',
    });
    try {
      const data = await api<{ case: TestCaseDetail }>(`/test-cases/${record.id}`);
      const detail = data.case;
      setEditor({ open: true, loading: false, case: detail });
      form.setFieldsValue({
        projectId: detail.projectId,
        name: detail.name,
        url: detail.url,
        username: detail.username,
        password: '',
        description: detail.description,
        steps: detail.steps,
      });
    } catch (err) {
      message.error((err as Error).message);
      setEditor({ open: false, loading: false, case: null });
    }
  };

  const closeEditor = () => {
    refine.stop();
    setEditor({ open: false, loading: false, case: null });
  };

  const save = async () => {
    let values: {
      projectId: string;
      name: string;
      url: string;
      username?: string;
      password?: string;
      description?: string;
      steps?: string;
    };
    try {
      values = await form.validateFields();
    } catch {
      return;
    }
    setSaving(true);
    try {
      const payload = {
        projectId: values.projectId,
        name: values.name,
        url: values.url,
        username: values.username ?? '',
        password: values.password?.trim() ? values.password : null,
        description: values.description ?? '',
        steps: values.steps ?? '',
      };
      const result = editor.case
        ? await putJson<TestCaseSaveResult>(`/test-cases/${editor.case.id}`, payload)
        : await postJson<TestCaseSaveResult>('/test-cases', payload);
      if (result.warnings?.length) {
        message.warning(result.warnings.slice(0, 3).join('；'));
      } else {
        message.success(editor.case ? '测试用例已更新' : '测试用例已创建');
      }
      setEditor({ open: false, loading: false, case: null });
      load();
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setSaving(false);
    }
  };

  const remove = async (record: TestCaseSummary) => {
    try {
      await api(`/test-cases/${record.id}`, { method: 'DELETE' });
      message.success('测试用例已删除');
      load();
    } catch (err) {
      message.error((err as Error).message);
    }
  };

  const startRefine = async () => {
    const values = form.getFieldsValue();
    const description = (values.description || '').trim();
    if (!description) {
      message.warning('请先填写执行描述，再让 AI 细化');
      return;
    }
    try {
      await refine.start({
        name: values.name || '',
        projectId: values.projectId,
        url: values.url || '',
        description,
        steps: values.steps || '',
      });
    } catch (err) {
      message.error((err as Error).message);
    }
  };

  const applyRefine = (mode: 'replace' | 'append') => {
    const current = (form.getFieldValue('steps') || '').trim();
    const next =
      mode === 'replace'
        ? refinePreview.steps
        : [current, refinePreview.steps].filter(Boolean).join('\n\n');
    form.setFieldsValue({ steps: next });
    setRefinePreview({ open: false, steps: '', warnings: [] });
  };

  const execute = async (record: TestCaseSummary) => {
    if (runningCaseId) {
      message.warning('已有测试用例正在执行，请等待完成');
      return;
    }
    setRunOpen(true);
    setRun(null);
    setRunningCaseId(record.id);
    try {
      const data = await postJson<TestRun>(`/test-cases/${record.id}/run`, {});
      setRun(data);
      if (data.status !== 'running') {
        setRunningCaseId(null);
      }
    } catch (err) {
      setRunningCaseId(null);
      setRunOpen(false);
      message.error((err as Error).message);
    }
  };

  const stopRun = async () => {
    if (!run) return;
    setStopping(true);
    try {
      const data = await postJson<TestRun | null>(
        `/test-cases/runs/${run.id}/stop`,
        {},
      );
      if (data) setRun(data);
      setRunningCaseId(null);
      message.info('已停止执行');
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setStopping(false);
    }
  };

  const columns: ColumnsType<TestCaseSummary> = [
    {
      title: '用例',
      dataIndex: 'name',
      width: 220,
      render: (_value, record) => (
        <div className="min-w-0">
          <div className="truncate text-[13px] font-semibold">{record.name}</div>
          <div className="ab-code mt-0.5 truncate text-[10px] text-muted">{record.id}</div>
        </div>
      ),
    },
    {
      title: '项目',
      dataIndex: 'projectId',
      width: 110,
      render: (value: string) => (
        <Tag variant="filled" className="!m-0">
          {projectNames.get(value) ?? value}
        </Tag>
      ),
    },
    {
      title: '本地路径',
      dataIndex: 'url',
      width: 260,
      ellipsis: true,
      render: (value: string) => (
        <span className="ab-code block truncate text-[11px]" title={value}>
          {value}
        </span>
      ),
    },
    {
      title: '登录',
      key: 'login',
      width: 120,
      render: (_value, record) => (
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="ab-code truncate text-[11px]">{record.username || '未设置'}</span>
          {record.hasPassword && (
            <Tag variant="filled" color="green" className="!m-0 !text-[10px]">
              有密码
            </Tag>
          )}
        </div>
      ),
    },
    {
      title: '更新时间',
      dataIndex: 'updatedAt',
      width: 150,
      render: (value: string) => (
        <span className="ab-code text-[10px] text-muted">{formatTime(value)}</span>
      ),
    },
    {
      title: '',
      key: 'actions',
      width: 200,
      align: 'right',
      fixed: 'right',
      render: (_value, record) => (
        <Space size={2}>
          <Button
            size="small"
            type="text"
            icon={<PlayCircleOutlined />}
            loading={runningCaseId === record.id}
            disabled={runningCaseId !== null && runningCaseId !== record.id}
            onClick={() => execute(record)}
          >
            立即执行
          </Button>
          <Tooltip title="编辑">
            <Button
              size="small"
              type="text"
              icon={<EditOutlined />}
              onClick={() => openEdit(record)}
            />
          </Tooltip>
          <Popconfirm
            title="删除这个测试用例？"
            description="只删除用例定义，不会删除执行记录。"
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

  const visibleCases = useMemo(() => {
    const text = keyword.trim().toLowerCase();
    if (!text) return cases;
    return cases.filter((item) =>
      `${item.name} ${item.url} ${item.projectId}`.toLowerCase().includes(text),
    );
  }, [cases, keyword]);

  return (
    <div>
      <PageHeader
        eyebrow="Test cases"
        title="测试用例"
        description="按项目维护测试用例。点击「立即执行」会打开 Edge、自动登录并按步骤执行，页面、日志和截图写入本地 SQLite。"
        actions={
          <>
            <Button icon={<ReloadOutlined />} onClick={load}>
              刷新
            </Button>
            <Button
              type="primary"
              icon={<PlusOutlined />}
              disabled={session.projects.length === 0}
              onClick={openCreate}
            >
              新增用例
            </Button>
          </>
        }
      />

      {session.projects.length === 0 && (
        <Alert
          type="warning"
          showIcon
          className="mb-5"
          message="还没有项目"
          description="请先到「项目」页添加本地项目，测试用例需要归属到某个项目。"
        />
      )}

      <div className="ab-card mb-4 flex flex-wrap items-center gap-3 rounded-xl px-4 py-3">
        <Select
          value={projectFilter}
          onChange={setProjectFilter}
          className="min-w-[220px]"
          options={[
            { value: 'all', label: '全部项目' },
            ...session.projects.map((project) => ({
              value: project.id,
              label: project.name,
            })),
          ]}
        />
        <Input.Search
          value={keyword}
          onChange={(event) => setKeyword(event.target.value)}
          placeholder="搜索用例名称 / URL"
          allowClear
          className="max-w-[320px]"
        />
        <span className="text-[11px] text-muted">共 {visibleCases.length} 个用例</span>
      </div>

      <div className="ab-card rounded-xl px-3">
        {visibleCases.length === 0 && !loading ? (
          <Empty
            className="py-12"
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description={
              <span className="text-[12px] text-muted">
                还没有测试用例。先新增一个用例，把页面路径和执行流程记录下来。
              </span>
            }
          >
            <Button
              type="primary"
              icon={<ExperimentOutlined />}
              disabled={session.projects.length === 0}
              onClick={openCreate}
            >
              新增第一个用例
            </Button>
          </Empty>
        ) : (
          <Table<TestCaseSummary>
            rowKey="id"
            dataSource={visibleCases}
            columns={columns}
            loading={loading}
            pagination={false}
            size="middle"
            tableLayout="fixed"
            scroll={{ x: 1120 }}
          />
        )}
      </div>

      <Drawer
        title={editor.case ? '编辑测试用例' : '新增测试用例'}
        open={editor.open}
        onClose={closeEditor}
        width={780}
        destroyOnHidden
        extra={
          <Button
            type="primary"
            loading={saving}
            disabled={editor.loading}
            onClick={save}
          >
            保存
          </Button>
        }
      >
        <Form form={form} layout="vertical" className="mt-2" disabled={editor.loading}>
          <Form.Item
            label="所属项目"
            name="projectId"
            rules={[{ required: true, message: '请选择项目' }]}
          >
            <Select
              placeholder="选择项目"
              options={session.projects.map((project) => ({
                value: project.id,
                label: project.name,
              }))}
            />
          </Form.Item>

          <Form.Item
            label="用例名称"
            name="name"
            rules={[{ required: true, message: '请填写用例名称' }]}
          >
            <Input placeholder="例如：订单列表接口检查" maxLength={120} />
          </Form.Item>

          <Form.Item
            label="本地路径 / 页面 URL"
            name="url"
            rules={[{ required: true, message: '请填写页面路径或 URL' }]}
            extra="打开页面后会先尝试自动登录，再执行下面的步骤。"
          >
            <Input placeholder="http://localhost:3010/orders" maxLength={2000} />
          </Form.Item>

          <div className="grid gap-3 sm:grid-cols-2">
            <Form.Item label="登录账号" name="username" extra="可选">
              <Input placeholder="例如：admin" autoComplete="off" maxLength={200} />
            </Form.Item>
            <Form.Item
              label="登录密码"
              name="password"
              extra={editor.case?.hasPassword ? '已保存密码，留空不修改' : '可选'}
            >
              <Input.Password
                placeholder={editor.case?.hasPassword ? '留空保持原密码' : '密码'}
                autoComplete="new-password"
                maxLength={500}
              />
            </Form.Item>
          </div>

          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <span className="text-[13px] font-medium">执行描述</span>
            <div className="flex items-center gap-2">
              {refine.running && (
                <span className="text-[10.5px] text-muted">AI 正在细化，通常需要十几秒…</span>
              )}
              <Button
                size="small"
                icon={<RobotOutlined />}
                loading={refine.running}
                onClick={startRefine}
              >
                AI 细化
              </Button>
            </div>
          </div>
          <Form.Item
            name="description"
            extra="用自然语言描述要验证的流程，AI 会把描述细化成下面的执行步骤。账号密码不会发送给 AI；如果超时，可以缩短描述后重试。"
          >
            <Input.TextArea
              rows={4}
              placeholder="例如：进入订单管理，筛选已支付订单，点击查询，确认列表出现数据且没有接口报错。"
              maxLength={10_000}
            />
          </Form.Item>

          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <span className="text-[13px] font-medium">执行流程</span>
            <span className="mono-label text-[8px] text-muted">
              wait / click / fill / press / goto / assert / screenshot
            </span>
          </div>
          <Form.Item name="steps">
            <Input.TextArea
              rows={12}
              className="!font-mono"
              placeholder={
                'wait 800\nclick text=订单管理\nassert no-api-error\nscreenshot'
              }
              maxLength={20_000}
            />
          </Form.Item>

          <div className="rounded-lg border border-line bg-white/60 px-3 py-2.5 text-[11px] leading-6 text-muted">
            支持的动作：<span className="ab-code">wait</span>、
            <span className="ab-code">click text= / css=</span>、
            <span className="ab-code">fill css= 值</span>、
            <span className="ab-code">press</span>、
            <span className="ab-code">goto</span>、
            <span className="ab-code">assert text= / no-api-error</span>、
            <span className="ab-code">screenshot</span>。
            一行一个动作，<span className="ab-code">#</span> 开头是注释。
          </div>
        </Form>
      </Drawer>

      <Drawer
        title="执行记录"
        open={runOpen}
        onClose={() => setRunOpen(false)}
        width={920}
        extra={
          run?.status === 'running' ? (
            <Button danger loading={stopping} onClick={stopRun}>
              停止执行
            </Button>
          ) : null
        }
        footer={
          <div className="text-right">
            <Button onClick={() => setRunOpen(false)}>关闭</Button>
          </div>
        }
      >
        {!run ? (
          <div className="flex items-center gap-3 py-10 text-muted">
            <Spin size="small" />
            <span className="text-[12px]">正在启动执行…</span>
          </div>
        ) : (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-2">
              <Tag variant="filled" color={RUN_STATUS_COLOR[run.status]} className="!m-0">
                {RUN_STATUS_LABEL[run.status]}
              </Tag>
              <span className="text-[14px] font-semibold">
                {cases.find((item) => item.id === run.caseId)?.name ?? run.caseId}
              </span>
              <span className="ab-code text-[10px] text-muted">{run.id}</span>
            </div>
            <div className="flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-muted">
              <span>开始 {formatTime(run.startedAt)}</span>
              <span>耗时 {formatDuration(run.durationMs)}</span>
              {run.page.url && (
                <span className="ab-code truncate" title={run.page.url}>
                  {run.page.url}
                </span>
              )}
              {run.login.message && <span>登录：{run.login.message}</span>}
            </div>

            {run.status === 'running' && (
              <div className="flex items-center gap-2 rounded-lg border border-line bg-white/60 px-3 py-2.5 text-[12px] text-muted">
                <Spin size="small" />
                正在执行测试步骤，完成后会自动刷新…
              </div>
            )}

            {run.error && (
              <Alert type="error" showIcon message="执行失败" description={run.error} />
            )}

            <div>
              <div className="mb-2 text-[12px] font-medium">步骤</div>
              {run.steps.length === 0 ? (
                <div className="rounded-lg border border-line bg-white/60 px-3 py-6 text-center text-[11px] text-muted">
                  {run.status === 'running'
                    ? '正在执行第一步…'
                    : '没有执行步骤，页面已打开并完成登录/截图。'}
                </div>
              ) : (
                <div className="space-y-2">
                  {run.steps.map((step) => (
                    <div
                      key={step.index}
                      className="flex items-start gap-3 rounded-lg border border-line bg-white/60 px-3 py-2"
                    >
                      <span className="ab-code w-5 shrink-0 pt-0.5 text-[10px] text-muted">
                        {step.index}
                      </span>
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <Tag
                            variant="filled"
                            color={
                              step.status === 'passed'
                                ? 'green'
                                : step.status === 'failed'
                                  ? 'red'
                                  : 'default'
                            }
                            className="!m-0 !text-[10px]"
                          >
                            {step.status === 'passed'
                              ? '通过'
                              : step.status === 'failed'
                                ? '失败'
                                : '跳过'}
                          </Tag>
                          <span className="ab-code break-all text-[11px]">{step.raw}</span>
                        </div>
                        {step.error && (
                          <div className="mt-1 text-[11px] text-danger">{step.error}</div>
                        )}
                      </div>
                      <span className="ab-code shrink-0 text-[10px] text-muted">
                        {formatDuration(step.durationMs)}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div>
              <div className="mb-2 text-[12px] font-medium">截图</div>
              {run.artifacts.filter((item) => item.kind === 'screenshot').length === 0 ? (
                <div className="rounded-lg border border-line bg-white/60 px-3 py-6 text-center text-[11px] text-muted">
                  没有生成截图
                </div>
              ) : (
                <div className="space-y-3">
                  {run.artifacts
                    .filter((item) => item.kind === 'screenshot')
                    .map((item) => (
                      <div
                        key={item.file}
                        className="overflow-hidden rounded-lg border border-line bg-[#eae5d8]"
                      >
                        <img
                          src={item.url}
                          alt="测试执行截图"
                          className="block h-auto w-full"
                        />
                      </div>
                    ))}
                </div>
              )}
            </div>

            <div className="grid gap-3 xl:grid-cols-2">
              <EventList
                title={`Console (${run.events.filter((event) => event.kind === 'console' || event.kind === 'pageerror').length})`}
                events={run.events.filter(
                  (event) => event.kind === 'console' || event.kind === 'pageerror',
                )}
                empty="没有 console / pageerror 输出"
              />
              <EventList
                title={`网络 (${run.events.filter((event) => event.kind === 'http' || event.kind === 'requestfailed').length})`}
                events={run.events.filter(
                  (event) => event.kind === 'http' || event.kind === 'requestfailed',
                )}
                empty="没有 4xx / 5xx 或失败请求"
              />
            </div>
          </div>
        )}
      </Drawer>

      <Modal
        open={refinePreview.open}
        title="AI 生成的执行流程"
        width={760}
        // Drawer 与 Modal 默认 z-index 都是 1000；Drawer 关闭再打开时，
        // 新 portal 会排在 Modal 之后，导致这个预览层被 Drawer 盖住。
        zIndex={1200}
        onCancel={() => setRefinePreview({ open: false, steps: '', warnings: [] })}
        footer={[
          <Button
            key="cancel"
            onClick={() => setRefinePreview({ open: false, steps: '', warnings: [] })}
          >
            取消
          </Button>,
          <Button key="append" onClick={() => applyRefine('append')}>
            追加到末尾
          </Button>,
          <Button key="replace" type="primary" onClick={() => applyRefine('replace')}>
            替换执行流程
          </Button>,
        ]}
      >
        {refinePreview.warnings.length > 0 && (
          <Alert
            type="warning"
            showIcon
            className="mb-3"
            message="部分步骤未通过校验，已自动过滤"
            description={
              <ul className="m-0 list-disc pl-5 text-[12px]">
                {refinePreview.warnings.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            }
          />
        )}
        <pre className="max-h-[420px] overflow-auto rounded-lg border border-line bg-[#f8f5ec] p-3 text-[12px] leading-6">
          {refinePreview.steps}
        </pre>
      </Modal>
    </div>
  );
}