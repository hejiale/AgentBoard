import { useEffect, useState } from 'react';
import { App as AntApp, Button, Empty, Table, Tag } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { HistoryOutlined, ReloadOutlined, RollbackOutlined } from '@ant-design/icons';
import { api, postJson } from '../api';
import type { BackupEntry } from '../types';
import PageHeader from '../components/PageHeader';
import { formatTime, shortPath } from '../utils';

const OP_LABEL: Record<string, { label: string; color?: string }> = {
  'save-agent': { label: '保存 Agent', color: 'green' },
  'delete-agent': { label: '删除 Agent', color: 'red' },
  'save-command': { label: '保存命令', color: 'green' },
  'delete-command': { label: '删除命令', color: 'red' },
  'save-skill': { label: '保存 Skill', color: 'green' },
  'delete-skill': { label: '删除 Skill', color: 'red' },
  'sync-import': { label: '同步导入', color: 'blue' },
  'sync-generate-agent': { label: '同步生成 Agent 正文', color: 'green' },
  'sync-generate-skill': { label: '同步生成 Skill 正文', color: 'green' },
};

interface OverlayBackup {
  id: string;
  createdAt: string;
  kind: string;
  rel: string;
  path: string;
  snapshot: string;
}

export default function History() {
  const { message, modal } = AntApp.useApp();
  const [backups, setBackups] = useState<BackupEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [overlayBackups, setOverlayBackups] = useState<OverlayBackup[]>([]);

  const load = () => {
    setLoading(true);
    api<{ backups: BackupEntry[] }>('/history')
      .then((data) => setBackups(data.backups))
      .catch((err: Error) => message.error(err.message))
      .finally(() => setLoading(false));
  };

  const loadOverlay = () => {
    api<{ items: OverlayBackup[] }>('/history/overlay')
      .then((data) => setOverlayBackups(data.items))
      .catch((err: Error) => message.error(err.message));
  };

  useEffect(() => {
    load();
    loadOverlay();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const restoreOverlay = (entry: OverlayBackup) => {
    modal.confirm({
      title: '恢复这个全局覆盖安全副本？',
      content: `会写回 ${entry.path}，并执行一次 opencode reload。`,
      okText: '恢复',
      cancelText: '取消',
      onOk: async () => {
        try {
          const result = await postJson<{ restored: string }>(
            `/history/overlay/${entry.id}/restore`,
            {},
          );
          message.success(`已恢复 ${result.restored}`);
          loadOverlay();
        } catch (err) {
          message.error((err as Error).message);
        }
      },
    });
  };

  const rollback = (entry: BackupEntry) => {
    modal.confirm({
      title: `回滚到 ${formatTime(entry.createdAt)} 的快照？`,
      content: (
        <div className="text-[13px] leading-6">
          会恢复 {entry.files.length} 个文件到写入前的状态，并重新应用当前项目
          overlay；命令类 Prompt 会同步回 SQLite。
        </div>
      ),
      okText: '回滚',
      cancelText: '取消',
      onOk: async () => {
        try {
          const result = await postJson<{
            restored: string[];
            reload?: { ok: boolean; output?: string };
            prompt?: { commandId: string; status: string };
          }>(`/history/${entry.id}/rollback`, {});
          if (result.reload && !result.reload.ok) {
            message.warning(
              `已恢复 ${result.restored.length} 个文件，但 opencode reload 未成功：${
                result.reload.output || '未知原因'
              }`,
            );
          } else {
            message.success(`已恢复 ${result.restored.length} 个文件`);
          }
          if (result.prompt) {
            message.info(
              `命令 Prompt ${result.prompt.commandId} 已同步：${result.prompt.status}`,
            );
          }
          load();
        } catch (err) {
          message.error((err as Error).message);
        }
      },
    });
  };

  const columns: ColumnsType<BackupEntry> = [
    {
      title: '时间',
      dataIndex: 'createdAt',
      width: 150,
      render: (value: string) => <span className="ab-code text-[12px]">{formatTime(value)}</span>,
    },
    {
      title: '操作',
      dataIndex: 'op',
      width: 140,
      render: (value: string) => (
        <Tag variant="filled" color={OP_LABEL[value]?.color} className="!m-0">
          {OP_LABEL[value]?.label ?? value}
        </Tag>
      ),
    },
    {
      title: '对象',
      dataIndex: 'label',
      width: 200,
      render: (value: string) => <span className="ab-code text-[12px]">{value}</span>,
    },
    {
      title: '文件',
      dataIndex: 'files',
      ellipsis: true,
      render: (files: BackupEntry['files']) => (
        <span
          className="ab-code text-[11px] text-muted"
          title={files.map((file) => file.path).join('\n')}
        >
          {files.map((file) => shortPath(file.path, 2)).join(' · ')}
        </span>
      ),
    },
    {
      title: '状态',
      key: 'state',
      width: 110,
      render: (_value, record) =>
        record.rolledBackAt ? (
          <Tag variant="filled" color="gold" className="!m-0">
            已回滚
          </Tag>
        ) : (
          <Tag variant="filled" color="green" className="!m-0">
            可回滚
          </Tag>
        ),
    },
    {
      title: '',
      key: 'actions',
      width: 110,
      align: 'right',
      render: (_value, record) => (
        <Button
          size="small"
          icon={<RollbackOutlined />}
          disabled={Boolean(record.rolledBackAt)}
          onClick={() => rollback(record)}
        >
          回滚
        </Button>
      ),
    },
  ];

  const overlayColumns: ColumnsType<OverlayBackup> = [
    {
      title: '时间',
      dataIndex: 'createdAt',
      width: 180,
      render: (value: string) => <span className="ab-code text-[11px]">{value}</span>,
    },
    {
      title: '类型',
      dataIndex: 'kind',
      width: 90,
      render: (value: string) => (
        <Tag variant="filled" className="!m-0 !text-[10px]">
          {value === 'skills' ? 'Skill' : 'Agent'}
        </Tag>
      ),
    },
    {
      title: '文件',
      dataIndex: 'rel',
      render: (value: string) => (
        <span className="ab-code break-all text-[11px] text-muted">{value}</span>
      ),
    },
    {
      title: '',
      key: 'actions',
      width: 90,
      align: 'right',
      render: (_value, record) => (
        <Button size="small" icon={<RollbackOutlined />} onClick={() => restoreOverlay(record)}>
          恢复
        </Button>
      ),
    },
  ];

  return (
    <div>
      <PageHeader
        eyebrow="Backups"
        title="历史与回滚"
        description="每次写入前都会生成快照。回滚会按文件恢复，不依赖 OpenCode 自身的历史。"
        actions={
          <Button icon={<ReloadOutlined />} onClick={load}>
            刷新
          </Button>
        }
      />

      <div className="ab-card rounded-xl">
        <div className="flex items-center gap-2 border-b border-line px-4 py-3 text-[11px] text-muted">
          <HistoryOutlined />
          <span>{backups.length} 个快照 · 最多保留 200 个</span>
        </div>
        <Table<BackupEntry>
          rowKey="id"
          dataSource={backups}
          columns={columns}
          loading={loading}
          size="middle"
          pagination={{ pageSize: 15, hideOnSinglePage: true, showSizeChanger: false }}
          expandable={{
            expandedRowRender: (record) => (
              <div className="space-y-1 py-1">
                {record.files.map((file) => (
                  <div key={file.path} className="ab-code flex items-center gap-3 text-[11px]">
                    <span className={file.existed ? 'text-accent' : 'text-amber'}>
                      {file.existed ? 'M' : 'A'}
                    </span>
                    <span className="break-all text-muted">{file.path}</span>
                  </div>
                ))}
              </div>
            ),
            rowExpandable: (record) => record.files.length > 0,
          }}
          locale={{
            emptyText: (
              <Empty
                image={Empty.PRESENTED_IMAGE_SIMPLE}
                description={
                  <span className="text-[12px] text-muted">
                    还没有写入记录，保存一个 Agent 后会出现在这里。
                  </span>
                }
              />
            ),
          }}
        />
      </div>

      {overlayBackups.length > 0 && (
        <div className="ab-card mt-5 rounded-xl">
          <div className="border-b border-line px-4 py-3">
            <div className="text-[14px] font-semibold">项目覆盖安全副本</div>
            <div className="mt-1 text-[11px] text-muted">
              切换项目时被覆盖、但目前没有被活动 overlay 管理的全局文件。项目切换通常会自动恢复；
              这里只列出孤立副本，避免误覆盖当前项目配置。
            </div>
          </div>
          <Table<OverlayBackup>
            rowKey="id"
            dataSource={overlayBackups}
            columns={overlayColumns}
            size="middle"
            pagination={false}
          />
        </div>
      )}
    </div>
  );
}