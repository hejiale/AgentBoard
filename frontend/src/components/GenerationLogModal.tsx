import { useEffect, useRef } from 'react';
import { Button, Modal } from 'antd';
import type { GenerationJob, GenerationLog } from '../types';

interface Props {
  open: boolean;
  log: GenerationLog | GenerationJob | null;
  onClose: () => void;
}

function statusOf(log: GenerationLog | GenerationJob | null): string {
  if (!log) return 'waiting';
  if ('status' in log) return log.status;
  return log.exitCode === 0 ? 'done' : 'process';
}

function formatLog(log: GenerationLog | GenerationJob): string {
  const lines = [
    `${log.cwd || '(starting)'}> ${log.command || 'opencode run --format json --agent plan'}`,
    '',
    '[prompt]',
    log.prompt || '(waiting…)',
    '',
    '[stdout]',
    log.stdout || '(waiting…)',
    '',
    '[stderr]',
    log.stderr || '(empty)',
    '',
    `[exit code] ${log.exitCode ?? 'running'}`,
    `[duration] ${(log.durationMs / 1000).toFixed(1)}s`,
  ];
  if ('error' in log && log.error) {
    lines.push('', `[error] ${log.error}`);
  }
  return lines.join('\n');
}

export default function GenerationLogModal({ open, log, onClose }: Props) {
  const bodyRef = useRef<HTMLPreElement>(null);

  useEffect(() => {
    if (!open || !log) return;
    if ('status' in log && log.status !== 'running') return;
    const body = bodyRef.current;
    if (body) body.scrollTop = body.scrollHeight;
  }, [open, log]);

  return (
    <Modal
      open={open}
      onCancel={onClose}
      width={900}
      // 打开它的 Drawer 与 Modal 默认 z-index 相同（1000），
      // Drawer 重新打开后 portal 会排到 Modal 之后并盖住 Modal。
      zIndex={1200}
      title={
        <div className="flex items-center gap-2">
          <span className="text-[15px] font-semibold">AI 生成过程</span>
          <span className="mono-label text-[9px] text-muted">OPENCODE RUN</span>
        </div>
      }
      footer={
        <Button onClick={onClose} type="primary">
          关闭
        </Button>
      }
      destroyOnHidden
    >
      <div className="ab-console">
        <div className="ab-console-bar">
          <span className="ab-console-dot" style={{ background: '#ff5f57' }} />
          <span className="ab-console-dot" style={{ background: '#febc2e' }} />
          <span className="ab-console-dot" style={{ background: '#28c840' }} />
          <span className="ab-console-title">opencode · {statusOf(log)}</span>
        </div>
        <pre ref={bodyRef} className="ab-console-body">
          {log ? formatLog(log) : '正在启动生成任务…'}
        </pre>
      </div>
    </Modal>
  );
}