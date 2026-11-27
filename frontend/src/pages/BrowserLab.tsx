import { useEffect, useMemo, useState } from 'react';
import {
  Alert,
  App as AntApp,
  Button,
  Empty,
  Input,
  Segmented,
  Tabs,
  Tag,
  Tooltip,
} from 'antd';
import {
  CameraOutlined,
  CloseOutlined,
  ExportOutlined,
  ThunderboltOutlined,
} from '@ant-design/icons';
import type { SessionBootstrap } from '../api';
import { api, postJson } from '../api';
import type { BrowserEvent, BrowserResult, BrowserStatus } from '../types';
import PageHeader from '../components/PageHeader';
import { shortPath } from '../utils';

interface Props {
  session: SessionBootstrap;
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

function timeOf(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleTimeString('zh-CN', { hour12: false });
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

export default function BrowserLab({ session }: Props) {
  const { message } = AntApp.useApp();
  const [status, setStatus] = useState<BrowserStatus | null>(null);
  const [result, setResult] = useState<BrowserResult | null>(null);
  const [url, setUrl] = useState('http://127.0.0.1:3000/');
  const [size, setSize] = useState('1440x900');
  const [busy, setBusy] = useState<'open' | 'shot' | 'close' | null>(null);
  const [error, setError] = useState('');

  const refreshStatus = () => {
    api<BrowserStatus>('/browser/status')
      .then(setStatus)
      .catch(() => setStatus(null));
  };

  useEffect(() => {
    refreshStatus();
  }, []);

  const events = result?.events ?? [];
  const consoleEvents = useMemo(
    () => events.filter((event) => event.kind === 'console' || event.kind === 'pageerror'),
    [events],
  );
  const networkEvents = useMemo(
    () => events.filter((event) => event.kind === 'http' || event.kind === 'requestfailed'),
    [events],
  );
  const errorCount = consoleEvents.filter((event) => event.level === 'error').length;
  const networkErrorCount = networkEvents.filter((event) => event.level === 'error').length;

  const open = async () => {
    if (!url.trim()) {
      message.warning('请填写要打开的页面地址');
      return;
    }
    const [width, height] = size.split('x').map(Number);
    setBusy('open');
    setError('');
    try {
      const data = await postJson<BrowserResult>('/browser/open', {
        url: url.trim(),
        width,
        height,
        fullPage: true,
        waitMs: 1200,
      });
      setResult(data);
      refreshStatus();
      if (data.warning) {
        message.warning(data.warning);
      } else if (data.ok) {
        message.success(`页面已打开 · HTTP ${data.status ?? '—'}`);
      } else {
        message.warning(`页面返回 HTTP ${data.status ?? '—'}`);
      }
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const snapshot = async () => {
    setBusy('shot');
    try {
      const data = await api<BrowserResult>('/browser/snapshot?fullPage=true', { method: 'POST' });
      setResult((prev) => ({ ...(prev ?? data), ...data }));
      refreshStatus();
      message.success('已重新截图');
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const close = async () => {
    setBusy('close');
    try {
      await postJson('/browser/close', {});
      setResult(null);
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
        description="用独立 profile 的 Microsoft Edge 打开页面；AgentBoard 通过 CDP 采集 console、失败请求和截图。"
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

      {error && (
        <Alert
          type="error"
          showIcon
          className="mb-5"
          message="浏览器启动或打开失败"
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

      <div className="ab-card mb-5 rounded-xl p-4">
        <div className="flex flex-wrap items-center gap-3">
          <Input
            value={url}
            onChange={(event) => setUrl(event.target.value)}
            onPressEnter={open}
            prefix={<span className="mono-label text-[9px] text-muted">URL</span>}
            placeholder="http://127.0.0.1:3000/"
            className="min-w-[280px] flex-1"
          />
          <Segmented value={size} onChange={(value) => setSize(String(value))} options={SIZES} />
          <Button
            type="primary"
            icon={<ThunderboltOutlined />}
            loading={busy === 'open'}
            onClick={open}
          >
            打开页面
          </Button>
          <Button
            icon={<CameraOutlined />}
            loading={busy === 'shot'}
            disabled={!status?.running && !result}
            onClick={snapshot}
          >
            重新截图
          </Button>
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-line pt-3 text-[11px] text-muted">
          <span className="flex items-center gap-1.5">
            <span
              className={`h-1.5 w-1.5 rounded-full ${status?.running ? 'bg-accent' : status?.cdp ? 'bg-amber' : 'bg-[#c3bba8]'}`}
            />
            {status?.running ? '已连接页面' : status?.cdp ? 'CDP 就绪' : '浏览器未启动'}
          </span>
          <span className="ab-code truncate" title={status?.executable ?? ''}>
            {status?.executable
              ? shortPath(status.executable, 2)
              : 'Microsoft Edge'}
          </span>
          <span className="ab-code">port {status?.port ?? session.browserPort}</span>
          <Tooltip title={status?.profileDir}>
            <span className="ab-code truncate">
              profile {status?.profileDir ? shortPath(status.profileDir, 2) : '—'}
            </span>
          </Tooltip>
          {result?.url && (
            <span
              className="ab-code flex items-center gap-1 truncate text-accent"
              title={result.url}
            >
              <ExportOutlined /> {result.url}
            </span>
          )}
        </div>
      </div>

      {!result ? (
        <div className="ab-card rounded-xl">
          <div className="flex flex-col items-center justify-center px-6 py-16 text-center">
            <div className="mb-5 grid h-14 w-14 place-items-center rounded-2xl border border-line bg-[#f8f5ec] text-[22px] text-accent">
              <ThunderboltOutlined />
            </div>
            <div className="text-[16px] font-semibold">先启动一个子应用，再把地址粘进来</div>
            <p className="mb-6 mt-2 max-w-[520px] text-[12.5px] leading-6 text-muted">
              自测按需启动，不用跑全部子项目。例如只起 main + bm：
              <span className="ab-code mx-1 rounded bg-[#f3efe4] px-1.5 py-0.5">
                pnpm dev:bw-cloud bm
              </span>
              ，然后把 Vite 输出的地址填入上方。
            </p>
            <div className="grid w-full max-w-[680px] gap-2 text-left sm:grid-cols-3">
              {[
                ['01', '起服务', 'main + 本次改动的子应用'],
                ['02', '打开页面', '外部 Edge 弹出并保留登录态'],
                ['03', '收证据', 'console / 4xx / 截图'],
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
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-3.5">
            <div className="min-w-0">
              <div className="truncate text-[14px] font-semibold">
                {result.title || '未命名页面'}
              </div>
              <div className="ab-code mt-0.5 truncate text-[11px] text-muted">{result.url}</div>
            </div>
            <div className="flex items-center gap-2">
              <Tag variant="filled" color={result.ok ? 'green' : 'red'} className="!m-0">
                HTTP {result.status ?? '—'}
              </Tag>
              <Tag variant="filled" color={errorCount ? 'red' : 'default'} className="!m-0">
                {errorCount} console error
              </Tag>
              <Tag
                variant="filled"
                color={networkErrorCount ? 'gold' : 'default'}
                className="!m-0"
              >
                {networkErrorCount} network 异常
              </Tag>
            </div>
          </div>

          <Tabs
            className="px-5 pt-2"
            items={[
              {
                key: 'shot',
                label: '截图',
                children: (
                  <div className="pb-5">
                    <div className="mb-2 flex items-center justify-between text-[11px] text-muted">
                      <span className="ab-code">
                        {result.screenshot.file} · {(result.screenshot.bytes / 1024).toFixed(0)} KB
                      </span>
                      <span>{result.screenshot.fullPage ? '整页截图' : '视口截图'}</span>
                    </div>
                    <div className="overflow-hidden rounded-lg border border-line bg-[#eae5d8]">
                      <img
                        src={result.screenshot.url}
                        alt="页面截图"
                        className="block h-auto w-full"
                      />
                    </div>
                  </div>
                ),
              },
              {
                key: 'console',
                label: `Console (${consoleEvents.length})`,
                children: (
                  <div className="max-h-[560px] overflow-auto rounded-lg border border-line bg-white/60">
                    {consoleEvents.length === 0 ? (
                      <Empty
                        image={Empty.PRESENTED_IMAGE_SIMPLE}
                        description={
                          <span className="text-[12px] text-muted">
                            没有 console / pageerror 输出
                          </span>
                        }
                      />
                    ) : (
                      consoleEvents.map((event, index) => (
                        <EventRow key={`${event.at}-${index}`} event={event} />
                      ))
                    )}
                  </div>
                ),
              },
              {
                key: 'network',
                label: `网络 (${networkEvents.length})`,
                children: (
                  <div className="max-h-[560px] overflow-auto rounded-lg border border-line bg-white/60">
                    {networkEvents.length === 0 ? (
                      <Empty
                        image={Empty.PRESENTED_IMAGE_SIMPLE}
                        description={
                          <span className="text-[12px] text-muted">
                            没有 4xx / 5xx 或失败请求
                          </span>
                        }
                      />
                    ) : (
                      networkEvents.map((event, index) => (
                        <EventRow key={`${event.at}-${index}`} event={event} />
                      ))
                    )}
                  </div>
                ),
              },
            ]}
          />
        </div>
      )}
    </div>
  );
}