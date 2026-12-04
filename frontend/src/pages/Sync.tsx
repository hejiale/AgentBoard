import { useEffect, useMemo, useState } from 'react';
import { Alert, App as AntApp, Button, Checkbox, Empty, Select, Tag } from 'antd';
import { DiffOutlined, ReloadOutlined, SyncOutlined } from '@ant-design/icons';
import type { SessionBootstrap } from '../api';
import { postJson } from '../api';
import PageHeader from '../components/PageHeader';

interface SyncChange {
  kind: 'agents' | 'skills' | 'commands';
  name: string;
  status: 'new' | 'modified' | 'same' | 'deleted';
  source: string;
  target: string;
}

interface SyncPreview {
  projectId: string;
  counts: {
    new: number;
    modified: number;
    same: number;
    deleted: number;
    skipped?: number;
  };
  changes: SyncChange[];
  total: number;
  hasChanges: boolean;
}

interface SyncResult extends SyncPreview {
  ok: boolean;
  agents: number;
  skills: number;
  commands: number;
  backupDir: string;
  preview?: SyncPreview;
  repairedSkills?: { name?: string; path: string; projectId?: string }[];
  corruptedSkills?: { name?: string; path: string; projectId?: string }[];
  reload?: { ok: boolean; output: string };
}

const KIND_LABEL: Record<SyncChange['kind'], string> = {
  agents: 'Agent',
  skills: 'Skill',
  commands: 'Command',
};

const STATUS_LABEL: Record<SyncChange['status'], string> = {
  new: '新增',
  modified: '修改',
  same: '相同',
  deleted: '仅 AgentBoard 有',
};

const STATUS_COLOR: Record<SyncChange['status'], string> = {
  new: 'green',
  modified: 'gold',
  same: 'default',
  deleted: 'red',
};

interface Props {
  session: SessionBootstrap;
}

export default function Sync({ session }: Props) {
  const { message } = AntApp.useApp();
  const [projectId, setProjectId] = useState(
    session.activeProjectId || session.projects[0]?.id || '',
  );
  const [overwrite, setOverwrite] = useState(true);
  const [prune, setPrune] = useState(false);
  const [preview, setPreview] = useState<SyncPreview | null>(null);
  const [result, setResult] = useState<SyncResult | null>(null);
  const [busy, setBusy] = useState<'preview' | 'apply' | null>(null);

  useEffect(() => {
    const ids = new Set(session.projects.map((project) => project.id));
    if (!projectId || !ids.has(projectId)) {
      setProjectId(session.activeProjectId || session.projects[0]?.id || '');
      setPreview(null);
      setResult(null);
    }
  }, [projectId, session.activeProjectId, session.projects]);

  useEffect(() => {
    setPreview(null);
    setResult(null);
  }, [projectId]);

  const project = useMemo(
    () => session.projects.find((item) => item.id === projectId),
    [projectId, session.projects],
  );

  const loadPreview = async () => {
    if (!projectId) {
      message.warning('请先选择项目');
      return;
    }
    setBusy('preview');
    try {
      const data = await postJson<SyncPreview>('/projects/sync/preview', { projectId });
      setPreview(data);
      setResult(null);
      if (data.hasChanges) {
        message.success(
          `发现 ${data.counts.new} 个新增、${data.counts.modified} 个修改、${data.counts.deleted} 个仅 AgentBoard 有的条目`,
        );
      } else {
        message.info('项目目录与 AgentBoard 项目副本一致');
      }
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const apply = async () => {
    if (!projectId) {
      message.warning('请先选择项目');
      return;
    }
    if (!preview) {
      message.warning('请先扫描差异');
      return;
    }
    setBusy('apply');
    try {
      const data = await postJson<SyncResult>('/projects/sync', {
        projectId,
        overwrite,
        prune,
      });
      setResult(data);
      setPreview(data.preview ?? preview);
      const parts = [
        data.counts.new ? `新增 ${data.counts.new}` : '',
        data.counts.modified ? `修改 ${data.counts.modified}` : '',
        data.counts.deleted ? `删除 ${data.counts.deleted}` : '',
        data.counts.skipped ? `跳过 ${data.counts.skipped}` : '',
      ].filter(Boolean);
      message.success(`导入完成：${parts.join('，') || '没有变化'}`);
      if (data.reload && !data.reload.ok) {
        message.warning(`导入完成，但 opencode reload 未成功：${data.reload.output}`);
      }
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const visibleChanges = (preview?.changes ?? []).filter((item) => item.status !== 'same');

  return (
    <div>
      <PageHeader
        eyebrow="Project import"
        title="同步项目配置"
        description="单向把项目目录里的 Agent / Skill / Command 导入 AgentBoard。先扫描差异，再决定是否覆盖同名条目；项目目录里的原文件不会被修改。"
        actions={
          <Button icon={<ReloadOutlined />} onClick={loadPreview} loading={busy === 'preview'}>
            重新扫描
          </Button>
        }
      />

      <Alert
        type="info"
        showIcon
        className="mb-5"
        message="AgentBoard 是主副本，项目目录只作为导入来源"
        description={
          <div className="text-[12px] leading-6">
            导入时先备份，再写入 AgentBoard 的
            <span className="ab-code mx-1">projects/&lt;id&gt;/</span>
            副本。应用启动时不会再自动覆盖已有副本；只有 AgentBoard 还没有副本时才会做一次初始导入。
          </div>
        }
      />

      <div className="ab-card mb-4 rounded-xl p-4">
        <div className="flex flex-wrap items-center gap-3">
          <Select
            value={projectId || undefined}
            onChange={setProjectId}
            className="min-w-[280px]"
            placeholder="选择要导入的项目"
            showSearch
            optionFilterProp="label"
            options={session.projects.map((item) => ({
              value: item.id,
              label: `${item.name} · ${item.path}`,
            }))}
            notFoundContent="还没有项目，请先在「项目」页添加"
          />
          <Button
            type="primary"
            icon={<DiffOutlined />}
            loading={busy === 'preview'}
            disabled={!projectId}
            onClick={loadPreview}
          >
            扫描差异
          </Button>
          <Button
            icon={<SyncOutlined />}
            loading={busy === 'apply'}
            disabled={!preview || !preview.hasChanges}
            onClick={apply}
          >
            执行导入
          </Button>
          <span className="text-[11px] text-muted">
            {project ? project.path : '未选择项目'}
          </span>
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-x-6 gap-y-2 border-t border-line pt-3 text-[12px]">
          <Checkbox checked={overwrite} onChange={(event) => setOverwrite(event.target.checked)}>
            覆盖 AgentBoard 中内容不同的同名条目
          </Checkbox>
          <Checkbox checked={prune} onChange={(event) => setPrune(event.target.checked)}>
            删除项目目录中已移除、但 AgentBoard 副本仍存在的条目
          </Checkbox>
          <span className="text-[11px] text-muted">
            删除前会写入 <span className="ab-code">migrations/previous/</span>
          </span>
        </div>
      </div>

      {!project ? (
        <div className="ab-card rounded-xl">
          <Empty
            className="py-12"
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description={<span className="text-[12px] text-muted">请先选择一个项目</span>}
          />
        </div>
      ) : !preview ? (
        <div className="ab-card rounded-xl">
          <Empty
            className="py-12"
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description={
              <span className="text-[12px] text-muted">
                点击「扫描差异」查看项目目录与 AgentBoard 副本的差异。
              </span>
            }
          />
        </div>
      ) : (
        <>
          <div className="mb-4 grid gap-3 sm:grid-cols-4">
            {(
              [
                ['新增', preview.counts.new, 'text-accent'],
                ['修改', preview.counts.modified, 'text-amber'],
                ['仅 AgentBoard 有', preview.counts.deleted, 'text-danger'],
                ['相同', preview.counts.same, 'text-muted'],
              ] as const
            ).map(([label, value, tone]) => (
              <div key={label} className="ab-card rounded-xl px-4 py-3">
                <div className="mono-label text-[8px] text-muted">{label}</div>
                <div className={`mt-1 text-[20px] font-semibold ${tone}`}>{value}</div>
              </div>
            ))}
          </div>

          <div className="ab-card rounded-xl">
            <div className="flex items-center justify-between border-b border-line px-5 py-3">
              <div className="text-[13px] font-semibold">差异明细</div>
              <div className="text-[11px] text-muted">
                共 {preview.total} 条，显示 {visibleChanges.length} 条变化
              </div>
            </div>
            {visibleChanges.length === 0 ? (
              <div className="px-4 py-10 text-center text-[12px] text-muted">
                没有需要导入的变化。
              </div>
            ) : (
              <div className="max-h-[520px] overflow-auto p-2">
                {visibleChanges.map((item) => (
                  <div
                    key={`${item.kind}:${item.name}`}
                    className="flex flex-wrap items-center gap-2 border-b border-line/70 px-3 py-2.5 last:border-b-0"
                  >
                    <Tag variant="filled" color={STATUS_COLOR[item.status]} className="!m-0">
                      {STATUS_LABEL[item.status]}
                    </Tag>
                    <Tag variant="filled" className="!m-0">
                      {KIND_LABEL[item.kind]}
                    </Tag>
                    <span className="ab-code min-w-0 flex-1 break-all text-[11px]">
                      {item.name}
                    </span>
                    {item.status === 'deleted' ? (
                      <span className="text-[10px] text-muted">仅存在于 AgentBoard</span>
                    ) : (
                      <span className="text-[10px] text-muted">来自项目目录</span>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>

          {result && (
            <Alert
              className="mt-4"
              type="success"
              showIcon
              message="导入已完成"
              description={
                <div className="text-[12px] leading-6">
                  <div>
                    Agent {result.agents} · Skill {result.skills} · Command {result.commands}
                  </div>
                  <div className="ab-code break-all">备份：{result.backupDir}</div>
                </div>
              }
            />
          )}

          {result && (result.repairedSkills?.length ?? 0) > 0 && (
            <Alert
              className="mt-3"
              type="warning"
              showIcon
              message={`已修复 ${result.repairedSkills?.length} 个读取异常的 Skill`}
              description={
                <div className="text-[12px] leading-6">
                  导入时文件流异常，已用项目源文件重新写入：
                  <span className="ab-code ml-1">
                    {result.repairedSkills?.map((item) => item.name || item.path).join('、')}
                  </span>
                </div>
              }
            />
          )}

          {result && (result.corruptedSkills?.length ?? 0) > 0 && (
            <Alert
              className="mt-3"
              type="error"
              showIcon
              message={`${result.corruptedSkills?.length} 个 Skill 仍疑似乱码`}
              description={
                <div className="text-[12px] leading-6">
                  项目源文件也无法读取正常内容，请到 Skills 页打开对应 Skill 点「尝试修复」，
                  或从历史备份恢复：
                  <span className="ab-code ml-1">
                    {result.corruptedSkills?.map((item) => item.name || item.path).join('、')}
                  </span>
                </div>
              }
            />
          )}
        </>
      )}
    </div>
  );
}