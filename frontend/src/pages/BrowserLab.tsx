import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Alert,
  App as AntApp,
  Button,
  Checkbox,
  Collapse,
  Empty,
  Input,
  InputNumber,
  Progress,
  Segmented,
  Select,
  Tag,
  Tooltip,
} from 'antd';
import {
  CloseOutlined,
  ExperimentOutlined,
  ExportOutlined,
  FolderOpenOutlined,
  LockOutlined,
  StopOutlined,
  ThunderboltOutlined,
  UserOutlined,
} from '@ant-design/icons';
import type { SessionBootstrap } from '../api';
import { api, postJson } from '../api';
import type {
  BrowserEvent,
  BrowserScan,
  BrowserScanPage,
  BrowserStatus,
  TestCaseDraft,
} from '../types';
import PageHeader from '../components/PageHeader';
import { shortPath } from '../utils';

interface Props {
  session: SessionBootstrap;
  onCreateTestCase?: (draft: TestCaseDraft) => void;
}

const SIZES = [
  { value: '1440x900', label: '1440 × 900' },
  { value: '1920x1080', label: '1920 × 1080' },
  { value: '1280x800', label: '1280 × 800' },
  { value: '390x844', label: '390 × 844' },
];

const LEVEL_DOT: Record<string, string> = {
  error: 'bg-danger',
  warning: 'bg-amber',
  info: 'bg-accent',
  debug: 'bg-[#9aa8a1]',
};

const STATE_LABEL: Record<BrowserScan['state'], string> = {
  running: '巡检中',
  done: '已完成',
  error: '失败',
  cancelled: '已停止',
};

const STATE_COLOR: Record<BrowserScan['state'], string> = {
  running: 'processing',
  done: 'green',
  error: 'red',
  cancelled: 'default',
};

function timeOf(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleTimeString('zh-CN', { hour12: false });
}

function durationOf(ms: number | null | undefined): string {
  if (ms == null) return '—';
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(1)} s`;
}

function isOutdatedApiError(text: string): boolean {
  return /method not allowed|not found|接口不存在|^40[045]\b/i.test(text);
}

function httpTone(page: BrowserScanPage): string {
  if (page.status == null) return 'red';
  return page.status >= 400 ? 'red' : 'green';
}

function EventRow({ event }: { event: BrowserEvent }) {
  return (
    <div className="flex items-start gap-3 border-b border-line/70 px-3 py-2 last:border-b-0">
      <span
        className={`mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full ${LEVEL_DOT[event.level] ?? 'bg-[#9aa8a1]'}`}
      />
      <span className="ab-code w-[62px] shrink-0 text-[10px] text-muted">{timeOf(event.at)}</span>
      <span className="min-w-0 flex-1 break-words text-[12px] leading-5">{event.text}</span>
      <span className="mono-label shrink-0 text-[8px] text-muted">{event.kind}</span>
    </div>
  );
}

function EventPanel({
  title,
  events,
  empty,
}: {
  title: string;
  events: BrowserEvent[];
  empty: string;
}) {
  return (
    <div className="overflow-hidden rounded-lg border border-line bg-white/60">
      <div className="border-b border-line px-3 py-2 text-[11.5px] font-medium">{title}</div>
      <div className="max-h-[300px] overflow-auto">
        {events.length === 0 ? (
          <div className="px-3 py-8 text-center text-[11px] text-muted">{empty}</div>
        ) : (
          events.map((event, index) => (
            <EventRow key={`${event.at}-${index}`} event={event} />
          ))
        )}
      </div>
    </div>
  );
}

function ScanPageDetail({
  page,
  onCreateTestCase,
}: {
  page: BrowserScanPage;
  onCreateTestCase?: (page: BrowserScanPage) => void;
}) {
  const consoleEvents = useMemo(
    () => page.events.filter((event) => event.kind === 'console' || event.kind === 'pageerror'),
    [page.events],
  );
  const networkEvents = useMemo(
    () => page.events.filter((event) => event.kind === 'http' || event.kind === 'requestfailed'),
    [page.events],
  );

  return (
    <div className="space-y-3">
      {onCreateTestCase && (
        <div className="flex justify-end">
          <Button
            size="small"
            icon={<ExperimentOutlined />}
            onClick={() => onCreateTestCase(page)}
          >
            保存为测试用例
          </Button>
        </div>
      )}
      {page.error && (
        <Alert
          type="warning"
          showIcon
          message="页面加载或截图出现问题"
          description={<span className="text-[12px]">{page.error}</span>}
        />
      )}
      <div className="overflow-hidden rounded-lg border border-line bg-[#eae5d8]">
        {page.screenshot ? (
          <img src={page.screenshot.url} alt="接口报错页面截图" className="block h-auto w-full" />
        ) : (
          <div className="px-4 py-8 text-center text-[11.5px] leading-6 text-muted">
            {page.hasNetworkIssues
              ? '该页面有接口报错，但截图失败，请查看日志目录里的 scan.log。'
              : '该页面没有接口报错，按规则不保存截图。'}
          </div>
        )}
      </div>
      {page.screenshot && (
        <div className="ab-code text-[10px] text-muted">
          {page.screenshot.file} · {(page.screenshot.bytes / 1024).toFixed(0)} KB ·{' '}
          {page.screenshot.fullPage ? '整页截图' : '视口截图'}
        </div>
      )}
      <div className="grid gap-3 xl:grid-cols-2">
        <EventPanel
          title={`Console (${consoleEvents.length})`}
          events={consoleEvents}
          empty="没有 console / pageerror 输出"
        />
        <EventPanel
          title={`网络 (${networkEvents.length})`}
          events={networkEvents}
          empty="没有 4xx / 5xx 或失败请求"
        />
      </div>
    </div>
  );
}

function SummaryItem({
  label,
  value,
  tone = 'default',
}: {
  label: string;
  value: string | number;
  tone?: 'default' | 'danger' | 'accent';
}) {
  const color =
    tone === 'danger' ? 'text-danger' : tone === 'accent' ? 'text-accent' : 'text-ink';
  return (
    <div className="rounded-lg border border-line bg-white/55 px-3 py-2.5">
      <div className="mono-label text-[8px] text-muted">{label}</div>
      <div className={`mt-1 text-[16px] font-semibold leading-none ${color}`}>{value}</div>
    </div>
  );
}

export default function BrowserLab({ session, onCreateTestCase }: Props) {
  const { message } = AntApp.useApp();
  const [status, setStatus] = useState<BrowserStatus | null>(null);
  const [scan, setScan] = useState<BrowserScan | null>(null);
  const [url, setUrl] = useState('http://127.0.0.1:3000/');
  const [size, setSize] = useState('1440x900');
  const [projectId, setProjectId] = useState(
    session.activeProjectId || session.projects[0]?.id || '',
  );
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [maxPages, setMaxPages] = useState(30);
  const [onlyIssues, setOnlyIssues] = useState(false);
  const [openKeys, setOpenKeys] = useState<string[]>([]);
  const [busy, setBusy] = useState<'scan' | 'stop' | 'close' | null>(null);
  const [error, setError] = useState('');
  const [outdatedApi, setOutdatedApi] = useState('');

  const activeScanId = useRef('');
  const previousState = useRef<BrowserScan['state'] | ''>('');

  const refreshStatus = () => {
    api<BrowserStatus>('/browser/status')
      .then(setStatus)
      .catch(() => setStatus(null));
  };

  const loadScan = useCallback(
    async (silent = true) => {
      try {
        const data = await api<BrowserScan | null>('/browser/scan');
        setOutdatedApi('');
        if (data?.state === 'running' && !previousState.current) {
          previousState.current = 'running';
        }
        setScan(data);
      } catch (err) {
        const text = (err as Error).message;
        if (isOutdatedApiError(text)) {
          setOutdatedApi(
            '当前页面已经更新，但正在运行的 AgentBoard 后端还是旧版本，缺少自动巡检接口。请关闭 AgentBoard 窗口后重新运行 scripts\\client.ps1（或重启 8787 端口的后端进程）。',
          );
          return;
        }
        if (!silent) {
          message.error(text);
        }
      }
    },
    [message],
  );

  useEffect(() => {
    refreshStatus();
    void loadScan(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const ids = new Set(session.projects.map((project) => project.id));
    if (!projectId || !ids.has(projectId)) {
      setProjectId(session.activeProjectId || session.projects[0]?.id || '');
    }
  }, [projectId, session.activeProjectId, session.projects]);

  useEffect(() => {
    if (!scan || scan.id === activeScanId.current) return;
    activeScanId.current = scan.id;
    setOpenKeys([]);
  }, [scan]);

  useEffect(() => {
    if (scan?.state !== 'running') return;
    const timer = window.setInterval(() => {
      void loadScan(true);
    }, 1500);
    return () => window.clearInterval(timer);
  }, [scan?.state, loadScan]);

  useEffect(() => {
    if (!scan) return;
    const current = scan.state;
    const previous = previousState.current;
    previousState.current = current;
    if (previous !== 'running') return;
    if (current === 'done') {
      refreshStatus();
      const firstIssue = scan.pages.find((page) => page.hasIssues);
      if (firstIssue) setOpenKeys([firstIssue.url]);
      if (scan.issues > 0) {
        message.warning(`巡检完成：${scan.visited} 个页面，${scan.issues} 个异常`);
      } else {
        message.success(`巡检完成：${scan.visited} 个页面，没有发现问题`);
      }
    } else if (current === 'cancelled') {
      refreshStatus();
      message.info('巡检已停止');
    } else if (current === 'error') {
      refreshStatus();
      message.error(scan.error || '巡检失败');
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scan?.state]);

  const showPage = (page: BrowserScanPage) => !onlyIssues || page.hasIssues;
  const visiblePages = (scan?.pages ?? []).filter(showPage);
  const progress =
    scan && scan.total > 0 ? Math.min(100, Math.round((scan.visited / scan.total) * 100)) : 0;

  const startScan = async () => {
    if (!url.trim()) {
      message.warning('请填写要巡检的页面地址');
      return;
    }
    if (!projectId) {
      message.warning('请先选择报告保存到哪个项目');
      return;
    }
    const [width, height] = size.split('x').map(Number);
    setBusy('scan');
    setError('');
    try {
      const data = await postJson<BrowserScan>('/browser/scan', {
        url: url.trim(),
        projectId,
        username: username.trim(),
        password,
        width,
        height,
        fullPage: true,
        waitMs: 1000,
        maxPages,
      });
      previousState.current = data.state;
      setScan(data);
      setOutdatedApi('');
      setError('');
      refreshStatus();
      message.success('已开始自动巡检：自动登录 → 遍历同源页面 → 只截接口报错页面');
    } catch (err) {
      const text = (err as Error).message;
      if (isOutdatedApiError(text)) {
        setError('');
        setOutdatedApi(
          '当前页面已经更新，但正在运行的 AgentBoard 后端还是旧版本，缺少自动巡检接口。请关闭 AgentBoard 窗口后重新运行 scripts\\client.ps1（或重启 8787 端口的后端进程）。',
        );
      } else {
        setError(text);
      }
    } finally {
      setBusy(null);
    }
  };

  const stopScan = async () => {
    setBusy('stop');
    try {
      const data = await postJson<BrowserScan | null>('/browser/scan/stop', {});
      setScan(data);
      refreshStatus();
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const revealReport = async (kind: 'logs' | 'shots') => {
    if (!scan) return;
    try {
      await postJson(`/browser/scans/${scan.id}/reveal?kind=${kind}`, {});
    } catch (err) {
      message.error((err as Error).message);
    }
  };

  const close = async () => {
    setBusy('close');
    try {
      await postJson('/browser/close', {});
      setScan(null);
      setStatus(null);
      refreshStatus();
      message.success('浏览器已关闭');
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setBusy(null);
    }
  };

  return (
    <div>
      <PageHeader
        eyebrow="Browser lab"
        title="调试台"
        actions={
          <>
            <Tooltip title="外部浏览器窗口会单独弹出，这是预期行为">
              <Tag variant="filled" className="!m-0">
                edge · cdp :{session.browserPort}
              </Tag>
            </Tooltip>
            <Button icon={<CloseOutlined />} loading={busy === 'close'} onClick={close}>
              关闭浏览器
            </Button>
          </>
        }
      />

      {outdatedApi && (
        <Alert
          type="warning"
          showIcon
          className="mb-5"
          message="需要重启 AgentBoard 后端"
          description={outdatedApi}
        />
      )}

      {error && (
        <Alert
          type="error"
          showIcon
          className="mb-5"
          message="巡检启动失败"
          description={
            <div>
              <div>{error}</div>
              <div className="mt-1 text-[12px] text-muted">
                可在「设置」里确认 Edge 与视口配置，或检查 CDP 端口是否被占用。
              </div>
            </div>
          }
        />
      )}

      {session.projects.length === 0 && (
        <Alert
          type="warning"
          showIcon
          className="mb-5"
          message="还没有项目"
          description="请先到「项目」页添加本地项目。截图会保存到所选项目的 .agentboard/browser-lab/ 下，日志和报告会写入 AgentBoard 数据目录。"
        />
      )}

      <div className="ab-card mb-5 rounded-xl p-4">
        <div className="flex flex-wrap items-center gap-3">
          <Input
            value={url}
            onChange={(event) => setUrl(event.target.value)}
            onPressEnter={startScan}
            prefix={<span className="mono-label text-[9px] text-muted">URL</span>}
            placeholder="http://127.0.0.1:3000/"
            className="min-w-[280px] flex-1"
          />
          <Segmented value={size} onChange={(value) => setSize(String(value))} options={SIZES} />
          <Button
            type="primary"
            icon={<ThunderboltOutlined />}
            loading={busy === 'scan'}
            disabled={scan?.state === 'running'}
            onClick={startScan}
          >
            打开页面
          </Button>
        </div>

        <div className="mt-3 grid gap-3 border-t border-line pt-3 lg:grid-cols-[minmax(220px,1.3fr)_minmax(170px,1fr)_minmax(170px,1fr)_150px]">
          <Select
            value={projectId || undefined}
            onChange={(value) => setProjectId(value)}
            placeholder="选择项目（报告保存位置）"
            showSearch
            optionFilterProp="label"
            options={session.projects.map((project) => ({
              value: project.id,
              label: `${project.name} · ${shortPath(project.path, 1)}`,
            }))}
            notFoundContent="还没有项目，请先在「项目」页添加"
          />
          <Input
            value={username}
            onChange={(event) => setUsername(event.target.value)}
            prefix={<UserOutlined className="text-muted" />}
            placeholder="登录账号（可选）"
            autoComplete="off"
          />
          <Input.Password
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            prefix={<LockOutlined className="text-muted" />}
            placeholder="登录密码（可选）"
            autoComplete="new-password"
          />
          <InputNumber
            min={1}
            max={200}
            value={maxPages}
            onChange={(value) => setMaxPages(Number(value) || 30)}
            addonBefore="最多"
            addonAfter="页"
            className="w-full"
          />
        </div>
        <div className="mt-2 text-[10.5px] text-muted">
          账号和密码都填写后才会自动登录；留空则跳过登录。凭据只用于本次巡检，不落盘、不写日志。巡检只访问与入口同源的 http/https 页面。
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-line pt-3 text-[11px] text-muted">
          <span className="flex items-center gap-1.5">
            <span
              className={`h-1.5 w-1.5 rounded-full ${status?.running ? 'bg-accent' : status?.cdp ? 'bg-amber' : 'bg-[#c3bba8]'}`}
            />
            {status?.running ? '已连接页面' : status?.cdp ? 'CDP 就绪' : '浏览器未启动'}
          </span>
          {scan?.state === 'running' && (
            <span className="flex items-center gap-1.5 text-accent">
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-accent" />
              自动巡检进行中
            </span>
          )}
          {status?.url && (
            <span className="ab-code flex items-center gap-1 truncate text-accent" title={status.url}>
              <ExportOutlined /> {status.url}
            </span>
          )}
        </div>
      </div>

      {!scan ? (
        <div className="ab-card rounded-xl">
          <div className="flex flex-col items-center justify-center px-6 py-16 text-center">
            <div className="mb-5 grid h-14 w-14 place-items-center rounded-2xl border border-line bg-[#f8f5ec] text-[22px] text-accent">
              <ThunderboltOutlined />
            </div>
            <div className="text-[16px] font-semibold">选好项目，填上账号密码，然后打开页面</div>
            <p className="mb-6 mt-2 max-w-[620px] text-[12.5px] leading-6 text-muted">
              AgentBoard 会用 Edge 打开入口地址并自动登录，然后遍历同源链接；只有当页面出现接口报错时才截图。截图保存到所选项目的
              <span className="ab-code mx-1 rounded bg-[#f3efe4] px-1.5 py-0.5">
                .agentboard/browser-lab/
              </span>
              下，console、网络日志和报告写入 AgentBoard 数据目录的
              <span className="ab-code mx-1 rounded bg-[#f3efe4] px-1.5 py-0.5">
                logs/browser-lab/
              </span>
              下。
            </p>
            <div className="grid w-full max-w-[720px] gap-2 text-left sm:grid-cols-3">
              {[
                ['01', '选择项目', '报告落到对应项目目录'],
                ['02', '自动登录', '账号密码只用于本次巡检'],
                ['03', '收集证据', '只截接口报错页面'],
              ].map(([n, title, detail]) => (
                <div key={n} className="rounded-lg border border-line bg-white/50 px-3 py-3">
                  <div className="ab-code text-[10px] text-accent">{n}</div>
                  <div className="mt-1 text-[12.5px] font-medium">{title}</div>
                  <div className="text-[11px] text-muted">{detail}</div>
                </div>
              ))}
            </div>
          </div>
        </div>
      ) : (
        <div className="ab-card rounded-xl">
          <div className="border-b border-line px-5 py-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-[14px] font-semibold">巡检报告</span>
                  <Tag variant="filled" color={STATE_COLOR[scan.state]} className="!m-0">
                    {STATE_LABEL[scan.state]}
                  </Tag>
                  <Tag variant="filled" className="!m-0">
                    {scan.projectName}
                  </Tag>
                </div>
                <div className="ab-code mt-1 truncate text-[11px] text-muted" title={scan.url}>
                  {scan.url}
                </div>
                <div
                  className="ab-code mt-1 truncate text-[10px] text-muted"
                  title={scan.reportDir}
                >
                  日志目录：{scan.reportDir}
                </div>
                <div
                  className="ab-code mt-1 truncate text-[10px] text-muted"
                  title={scan.screenshotDir || ''}
                >
                  截图目录：{scan.screenshotDir || '—'}
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Button icon={<FolderOpenOutlined />} onClick={() => revealReport('logs')}>
                  打开日志目录
                </Button>
                <Button icon={<FolderOpenOutlined />} onClick={() => revealReport('shots')}>
                  打开截图目录
                </Button>
                {scan.state === 'running' && (
                  <Button
                    danger
                    icon={<StopOutlined />}
                    loading={busy === 'stop'}
                    onClick={stopScan}
                  >
                    停止巡检
                  </Button>
                )}
              </div>
            </div>

            <div className="mt-3 grid gap-2 sm:grid-cols-4">
              <SummaryItem label="已巡检" value={`${scan.visited}/${scan.total}`} />
              <SummaryItem
                label="异常页面"
                value={scan.issues}
                tone={scan.issues ? 'danger' : 'default'}
              />
              <SummaryItem label="接口异常" value={scan.networkErrors} />
              <SummaryItem label="Console error" value={scan.consoleErrors} />
            </div>

            {scan.state === 'running' && (
              <div className="mt-3">
                <Progress percent={progress} size="small" status="active" showInfo={false} />
                <div className="mt-1.5 truncate text-[11px] text-muted">
                  {scan.message}
                  {scan.currentUrl ? ` · ${scan.currentUrl}` : ''}
                </div>
              </div>
            )}

            {scan.login?.attempted && (
              <Alert
                className="mt-3"
                type={scan.login.ok ? 'success' : 'warning'}
                showIcon
                message={`自动登录：${scan.login.message}`}
              />
            )}
            {scan.error && (
              <Alert
                className="mt-3"
                type="error"
                showIcon
                message="巡检失败"
                description={<span className="text-[12px]">{scan.error}</span>}
              />
            )}
            {scan.state !== 'running' && (
              <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-[10.5px] text-muted">
                <span>开始 {timeOf(scan.startedAt)}</span>
                {scan.finishedAt && <span>结束 {timeOf(scan.finishedAt)}</span>}
                <span>耗时 {durationOf(scan.durationMs)}</span>
                <span>{scan.message}</span>
              </div>
            )}
          </div>

          <div className="px-5 py-4">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div className="text-[11.5px] text-muted">
                共 {scan.pages.length} 个页面；只有出现接口报错的页面会保存截图。
              </div>
              <Checkbox
                checked={onlyIssues}
                onChange={(event) => setOnlyIssues(event.target.checked)}
              >
                <span className="text-[12px]">仅看异常</span>
              </Checkbox>
            </div>

            {visiblePages.length === 0 ? (
              <Empty
                image={Empty.PRESENTED_IMAGE_SIMPLE}
                description={
                  <span className="text-[12px] text-muted">
                    {scan.state === 'running' ? '正在发现页面…' : '没有符合筛选条件的页面'}
                  </span>
                }
              />
            ) : (
              <Collapse
                activeKey={openKeys}
                onChange={(keys) => setOpenKeys(Array.isArray(keys) ? keys : [keys])}
                expandIconPosition="end"
                items={visiblePages.map((page) => ({
                  key: page.url,
                  label: (
                    <div className="flex min-w-0 flex-1 items-center gap-2.5 pr-1">
                      <Tag
                        variant="filled"
                        color={httpTone(page)}
                        className="!m-0 !min-w-[52px] !justify-center"
                      >
                        {page.status ?? 'ERR'}
                      </Tag>
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-[12.5px] font-medium">
                          {page.title || page.url}
                        </div>
                        <div className="ab-code truncate text-[10px] text-muted">{page.url}</div>
                      </div>
                      {page.consoleErrors > 0 && (
                        <Tag variant="filled" color="gold" className="!m-0 !text-[10px]">
                          {page.consoleErrors} console
                        </Tag>
                      )}
                      {page.apiErrors > 0 && (
                        <Tag variant="filled" color="red" className="!m-0 !text-[10px]">
                          {page.apiErrors} 接口
                        </Tag>
                      )}
                      <span className="ab-code hidden shrink-0 text-[10px] text-muted sm:inline">
                        {durationOf(page.durationMs)}
                      </span>
                      {page.screenshot ? (
                        <Tag variant="filled" color="green" className="!m-0 !text-[10px]">
                          已截图
                        </Tag>
                      ) : page.hasNetworkIssues ? (
                        <Tag variant="filled" color="red" className="!m-0 !text-[10px]">
                          截图失败
                        </Tag>
                      ) : null}
                    </div>
                  ),
                  children: (
                    <ScanPageDetail
                      page={page}
                      onCreateTestCase={
                        onCreateTestCase
                          ? (target) =>
                              onCreateTestCase({
                                projectId: scan.projectId,
                                name: target.title?.trim() || target.url,
                                url: target.url,
                                username: username.trim(),
                                password,
                                description: target.hasIssues
                                  ? `Browser Lab 巡检发现 ${target.apiErrors} 个接口报错、${target.consoleErrors} 个 console error。`
                                  : '',
                              })
                          : undefined
                      }
                    />
                  ),
                }))}
              />
            )}
          </div>
        </div>
      )}
    </div>
  );
}