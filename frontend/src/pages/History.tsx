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
};

export default function History() {
  const { message, modal } = AntApp.useApp();
  const [backups, setBackups] = useState<BackupEntry[]>([]);
  const [loading, setLoading] = useState(true);

  const load = () => {
    setLoading(true);
    api<{ backups: BackupEntry[] }>('/history')
      .then((data) => setBackups(data.backups))
      .catch((err: Error) => message.error(err.message))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const rollback = (entry: BackupEntry) => {
    modal.confirm({
      title: `回滚到 ${formatTime(entry.createdAt)} 的快照？`,
      content: (
        <div className="text-[13px] leading-6">
          会恢复 {entry.files.length} 个文件到写入前的状态，之后执行一次 opencode reload。
        </div>
      ),
      okText: '回滚',
      cancelText: '取消',
      onOk: async () => {
        try {
          const result = await postJson<{ restored: string[] }>(
            `/history/${entry.id}/rollback`,
            {},
          );
          message.success(`已恢复 ${result.restored.length} 个文件`);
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
    </div>
  );
}