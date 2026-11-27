import { useEffect, useState } from 'react';
import { App as AntApp, Button, ConfigProvider, Result, Spin, theme } from 'antd';
import zhCN from 'antd/locale/zh_CN';
import { bootstrap, type SessionBootstrap } from './api';
import Shell from './components/Shell';

const appTheme = {
  algorithm: theme.defaultAlgorithm,
  token: {
    colorPrimary: '#2c7a63',
    colorInfo: '#2c7a63',
    colorSuccess: '#2c7a63',
    colorWarning: '#b8792f',
    colorError: '#b04a3f',
    colorText: '#14211c',
    colorTextSecondary: '#5f6f68',
    colorBorder: '#ddd6c6',
    colorBorderSecondary: '#e9e3d5',
    colorBgContainer: '#fffdf7',
    colorBgElevated: '#fffdf7',
    colorFillAlter: '#f6f3ea',
    borderRadius: 8,
    controlHeight: 34,
    fontFamily:
      "'Segoe UI Variable Display', 'Segoe UI', 'Microsoft YaHei UI', 'Microsoft YaHei', system-ui, sans-serif",
  },
  components: {
    Button: { primaryShadow: 'none', defaultShadow: 'none', dangerShadow: 'none' },
    Table: {
      headerBg: '#f6f3ea',
      headerColor: '#5f6f68',
      rowHoverBg: '#faf7ef',
    },
    Drawer: { paddingLG: 24 },
    Segmented: { itemSelectedBg: '#ffffff' },
    Tag: { defaultBg: '#f4f1e7' },
  },
};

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
        {session ? (
          <Shell session={session} onSessionRefresh={() => setAttempt((n) => n + 1)} />
        ) : (
          <Boot error={error} onRetry={() => setAttempt((n) => n + 1)} />
        )}
      </AntApp>
    </ConfigProvider>
  );
}