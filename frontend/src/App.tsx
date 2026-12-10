import { useEffect, useRef, useState } from 'react';
import { App as AntApp, Button, ConfigProvider, Result, Spin, theme } from 'antd';
import zhCN from 'antd/locale/zh_CN';
import { bootstrap, type SessionBootstrap } from './api';
import Shell from './components/Shell';
import ErrorBoundary from './components/ErrorBoundary';

const appTheme = {
  algorithm: theme.darkAlgorithm,
  token: {
    colorPrimary: '#3f9d7f',
    colorInfo: '#3f9d7f',
    colorSuccess: '#57bf9c',
    colorWarning: '#d99a4e',
    colorError: '#e07364',
    colorText: '#e6efe9',
    colorTextSecondary: '#9aa9a2',
    colorBorder: '#2b352e',
    colorBorderSecondary: '#222b25',
    colorBgBase: '#0d1210',
    colorBgLayout: '#0d1210',
    colorBgContainer: '#141b17',
    colorBgElevated: '#18201b',
    colorFillAlter: '#1a221d',
    borderRadius: 8,
    controlHeight: 34,
    fontFamily:
      "'Segoe UI Variable Display', 'Segoe UI', 'Microsoft YaHei UI', 'Microsoft YaHei', system-ui, sans-serif",
  },
  components: {
    Button: { primaryShadow: 'none', defaultShadow: 'none', dangerShadow: 'none' },
    Table: {
      headerBg: '#18201b',
      headerColor: '#9aa9a2',
      rowHoverBg: '#1b241e',
      borderColor: '#263029',
    },
    Drawer: { paddingLG: 24 },
    Segmented: { itemSelectedBg: '#2b352e' },
    Tag: { defaultBg: '#1e2721' },
  },
};

function GlobalErrorReporter() {
  const { message } = AntApp.useApp();
  const last = useRef<{ key: string; at: number } | null>(null);

  useEffect(() => {
    const report = (key: string, text: string) => {
      const now = Date.now();
      if (last.current && last.current.key === key && now - last.current.at < 3000) {
        return;
      }
      last.current = { key, at: now };
      message.error(text);
    };
    const onError = (event: ErrorEvent) => {
      const text = event.message || '';
      if (!text || /ResizeObserver loop/i.test(text)) return;
      report(text, `运行错误：${text}`);
    };
    const onRejection = (event: PromiseRejectionEvent) => {
      const reason = event.reason as { message?: string } | string | undefined;
      const text =
        typeof reason === 'string'
          ? reason
          : reason?.message || String(reason ?? '未知异常');
      report(text, `未处理异常：${text}`);
    };
    window.addEventListener('error', onError);
    window.addEventListener('unhandledrejection', onRejection);
    return () => {
      window.removeEventListener('error', onError);
      window.removeEventListener('unhandledrejection', onRejection);
    };
  }, [message]);

  return null;
}

function Boot({ error, onRetry }: { error: string; onRetry: () => void }) {
  if (!error) {
    return (
      <div className="flex h-full items-center justify-center gap-3 text-muted">
        <Spin size="small" />
        <span>正在连接本地 OpenCode…</span>
      </div>
    );
  }
  return (
    <Result
      status="warning"
      title="连接 AgentBoard 后端失败"
      subTitle={error}
      extra={
        <Button type="primary" onClick={onRetry}>
          重试
        </Button>
      }
    />
  );
}

export default function App() {
  const [session, setSession] = useState<SessionBootstrap | null>(null);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let alive = true;
    setError('');
    bootstrap()
      .then((data) => {
        if (alive) setSession(data);
      })
      .catch((err: Error) => {
        if (alive) setError(err.message);
      });
    return () => {
      alive = false;
    };
  }, [attempt]);

  return (
    <ConfigProvider locale={zhCN} theme={appTheme}>
      <AntApp>
        <GlobalErrorReporter />
        <ErrorBoundary resetKey={session ? 'shell' : 'boot'}>
          {session ? (
            <Shell session={session} onSessionRefresh={() => setAttempt((n) => n + 1)} />
          ) : (
            <Boot error={error} onRetry={() => setAttempt((n) => n + 1)} />
          )}
        </ErrorBoundary>
      </AntApp>
    </ConfigProvider>
  );
}