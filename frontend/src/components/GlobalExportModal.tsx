import { useEffect, useMemo, useState } from 'react';
import {
  Alert,
  App as AntApp,
  Button,
  Checkbox,
  Modal,
  Tag,
} from 'antd';
import { ExportOutlined } from '@ant-design/icons';
import { postJson } from '../api';
import type {
  GlobalExportResponse,
  GlobalTarget,
  GlobalTargetId,
  Scope,
} from '../types';

interface Props {
  open: boolean;
  kind: 'agent' | 'skill';
  itemName: string;
  scope: Scope;
  projectId?: string | null;
  projectName?: string | null;
  sourcePath: string;
  targets: GlobalTarget[];
  onClose: () => void;
}

const STATUS_LABEL: Record<string, string> = {
  written: '已写入',
  'already-present': '已存在',
  'already-synced': '当前项目已同步',
};

export default function GlobalExportModal({
  open,
  kind,
  itemName,
  scope,
  projectId,
  projectName,
  sourcePath,
  targets,
  onClose,
}: Props) {
  const { message, modal } = AntApp.useApp();
  const [selected, setSelected] = useState<GlobalTargetId[]>([]);
  const [overwrite, setOverwrite] = useState(false);
  const [busy, setBusy] = useState(false);

  const allTargetIds = useMemo(
    () => targets.map((target) => target.id),
    [targets],
  );

  useEffect(() => {
    if (!open) return;
    setSelected(allTargetIds);
    setOverwrite(false);
    setBusy(false);
  }, [open, itemName, allTargetIds]);

  const toggleTarget = (targetId: GlobalTargetId) => {
    setSelected((current) =>
      current.includes(targetId)
        ? current.filter((item) => item !== targetId)
        : [...current, targetId],
    );
  };

  const submit = async () => {
    if (selected.length === 0) {
      message.warning('请至少选择一个全局配置目标');
      return;
    }
    setBusy(true);
    try {
      const endpoint =
        kind === 'agent' ? '/agents/global-export' : '/skills/global-export';
      const payload =
        kind === 'agent'
          ? {
              id: itemName,
              scope,
              projectId: projectId ?? null,
              targets: selected,
              overwrite,
            }
          : {
              dir: itemName,
              scope,
              projectId: projectId ?? null,
              targets: selected,
              overwrite,
            };
      const result = await postJson<GlobalExportResponse>(endpoint, payload);
      const targetLabels = Object.fromEntries(
        targets.map((target) => [target.id, target.label]),
      );
      modal.info({
        title: '已导入全局配置',
        width: 640,
        okText: '知道了',
        content: (
          <div className="space-y-3 text-[12px] leading-6">
            <div className="space-y-2">
              {result.results.map((item) => (
                <div
                  key={`${item.target}:${item.path}`}
                  className="rounded-lg border border-line bg-wash px-3 py-2"
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-ink">
                      {targetLabels[item.target] ?? item.target}
                    </span>
                    <Tag
                      variant="filled"
                      color={item.status === 'written' ? 'green' : 'default'}
                      className="!m-0 !text-[10px]"
                    >
                      {STATUS_LABEL[item.status] ?? item.status}
                    </Tag>
                    {item.message && (
                      <span className="text-[11px] text-muted">{item.message}</span>
                    )}
                  </div>
                  <div className="ab-code mt-1 break-all text-[11px] text-muted">
                    {item.path}
                  </div>
                </div>
              ))}
            </div>
            {result.warnings.length > 0 && (
              <Alert
                type="warning"
                showIcon
                message="导出完成，但有注意事项"
                description={
                  <ul className="mb-0 list-disc pl-5">
                    {result.warnings.map((warning) => (
                      <li key={warning}>{warning}</li>
                    ))}
                  </ul>
                }
              />
            )}
          </div>
        ),
      });
      onClose();
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const label = kind === 'agent' ? 'Agent' : 'Skill';

  return (
    <Modal
      open={open}
      width={640}
      title={`导入全局配置 · ${label} ${itemName}`}
      onCancel={onClose}
      maskClosable={!busy}
      closable={!busy}
      keyboard={!busy}
      footer={
        <div className="flex justify-end gap-2">
          <Button onClick={onClose} disabled={busy}>
            取消
          </Button>
          <Button
            type="primary"
            icon={<ExportOutlined />}
            loading={busy}
            disabled={selected.length === 0}
            onClick={() => void submit()}
          >
            导入 {selected.length} 个目标
          </Button>
        </div>
      }
    >
      <div className="space-y-4">
        <div className="rounded-lg border border-line bg-wash px-3 py-2.5 text-[11px] leading-6 text-muted">
          <div>
            来源：
            <Tag
              variant="filled"
              color={scope === 'project' ? 'gold' : 'green'}
              className="!m-0 !text-[10px]"
            >
              {scope === 'project' ? `项目级 · ${projectName || projectId || ''}` : '全局'}
            </Tag>
          </div>
          <div className="ab-code mt-1 break-all">{sourcePath}</div>
        </div>

        <div>
          <div className="mb-2 text-[12px] font-semibold text-ink">目标全局配置</div>
          <Checkbox.Group
            value={selected}
            onChange={(values) => setSelected(values as GlobalTargetId[])}
            className="!block"
          >
            <div className="grid gap-2">
              {targets.map((target) => {
                const dir = kind === 'agent' ? target.agentsDir : target.skillsDir;
                const checked = selected.includes(target.id);
                return (
                  <div
                    key={target.id}
                    className={`flex items-start gap-3 rounded-lg border px-3 py-2.5 transition-colors ${
                      checked
                        ? 'border-[#3f9d7f]/60 bg-[#3f9d7f]/10'
                        : 'border-line bg-wash hover:border-line'
                    }`}
                  >
                    <Checkbox
                      value={target.id}
                      aria-label={target.label}
                      className="mt-0.5"
                    />
                    <span
                      className="min-w-0 flex-1 cursor-pointer"
                      onClick={() => toggleTarget(target.id)}
                    >
                      <span className="block text-[12px] font-semibold text-ink">
                        {target.label}
                      </span>
                      <span className="ab-code mt-1 block break-all text-[11px] text-muted">
                        {dir}
                      </span>
                    </span>
                  </div>
                );
              })}
            </div>
          </Checkbox.Group>
        </div>

        {kind === 'agent' && (
          <Alert
            type="info"
            showIcon
            message="Codex 使用 TOML 自定义 Agent 格式"
            description="会导出 name、description、developer_instructions 和关联 Skill 名称；OpenCode 的模型、权限与路径约束不会自动映射。"
          />
        )}

        <Checkbox
          checked={overwrite}
          onChange={(event) => setOverwrite(event.target.checked)}
        >
          覆盖已有同名文件（覆盖前会先备份）
        </Checkbox>

        <div className="text-[11px] leading-5 text-muted">
          OpenCode 写入后会执行 reload；Codex 全局配置通常在新会话或重启 Codex 后生效。
        </div>
      </div>
    </Modal>
  );
}
