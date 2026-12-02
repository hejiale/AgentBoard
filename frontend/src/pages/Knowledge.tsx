import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Alert,
  App as AntApp,
  Button,
  Descriptions,
  Drawer,
  Empty,
  Form,
  Input,
  Modal,
  Popconfirm,
  Select,
  Space,
  Spin,
  Switch,
  Table,
  Tabs,
  Tag,
  Tooltip,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import {
  ApiOutlined,
  BookOutlined,
  EditOutlined,
  ReloadOutlined,
  SearchOutlined,
  SettingOutlined,
  SyncOutlined,
} from '@ant-design/icons';
import type { SessionBootstrap } from '../api';
import { api, postJson, putJson } from '../api';
import type {
  KbAnnotation,
  KbApiConfig,
  KbApiEndpoint,
  KbApiSearchResult,
  KbApiStats,
  KbDocumentDetail,
  KbErrorSignature,
  KbSearchHit,
  KbSearchResult,
  KbStats,
  KbSyncResult,
} from '../types';
import PageHeader from '../components/PageHeader';
import StatCard from '../components/StatCard';
import { formatTime } from '../utils';

interface Props {
  session: SessionBootstrap;
  initialQuery?: { query: string; tab?: string } | null;
  onQueryConsumed?: () => void;
}

const SOURCE_LABELS: Record<string, string> = {
  test_case: '用例',
  test_run: '执行',
  annotation: '排查记录',
};

const SOURCE_COLORS: Record<string, string> = {
  test_case: 'blue',
  test_run: 'geekblue',
  annotation: 'purple',
};

const STATUS_LABELS: Record<string, string> = {
  passed: '通过',
  failed: '失败',
  error: '异常',
  running: '执行中',
  cancelled: '已停止',
  open: '待处理',
  known: '已知',
  fixed: '已修复',
};

const STATUS_COLORS: Record<string, string> = {
  passed: 'green',
  failed: 'red',
  error: 'red',
  running: 'processing',
  cancelled: 'default',
  open: 'orange',
  known: 'blue',
  fixed: 'green',
};

const NOTE_LABELS: Record<string, string> = {
  root_cause: '根因',
  fix: '修复',
  note: '备注',
};

const METHOD_COLORS: Record<string, string> = {
  GET: 'green',
  POST: 'blue',
  PUT: 'orange',
  PATCH: 'purple',
  DELETE: 'red',
};

function linesOf(values: string[] | undefined): string {
  return (values ?? []).join('\n');
}

function listOf(value: string | undefined): string[] {
  return String(value ?? '')
    .split(/[\n,，]/)
    .map((item) => item.trim())
    .filter((item, index, items) => item && items.indexOf(item) === index);
}

function Highlight({ text, query }: { text: string; query: string }) {
  const value = query.trim();
  if (!value) return <>{text}</>;
  const index = text.toLowerCase().indexOf(value.toLowerCase());
  if (index < 0) return <>{text}</>;
  return (
    <>
      {text.slice(0, index)}
      <mark className="rounded bg-amber/20 px-0.5 text-ink">
        {text.slice(index, index + value.length)}
      </mark>
      {text.slice(index + value.length)}
    </>
  );
}

function AnnotationList({ items }: { items: KbAnnotation[] }) {
  if (!items.length) {
    return <div className="text-[11px] text-muted">还没有排查记录。</div>;
  }
  return (
    <div className="space-y-2">
      {items.map((item) => (
        <div key={item.id} className="rounded-lg border border-line bg-white/60 px-3 py-2">
          <div className="flex flex-wrap items-center gap-2">
            <Tag variant="filled" className="!m-0 !text-[10px]">
              {NOTE_LABELS[item.kind] ?? item.kind}
            </Tag>
            <span className="ab-code text-[10px] text-muted">
              {item.author} · {formatTime(item.createdAt)}
            </span>
          </div>
          <div className="mt-1 whitespace-pre-wrap text-[12px]">{item.content}</div>
        </div>
      ))}
    </div>
  );
}

function ApiEndpointCard({ endpoint }: { endpoint: KbApiEndpoint }) {
  return (
    <div className="ab-card rounded-xl px-4 py-3">
      <div className="flex flex-wrap items-center gap-2">
        <Tag
          variant="filled"
          color={METHOD_COLORS[endpoint.method] ?? 'default'}
          className="!m-0 !text-[10px]"
        >
          {endpoint.method}
        </Tag>
        <span className="ab-code break-all text-[12px] font-semibold">
          {endpoint.path}
        </span>
        {endpoint.operationId && (
          <span className="ab-code text-[10px] text-muted">
            {endpoint.operationId}
          </span>
        )}
        {endpoint.summary && <span className="text-[12px]">{endpoint.summary}</span>}
        {endpoint.tags && (
          <Tag variant="filled" className="!m-0 !text-[10px]">
            {endpoint.tags}
          </Tag>
        )}
        <span className="text-[10px] text-muted">{endpoint.domain}</span>
        <span className="ml-auto text-[10px] text-muted">
          {endpoint.pageCount} 个页面
        </span>
      </div>
      <div className="mt-2 space-y-1.5">
        {endpoint.pages.slice(0, 6).map((page) => (
          <div
            key={`${endpoint.id}:${page.pageFile}:${page.routePath}`}
            className="flex flex-wrap items-center gap-2 text-[11px]"
          >
            <Tag
              variant="filled"
              color={page.routePath ? 'green' : 'default'}
              className="!m-0 !text-[10px]"
            >
              {page.routePath || '全局组件'}
            </Tag>
            <span className="ab-code break-all text-muted" title={page.evidence}>
              {page.pageFile}
            </span>
            <span className="text-[10px] text-muted">
              {page.confidence === 'high'
                ? '直接调用'
                : page.confidence === 'medium'
                  ? '间接引用'
                  : '弱关联'}
            </span>
          </div>
        ))}
        {endpoint.pages.length > 6 && (
          <div className="text-[10px] text-muted">
            还有 {endpoint.pages.length - 6} 个页面
          </div>
        )}
      </div>
    </div>
  );
}

export default function Knowledge({ session, initialQuery, onQueryConsumed }: Props) {
  const { message } = AntApp.useApp();
  const [stats, setStats] = useState<KbStats | null>(null);
  const [loading, setLoading] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [rebuilding, setRebuilding] = useState(false);
  const [projectFilter, setProjectFilter] = useState(session.activeProjectId || 'all');
  const [sourceType, setSourceType] = useState('all');
  const [statusFilter, setStatusFilter] = useState('all');
  const [query, setQuery] = useState('');
  const [searching, setSearching] = useState(false);
  const [result, setResult] = useState<KbSearchResult | null>(null);
  const [errors, setErrors] = useState<KbErrorSignature[]>([]);
  const [errorStatus, setErrorStatus] = useState('all');
  const [errorKeyword, setErrorKeyword] = useState('');
  const [tab, setTab] = useState('search');
  const [docOpen, setDocOpen] = useState(false);
  const [docLoading, setDocLoading] = useState(false);
  const [document, setDocument] = useState<KbDocumentDetail | null>(null);
  const [noteOpen, setNoteOpen] = useState(false);
  const [noteSaving, setNoteSaving] = useState(false);
  const [noteForm] = Form.useForm();
  const [editingError, setEditingError] = useState<KbErrorSignature | null>(null);
  const [errorForm] = Form.useForm();
  const [apiStats, setApiStats] = useState<KbApiStats | null>(null);
  const [apiConfig, setApiConfig] = useState<KbApiConfig | null>(null);
  const [apiDefaults, setApiDefaults] = useState<KbApiConfig | null>(null);
  const [apiEndpoints, setApiEndpoints] = useState<KbApiEndpoint[]>([]);
  const [apiQuery, setApiQuery] = useState('');
  const [apiMethod, setApiMethod] = useState('all');
  const [apiLoading, setApiLoading] = useState(false);
  const [apiScanning, setApiScanning] = useState(false);
  const [apiError, setApiError] = useState('');
  const [apiConfigOpen, setApiConfigOpen] = useState(false);
  const [apiForm] = Form.useForm();
  const autoScanRef = useRef<Set<string>>(new Set());

  const projectNames = useMemo(() => {
    const map = new Map<string, string>();
    session.projects.forEach((project) => map.set(project.id, project.name));
    return map;
  }, [session.projects]);

  const loadStats = () => {
    const query =
      projectFilter === 'all' ? '' : `?projectId=${encodeURIComponent(projectFilter)}`;
    return api<{ stats: KbStats }>(`/kb/stats${query}`)
      .then((data) => setStats(data.stats))
      .catch((err: Error) => message.error(err.message));
  };

  const search = (nextQuery = query) => {
    setSearching(true);
    const params = new URLSearchParams();
    if (nextQuery.trim()) params.set('q', nextQuery.trim());
    if (projectFilter !== 'all') params.set('projectId', projectFilter);
    if (sourceType !== 'all') params.set('sourceType', sourceType);
    if (statusFilter !== 'all') params.set('status', statusFilter);
    params.set('limit', '30');
    api<KbSearchResult>(`/kb/search?${params.toString()}`)
      .then((data) => setResult(data))
      .catch((err: Error) => message.error(err.message))
      .finally(() => setSearching(false));
  };

  const loadErrors = (overrides: { keyword?: string; status?: string } = {}) => {
    const params = new URLSearchParams();
    if (projectFilter !== 'all') params.set('projectId', projectFilter);
    const status = overrides.status ?? errorStatus;
    const keyword = overrides.keyword ?? errorKeyword;
    if (status !== 'all') params.set('status', status);
    if (keyword.trim()) params.set('q', keyword.trim());
    params.set('limit', '200');
    return api<{ errors: KbErrorSignature[] }>(`/kb/errors?${params.toString()}`)
      .then((data) => setErrors(data.errors))
      .catch((err: Error) => message.error(err.message));
  };

  const loadAll = () => {
    setLoading(true);
    Promise.all([loadStats(), loadErrors()])
      .then(() => search(query))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectFilter, errorStatus]);

  useEffect(() => {
    if (!initialQuery) return;
    if (initialQuery.tab === 'errors') {
      setTab('errors');
      setErrorKeyword(initialQuery.query);
      void loadErrors({ keyword: initialQuery.query });
    } else {
      setTab('search');
      setQuery(initialQuery.query);
      void search(initialQuery.query);
    }
    onQueryConsumed?.();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialQuery]);

  const fetchApiConfig = async (projectId: string) => {
    const data = await api<{
      config: KbApiConfig;
      defaults: KbApiConfig;
      stats: KbApiStats;
    }>(`/kb/api-index/config?projectId=${encodeURIComponent(projectId)}`);
    setApiConfig(data.config);
    setApiDefaults(data.defaults);
    setApiStats(data.stats);
    return data;
  };

  const searchApi = (
    projectId = projectFilter,
    q = apiQuery,
    method = apiMethod,
  ) => {
    if (projectId === 'all') return Promise.resolve();
    setApiLoading(true);
    const params = new URLSearchParams();
    if (q.trim()) params.set('q', q.trim());
    if (method !== 'all') params.set('method', method);
    params.set('limit', '200');
    return api<KbApiSearchResult>(
      `/kb/api-index/search?projectId=${encodeURIComponent(projectId)}&${params.toString()}`,
    )
      .then((data) => setApiEndpoints(data.endpoints))
      .catch((err: Error) => message.error(err.message))
      .finally(() => setApiLoading(false));
  };

  const scanApi = async (projectId = projectFilter, auto = false) => {
    if (projectId === 'all') {
      message.warning('请先选择一个项目');
      return;
    }
    setApiScanning(true);
    setApiError('');
    try {
      const data = await postJson<{
        ok: boolean;
        stats: { endpoints: number; mappedEndpoints: number; edges: number; pages: number };
      }>('/kb/api-index/scan', { projectId });
      if (data.ok && !auto) {
        message.success(
          `接口索引扫描完成：${data.stats.mappedEndpoints} 个接口有调用页面，${data.stats.edges} 条关联`,
        );
      }
      await fetchApiConfig(projectId);
      await searchApi(projectId);
    } catch (err) {
      const text = (err as Error).message;
      if (text.includes('接口索引没有解析到任何页面关联')) {
        // Known DLP / endpoint-security case: the packaged exe cannot read
        // source files. Keep the old index and do not surface a scary error.
        console.warn('[AgentBoard] API index scan skipped:', text);
      } else {
        setApiError(text);
        if (!auto) message.error(text);
      }
    } finally {
      setApiScanning(false);
    }
  };

  const loadApiTab = async (projectId: string) => {
    if (projectId === 'all') return;
    setApiLoading(true);
    try {
      const data = await fetchApiConfig(projectId);
      await searchApi(projectId);
      const last = data.stats.lastRun;
      const stale =
        !last || Date.now() - new Date(last.startedAt).getTime() > 10 * 60 * 1000;
      const blocked = last?.status === 'error';
      if (
        data.config.autoScan &&
        stale &&
        !blocked &&
        !autoScanRef.current.has(projectId)
      ) {
        autoScanRef.current.add(projectId);
        await scanApi(projectId, true);
      }
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setApiLoading(false);
    }
  };

  useEffect(() => {
    if (tab === 'api' && projectFilter !== 'all') {
      loadApiTab(projectFilter);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, projectFilter]);

  const fillApiForm = (config: KbApiConfig) => {
    apiForm.setFieldsValue({
      enabled: config.enabled,
      autoScan: config.autoScan,
      apiDirs: linesOf(config.apiDirs),
      pageDirs: linesOf(config.pageDirs),
      serviceDirs: linesOf(config.serviceDirs),
      swaggerDirs: linesOf(config.swaggerDirs),
      routerFiles: linesOf(config.routerFiles),
      exclude: linesOf(config.exclude),
    });
  };

  const openApiConfig = async () => {
    if (projectFilter === 'all') {
      message.warning('请先选择一个项目');
      return;
    }
    try {
      const data = await fetchApiConfig(projectFilter);
      fillApiForm(data.config);
      setApiConfigOpen(true);
    } catch (err) {
      message.error((err as Error).message);
    }
  };

  const saveApiConfig = async (values: Record<string, string | boolean>) => {
    if (projectFilter === 'all') return;
    const config: KbApiConfig = {
      enabled: Boolean(values.enabled),
      autoScan: Boolean(values.autoScan),
      apiDirs: listOf(String(values.apiDirs ?? '')),
      pageDirs: listOf(String(values.pageDirs ?? '')),
      serviceDirs: listOf(String(values.serviceDirs ?? '')),
      swaggerDirs: listOf(String(values.swaggerDirs ?? '')),
      routerFiles: listOf(String(values.routerFiles ?? '')),
      exclude: listOf(String(values.exclude ?? '')),
    };
    try {
      await putJson('/kb/api-index/config', { projectId: projectFilter, config });
      setApiConfig(config);
      setApiConfigOpen(false);
      message.success('接口索引配置已保存，开始扫描');
      await scanApi(projectFilter);
    } catch (err) {
      message.error((err as Error).message);
    }
  };

  const syncNow = async (full: boolean) => {
    const setter = full ? setRebuilding : setSyncing;
    setter(true);
    try {
      const data = await postJson<KbSyncResult>('/kb/sync', {
        projectId: projectFilter === 'all' ? null : projectFilter,
        full,
      });
      if (data.ok) {
        message.success(
          `${full ? '重建' : '同步'}完成：新增 ${data.indexed}，跳过 ${data.skipped}`,
        );
      } else {
        message.warning(`同步完成，但有 ${data.failed} 条失败`);
      }
      if (data.errors.length) {
        Modal.warning({
          title: '部分记录未能入库',
          content: (
            <div className="max-h-[300px] overflow-auto text-[11px]">
              {data.errors.map((item) => (
                <div key={item}>{item}</div>
              ))}
            </div>
          ),
        });
      }
      setStats(data.stats);
      await Promise.all([search(query), loadErrors()]);
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setter(false);
    }
  };

  const openDocument = async (docId: string) => {
    setDocOpen(true);
    setDocLoading(true);
    try {
      const data = await api<{ document: KbDocumentDetail }>(
        `/kb/documents/${encodeURIComponent(docId)}`,
      );
      setDocument(data.document);
    } catch (err) {
      setDocument(null);
      message.error((err as Error).message);
    } finally {
      setDocLoading(false);
    }
  };

  const openErrorEditor = (record: KbErrorSignature) => {
    setEditingError(record);
    errorForm.setFieldsValue({
      status: record.status,
      rootCause: record.rootCause,
      fix: record.fix,
    });
  };

  const saveError = async (values: Record<string, string>) => {
    if (!editingError) return;
    try {
      await putJson(`/kb/errors/${editingError.id}`, values);
      message.success('错误知识已更新');
      setEditingError(null);
      await loadErrors();
      await loadStats();
    } catch (err) {
      message.error((err as Error).message);
    }
  };

  const openNote = () => {
    noteForm.resetFields();
    noteForm.setFieldsValue({ kind: 'note', content: '' });
    setNoteOpen(true);
  };

  const saveNote = async (values: { kind: string; content: string }) => {
    if (!document) return;
    setNoteSaving(true);
    try {
      await postJson('/kb/annotations', {
        runId: document.sourceRef,
        kind: values.kind,
        content: values.content,
      });
      message.success('排查记录已写入知识库');
      setNoteOpen(false);
      await openDocument(document.id);
      await Promise.all([search(query), loadErrors(), loadStats()]);
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setNoteSaving(false);
    }
  };

  const errorColumns: ColumnsType<KbErrorSignature> = [
    {
      title: '次数',
      dataIndex: 'occurrences',
      width: 86,
      render: (value: number, record) => (
        <div>
          <div className="text-[14px] font-semibold">{value}</div>
          <div className="mt-0.5 text-[10px] text-muted">{record.runCount} 次执行</div>
        </div>
      ),
    },
    {
      title: '类型',
      key: 'kind',
      width: 100,
      render: (_value, record) => (
        <div className="flex flex-col items-start gap-1">
          <Tag variant="filled" className="!m-0 !text-[10px]">
            {record.kind}
          </Tag>
          <Tag
            variant="filled"
            color={record.level === 'error' ? 'red' : 'orange'}
            className="!m-0 !text-[10px]"
          >
            {record.level}
          </Tag>
        </div>
      ),
    },
    {
      title: '错误签名',
      dataIndex: 'text',
      render: (value: string, record) => (
        <div className="min-w-0">
          <div className="break-words text-[12px]">{value}</div>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-[10px] text-muted">
            {record.action && <span className="ab-code">action={record.action}</span>}
            {record.selector && (
              <span className="ab-code truncate" title={record.selector}>
                selector={record.selector}
              </span>
            )}
            {record.pageUrl && (
              <span className="ab-code truncate" title={record.pageUrl}>
                {record.pageUrl}
              </span>
            )}
            {record.verifiedRunId && (
              <span className="ab-code truncate text-accent" title={record.verifiedRunId}>
                verified={record.verifiedRunId}
              </span>
            )}
          </div>
        </div>
      ),
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 90,
      render: (value: string) => (
        <Tag variant="filled" color={STATUS_COLORS[value] ?? 'default'} className="!m-0 !text-[10px]">
          {STATUS_LABELS[value] ?? value}
        </Tag>
      ),
    },
    {
      title: '最近出现',
      dataIndex: 'lastSeenAt',
      width: 120,
      render: (value: string) => (
        <span className="ab-code text-[10px] text-muted">{formatTime(value)}</span>
      ),
    },
    {
      title: '',
      key: 'actions',
      width: 64,
      align: 'right',
      render: (_value, record) => (
        <Tooltip title="记录根因 / 修复">
          <Button
            size="small"
            type="text"
            icon={<EditOutlined />}
            onClick={() => openErrorEditor(record)}
          />
        </Tooltip>
      ),
    },
  ];

  const hits = result?.hits ?? [];
  const resultQuery = result?.query ?? '';

  return (
    <div>
      <PageHeader
        eyebrow="Knowledge base"
        title="知识库"
        description="把测试用例与执行记录蒸馏成可检索的证据。原始日志仍保留在执行记录里，这里只存步骤、错误签名、截图指针和排查结论。"
        actions={
          <>
            <Button icon={<ReloadOutlined />} onClick={loadAll} loading={loading}>
              刷新
            </Button>
            <Button
              icon={<SyncOutlined />}
              onClick={() => syncNow(false)}
              loading={syncing}
              disabled={rebuilding}
            >
              同步
            </Button>
            <Popconfirm
              title="重建知识库索引？"
              description="会清空当前项目的 KB 文档和片段，再从执行记录重新生成。原始日志不会删除。"
              okText="重建"
              cancelText="取消"
              okButtonProps={{ danger: true }}
              onConfirm={() => syncNow(true)}
            >
              <Button danger loading={rebuilding} disabled={syncing}>
                重建索引
              </Button>
            </Popconfirm>
          </>
        }
      />

      <div className="mb-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Documents / Chunks"
          value={stats?.documents ?? '—'}
          hint={`${stats?.chunks ?? 0} 个可检索片段`}
        />
        <StatCard
          label="Test Runs"
          value={stats?.runs ?? '—'}
          hint={`分词器 ${stats?.tokenizer ?? '—'} · 上次同步 ${formatTime(stats?.lastSyncAt ?? '')}`}
        />
        <StatCard
          label="Open Errors"
          value={stats?.openErrors ?? '—'}
          hint="未标记为已知 / 已修复的错误签名"
          tone="amber"
        />
        <StatCard
          label="Annotations"
          value={stats?.annotations ?? '—'}
          hint="人工确认的根因、修复与备注"
          tone="accent"
        />
      </div>

      <div className="ab-card mb-4 flex flex-wrap items-center gap-3 rounded-xl px-4 py-3">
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
        <Select
          value={sourceType}
          onChange={setSourceType}
          className="min-w-[140px]"
          options={[
            { value: 'all', label: '全部来源' },
            { value: 'test_run', label: '执行记录' },
            { value: 'test_case', label: '测试用例' },
            { value: 'annotation', label: '排查记录' },
          ]}
        />
        <Select
          value={statusFilter}
          onChange={setStatusFilter}
          className="min-w-[130px]"
          options={[
            { value: 'all', label: '全部状态' },
            { value: 'failed', label: '失败' },
            { value: 'error', label: '异常' },
            { value: 'passed', label: '通过' },
          ]}
        />
        <Input.Search
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          onSearch={(value) => search(value)}
          placeholder="搜索错误、步骤、页面、根因…"
          allowClear
          enterButton={<SearchOutlined />}
          className="max-w-[420px]"
          loading={searching}
        />
        <span className="text-[11px] text-muted">
          {result ? `${result.count} 个片段 · ${result.mode}` : '尚未检索'}
        </span>
      </div>

      <Tabs
        activeKey={tab}
        onChange={setTab}
        items={[
          {
            key: 'search',
            label: `检索${result ? ` · ${result.count}` : ''}`,
            children: (
              <div className="space-y-2">
                {searching && hits.length === 0 ? (
                  <div className="ab-card flex items-center justify-center gap-3 rounded-xl py-16 text-muted">
                    <Spin size="small" /> 正在检索知识库…
                  </div>
                ) : hits.length === 0 ? (
                  <div className="ab-card rounded-xl py-12">
                    <Empty
                      image={Empty.PRESENTED_IMAGE_SIMPLE}
                      description={
                        <span className="text-[12px] text-muted">
                          没有命中。先同步执行记录，或换一个关键词。
                        </span>
                      }
                    >
                      <Button
                        type="primary"
                        icon={<BookOutlined />}
                        onClick={() => syncNow(false)}
                      >
                        同步已有执行记录
                      </Button>
                    </Empty>
                  </div>
                ) : (
                  hits.map((hit: KbSearchHit) => (
                    <button
                      key={`${hit.documentId}:${hit.chunkId}`}
                      type="button"
                      onClick={() => openDocument(hit.documentId)}
                      className="ab-card block w-full cursor-pointer rounded-xl px-4 py-3 text-left transition-colors hover:border-accent/40 hover:bg-[#fbf9f2]"
                    >
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-[13px] font-semibold">{hit.title}</span>
                        <Tag
                          variant="filled"
                          color={SOURCE_COLORS[hit.sourceType] ?? 'default'}
                          className="!m-0 !text-[10px]"
                        >
                          {SOURCE_LABELS[hit.sourceType] ?? hit.sourceType}
                        </Tag>
                        {hit.status && (
                          <Tag
                            variant="filled"
                            color={STATUS_COLORS[hit.status] ?? 'default'}
                            className="!m-0 !text-[10px]"
                          >
                            {STATUS_LABELS[hit.status] ?? hit.status}
                          </Tag>
                        )}
                        <span className="ab-code text-[10px] text-muted">{hit.citation}</span>
                        <span className="ab-code text-[10px] text-muted">
                          score {hit.score.toFixed(3)}
                        </span>
                      </div>
                      <div className="mt-2 text-[12px] leading-5 text-ink/90">
                        <Highlight text={hit.snippet} query={resultQuery} />
                      </div>
                      <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[10px] text-muted">
                        {hit.heading && <span>#{hit.heading}</span>}
                        {hit.stepAction && <span className="ab-code">step={hit.stepAction}</span>}
                        {hit.pageUrl && <span className="ab-code truncate">{hit.pageUrl}</span>}
                      </div>
                    </button>
                  ))
                )}
              </div>
            ),
          },
          {
            key: 'errors',
            label: `错误签名 · ${errors.length}`,
            children: (
              <div className="ab-card rounded-xl px-3">
                <div className="flex flex-wrap items-center gap-2 border-b border-line px-1 py-2">
                  <Input.Search
                    value={errorKeyword}
                    onChange={(event) => setErrorKeyword(event.target.value)}
                    onSearch={() => loadErrors()}
                    placeholder="搜索错误文本 / 选择器"
                    allowClear
                    className="max-w-[320px]"
                  />
                  <Select
                    value={errorStatus}
                    onChange={setErrorStatus}
                    className="min-w-[130px]"
                    options={[
                      { value: 'all', label: '全部状态' },
                      { value: 'open', label: '待处理' },
                      { value: 'known', label: '已知' },
                      { value: 'fixed', label: '已修复' },
                    ]}
                  />
                  <span className="text-[11px] text-muted">
                    同一错误会跨执行聚合，次数不会因重复同步而叠加。
                  </span>
                </div>
                {errors.length === 0 ? (
                  <div className="py-10 text-center text-[12px] text-muted">
                    还没有错误签名。运行一次测试用例后会自动汇入。
                  </div>
                ) : (
                  <Table<KbErrorSignature>
                    rowKey="id"
                    dataSource={errors}
                    columns={errorColumns}
                    loading={loading}
                    pagination={false}
                    size="small"
                    tableLayout="fixed"
                    scroll={{ x: 1000 }}
                  />
                )}
              </div>
            ),
          },
        {
            key: 'api',
            label: `接口索引${apiStats ? ` · ${apiStats.endpoints}` : ''}`,
            children:
              projectFilter === 'all' ? (
                <Alert
                  type="info"
                  showIcon
                  message="先选择一个项目"
                  description="接口索引按项目扫描 src/api、页面目录和路由文件，用来把接口反查到调用页面。"
                />
              ) : (
                <div className="space-y-3">
                  <div className="ab-card flex flex-wrap items-center gap-2 rounded-xl px-4 py-3">
                    <Input.Search
                      value={apiQuery}
                      onChange={(event) => setApiQuery(event.target.value)}
                      onSearch={(value) => searchApi(projectFilter, value, apiMethod)}
                      placeholder="粘贴接口路径 / 完整 URL / operationId…"
                      allowClear
                      enterButton={<SearchOutlined />}
                      className="max-w-[380px]"
                      loading={apiLoading}
                    />
                    <Select
                      value={apiMethod}
                      onChange={(value) => {
                        setApiMethod(value);
                        searchApi(projectFilter, apiQuery, value);
                      }}
                      className="min-w-[110px]"
                      options={[
                        { value: 'all', label: '全部方法' },
                        { value: 'GET', label: 'GET' },
                        { value: 'POST', label: 'POST' },
                        { value: 'PUT', label: 'PUT' },
                        { value: 'PATCH', label: 'PATCH' },
                        { value: 'DELETE', label: 'DELETE' },
                      ]}
                    />
                    <Button
                      icon={<SyncOutlined />}
                      loading={apiScanning}
                      onClick={() => scanApi()}
                    >
                      重新扫描
                    </Button>
                    <Button icon={<SettingOutlined />} onClick={openApiConfig}>
                      配置
                    </Button>
                    <span className="text-[11px] text-muted">
                      {apiStats
                        ? `${apiStats.mappedEndpoints} 个有页面 · ${apiStats.endpoints} 个接口 · ${apiStats.edges} 条页面关联 · ${apiStats.pages} 个页面`
                        : '尚未扫描'}
                      {apiConfig?.autoScan ? ' · 自动扫描已开启' : ' · 自动扫描已关闭'}
                    </span>
                  </div>

                  {apiError && (
                    <Alert
                      type="warning"
                      showIcon
                      closable
                      onClose={() => setApiError('')}
                      message="接口索引未更新"
                      description={apiError}
                    />
                  )}

                  {apiScanning && (
                    <Alert
                      type="info"
                      showIcon
                      message="正在扫描项目源码…"
                      description="解析 Swagger / service / api / pages / router；首次扫描可能需要几秒到十几秒。"
                    />
                  )}

                  {apiLoading && !apiScanning && apiEndpoints.length === 0 ? (
                    <div className="ab-card flex items-center justify-center gap-3 rounded-xl py-16 text-muted">
                      <Spin size="small" /> 正在读取接口索引…
                    </div>
                  ) : apiEndpoints.length === 0 ? (
                    <div className="ab-card rounded-xl py-12">
                      <Empty
                        image={Empty.PRESENTED_IMAGE_SIMPLE}
                        description={
                          <span className="text-[12px] text-muted">
                            还没有接口索引。扫描后这里会显示接口和调用它的页面。
                          </span>
                        }
                      >
                        <Button
                          type="primary"
                          icon={<ApiOutlined />}
                          loading={apiScanning}
                          onClick={() => scanApi()}
                        >
                          扫描当前项目
                        </Button>
                      </Empty>
                    </div>
                  ) : (
                    apiEndpoints.map((endpoint) => (
                      <ApiEndpointCard key={endpoint.id} endpoint={endpoint} />
                    ))
                  )}
                </div>
              ),
          },
        ]}
      />

      <Drawer
        title={document ? document.title : '知识库文档'}
        open={docOpen}
        onClose={() => setDocOpen(false)}
        width={880}
        destroyOnHidden
        extra={
          document?.sourceType === 'test_run' ? (
            <Button type="primary" onClick={openNote}>
              添加排查记录
            </Button>
          ) : null
        }
      >
        {docLoading ? (
          <div className="flex justify-center py-16">
            <Spin />
          </div>
        ) : document ? (
          <div className="space-y-4">
            <Descriptions size="small" column={2} bordered>
              <Descriptions.Item label="来源">
                <Space size={4}>
                  <Tag
                    variant="filled"
                    color={SOURCE_COLORS[document.sourceType] ?? 'default'}
                    className="!m-0 !text-[10px]"
                  >
                    {SOURCE_LABELS[document.sourceType] ?? document.sourceType}
                  </Tag>
                  <span className="ab-code text-[11px]">{document.sourceRef}</span>
                </Space>
              </Descriptions.Item>
              <Descriptions.Item label="项目">
                {projectNames.get(document.projectId) ?? document.projectId}
              </Descriptions.Item>
              <Descriptions.Item label="状态">
                {document.status ? (
                  <Tag
                    variant="filled"
                    color={STATUS_COLORS[document.status] ?? 'default'}
                    className="!m-0 !text-[10px]"
                  >
                    {STATUS_LABELS[document.status] ?? document.status}
                  </Tag>
                ) : (
                  '—'
                )}
              </Descriptions.Item>
              <Descriptions.Item label="更新时间">
                {formatTime(document.updatedAt)}
              </Descriptions.Item>
              <Descriptions.Item label="页面 URL" span={2}>
                <span className="ab-code break-all text-[11px]">
                  {document.pageUrl || '—'}
                </span>
              </Descriptions.Item>
            </Descriptions>

            <div>
              <div className="mono-label mb-2 text-[9px] text-muted">Evidence</div>
              <pre className="ab-code max-h-[420px] overflow-auto rounded-lg border border-line bg-[#f8f5ec] p-3 text-[11.5px] leading-5 whitespace-pre-wrap">
                {document.content}
              </pre>
            </div>

            <div>
              <div className="mono-label mb-2 text-[9px] text-muted">
                Annotations · {document.annotations.length}
              </div>
              <AnnotationList items={document.annotations} />
            </div>
          </div>
        ) : (
          <Alert type="warning" showIcon message="文档不存在或已删除" />
        )}
      </Drawer>

      <Modal
        title="添加排查记录"
        open={noteOpen}
        onCancel={() => setNoteOpen(false)}
        onOk={() => noteForm.submit()}
        okText="写入知识库"
        confirmLoading={noteSaving}
        destroyOnHidden
      >
        <Form form={noteForm} layout="vertical" onFinish={saveNote}>
          <Form.Item label="类型" name="kind" rules={[{ required: true }]}>
            <Select
              options={[
                { value: 'root_cause', label: '根因' },
                { value: 'fix', label: '修复方式' },
                { value: 'note', label: '备注' },
              ]}
            />
          </Form.Item>
          <Form.Item
            label="内容"
            name="content"
            rules={[{ required: true, message: '请填写排查结论' }]}
          >
            <Input.TextArea
              rows={5}
              placeholder="例如：createApp 在读取 name 前没有判空，接口 500 后被跳转打断。"
              maxLength={10000}
              showCount
            />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title="错误签名"
        open={editingError !== null}
        onCancel={() => setEditingError(null)}
        onOk={() => errorForm.submit()}
        okText="保存"
        destroyOnHidden
      >
        {editingError && (
          <div className="mb-4 rounded-lg border border-line bg-white/60 px-3 py-2">
            <div className="break-words text-[12px]">{editingError.text}</div>
            <div className="mt-1 flex flex-wrap gap-2 text-[10px] text-muted">
              <span>出现 {editingError.occurrences} 次</span>
              <span>{editingError.runCount} 次执行</span>
              {editingError.selector && (
                <span className="ab-code">selector={editingError.selector}</span>
              )}
            </div>
          </div>
        )}
        <Form form={errorForm} layout="vertical" onFinish={saveError}>
          <Form.Item label="状态" name="status">
            <Select
              options={[
                { value: 'open', label: '待处理' },
                { value: 'known', label: '已知' },
                { value: 'fixed', label: '已修复' },
              ]}
            />
          </Form.Item>
          <Form.Item label="根因" name="rootCause">
            <Input.TextArea rows={3} placeholder="确认后的根因，会进入知识库检索" />
          </Form.Item>
          <Form.Item label="修复方式" name="fix">
            <Input.TextArea rows={3} placeholder="修复方式或规避建议" />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title="接口索引配置"
        open={apiConfigOpen}
        onCancel={() => setApiConfigOpen(false)}
        width={760}
        destroyOnHidden
        footer={[
          <Button
            key="defaults"
            onClick={() => {
              if (apiDefaults) fillApiForm(apiDefaults);
            }}
          >
            恢复默认
          </Button>,
          <Button key="cancel" onClick={() => setApiConfigOpen(false)}>
            取消
          </Button>,
          <Button key="ok" type="primary" onClick={() => apiForm.submit()}>
            保存并扫描
          </Button>,
        ]}
      >
        <Alert
          type="info"
          showIcon
          className="mb-4"
          message="按项目扫描，不改动项目源码"
          description="默认配置覆盖 bw-web monorepo（apps/*/src/api + packages/network）。单项目可改成 src/api、src/pages、src/router。每行一个 glob。"
        />
        <Form form={apiForm} layout="vertical" onFinish={saveApiConfig}>
          <div className="grid grid-cols-2 gap-3">
            <Form.Item
              label="启用接口索引"
              name="enabled"
              valuePropName="checked"
            >
              <Switch />
            </Form.Item>
            <Form.Item
              label="进入项目时自动扫描"
              name="autoScan"
              valuePropName="checked"
            >
              <Switch />
            </Form.Item>
          </div>

          <Form.Item
            label="API 包装目录"
            name="apiDirs"
            extra="通常放 src/api，里面的函数会再调用 network service。"
          >
            <Input.TextArea rows={2} className="ab-code" />
          </Form.Item>
          <Form.Item
            label="页面 / 组件目录"
            name="pageDirs"
            extra="扫描这些文件里对 @/api 的 import，并向上归到路由页面。"
          >
            <Input.TextArea rows={2} className="ab-code" />
          </Form.Item>
          <Form.Item
            label="Service 定义目录"
            name="serviceDirs"
            extra="没有 Swagger 时，从 @request METHOD:/path 解析接口。"
          >
            <Input.TextArea rows={2} className="ab-code" />
          </Form.Item>
          <Form.Item
            label="Swagger / OpenAPI 目录"
            name="swaggerDirs"
            extra="优先从 swagger.json 读取 method / path / operationId / summary。"
          >
            <Input.TextArea rows={2} className="ab-code" />
          </Form.Item>
          <Form.Item
            label="路由文件"
            name="routerFiles"
            extra="用于把页面文件映射到可访问的 URL。"
          >
            <Input.TextArea rows={2} className="ab-code" />
          </Form.Item>
          <Form.Item label="排除目录" name="exclude">
            <Input.TextArea rows={2} className="ab-code" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
