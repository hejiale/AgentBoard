import { useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import {
  AppstoreOutlined,
  BookOutlined,
  ExperimentOutlined,
  FileTextOutlined,
  FolderOpenOutlined,
  HistoryOutlined,
  MedicineBoxOutlined,
  MessageOutlined,
  ReloadOutlined,
  RobotOutlined,
  SettingOutlined,
  SyncOutlined,
} from '@ant-design/icons';
import { Button, Tooltip } from 'antd';
import type { SessionBootstrap } from '../api';
import type { RouteKey } from '../routes';
import Overview from '../pages/Overview';
import Projects from '../pages/Projects';
import Sync from '../pages/Sync';
import Agents from '../pages/Agents';
import Skills from '../pages/Skills';
import BrowserLab from '../pages/BrowserLab';
import TestCases from '../pages/TestCases';
import Knowledge from '../pages/Knowledge';
import Prompts from '../pages/Prompts';
import Doctor from '../pages/Doctor';
import History from '../pages/History';
import SettingsDrawer from './SettingsDrawer';

const ROUTES: Record<RouteKey, { label: string; hint: string; sub: string }> = {
  overview: { label: '概览', hint: 'STATUS', sub: '本机 OpenCode 与工作台状态' },
  projects: { label: '项目', hint: 'WORKSPACES', sub: '多个项目目录与当前项目' },
  sync: { label: '同步', hint: 'PROJECT SYNC', sub: '把项目内 Agent / Skill 同步到项目备份' },
  agents: { label: 'Agents', hint: 'MARKDOWN', sub: '生成、编辑并校验 Agent 文件' },
  skills: { label: 'Skills', hint: 'SKILL.MD', sub: '全局与项目级 Skill' },
  prompts: { label: 'Prompts', hint: 'SNIPPETS · COMMANDS', sub: '提示词片段、命令与版本' },
  browser: { label: '调试台', hint: 'EDGE · CDP', sub: '自动登录并巡检页面，接口报错才截图' },
  tests: { label: '测试用例', hint: 'TEST CASES', sub: '按项目维护用例与执行流程' },
  knowledge: { label: '知识库', hint: 'KB · SQLITE', sub: '执行记录、错误签名与检索测试台' },
  history: { label: '历史', hint: 'BACKUPS', sub: '每次写入前的快照与回滚点' },
  doctor: { label: '环境体检', hint: 'DOCTOR', sub: 'OpenCode 与运行环境检查' },
};

const NAV: { key: RouteKey; icon: ReactNode }[] = [
  { key: 'overview', icon: <AppstoreOutlined /> },
  { key: 'projects', icon: <FolderOpenOutlined /> },
  { key: 'sync', icon: <SyncOutlined /> },
  { key: 'agents', icon: <RobotOutlined /> },
  { key: 'skills', icon: <FileTextOutlined /> },
  { key: 'prompts', icon: <MessageOutlined /> },
  { key: 'tests', icon: <ExperimentOutlined /> },
  { key: 'knowledge', icon: <BookOutlined /> },
  { key: 'history', icon: <HistoryOutlined /> },
  { key: 'doctor', icon: <MedicineBoxOutlined /> },
];

function readRoute(): RouteKey {
  const value = window.location.hash.replace(/^#\/?/, '');
  return (Object.keys(ROUTES) as RouteKey[]).includes(value as RouteKey)
    ? (value as RouteKey)
    : 'overview';
}

interface Props {
  session: SessionBootstrap;
  onSessionRefresh: () => void;
}

export default function Shell({ session, onSessionRefresh }: Props) {
  const [route, setRoute] = useState<RouteKey>(readRoute);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [createSignal, setCreateSignal] = useState(0);

  useEffect(() => {
    const onHash = () => setRoute(readRoute());
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  const go = (key: RouteKey) => {
    if (readRoute() === key) {
      setRoute(key);
    } else {
      window.location.hash = `#/${key}`;
    }
  };

  const openCreate = () => {
    go('agents');
    setCreateSignal((n) => n + 1);
  };

  const page = useMemo(() => {
    switch (route) {
      case 'projects':
        return <Projects session={session} onChanged={onSessionRefresh} />;
      case 'sync':
        return <Sync />;
      case 'agents':
        return <Agents session={session} createSignal={createSignal} />;
      case 'skills':
        return <Skills session={session} />;
      case 'prompts':
        return <Prompts session={session} />;
      case 'browser':
        return <BrowserLab session={session} />;
      case 'tests':
        return <TestCases session={session} />;
      case 'knowledge':
        return <Knowledge session={session} />;
      case 'history':
        return <History />;
      case 'doctor':
        return <Doctor />;
      default:
        return <Overview session={session} onNavigate={go} onCreateAgent={openCreate} />;
    }
  }, [route, session, createSignal]);

  return (
    <div className="ab-shell-bg flex h-screen overflow-hidden">
      <aside className="flex w-[236px] shrink-0 flex-col overflow-hidden bg-ink text-white">
        <div className="flex items-center gap-3 px-5 pb-5 pt-6">
          <img src="/mark.svg" alt="AgentBoard" className="h-9 w-9 rounded-[10px]" />
          <div>
            <div className="text-[15px] font-semibold tracking-[-0.01em] text-[#f4f0e6]">
              AgentBoard
            </div>
            <div className="mono-label text-[9px] text-[#7f948b]">OpenCode workbench</div>
          </div>
        </div>

        <div className="mono-label px-5 pb-2 text-[9px] text-[#6f857c]">Workspace</div>
        <nav className="flex min-h-0 flex-1 flex-col gap-1 overflow-y-auto px-3 pb-2">
          {NAV.map((item) => {
            const active = route === item.key;
            const meta = ROUTES[item.key];
            return (
              <button
                key={item.key}
                type="button"
                onClick={() => go(item.key)}
                className={`group flex items-center gap-3 rounded-lg px-3 py-2.5 text-left transition-colors ${
                  active
                    ? 'bg-white/[0.09] text-[#f4f0e6]'
                    : 'text-[#b9c8c1] hover:bg-white/[0.045] hover:text-[#f4f0e6]'
                }`}
              >
                <span
                  className={`flex h-7 w-7 items-center justify-center rounded-md text-[14px] ${
                    active ? 'bg-[#4fae8f]/20 text-[#7fd3b6]' : 'bg-white/[0.05] text-[#8ba196]'
                  }`}
                >
                  {item.icon}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-[13px] font-medium leading-tight">{meta.label}</span>
                  <span className="mono-label block truncate text-[8px] text-[#6f857c]">
                    {meta.hint}
                  </span>
                </span>
                {active && <span className="h-1.5 w-1.5 rounded-full bg-[#7fd3b6]" />}
              </button>
            );
          })}
        </nav>

        <div className="shrink-0 px-4 pb-4 pt-4">
          <Button
            block
            ghost
            icon={<SettingOutlined />}
            className="!border-white/15 !text-[#c8d5cf] hover:!border-white/30 hover:!text-white"
            onClick={() => setSettingsOpen(true)}
          >
            设置
          </Button>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-[58px] shrink-0 items-center justify-between border-b border-line bg-[#fbf9f2]/85 px-7 backdrop-blur">
          <div className="flex items-center gap-3">
            <span className="mono-label text-[10px] text-muted">{ROUTES[route].sub}</span>
          </div>
          <div className="flex items-center gap-3">
            <span className="flex items-center gap-1.5 rounded-full border border-line bg-white/60 px-2.5 py-1 text-[10px] text-muted">
              <span className="h-1.5 w-1.5 rounded-full bg-accent" />
              LOCAL · {session.browserPort}
            </span>
            <Tooltip title="重新读取 OpenCode 配置">
              <Button
                size="small"
                icon={<ReloadOutlined />}
                onClick={() => {
                  window.location.reload();
                }}
              />
            </Tooltip>
          </div>
        </header>

        <main className="ab-scroll min-h-0 flex-1 overflow-y-auto">
          <div className="ab-fade-in mx-auto w-full max-w-[1400px] px-7 py-7">{page}</div>
        </main>
      </div>

      <SettingsDrawer
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        onSaved={() => {
          setSettingsOpen(false);
          onSessionRefresh();
        }}
      />
    </div>
  );
}