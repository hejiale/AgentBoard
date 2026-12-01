import { useState } from 'react';
import { App as AntApp, Alert, Button, Empty, Tag } from 'antd';
import { SyncOutlined } from '@ant-design/icons';
import { postJson } from '../api';
import PageHeader from '../components/PageHeader';
import { shortPath } from '../utils';

interface SyncProjectResult {
  id: string;
  name: string;
  path: string;
  agents: number;
  skills: number;
  commands: number;
  ok: boolean;
  error?: string;
}

interface SyncResult {
  ok: boolean;
  projects: SyncProjectResult[];
  agents: number;
  skills: number;
  commands: number;
  backupDir: string;
  activeProjectId: string;
  reload?: { ok: boolean; output: string };
}

export default function Sync() {
  const { message, modal } = AntApp.useApp();
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<SyncResult | null>(null);

  const run = () => {
    modal.confirm({
      title: '同步所有项目的 Agent / Skill / Command？',
      content: (
        <div className="text-[13px] leading-6">
          会扫描每个项目的 <span className="ab-code">.opencode/agents</span>、
          <span className="ab-code">skills/</span>、
          <span className="ab-code">.opencode/skills/</span>、
          <span className="ab-code">.opencode/commands/</span>，
          备份后复制到 AgentBoard 对应项目备份。
          <strong>项目目录里的原文件会保留，不会被删除。</strong>
          备份在 <span className="ab-code">migrations/</span>。
        </div>
      ),
      okText: '开始同步',
      cancelText: '取消',
      onOk: async () => {
        setBusy(true);
        try {
          const data = await postJson<SyncResult>('/projects/sync', {});
          setResult(data);
          if (data.reload && !data.reload.ok) {
            message.warning(
              `同步完成，但当前项目 opencode reload 未成功：${data.reload.output}`,
            );
          } else {
            message.success(
              `同步完成：${data.agents} 个 Agent，${data.skills} 个 Skill，${data.commands} 个 Command`,
            );
          }
        } catch (err) {
          message.error((err as Error).message);
        } finally {
          setBusy(false);
        }
      },
    });
  };

  return (
    <div>
      <PageHeader
        eyebrow="Project sync"
        title="同步项目配置"
        description="把各个项目目录里已有的 Agent / Skill / Command 同步到 AgentBoard，并保存为该项目的项目级备份。"
        actions={
          <Button type="primary" icon={<SyncOutlined />} loading={busy} onClick={run}>
            同步所有项目
          </Button>
        }
      />

      <Alert
        type="info"
        showIcon
        className="mb-5"
        message="同步是「复制」，不会删除项目文件"
        description={
          <div className="text-[12px] leading-6">
            项目目录里的 Agent / Skill / Command 会先备份到
            <span className="ab-code mx-1">migrations/&lt;timestamp&gt;/</span>
            再复制到 AgentBoard 项目备份；项目目录中的原文件会保留，方便继续在项目里维护。
            当前项目同步后会自动执行 opencode reload。
          </div>
        }
      />

      <div className="ab-card rounded-xl">
        {!result && !busy && (
          <Empty
            className="py-12"
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description={
              <span className="text-[12px] text-muted">
                点击「同步所有项目」扫描项目目录中的 Agent / Skill / Command。
              </span>
            }
          />
        )}

        {result && (
          <>
            <div className="grid gap-4 border-b border-line p-5 sm:grid-cols-4">
              <div>
                <div className="mono-label text-[9px] text-muted">Projects</div>
                <div className="mt-1 text-[20px] font-semibold">{result.projects.length}</div>
              </div>
              <div>
                <div className="mono-label text-[9px] text-muted">Agents</div>
                <div className="mt-1 text-[20px] font-semibold">{result.agents}</div>
              </div>
              <div>
                <div className="mono-label text-[9px] text-muted">Skills</div>
                <div className="mt-1 text-[20px] font-semibold">{result.skills}</div>
              </div>
              <div>
                <div className="mono-label text-[9px] text-muted">Commands</div>
                <div className="mt-1 text-[20px] font-semibold">{result.commands}</div>
              </div>
            </div>

            <div className="p-2">
              {result.projects.map((project) => (
                <div
                  key={project.id}
                  className="flex flex-wrap items-center gap-3 border-b border-line/70 px-3 py-3 last:border-b-0"
                >
                  <span className="min-w-0 flex-1">
                    <span className="block text-[13px] font-medium">{project.name}</span>
                    <span className="ab-code block truncate text-[11px] text-muted">
                      {project.path}
                    </span>
                  </span>
                  <Tag variant="filled" color={project.agents ? 'green' : 'default'}>
                    Agent {project.agents}
                  </Tag>
                  <Tag variant="filled" color={project.skills ? 'green' : 'default'}>
                    Skill {project.skills}
                  </Tag>
                  <Tag variant="filled" color={project.commands ? 'green' : 'default'}>
                    Command {project.commands}
                  </Tag>
                  {project.ok ? (
                    <Tag variant="filled" color="green" className="!m-0">
                      已同步
                    </Tag>
                  ) : (
                    <Tag variant="filled" color="red" className="!m-0" title={project.error}>
                      失败
                    </Tag>
                  )}
                </div>
              ))}
            </div>

            <div className="border-t border-line px-5 py-3 text-[11px] text-muted">
              备份目录：<span className="ab-code">{shortPath(result.backupDir, 3)}</span>
            </div>
          </>
        )}
      </div>
    </div>
  );
}