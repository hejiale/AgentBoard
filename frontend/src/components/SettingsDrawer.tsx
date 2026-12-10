import { useEffect, useState } from 'react';
import { App as AntApp, Alert, AutoComplete, Button, Drawer, Form, Input, InputNumber, Space, Tag } from 'antd';
import {
  FileTextOutlined,
  FolderOpenOutlined,
  SettingOutlined,
} from '@ant-design/icons';
import { api, postJson, putJson } from '../api';
import type { SettingsData } from '../types';

interface Props {
  open: boolean;
  onClose: () => void;
  onSaved: () => void;
}

export default function SettingsDrawer({ open, onClose, onSaved }: Props) {
  const { message } = AntApp.useApp();
  const [form] = Form.useForm();
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [data, setData] = useState<SettingsData | null>(null);
  const [modelOptions, setModelOptions] = useState<string[]>([]);

  useEffect(() => {
    if (!open) return;
    setLoading(true);
    api<SettingsData>('/settings')
      .then((result) => {
        setData(result);
        form.setFieldsValue({
          dataDir: result.dataDir,
          opencodeConfigDir: result.settings.opencodeConfigDir,
          generationModel: result.settings.generationModel ?? '',
          browserPort: result.settings.browser.port ?? 9333,
          viewportWidth: result.settings.browser.viewport?.width ?? 1280,
          viewportHeight: result.settings.browser.viewport?.height ?? 800,
        });
      })
      .catch((err: Error) => message.error(err.message))
      .finally(() => setLoading(false));
    api<{ models: string[] }>('/models')
      .then((result) => setModelOptions(result.models ?? []))
      .catch(() => setModelOptions([]));
  }, [open, form, message]);

  const save = async () => {
    const values = await form.validateFields();
    setSaving(true);
    try {
      const result = await putJson<{
        warnings: string[];
        restartRequired?: boolean;
      }>('/settings', {
        dataDir: values.dataDir ?? '',
        opencodeConfigDir: values.opencodeConfigDir ?? '',
        generationModel: values.generationModel ?? '',
        browserPort: values.browserPort,
        viewportWidth: values.viewportWidth,
        viewportHeight: values.viewportHeight,
      });
      if (result.warnings?.length) {
        result.warnings.forEach((warning) => message.warning(warning));
      }
      if (result.restartRequired) {
        message.warning('数据目录已保存，关闭并重新启动 AgentBoard 后生效');
      } else {
        message.success('设置已保存');
      }
      onSaved();
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setSaving(false);
    }
  };

  const reveal = async (kind: string) => {
    try {
      await postJson(`/reveal/${kind}`, {});
    } catch (err) {
      message.error((err as Error).message);
    }
  };

  const envPinned = data?.homeSource === 'env';
  const envMatches = Boolean(envPinned && data?.envHome && data.envHome === data.dataDir);

  return (
    <Drawer
      title="工作台设置"
      size={560}
      open={open}
      onClose={onClose}
      footer={
        <div className="flex justify-end gap-2 py-1">
          <Button onClick={onClose}>取消</Button>
          <Button type="primary" loading={saving} onClick={save}>
            保存
          </Button>
        </div>
      }
    >
      <Alert
        type="info"
        showIcon
        className="mb-5"
        message="全局优先，所有配置都在本机"
        description={
          <div className="text-[12px] leading-6">
            <div>
              数据目录：
              <span className="ab-code ml-1">{data?.dataDir ?? '—'}</span>
            </div>
            <div>
              OpenCode 全局配置：
              <span className="ab-code ml-1">{data?.discovered.configDir ?? '—'}</span>
            </div>
            <div>Agent / Skill 默认写入全局；项目目录请在左侧「项目」页添加和管理。</div>
          </div>
        }
      />
      {envPinned && !envMatches && (
        <Alert
          type="info"
          showIcon
          className="mb-4"
          message="当前数据目录由 AGENTBOARD_HOME 固定"
          description={`${data?.envHome}；修改下方数据目录不会生效，请先移除该用户环境变量。`}
        />
      )}
      <Form form={form} layout="vertical" disabled={loading}>
        <Form.Item
          label="数据目录"
          name="dataDir"
          extra="修改后需重启 AgentBoard；不会自动搬迁旧数据。"
        >
          <Input
            placeholder={'例如 D:\\AgentBoardData'}
            className="ab-code"
            disabled={envPinned}
          />
        </Form.Item>
        {envMatches && (
          <div className="-mt-3 mb-4 text-[11px] leading-5 text-muted">
            当前数据目录由用户环境变量 <span className="ab-code">AGENTBOARD_HOME</span>{' '}
            固定为 {data?.envHome}；如需在设置页切换，请先移除该变量。
          </div>
        )}
        <div className="mb-5 flex flex-wrap gap-2">
          <Button
            size="small"
            icon={<FolderOpenOutlined />}
            disabled={!data}
            onClick={() => reveal('data')}
          >
            数据目录
          </Button>
          <Button
            size="small"
            icon={<FileTextOutlined />}
            disabled={!data}
            onClick={() => reveal('logs')}
          >
            日志目录
          </Button>
          <Button
            size="small"
            icon={<SettingOutlined />}
            disabled={!data}
            onClick={() => reveal('opencode')}
          >
            OpenCode 配置
          </Button>
        </div>
        <Form.Item
          label="OpenCode 配置目录"
          name="opencodeConfigDir"
          extra="留空则通过 opencode debug paths 自动发现"
        >
          <Input placeholder="自动发现" />
        </Form.Item>
        <Form.Item
          label="AI 生成模型"
          name="generationModel"
          extra="用于 Agent / Skill / 用例步骤的 AI 生成；留空使用 OpenCode 默认模型。默认模型无效或输出上限过大时，AI 生成会报上下文超限，这里指定一个可用模型即可。"
        >
          <AutoComplete
            allowClear
            options={modelOptions.map((value) => ({ value }))}
            placeholder="例如 alibaba-token-plan-cn/qwen3.8-max"
            filterOption={(input, option) =>
              String(option?.value ?? '')
                .toLowerCase()
                .includes(input.toLowerCase())
            }
          />
        </Form.Item>

        <div className="mb-4 mt-6 flex items-center gap-2">
          <span className="mono-label text-[9px] text-muted">Browser Lab</span>
          <span className="h-px flex-1 bg-line" />
        </div>

        <div className="mb-4 rounded-lg border border-line bg-wash px-3 py-2.5">
          <div className="flex items-center gap-2">
            <Tag variant="filled" color="blue" className="!m-0">
              Microsoft Edge
            </Tag>
            <span className="text-[12px] text-muted">v1 固定使用系统 Edge</span>
          </div>
          <div className="mt-1 text-[11px] text-muted">
            独立 profile + CDP，不读取你日常浏览器的登录态。
          </div>
        </div>

        <Form.Item
          label="CDP 端口"
          name="browserPort"
          extra="修改后需要重启 AgentBoard 和调试浏览器才会生效"
        >
          <InputNumber min={1024} max={65535} className="!w-[160px]" />
        </Form.Item>

        <Space size={16} className="w-full">
          <Form.Item label="默认视口宽" name="viewportWidth" className="!mb-4">
            <InputNumber min={320} max={3840} className="!w-[140px]" />
          </Form.Item>
          <Form.Item label="默认视口高" name="viewportHeight" className="!mb-4">
            <InputNumber min={240} max={2160} className="!w-[140px]" />
          </Form.Item>
        </Space>
      </Form>
    </Drawer>
  );
}