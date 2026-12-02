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
  ApartmentOutlined,
  BookOutlined,
  CopyOutlined,
  DeleteOutlined,
  EditOutlined,
  ExperimentOutlined,
  HistoryOutlined,
  PlusOutlined,
  PlayCircleOutlined,
  ReloadOutlined,
  RobotOutlined,
  ToolOutlined,
  WarningOutlined,
} from '@ant-design/icons';
import type { SessionBootstrap } from '../api';
import { api, postJson, putJson } from '../api';
import type {
  TestCaseDetail,
  TestCaseDraft,
  TestCaseList,
  TestCaseSaveResult,
  TestCaseSummary,
  TestRun,
  TestRunStatus,
  TestRunSummary,
} from '../types';
import PageHeader from '../components/PageHeader';
import { useGenerationJob } from '../hooks/useGenerationJob';

interface Props {
  session: SessionBootstrap;
  draft?: TestCaseDraft | null;
  onDraftConsumed?: () => void;
  onOpenKnowledge?: (query: string, tab?: string) => void;
}

interface ImpactResult {
  endpoints?: Array<{
    method?: string;
    path?: string;
    operationId?: string;
    summary?: string;
  }>;
  pages?: Array<{ pageFile?: string; routePath?: string; app?: string }>;
  services?: Array<{ file?: string; name?: string }>;
  similar?: Array<{ runId?: string; score?: number }>;
}

interface ChecksInfo {
  projectId: string;
  hasPackageJson: boolean;
  manager: string;
  managerAvailable?: boolean;
  scripts: Record<string, string>;
  presets: string[];
}

interface CheckResult {
  ok: boolean;
  timeout: boolean;
  preset: string;
  command: string;
  cwd: string;
  durationMs: number;
  exitCode: number | null;
  stdout: string;
  stderr: string;
}

interface BatchResult {
  caseId: string;
  name: string;
  status: TestRunStatus;
  runId: string;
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

export default function TestCases({
  session,
  draft,
  onDraftConsumed,
  onOpenKnowledge,
}: Props) {
  const { message } = AntApp.useApp();
  const [form] = Form.useForm();
  const [cases, setCases] = useState<TestCaseSummary[]>([]);
  const [loading, setLoading] = useState(false);
  const [projectFilter, setProjectFilter] = useState(
    session.activeProjectId || 'all',
  );
  const [tagFilter, setTagFilter] = useState('all');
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
  const [impactOpen, setImpactOpen] = useState(false);
  const [impactLoading, setImpactLoading] = useState(false);
  const [impact, setImpact] = useState<ImpactResult | null>(null);
  const [checksOpen, setChecksOpen] = useState(false);
  const [checksLoading, setChecksLoading] = useState(false);
  const [checksInfo, setChecksInfo] = useState<ChecksInfo | null>(null);
  const [checkResult, setCheckResult] = useState<CheckResult | null>(null);
  const [checkingPreset, setCheckingPreset] = useState<string | null>(null);
  const [batchRunning, setBatchRunning] = useState(false);
  const [batchResults, setBatchResults] = useState<BatchResult[]>([]);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyCase, setHistoryCase] = useState<TestCaseSummary | null>(null);
  const [historyRuns, setHistoryRuns] = useState<TestRunSummary[]>([]);

  const projectNames = useMemo(() => {
    const map = new Map<string, string>();
    session.projects.forEach((project) => map.set(project.id, project.name));
    return map;
  }, [session.projects]);

  const allTags = useMemo(() => {
    const tags = new Set<string>();
    cases.forEach((item) => {
      (item.tags ?? '')
        .split(/[,，;；]/)
        .map((tag) => tag.trim())
        .filter(Boolean)
        .forEach((tag) => tags.add(tag));
    });
    return [...tags].sort((a, b) => a.localeCompare(b, 'zh-CN'));
  }, [cases]);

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
      tags: '',
      steps: STEP_TEMPLATE,
    });
  };

  useEffect(() => {
    if (!draft) return;
    if (draft.projectId) setProjectFilter(draft.projectId);
    openCreate();
    form.setFieldsValue({
      projectId: draft.projectId || defaultProjectId(),
      name: draft.name,
      url: draft.url,
      username: draft.username ?? '',
      password: draft.password ?? '',
      description: draft.description ?? '',
      steps: STEP_TEMPLATE,
    });
    onDraftConsumed?.();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [draft]);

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
      tags: record.tags ?? '',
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
        tags: detail.tags ?? '',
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
      tags?: string;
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
        tags: values.tags ?? '',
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
    if (runningCaseId || batchRunning) {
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

  const loadHistory = async (record: TestCaseSummary) => {
    setHistoryLoading(true);
    try {
      const data = await api<{ runs: TestRunSummary[] }>(
        `/test-cases/${record.id}/runs?limit=50`,
      );
      setHistoryRuns(data.runs);
    } catch (err) {
      message.error((err as Error).message);
      setHistoryRuns([]);
    } finally {
      setHistoryLoading(false);
    }
  };

  const openHistory = (record: TestCaseSummary) => {
    setHistoryCase(record);
    setHistoryOpen(true);
    setHistoryRuns([]);
    void loadHistory(record);
  };

  const openHistoryRun = async (summary: TestRunSummary) => {
    setHistoryOpen(false);
    setRunOpen(true);
    setRun(null);
    try {
      const data = await api<TestRun>(`/test-cases/runs/${summary.id}`);
      setRun(data);
      setRunningCaseId(data.status === 'running' ? data.caseId : null);
    } catch (err) {
      setRunOpen(false);
      setRunningCaseId(null);
      message.error((err as Error).message);
    }
  };

  const runQuery = (value: TestRun | null) => {
    if (!value) return '';
    const failed = value.steps.find((step) => step.status === 'failed');
    return [
      failed?.error,
      value.error,
      value.page.url,
      value.httpStatus ? `HTTP ${value.httpStatus}` : '',
      failed?.raw,
    ]
      .filter(Boolean)
      .join(' ')
      .slice(0, 400);
  };

  const copyDoctorPrompt = async () => {
    if (!run) return;
    const caseName = cases.find((item) => item.id === run.caseId)?.name ?? run.caseId;
    const failed = run.steps.find((step) => step.status === 'failed');
    const network = run.events
      .filter((event) => event.kind === 'http' || event.kind === 'requestfailed')
      .slice(0, 8)
      .map((event) => `- ${event.text}`)
      .join('\n');
    const text = [
      '请用 api-doctor 排查这次 AgentBoard 测试执行失败：',
      '',
      `执行记录：run:${run.id}`,
      `用例：${caseName}`,
      `页面：${run.page.url || run.pageUrl || '未知'}`,
      `状态：${run.status}`,
      run.error ? `错误：${run.error}` : '',
      failed ? `失败步骤：${failed.raw}\n步骤错误：${failed.error || '无'}` : '',
      network ? `网络事件：\n${network}` : '',
      '请先查知识库相似失败和接口索引，再读页面源码给出根因与最小修复；结论引用 run 或页面文件。',
    ]
      .filter(Boolean)
      .join('\n');
    try {
      await navigator.clipboard.writeText(text);
      message.success('已复制 api-doctor 提示，可直接粘贴到 OpenCode');
    } catch {
      message.error('复制失败，请手动选择执行记录中的错误信息');
    }
  };

  const openRunImpact = async () => {
    if (!run) return;
    setImpactOpen(true);
    setImpactLoading(true);
    setImpact(null);
    try {
      setImpact(
        await api<ImpactResult>(`/impact/run?runId=${encodeURIComponent(run.id)}`),
      );
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setImpactLoading(false);
    }
  };

  const openRunChecks = async () => {
    if (!run) return;
    setChecksOpen(true);
    setChecksLoading(true);
    setChecksInfo(null);
    setCheckResult(null);
    try {
      setChecksInfo(
        await api<ChecksInfo>(`/checks?projectId=${encodeURIComponent(run.projectId)}`),
      );
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setChecksLoading(false);
    }
  };

  const runPreset = async (preset: string) => {
    if (!run) return;
    setCheckingPreset(preset);
    setCheckResult(null);
    try {
      setCheckResult(
        await postJson<CheckResult>('/checks/run', {
          preset,
          projectId: run.projectId,
          timeoutSeconds: 180,
        }),
      );
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setCheckingPreset(null);
    }
  };

  const runBatch = async (targets: TestCaseSummary[] = visibleCases) => {
    if (runningCaseId || batchRunning) {
      message.warning('已有测试用例正在执行，请等待完成');
      return;
    }
    if (targets.length === 0) {
      message.warning('当前列表没有可执行的用例');
      return;
    }
    setBatchRunning(true);
    setBatchResults([]);
    const results: BatchResult[] = [];
    try {
      for (const item of targets) {
        try {
          let current = await postJson<TestRun>(`/test-cases/${item.id}/run`, {});
          while (current.status === 'running') {
            await new Promise((resolve) => setTimeout(resolve, 1000));
            current = await api<TestRun>(`/test-cases/runs/${current.id}`);
          }
          results.push({
            caseId: item.id,
            name: item.name,
            status: current.status,
            runId: current.id,
          });
        } catch (err) {
          results.push({ caseId: item.id, name: item.name, status: 'error', runId: '' });
          message.error(`${item.name}：${(err as Error).message}`);
        }
        setBatchResults([...results]);
      }
      const failed = results.filter((item) => item.status !== 'passed').length;
      if (failed) {
        message.warning(`批量执行完成：${results.length} 条，${failed} 条未通过`);
      } else {
        message.success(`批量执行完成：${results.length} 条全部通过`);
      }
    } finally {
      setBatchRunning(false);
    }
  };

  const columns: ColumnsType<TestCaseSummary> = [
    {
      title: '用例',
      dataIndex: 'name',
      render: (_value, record) => (
        <div className="min-w-0">
          <div className="text-[13px] font-semibold">{record.name}</div>
          <div className="ab-code mt-0.5 text-[10px] text-muted">{record.id}</div>
        </div>
      ),
    },
    {
      title: '项目',
      dataIndex: 'projectId',
      render: (value: string) => (
        <Tag variant="filled" className="!m-0 whitespace-nowrap">
          {projectNames.get(value) ?? value}
        </Tag>
      ),
    },
    {
      title: '标签',
      dataIndex: 'tags',
      width: 160,
      render: (value?: string) => {
        const tags = (value ?? '')
          .split(/[,，;；]/)
          .map((tag) => tag.trim())
          .filter(Boolean);
        if (tags.length === 0) return <span className="text-[11px] text-muted">—</span>;
        return (
          <div className="flex flex-wrap gap-1">
            {tags.map((tag) => (
              <Tag key={tag} variant="filled" className="!m-0 !text-[10px]">
                {tag}
              </Tag>
            ))}
          </div>
        );
      },
    },
    {
      title: '本地路径',
      dataIndex: 'url',
      render: (value: string) => (
        <span className="ab-code block break-all text-[11px]" title={value}>
          {value}
        </span>
      ),
    },
    {
      title: '登录',
      key: 'login',
      render: (_value, record) => (
        <div className="flex flex-wrap items-center gap-1.5 whitespace-nowrap">
          <span className="ab-code text-[11px]">{record.username || '未设置'}</span>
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
      render: (value: string) => (
        <span className="ab-code whitespace-nowrap text-[10px] text-muted">
          {formatTime(value)}
        </span>
      ),
    },
    {
      title: '',
      key: 'actions',
      align: 'right',
      render: (_value, record) => (
        <Space size={2} className="whitespace-nowrap">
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
          <Tooltip title="执行历史">
            <Button
              size="small"
              type="text"
              icon={<HistoryOutlined />}
              onClick={() => openHistory(record)}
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

  const historyColumns: ColumnsType<TestRunSummary> = [
    {
      title: '状态',
      dataIndex: 'status',
      width: 90,
      render: (value: TestRunStatus) => (
        <Tag variant="filled" color={RUN_STATUS_COLOR[value]} className="!m-0">
          {RUN_STATUS_LABEL[value]}
        </Tag>
      ),
    },
    {
      title: '开始',
      dataIndex: 'startedAt',
      width: 165,
      render: (value: string) => (
        <span className="ab-code whitespace-nowrap text-[11px] text-muted">
          {formatTime(value)}
        </span>
      ),
    },
    {
      title: '耗时',
      dataIndex: 'durationMs',
      width: 90,
      render: (value: number | null) => (
        <span className="ab-code text-[11px] text-muted">{formatDuration(value)}</span>
      ),
    },
    {
      title: '结果',
      key: 'result',
      render: (_value, record) => (
        <span
          className="block truncate text-[11px] text-muted"
          title={record.error || record.pageUrl || record.id}
        >
          {record.error || record.pageUrl || '—'}
        </span>
      ),
    },
    {
      title: '',
      key: 'open',
      width: 72,
      align: 'right',
      render: (_value, record) => (
        <Button size="small" type="link" onClick={() => void openHistoryRun(record)}>
          查看
        </Button>
      ),
    },
  ];

  const visibleCases = useMemo(() => {
    const text = keyword.trim().toLowerCase();
    return cases.filter((item) => {
      if (tagFilter !== 'all') {
        const tags = (item.tags ?? '')
          .split(/[,，;；]/)
          .map((tag) => tag.trim());
        if (!tags.includes(tagFilter)) return false;
      }
      if (!text) return true;
      return `${item.name} ${item.url} ${item.projectId} ${item.tags ?? ''}`
        .toLowerCase()
        .includes(text);
    });
  }, [cases, keyword, tagFilter]);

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
              icon={<ExperimentOutlined />}
              loading={batchRunning}
              disabled={visibleCases.length === 0 || runningCaseId !== null}
              onClick={() => runBatch()}
            >
              批量执行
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

      {(batchRunning || batchResults.length > 0) && (
        <div className="ab-card mb-4 rounded-xl px-4 py-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-[13px] font-semibold">
              批量执行 {batchRunning ? '进行中…' : `完成 · ${batchResults.length} 条`}
            </div>
            {!batchRunning && batchResults.some((item) => item.status !== 'passed') && (
              <Button
                size="small"
                icon={<ReloadOutlined />}
                onClick={() => {
                  const failed = visibleCases.filter((item) =>
                    batchResults.some(
                      (result) => result.caseId === item.id && result.status !== 'passed',
                    ),
                  );
                  void runBatch(failed);
                }}
              >
                重跑失败
              </Button>
            )}
          </div>
          <div className="mt-2 flex flex-wrap gap-2">
            {batchResults.map((item) => (
              <Tag
                key={`${item.caseId}:${item.runId}`}
                variant="filled"
                color={
                  item.status === 'passed'
                    ? 'green'
                    : item.status === 'running'
                      ? 'processing'
                      : 'red'
                }
                className="!m-0"
              >
                {item.name} · {RUN_STATUS_LABEL[item.status] ?? item.status}
              </Tag>
            ))}
            {batchRunning && <Tag color="processing">等待下一条…</Tag>}
          </div>
        </div>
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
        <Select
          value={tagFilter}
          onChange={setTagFilter}
          className="min-w-[150px]"
          options={[
            { value: 'all', label: '全部标签' },
            ...allTags.map((tag) => ({ value: tag, label: tag })),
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
            tableLayout="auto"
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

          <Form.Item
            label="标签 / 套件"
            name="tags"
            extra="用逗号分隔，例如 smoke, 订单；批量执行时可按标签筛选。"
          >
            <Input placeholder="smoke, 订单" maxLength={200} />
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

            {run.status !== 'running' && (
              <div className="flex flex-wrap items-center gap-2 rounded-lg border border-line bg-[#f8f5ec] px-3 py-2.5">
                <span className="mono-label mr-1 text-[8px] text-muted">Next</span>
                <Button
                  size="small"
                  icon={<PlayCircleOutlined />}
                  onClick={() => {
                    const record = cases.find((item) => item.id === run.caseId);
                    if (record) void execute(record);
                    else message.warning('关联用例已删除，无法重跑');
                  }}
                >
                  重跑
                </Button>
                <Button
                  size="small"
                  icon={<BookOutlined />}
                  onClick={() => {
                    if (onOpenKnowledge) onOpenKnowledge(runQuery(run), 'search');
                    else message.warning('当前页面无法跳转知识库');
                  }}
                >
                  查知识库
                </Button>
                <Button
                  size="small"
                  icon={<WarningOutlined />}
                  onClick={() => {
                    if (onOpenKnowledge) onOpenKnowledge(runQuery(run), 'errors');
                    else message.warning('当前页面无法跳转知识库');
                  }}
                >
                  处理错误签名
                </Button>
                <Button size="small" icon={<CopyOutlined />} onClick={copyDoctorPrompt}>
                  复制 api-doctor 提示
                </Button>
                <Button
                  size="small"
                  icon={<ApartmentOutlined />}
                  loading={impactLoading}
                  onClick={openRunImpact}
                >
                  影响面
                </Button>
                <Button
                  size="small"
                  icon={<ToolOutlined />}
                  loading={checksLoading}
                  onClick={openRunChecks}
                >
                  跑检查
                </Button>
              </div>
            )}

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

      <Drawer
        title="影响面"
        open={impactOpen}
        onClose={() => setImpactOpen(false)}
        width={720}
        zIndex={1200}
      >
        {impactLoading ? (
          <div className="flex items-center gap-3 py-10 text-muted">
            <Spin size="small" />
            <span className="text-[12px]">正在分析接口、页面和相似失败…</span>
          </div>
        ) : impact ? (
          <div className="space-y-4">
            <section>
              <div className="mb-2 text-[12px] font-medium">
                接口 · {impact.endpoints?.length ?? 0}
              </div>
              {(impact.endpoints?.length ?? 0) === 0 ? (
                <div className="rounded-lg border border-line bg-white/60 px-3 py-3 text-[11px] text-muted">
                  没有匹配到接口索引；可以先到知识库 → 接口索引重新扫描。
                </div>
              ) : (
                <div className="space-y-1.5">
                  {impact.endpoints?.map((endpoint, index) => (
                    <div
                      key={`${endpoint.method}:${endpoint.path}:${index}`}
                      className="flex flex-wrap items-center gap-2 rounded-lg border border-line bg-white/60 px-3 py-2"
                    >
                      <Tag variant="filled" color="blue" className="!m-0 !text-[10px]">
                        {endpoint.method || 'ANY'}
                      </Tag>
                      <span className="ab-code min-w-0 flex-1 break-all text-[11px]">
                        {endpoint.path || endpoint.operationId || '—'}
                      </span>
                      {endpoint.summary && (
                        <span className="text-[10px] text-muted">{endpoint.summary}</span>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </section>
            <section>
              <div className="mb-2 text-[12px] font-medium">
                调用页面 · {impact.pages?.length ?? 0}
              </div>
              {(impact.pages?.length ?? 0) === 0 ? (
                <div className="rounded-lg border border-line bg-white/60 px-3 py-3 text-[11px] text-muted">
                  没有匹配到页面或路由。
                </div>
              ) : (
                <div className="space-y-1.5">
                  {impact.pages?.map((page, index) => (
                    <div
                      key={`${page.pageFile}:${page.routePath}:${index}`}
                      className="rounded-lg border border-line bg-white/60 px-3 py-2"
                    >
                      <div className="ab-code break-all text-[11px]">
                        {page.pageFile || '—'}
                      </div>
                      <div className="mt-0.5 text-[10px] text-muted">
                        路由：{page.routePath || '全局组件'} {page.app ? `· ${page.app}` : ''}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>
            <section>
              <div className="mb-2 text-[12px] font-medium">
                相似失败 · {impact.similar?.length ?? 0}
              </div>
              {(impact.similar?.length ?? 0) === 0 ? (
                <div className="rounded-lg border border-line bg-white/60 px-3 py-3 text-[11px] text-muted">
                  知识库中没有相似失败。
                </div>
              ) : (
                <div className="space-y-1.5">
                  {impact.similar?.map((item, index) => (
                    <div
                      key={`${item.runId}:${index}`}
                      className="ab-code rounded-lg border border-line bg-white/60 px-3 py-2 text-[11px]"
                    >
                      {item.runId || '—'}
                      {typeof item.score === 'number' ? ` · ${item.score}` : ''}
                    </div>
                  ))}
                </div>
              )}
            </section>
          </div>
        ) : (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description={<span className="text-[12px] text-muted">没有分析结果</span>}
          />
        )}
      </Drawer>

      <Modal
        title="项目检查"
        open={checksOpen}
        onCancel={() => setChecksOpen(false)}
        footer={null}
        width={780}
        zIndex={1300}
      >
        {checksLoading ? (
          <div className="flex items-center gap-3 py-10 text-muted">
            <Spin size="small" />
            <span className="text-[12px]">正在读取 package.json 脚本…</span>
          </div>
        ) : !checksInfo ? (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description={<span className="text-[12px] text-muted">没有检查信息</span>}
          />
        ) : !checksInfo.hasPackageJson ? (
          <Alert
            type="warning"
            showIcon
            message="项目没有 package.json"
            description="ab-checks 只执行 package.json 中已有的脚本。"
          />
        ) : (
          <div className="space-y-3">
            <div className="text-[12px] text-muted">
              包管理器：<span className="ab-code">{checksInfo.manager}</span>
              {checksInfo.managerAvailable === false ? '（未检测到命令）' : ''}
            </div>
            {checksInfo.presets.length === 0 ? (
              <Alert
                type="info"
                showIcon
                message="没有可用的检查脚本"
                description={`未找到 lint / typecheck / type-check / build / test，当前脚本：${Object.keys(
                  checksInfo.scripts,
                ).join(', ') || '无'}`}
              />
            ) : (
              <div className="flex flex-wrap gap-2">
                {checksInfo.presets.map((preset) => (
                  <Button
                    key={preset}
                    size="small"
                    loading={checkingPreset === preset}
                    disabled={checkingPreset !== null && checkingPreset !== preset}
                    onClick={() => runPreset(preset)}
                  >
                    运行 {preset}
                  </Button>
                ))}
              </div>
            )}
            {checkResult && (
              <>
                <Alert
                  type={checkResult.ok ? 'success' : 'error'}
                  showIcon
                  message={`${checkResult.preset} · ${checkResult.ok ? '通过' : '失败'}`}
                  description={`${checkResult.command} · ${formatDuration(
                    checkResult.durationMs,
                  )} · exit ${checkResult.exitCode ?? '—'}`}
                />
                <pre className="max-h-[360px] overflow-auto rounded-lg border border-line bg-[#f8f5ec] p-3 text-[11px] leading-5">
                  {[checkResult.stdout, checkResult.stderr].filter(Boolean).join('\n') || '没有输出'}
                </pre>
              </>
            )}
          </div>
        )}
      </Modal>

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

      <Drawer
        title={historyCase ? `执行历史 · ${historyCase.name}` : '执行历史'}
        open={historyOpen}
        onClose={() => setHistoryOpen(false)}
        width={820}
        extra={
          <Button
            size="small"
            icon={<ReloadOutlined />}
            loading={historyLoading}
            disabled={!historyCase}
            onClick={() => {
              if (historyCase) void loadHistory(historyCase);
            }}
          >
            刷新
          </Button>
        }
      >
        {historyLoading ? (
          <div className="flex items-center gap-3 py-10 text-muted">
            <Spin size="small" />
            <span className="text-[12px]">正在读取执行历史…</span>
          </div>
        ) : historyRuns.length === 0 ? (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description={
              <span className="text-[12px] text-muted">
                这个用例还没有执行记录。点「立即执行」跑一次，记录会自动保存。
              </span>
            }
          />
        ) : (
          <Table<TestRunSummary>
            rowKey="id"
            dataSource={historyRuns}
            columns={historyColumns}
            pagination={false}
            size="middle"
            onRow={(record) => ({
              onDoubleClick: () => void openHistoryRun(record),
            })}
          />
        )}
      </Drawer>
    </div>
  );
}