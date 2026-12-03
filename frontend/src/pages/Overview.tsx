import { useEffect, useState } from 'react';
import { Alert, App as AntApp, Button, Skeleton, Tag } from 'antd';
import {
  ArrowRightOutlined,
  DownloadOutlined,
  ReloadOutlined,
} from '@ant-design/icons';
import type { SessionBootstrap } from '../api';
import { api, downloadFile } from '../api';
import type { RouteKey } from '../routes';
import type { AgentSummary, BackupEntry, DoctorResult, SkillItem } from '../types';
import PageHeader from '../components/PageHeader';
import StatCard from '../components/StatCard';
import { formatTime, formatVersion, scopeLabel, shortPath } from '../utils';

interface Props {
  session: SessionBootstrap;
  onNavigate: (route: RouteKey) => void;
  onCreateAgent: () => void;
}

const STATUS_DOT: Record<string, string> = {
  ok: 'bg-accent',
  warn: 'bg-amber',
  error: 'bg-danger',
};

export default function Overview({ session, onNavigate, onCreateAgent }: Props) {
  const { message } = AntApp.useApp();
  const [loading, setLoading] = useState(true);
  const [exporting, setExporting] = useState(false);
  const [agents, setAgents] = useState<AgentSummary[]>([]);
  const [skills, setSkills] = useState<SkillItem[]>([]);
  const [backups, setBackups] = useState<BackupEntry[]>([]);
  const [doctor, setDoctor] = useState<DoctorResult | null>(null);
  const [error, setError] = useState('');

  const load = () => {
    setLoading(true);
    setError('');
    Promise.all([
      api<{ agents: AgentSummary[] }>('/agents'),
      api<{ skills: SkillItem[] }>('/skills'),
      api<{ backups: BackupEntry[] }>('/history'),
      api<DoctorResult>('/doctor'),
    ])
      .then(([agentData, skillData, historyData, doctorData]) => {
        setAgents(agentData.agents);
        setSkills(skillData.skills);
        setBackups(historyData.backups);
        setDoctor(doctorData);
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const recent = agents.slice(0, 6);
  const projectAgents = agents.filter((item) => item.scope === 'project').length;

  const exportData = async () => {
    setExporting(true);
    try {
      await downloadFile('/export', 'agentboard-backup.zip');
      message.success('已导出本地备份');
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setExporting(false);
    }
  };

  return (
    <div>
      <PageHeader
        eyebrow="Workspace"
        title="工作台概览"
        description="管理本机 OpenCode 的全局 Agent 与 Skill；需要时用 Microsoft Edge 打开项目页面做自测。"
        actions={
          <>
            <Button
              icon={<DownloadOutlined />}
              loading={exporting}
              onClick={exportData}
            >
              导出数据
            </Button>
            <Button icon={<ReloadOutlined />} onClick={load}>
              刷新
            </Button>
          </>
        }
      />

      {error && (
        <Alert
          type="error"
          showIcon
          className="mb-5"
          message="读取状态失败"
          description={error}
          action={
            <Button size="small" onClick={load}>
              重试
            </Button>
          }
        />
      )}

      <div className="ab-card relative mb-5 overflow-hidden rounded-2xl">
        <div className="grid gap-6 p-6 lg:grid-cols-[1.55fr_1fr]">
          <div>
            <div className="mono-label mb-2 text-[9px] text-muted">Global OpenCode</div>
            <div className="ab-code break-all text-[19px] font-semibold tracking-tight text-ink">
              {shortPath(session.configDir, 3)}
            </div>
            <div className="mt-3 flex flex-wrap items-center gap-2 text-[11px] text-muted">
              <Tag variant="filled" className="!m-0">
                {agents.length - projectAgents} 个全局 Agent
              </Tag>
              {projectAgents > 0 && (
                <Tag variant="filled" className="!m-0">
                  {projectAgents} 个项目级 Agent
                </Tag>
              )}
              <Tag variant="filled" className="!m-0">
                {skills.length} 个 Skill
              </Tag>
            </div>
            <div className="mt-5 grid gap-2 text-[12px] text-muted sm:grid-cols-2">
              <div className="rounded-lg border border-line bg-white/50 px-3 py-2">
                <div className="mono-label text-[8px]">Config</div>
                <div className="ab-code mt-1 truncate" title={session.configDir}>
                  {shortPath(session.configDir, 3)}
                </div>
              </div>
              <div className="rounded-lg border border-line bg-white/50 px-3 py-2">
                <div className="mono-label text-[8px]">Data</div>
                <div className="ab-code mt-1 truncate" title={session.dataDir}>
                  {shortPath(session.dataDir, 3)}
                </div>
              </div>
            </div>
            <div className="mt-2 rounded-lg border border-dashed border-line bg-white/40 px-3 py-2">
              <div className="flex flex-wrap items-center gap-2">
                <span className="mono-label text-[8px] text-muted">Project</span>
                <span className="ab-code truncate text-[11px]" title={session.activeProjectPath || '未添加'}>
                  {session.activeProjectPath ? shortPath(session.activeProjectPath, 3) : '未添加项目'}
                </span>
                {session.projects?.length > 0 && (
                  <Tag variant="filled" className="!m-0 !text-[10px]">
                    {session.projects?.length} 个项目
                  </Tag>
                )}
                <Button
                  type="link"
                  size="small"
                  className="!px-0 !text-[11px]"
                  onClick={() => onNavigate('projects')}
                >
                  管理项目 <ArrowRightOutlined />
                </Button>
              </div>
              <div className="mt-1 text-[11px] text-muted">
                项目级 Agent / Skill 保存在 AgentBoard；切换当前项目时同步到全局 OpenCode。
              </div>
            </div>
          </div>

          <div className="flex flex-col justify-between rounded-xl border border-line bg-[#f8f5ec] p-5">
            <div>
              <div className="mono-label text-[9px] text-muted">OpenCode</div>
              <div className="mt-1 text-[34px] font-semibold leading-none tracking-[-0.03em]">
                {session.version ? formatVersion(session.version) : '—'}
              </div>
              <div className="mt-2 text-[12px] text-muted">
                {session.version
                  ? 'CLI 已就绪，可直接写入 agents/ 与 skills/'
                  : '未检测到 opencode，请先安装'}
              </div>
            </div>
            <div className="mt-5 flex items-center justify-between">
              <span className="flex items-center gap-2 text-[11px] text-muted">
                <span className="h-1.5 w-1.5 rounded-full bg-accent" />
                本地会话 · 127.0.0.1
              </span>
              <Button
                type="link"
                size="small"
                className="!px-0"
                onClick={() => onNavigate('agents')}
              >
                查看 Agents <ArrowRightOutlined />
              </Button>
            </div>
          </div>
        </div>
      </div>

      <div className="mb-5 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Agents"
          value={loading ? '—' : agents.length}
          hint={
            projectAgents
              ? `${projectAgents} 个项目级 · ${agents.length - projectAgents} 个全局`
              : '全部写入全局 OpenCode 配置'
          }
          tone="accent"
          onClick={() => onNavigate('agents')}
        />
        <StatCard
          label="Skills"
          value={loading ? '—' : skills.length}
          hint="来自全局与项目级 skills/"
          onClick={() => onNavigate('skills')}
        />
        <StatCard
          label="Backups"
          value={loading ? '—' : backups.length}
          hint={backups[0] ? `最近 · ${formatTime(backups[0].createdAt)}` : '还没有写入记录'}
          tone="amber"
          onClick={() => onNavigate('history')}
        />
        <StatCard
          label="Doctor"
          value={loading || !doctor ? '—' : doctor.errors ? `${doctor.errors} 错误` : '正常'}
          hint={
            doctor
              ? `${doctor.warnings} 条提醒 · ${doctor.checks.length} 项检查`
              : '正在检查环境'
          }
          tone={doctor?.errors ? 'amber' : 'default'}
          onClick={() => onNavigate('doctor')}
        />
      </div>

      <div className="grid gap-5 xl:grid-cols-[1.35fr_1fr]">
        <section className="ab-card rounded-xl">
          <div className="flex items-center justify-between border-b border-line px-5 py-4">
            <div>
              <div className="mono-label text-[9px] text-muted">Health</div>
              <div className="mt-1 text-[15px] font-semibold">环境体检</div>
            </div>
            <Button size="small" type="text" onClick={() => onNavigate('history')}>
              查看回滚点
            </Button>
          </div>
          <div className="p-2">
            {loading && <Skeleton active paragraph={{ rows: 5 }} className="p-3" />}
            {!loading &&
              doctor?.checks.map((item) => (
                <div
                  key={item.key}
                  className="flex items-start gap-3 rounded-lg px-3 py-2.5 hover:bg-[#f8f5ec]"
                >
                  <span
                    className={`mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full ${STATUS_DOT[item.status]}`}
                  />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span className="text-[13px] font-medium">{item.label}</span>
                      {item.status !== 'ok' && (
                        <Tag
                          variant="filled"
                          color={item.status === 'warn' ? 'gold' : 'red'}
                          className="!m-0 !text-[10px]"
                        >
                          {item.status}
                        </Tag>
                      )}
                    </div>
                    <div
                      className="ab-code mt-0.5 truncate text-[11px] text-muted"
                      title={item.detail}
                    >
                      {item.detail}
                    </div>
                  </div>
                </div>
              ))}
          </div>
        </section>

        <div className="flex flex-col gap-5">
          <section className="ab-card rounded-xl">
            <div className="border-b border-line px-5 py-4">
              <div className="mono-label text-[9px] text-muted">Next</div>
              <div className="mt-1 text-[15px] font-semibold">三步开始</div>
            </div>
            <div className="space-y-1 p-3">
              {[
                {
                  n: '01',
                  title: '导入一个 bw-fe Agent',
                  detail: '从模板开始，保存即写入全局或项目配置',
                  action: onCreateAgent,
                },
                {
                  n: '02',
                  title: '启动一个子应用',
                  detail: '按需只起 main + 本次改动的子应用',
                  action: () => onNavigate('browser'),
                },
                {
                  n: '03',
                  title: '用 Edge 自测',
                  detail: '打开页面，收 console、失败请求和截图',
                  action: () => onNavigate('browser'),
                },
              ].map((step) => (
                <button
                  key={step.n}
                  type="button"
                  onClick={step.action}
                  className="flex w-full items-center gap-3 rounded-lg px-2 py-2.5 text-left transition-colors hover:bg-[#f8f5ec]"
                >
                  <span className="ab-code text-[11px] text-accent">{step.n}</span>
                  <span className="min-w-0 flex-1">
                    <span className="block text-[13px] font-medium">{step.title}</span>
                    <span className="block text-[11px] text-muted">{step.detail}</span>
                  </span>
                  <ArrowRightOutlined className="text-[11px] text-muted" />
                </button>
              ))}
            </div>
          </section>

          <section className="ab-card rounded-xl">
            <div className="flex items-center justify-between border-b border-line px-5 py-4">
              <div className="text-[15px] font-semibold">最近 Agents</div>
              <Button
                size="small"
                type="link"
                className="!px-0"
                onClick={() => onNavigate('agents')}
              >
                全部
              </Button>
            </div>
            <div className="p-2">
              {recent.length === 0 && !loading && (
                <div className="px-3 py-6 text-center text-[12px] text-muted">
                  还没有 Agent，先新建一个。
                </div>
              )}
              {recent.map((agent) => (
                <button
                  key={`${agent.scope}:${agent.id}`}
                  type="button"
                  onClick={() => onNavigate('agents')}
                  className="flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left hover:bg-[#f8f5ec]"
                >
                  <span
                    className="h-2 w-2 shrink-0 rounded-full"
                    style={{ background: agent.color || '#9aa8a1' }}
                  />
                  <span className="min-w-0 flex-1">
                    <span className="ab-code block truncate text-[12px]">{agent.id}</span>
                    <span className="block truncate text-[11px] text-muted">
                      {agent.description || '未填写描述'}
                    </span>
                  </span>
                  <span className="shrink-0 text-[10px] text-muted">
                    {scopeLabel(agent.scope)} · {agent.mode}
                  </span>
                </button>
              ))}
            </div>
          </section>
        </div>
      </div>

      {!loading && doctor && doctor.errors > 0 && (
        <div className="mt-5">
          <Alert
            type="warning"
            showIcon
            message={`有 ${doctor.errors} 项环境问题需要处理`}
            description={doctor.checks
              .filter((item) => item.status === 'error')
              .map((item) => `${item.label}: ${item.detail}`)
              .join('；')}
          />
        </div>
      )}
    </div>
  );
}