import { useCallback, useEffect, useState } from 'react';
import {
  Alert,
  App as AntApp,
  Button,
  Drawer,
  Segmented,
  Space,
  Spin,
  Switch,
  Tag,
} from 'antd';
import { CopyOutlined, FolderOpenOutlined, ReloadOutlined } from '@ant-design/icons';
import { api, postJson } from '../api';
import type { LogData } from '../types';
import { formatBytes, formatTime } from '../utils';

const LOG_OPTIONS = [
  { value: 'agentboard', label: '后端' },
  { value: 'api-doctor', label: 'api-doctor' },
  { value: 'agent-router', label: '路由' },
];

interface Props {
  open: boolean;
  onClose: () => void;
}

export default function LogsDrawer({ open, onClose }: Props) {
  const { message } = AntApp.useApp();
  const [name, setName] = useState('agentboard');
  const [data, setData] = useState<LogData | null>(null);
  const [loading, setLoading] = useState(false);
  const [auto, setAuto] = useState(false);

  const load = useCallback(
    async (silent = false) => {
      if (!silent) setLoading(true);
      try {
        const result = await api<LogData>(
          `/logs?name=${encodeURIComponent(name)}&lines=400`,
        );
        setData(result);
      } catch (err) {
        message.error((err as Error).message);
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [name, message],
  );

  useEffect(() => {
    if (open) void load();
  }, [open, load]);

  useEffect(() => {
    if (!open || !auto) return;
    const timer = window.setInterval(() => {
      void load(true);
    }, 3000);
    return () => window.clearInterval(timer);
  }, [open, auto, load]);

  const revealLogs = async () => {
    try {
      await postJson('/reveal/logs', {});
    } catch (err) {
      message.error((err as Error).message);
    }
  };

  const copyPath = async () => {
    if (!data?.path) return;
    try {
      await navigator.clipboard.writeText(data.path);
      message.success('日志路径已复制');
    } catch {
      message.warning('复制失败，请手动从下方路径复制');
    }
  };

  return (
    <Drawer
      title="运行日志"
      size={820}
      open={open}
      onClose={onClose}
      extra={
        <Space size={6}>
          <Button size="small" icon={<ReloadOutlined />} loading={loading} onClick={() => load()}>
            刷新
          </Button>
          <Button size="small" icon={<FolderOpenOutlined />} onClick={revealLogs}>
            打开目录
          </Button>
        </Space>
      }
    >
      <div className="mb-3 flex flex-wrap items-center gap-3">
        <Segmented
          value={name}
          onChange={(value) => setName(String(value))}
          options={LOG_OPTIONS}
        />
        <span className="flex items-center gap-2 text-[11px] text-muted">
          <Switch size="small" checked={auto} onChange={setAuto} />
          每 3 秒刷新
        </span>
        {data?.exists && (
          <Tag variant="filled" className="!m-0">
            {formatBytes(data.size)} · {formatTime(data.modifiedAt ?? '')}
          </Tag>
        )}
      </div>

      {data && !data.exists && (
        <Alert
          type="info"
          showIcon
          className="mb-3"
          message="日志文件还没有生成"
          description={data.path}
        />
      )}

      {data?.path && (
        <div className="mb-2 flex items-center gap-2 text-[11px] text-muted">
          <span className="ab-code truncate" title={data.path}>
            {data.path}
          </span>
          <Button size="small" type="text" icon={<CopyOutlined />} onClick={copyPath}>
            复制路径
          </Button>
        </div>
      )}

      <Spin spinning={loading}>
        <pre className="ab-code max-h-[64vh] min-h-[260px] overflow-auto whitespace-pre rounded-lg border border-line bg-[#17211c] p-3 text-[11px] leading-5 text-[#d7e5dd]">
          {data?.text || (data?.exists ? '（空日志）' : '（暂无日志）')}
        </pre>
      </Spin>
    </Drawer>
  );
}