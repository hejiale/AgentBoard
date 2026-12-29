import { useEffect, useMemo, useState } from 'react';
import {
  Alert,
  App as AntApp,
  Button,
  Empty,
  Input,
  Segmented,
  Select,
  Space,
  Table,
  Tag,
  Tooltip,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import {
  CloudDownloadOutlined,
  DeleteOutlined,
  EditOutlined,
  ExportOutlined,
  PlusOutlined,
  ReloadOutlined,
  SafetyCertificateOutlined,
  SearchOutlined,
} from '@ant-design/icons';
import { api, postJson } from '../api';
import type { SessionBootstrap } from '../api';
import type {
  Scope,
  SkillItem,
  SkillRepairAllResult,
  SkillRepairResult,
  SkillSaveResult,
} from '../types';
import PageHeader from '../components/PageHeader';
import SkillDrawer from '../components/SkillDrawer';
import SkillEditDrawer from '../components/SkillEditDrawer';
import GlobalExportModal from '../components/GlobalExportModal';
import { scopeLabel, shortPath } from '../utils';

interface Props {
  session: SessionBootstrap;
}

type DrawerState = { open: false } | { open: true; tab: 'create' | 'import' };

export default function Skills({ session }: Props) {
  const { message, modal } = AntApp.useApp();
  const [skills, setSkills] = useState<SkillItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [scope, setScope] = useState<'all' | Scope>('all');
  const [projectFilter, setProjectFilter] = useState<string>('all');
  const [query, setQuery] = useState('');
  const [drawer, setDrawer] = useState<DrawerState>({ open: false });
  const [deleting, setDeleting] = useState<string | null>(null);
  const [repairing, setRepairing] = useState<string | null>(null);
  const [repairingAll, setRepairingAll] = useState(false);
  const [editingSkill, setEditingSkill] = useState<SkillItem | null>(null);
  const [exportingSkill, setExportingSkill] = useState<SkillItem | null>(null);

  const projects = session.projects ?? [];
  const activeProjectId = session.activeProjectId;
  const activeProject = projects.find((project) => project.id === activeProjectId);
  const hasProject = projects.length > 0;

  const load = () => {
    setLoading(true);
    api<{ skills: SkillItem[] }>('/skills')
      .then((data) => setSkills(data.skills))
      .catch((err: Error) => message.error(err.message))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (scope === 'project') {
      setProjectFilter(activeProjectId || projects[0]?.id || 'all');
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scope]);

  useEffect(() => {
    if (scope === 'project' && activeProjectId) {
      setProjectFilter(activeProjectId);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeProjectId]);

  const filtered = useMemo(() => {
    const keyword = query.trim().toLowerCase();
    return skills.filter((skill) => {
      if (scope !== 'all' && skill.scope !== scope) return false;
      if (scope === 'project' && projectFilter !== 'all' && skill.projectId !== projectFilter) {
        return false;
      }
      if (!keyword) return true;
      return (
        skill.id.toLowerCase().includes(keyword) ||
        skill.dir.toLowerCase().includes(keyword) ||
        skill.description.toLowerCase().includes(keyword) ||
        String(skill.descriptionZh ?? '')
          .toLowerCase()
          .includes(keyword) ||
        String(skill.projectName ?? '')
          .toLowerCase()
          .includes(keyword) ||
        skill.path.toLowerCase().includes(keyword)
      );
    });
  }, [skills, scope, projectFilter, query]);

  const onSaved = (savedScope: Scope, result: SkillSaveResult) => {
    setDrawer({ open: false });
    setScope(savedScope);
    setProjectFilter(result.skill?.projectId || activeProjectId || 'all');
    setQuery('');
    load();
  };

  const remove = (skill: SkillItem) => {
    const key = `${skill.scope}:${skill.projectId}:${skill.dir}`;
    const isProject = skill.scope === 'project';
    modal.confirm({
      title: `删除${isProject ? '项目级' : '全局'} Skill：${skill.dir}？`,
      content: (
        <div className="text-[13px] leading-6">
          会先保存一份删除备份。
          {isProject
            ? ' 如果该项目是当前项目，还会同步移除全局副本并执行 opencode reload。'
            : ' 从 OpenCode 全局 skills 目录删除后执行 opencode reload。'}
          <div className="ab-code mt-2 break-all text-[11px] text-muted">{skill.path}</div>
        </div>
      ),
      okText: '删除',
      okButtonProps: { danger: true },
      cancelText: '取消',
      onOk: async () => {
        setDeleting(key);
        try {
          const params = new URLSearchParams({ scope: skill.scope, dir: skill.dir });
          if (skill.projectId) params.set('projectId', skill.projectId);
          const result = await api<{
            backup: string;
            reload?: { ok: boolean; output: string };
          }>(`/skills?${params.toString()}`, { method: 'DELETE' });
          if (result.reload?.ok) {
            message.success(`已删除，备份在 ${result.backup}`);
          } else {
            message.warning(
              `已删除，但 opencode reload 未成功：${result.reload?.output ?? '未知原因'}`,
            );
          }
          load();
        } catch (err) {
          message.error((err as Error).message);
        } finally {
          setDeleting(null);
        }
      },
    });
  };

  const repair = async (skill: SkillItem) => {
    const key = `${skill.scope}:${skill.projectId}:${skill.dir}`;
    setRepairing(key);
    try {
      const result = await postJson<SkillRepairResult>('/skills/repair', {
        scope: skill.scope,
        projectId: skill.projectId,
        dir: skill.dir,
      });
      message.success(
        result.repairedFrom === 'current'
          ? `已重新写入 ${skill.dir} 的文件流`
          : `已从 ${result.repairedFrom} 恢复 ${skill.dir}`,
      );
      load();
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setRepairing(null);
    }
  };

  const repairAll = async () => {
    if (repairingAll) return;
    setRepairingAll(true);
    try {
      const result = await postJson<SkillRepairAllResult>('/skills/repair-all', {
        scope: scope === 'all' ? null : scope,
        projectId: scope === 'project' && projectFilter !== 'all' ? projectFilter : null,
      });
      if (result.failed.length) {
        message.warning(
          `已修复 ${result.repaired.length} 个，仍有 ${result.failed.length} 个失败，请打开详情手动处理`,
        );
      } else {
        message.success(`已修复 ${result.repaired.length} 个读取异常的 Skill`);
      }
      load();
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setRepairingAll(false);
    }
  };

  const columns: ColumnsType<SkillItem> = [
    {
      title: 'Skill',
      dataIndex: 'id',
      width: 280,
      render: (_value, record) => (
        <div className="min-w-0">
          <div className="flex items-center gap-1.5">
            <span
              className="ab-code truncate text-[12.5px] font-semibold text-ink"
              title={record.id}
            >
              {record.id}
            </span>
            {record.corrupted && (
              <Tag variant="filled" color="red" className="!m-0 !text-[10px]">
                乱码
              </Tag>
            )}
          </div>
          <div className="ab-code mt-0.5 truncate text-[11px] text-muted" title={record.dir}>
            {record.dir}
          </div>
        </div>
      ),
    },
    {
      title: '描述',
      dataIndex: 'description',
      width: 440,
      render: (_value, record) => {
        const text = record.descriptionZh || record.description;
        return (
          <span
            className="whitespace-normal break-words text-[13px] leading-5 text-ink"
            title={record.descriptionZh && record.description ? record.description : undefined}
          >
            {text || '—'}
          </span>
        );
      },
    },
    {
      title: '来源',
      dataIndex: 'scope',
      width: 190,
      render: (_value, record) => (
        <div className="flex items-center gap-2">
          <Tag
            variant="filled"
            color={record.scope === 'project' ? 'gold' : 'green'}
            className="!m-0 !text-[10px]"
          >
            {scopeLabel(record.scope)}
          </Tag>
          {record.scope === 'project' && (
            <span className="min-w-0 truncate text-[11px] text-muted" title={record.projectName ?? ''}>
              {record.projectName}
              {record.active ? ' · 当前' : ''}
            </span>
          )}
          {record.scope === 'global' && record.origin === 'agents' && (
            <span className="text-[11px] text-muted" title="~/.agents/skills">
              Agent Skills
            </span>
          )}
        </div>
      ),
    },
    {
      title: '路径',
      dataIndex: 'path',
      width: 400,
      render: (value: string) => (
        <span className="ab-code break-all text-[11px] text-muted" title={value}>
          {shortPath(value, 2)}
        </span>
      ),
    },
    {
      title: '',
      key: 'actions',
      width: 144,
      align: 'right',
      fixed: 'right',
      render: (_value, record) => (
        <Space size={0}>
          {record.corrupted && (
            <Tooltip title="尝试修复乱码 / 文件流异常">
              <Button
                type="text"
                size="small"
                icon={<SafetyCertificateOutlined />}
                loading={repairing === `${record.scope}:${record.projectId}:${record.dir}`}
                onClick={() => repair(record)}
              />
            </Tooltip>
          )}
          <Tooltip title="导入 OpenCode / Codex 全局配置">
            <Button
              type="text"
              size="small"
              icon={<ExportOutlined />}
              aria-label="导入全局配置"
              onClick={() => setExportingSkill(record)}
            />
          </Tooltip>
          <Tooltip title="编辑 Skill">
            <Button
              type="text"
              size="small"
              icon={<EditOutlined />}
              onClick={() => setEditingSkill(record)}
            />
          </Tooltip>
          <Tooltip title="删除 Skill">
            <Button
              type="text"
              size="small"
              danger
              icon={<DeleteOutlined />}
              loading={deleting === `${record.scope}:${record.projectId}:${record.dir}`}
              onClick={() => remove(record)}
            />
          </Tooltip>
        </Space>
      ),
    },
  ];

  const globalCount = skills.filter((skill) => skill.scope === 'global').length;
  const projectCount = skills.length - globalCount;
  const corruptedSkills = skills.filter((skill) => skill.corrupted);

  return (
    <div>
      <PageHeader
        eyebrow="Skill library"
        title="Skills"
        description="汇总全局与项目级的 Skill，列表直接读取各目录下的 SKILL.md。"
        actions={
          <>
            <Button icon={<ReloadOutlined />} onClick={load}>
              刷新
            </Button>
            <Button
              icon={<CloudDownloadOutlined />}
              onClick={() => setDrawer({ open: true, tab: 'import' })}
            >
              从远程导入
            </Button>
            <Button
              type="primary"
              icon={<PlusOutlined />}
              onClick={() => setDrawer({ open: true, tab: 'create' })}
            >
              新建 Skill
            </Button>
          </>
        }
      />

      {corruptedSkills.length > 0 && (
        <Alert
          className="mb-4"
          type="error"
          showIcon
          message={`${corruptedSkills.length} 个 Skill 读取异常（疑似乱码 / 文件流未刷新）`}
          description={
            <div className="flex flex-wrap items-center gap-2 text-[12px] leading-6">
              <span>
                文件内容可能正常，但客户端读到了未初始化的文件流。可以先尝试整体修复；
                仍失败的请打开详情，从历史备份恢复或手动替换正文。
              </span>
              <Button
                size="small"
                type="primary"
                icon={<SafetyCertificateOutlined />}
                loading={repairingAll}
                onClick={repairAll}
              >
                修复全部
              </Button>
            </div>
          }
        />
      )}

      <div className="ab-card rounded-xl">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-4 py-3">
          <div className="flex flex-wrap items-center gap-3">
            <Segmented
              value={scope}
              onChange={(value) => setScope(value as 'all' | Scope)}
              options={[
                { value: 'all', label: '全部' },
                { value: 'global', label: '全局' },
                { value: 'project', label: '项目级', disabled: !hasProject },
              ]}
            />
            {scope === 'project' && (
              <Select
                value={projectFilter}
                onChange={setProjectFilter}
                className="!w-[190px]"
                options={[
                  { value: 'all', label: '全部项目' },
                  ...projects.map((project) => ({
                    value: project.id,
                    label: `${project.name}${project.id === activeProjectId ? ' · 当前' : ''}`,
                  })),
                ]}
              />
            )}
            <Input
              allowClear
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              prefix={<SearchOutlined className="text-muted" />}
              placeholder="搜索名称 / 目录 / 描述"
              className="!w-[260px]"
            />
          </div>
          <div className="text-[11px] text-muted">
            {filtered.length} / {skills.length} · {globalCount} 全局 · {projectCount} 项目级
            {activeProject ? ` · 当前 ${activeProject.name}` : ''}
          </div>
        </div>

        <Table<SkillItem>
          rowKey={(record) => `${record.scope}:${record.projectId ?? 'global'}:${record.dir}`}
          dataSource={filtered}
          columns={columns}
          loading={loading}
          scroll={{ x: 1400 }}
          pagination={{ pageSize: 20, hideOnSinglePage: true, showSizeChanger: false }}
          size="middle"
          className="ab-skills-table"
          locale={{
            emptyText: (
              <Empty
                image={Empty.PRESENTED_IMAGE_SIMPLE}
                description={
                  <span className="text-[12px] text-muted">
                    还没有发现 Skill。可以本地新建，或从远程导入第三方 Skill。
                  </span>
                }
              />
            ),
          }}
        />
      </div>

      <SkillDrawer
        open={drawer.open}
        tab={drawer.open ? drawer.tab : 'create'}
        scope={scope === 'project' ? 'project' : 'global'}
        projectId={
          projectFilter !== 'all' ? projectFilter : activeProjectId || projects[0]?.id || null
        }
        projects={projects}
        activeProjectId={activeProjectId}
        onClose={() => setDrawer({ open: false })}
        onSaved={onSaved}
      />

      <SkillEditDrawer
        open={Boolean(editingSkill)}
        skill={editingSkill}
        onClose={() => setEditingSkill(null)}
        onSaved={() => {
          setEditingSkill(null);
          load();
        }}
        onRepaired={load}
      />

      <GlobalExportModal
        open={Boolean(exportingSkill)}
        kind="skill"
        itemName={exportingSkill?.dir ?? ''}
        scope={exportingSkill?.scope ?? 'global'}
        projectId={exportingSkill?.projectId ?? null}
        projectName={exportingSkill?.projectName ?? null}
        sourcePath={exportingSkill?.path ?? ''}
        targets={session.globalTargets ?? []}
        onClose={() => setExportingSkill(null)}
      />
    </div>
  );
}
