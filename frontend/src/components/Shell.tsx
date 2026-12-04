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
} from '@ant-design/icons';
import { App as AntApp, Button, Select, Tooltip } from 'antd';
import { postJson, type SessionBootstrap } from '../api';
import type { RouteKey } from '../routes';
import type { ProjectsState, TestCaseDraft } from '../types';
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
import LogsDrawer from './LogsDrawer';
import ErrorBoundary from './ErrorBoundary';
import { formatBuildTime } from '../utils';

const ROUTES: Record<RouteKey, { label: string; hint: string; sub: string }> = {
  overview: { label: '概览', hint: 'STATUS', sub: '本机 OpenCode 与工作台状态' },
  projects: { label: '项目', hint: 'WORKSPACES', sub: '多个项目目录与当前项目' },
  sync: { label: '同步', hint: 'PROJECT IMPORT', sub: '把项目内 Agent / Skill / Command 单向导入项目副本' },
  agents: { label: 'Agents', hint: 'MARKDOWN', sub: '生成、编辑并校验 Agent 文件' },
  skills: { label: 'Skills', hint: 'SKILL.MD', sub: '全局与项目级 Skill' },
  prompts: { label: 'Prompts', hint: 'SNIPPETS · COMMANDS', sub: '提示词片段、命令与版本' },
  browser: { label: '调试台', hint: 'EDGE · CDP', sub: '自动登录并巡检页面，接口报错才截图' },
  tests: { label: '测试用例', hint: 'TEST CASES', sub: '按项目维护用例与执行流程' },
  knowledge: { label: '知识库', hint: 'KB · SQLITE', sub: '执行记录、错误签名与检索测试台' },
  history: { label: '历史', hint: 'BACKUPS', sub: '每次写入前的快照与回滚点' },
  doctor: { label: '环境体检', hint: 'DOCTOR', sub: 'OpenCode 与运行环境检查' },
};

const NAV_GROUPS: { label: string; items: { key: RouteKey; icon: ReactNode }[] }[] = [
  {
    label: '工作台',
    items: [{ key: 'overview', icon: <AppstoreOutlined /> }],
  },
  {
    label: '配置',
    items: [
      { key: 'projects', icon: <FolderOpenOutlined /> },
      { key: 'agents', icon: <RobotOutlined /> },
      { key: 'skills', icon: <FileTextOutlined /> },
      { key: 'prompts', icon: <MessageOutlined /> },
    ],
  },
  {
    label: '验证',
    items: [
      { key: 'browser', icon: <ExperimentOutlined /> },
      { key: 'tests', icon: <ExperimentOutlined /> },
    ],
  },
  {
    label: '知识',
    items: [{ key: 'knowledge', icon: <BookOutlined /> }],
  },
  {
    label: '系统',
    items: [
      { key: 'history', icon: <HistoryOutlined /> },
      { key: 'doctor', icon: <MedicineBoxOutlined /> },
    ],
  },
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
  const { message, modal } = AntApp.useApp();
  const [route, setRoute] = useState<RouteKey>(readRoute);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [logsOpen, setLogsOpen] = useState(false);
  const [createSignal, setCreateSignal] = useState(0);
  const [switching, setSwitching] = useState(false);
  const [testDraft, setTestDraft] = useState<TestCaseDraft | null>(null);
  const [knowledgeQuery, setKnowledgeQuery] = useState<{
    query: string;
    tab?: string;
  } | null>(null);

  useEffect(() => {
    const onHash = () => setRoute(readRoute());
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  const go = (key: RouteKey) => {
    if (key !== 'tests') setTestDraft(null);
    if (key !== 'knowledge') setKnowledgeQuery(null);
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

  const openTestCase = (draft: TestCaseDraft) => {
    setTestDraft(draft);
    go('tests');
  };

  const openKnowledge = (query: string, tab?: string) => {
    setKnowledgeQuery({ query, tab });
    go('knowledge');
  };

  const switchProject = (projectId: string) => {
    if (!projectId || projectId === session.activeProjectId) return;
    const target = session.projects.find((project) => project.id === projectId);
    modal.confirm({
      title: `切换当前项目为 ${target?.name ?? projectId}？`,
      content:
        '会执行 opencode reload，并重新加载当前页面。当前页面未保存的编辑会丢失，请先保存。',
      okText: '切换',
      cancelText: '取消',
      onOk: async () => {
        setSwitching(true);
        try {
          const state = await postJson<
            ProjectsState & { reload?: { ok: boolean; output: string } }
          >('/projects/active', { projectId });
          if (state.reload?.ok) {
            message.success(`当前项目已切换为 ${target?.name ?? projectId}`);
          } else {
            message.warning(
              `当前项目已切换，但 opencode reload 未成功：${state.reload?.output ?? '未知原因'}`,
            );
          }
          onSessionRefresh();
        } catch (err) {
          message.error((err as Error).message);
        } finally {
          setSwitching(false);
        }
      },
    });
  };

  const page = useMemo(() => {
    switch (route) {
      case 'projects':
        return <Projects session={session} onChanged={onSessionRefresh} />;
      case 'sync':
        return <Sync session={session} />;
      case 'agents':
        return <Agents session={session} createSignal={createSignal} />;
      case 'skills':
        return <Skills session={session} />;
      case 'prompts':
        return <Prompts session={session} />;
      case 'browser':
        return <BrowserLab session={session} onCreateTestCase={openTestCase} />;
      case 'tests':
        return (
          <TestCases
            session={session}
            draft={testDraft}
            onDraftConsumed={() => setTestDraft(null)}
            onOpenKnowledge={openKnowledge}
          />
        );
      case 'knowledge':
        return (
          <Knowledge
            session={session}
            initialQuery={knowledgeQuery}
            onQueryConsumed={() => setKnowledgeQuery(null)}
          />
        );
      case 'history':
        return <History />;
      case 'doctor':
        return <Doctor />;
      default:
        return <Overview session={session} onNavigate={go} onCreateAgent={openCreate} />;
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [route, session, createSignal, testDraft, knowledgeQuery]);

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

        <nav className="flex min-h-0 flex-1 flex-col gap-0.5 overflow-y-auto px-3 pb-2">
          {NAV_GROUPS.map((group) => (
            <div key={group.label} className="mb-1">
              <div className="mono-label px-3 pb-1 pt-2 text-[8px] text-[#6f857c]">
                {group.label}
              </div>
              <div className="flex flex-col gap-0.5">
                {group.items.map((item) => {
                  const active = route === item.key;
                  const meta = ROUTES[item.key];
                  return (
                    <button
                      key={item.key}
                      type="button"
                      onClick={() => go(item.key)}
                      className={`group flex items-center gap-3 rounded-lg px-3 py-2 text-left transition-colors ${
                        active
                          ? 'bg-white/[0.09] text-[#f4f0e6]'
                          : 'text-[#b9c8c1] hover:bg-white/[0.045] hover:text-[#f4f0e6]'
                      }`}
                    >
                      <span
                        className={`flex h-7 w-7 items-center justify-center rounded-md text-[14px] ${
                          active
                            ? 'bg-[#4fae8f]/20 text-[#7fd3b6]'
                            : 'bg-white/[0.05] text-[#8ba196]'
                        }`}
                      >
                        {item.icon}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block text-[13px] font-medium leading-tight">
                          {meta.label}
                        </span>
                        <span className="mono-label block truncate text-[8px] text-[#6f857c]">
                          {meta.hint}
                        </span>
                      </span>
                      {active && <span className="h-1.5 w-1.5 rounded-full bg-[#7fd3b6]" />}
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </nav>

        <div className="shrink-0 px-4 pb-4 pt-4">
          <div
            className="mono-label mb-2 truncate px-1 text-[8px] text-[#6f857c]"
            title={`后端 127.0.0.1:${session.backendPort} · 数据目录 ${session.dataDir}`}
          >
            v{session.appVersion} · UI {formatBuildTime(__AGENTBOARD_BUILD_TIME__)}
          </div>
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
            {session.projects.length > 0 ? (
              <Select
                size="small"
                value={session.activeProjectId || undefined}
                placeholder="选择当前项目"
                className="min-w-[180px]"
                style={{ width: 210 }}
                loading={switching}
                onChange={switchProject}
                optionFilterProp="label"
                showSearch
                options={session.projects.map((project) => ({
                  value: project.id,
                  label: project.name,
                }))}
              />
            ) : (
              <Button size="small" onClick={() => go('projects')}>
                添加项目
              </Button>
            )}
            <Tooltip title="运行日志">
              <Button
                size="small"
                icon={<FileTextOutlined />}
                onClick={() => setLogsOpen(true)}
              />
            </Tooltip>
            <Tooltip title="刷新应用">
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
          <div
            key={`${route}:${session.activeProjectId}`}
            className="ab-fade-in mx-auto w-full max-w-[1400px] px-7 py-7"
          >
            <ErrorBoundary
              resetKey={`${route}:${session.activeProjectId}`}
              onOpenLogs={() => setLogsOpen(true)}
            >
              {page}
            </ErrorBoundary>
          </div>
        </main>
      </div>

      <LogsDrawer open={logsOpen} onClose={() => setLogsOpen(false)} />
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