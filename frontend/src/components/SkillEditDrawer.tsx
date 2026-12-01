import { useEffect, useState } from 'react';
import { App as AntApp, Button, Drawer, Form, Input, Spin, Tag } from 'antd';
import { RobotOutlined } from '@ant-design/icons';
import { api, putJson } from '../api';
import type { SkillDetail, SkillItem, SkillSaveResult } from '../types';
import { useGenerationJob } from '../hooks/useGenerationJob';
import GenerationLogModal from './GenerationLogModal';

interface Props {
  open: boolean;
  skill: SkillItem | null;
  onClose: () => void;
  onSaved: (result: SkillSaveResult) => void;
}

export default function SkillEditDrawer({ open, skill, onClose, onSaved }: Props) {
  const { message } = AntApp.useApp();
  const [form] = Form.useForm();
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [logOpen, setLogOpen] = useState(false);
  const [detail, setDetail] = useState<SkillDetail | null>(null);
  const {
    job: generationJob,
    running: generating,
    start: startGeneration,
    reset: resetGeneration,
  } = useGenerationJob({
    kind: 'skill',
    onDone: (job) => {
      form.setFieldsValue({ body: job.markdown ?? '' });
      message.success('AI 已优化正文，请检查后保存');
    },
    onError: (content) => message.error(content),
  });

  useEffect(() => {
    if (!open || !skill) return;
    setLoading(true);
    setDetail(null);
    resetGeneration();
    setLogOpen(false);
    form.resetFields();
    const params = new URLSearchParams({ scope: skill.scope, dir: skill.dir });
    if (skill.projectId) params.set('projectId', skill.projectId);
    api<SkillDetail>(`/skills/detail?${params.toString()}`)
      .then((data) => {
        setDetail(data);
        form.setFieldsValue({
          name: data.id,
          descriptionZh: data.descriptionZh ?? '',
          description: data.description,
          body: data.body,
        });
      })
      .catch((err: Error) => message.error(err.message))
      .finally(() => setLoading(false));
  }, [open, skill, form, message, resetGeneration]);

  const generateBody = async () => {
    const descriptionZh = String(form.getFieldValue('descriptionZh') ?? '').trim();
    const description = String(form.getFieldValue('description') ?? '').trim();
    if (!descriptionZh && !description) {
      message.warning('请先填写中文或英文描述');
      return;
    }
    if (generating) return;
    try {
      await startGeneration({
        name: form.getFieldValue('name') ?? '',
        description,
        descriptionZh,
        body: String(form.getFieldValue('body') ?? ''),
      });
      setLogOpen(true);
    } catch (err) {
      setLogOpen(false);
      message.error((err as Error).message);
    }
  };

  const save = async () => {
    if (!skill || !detail) return;
    const values = await form.validateFields();
    setSaving(true);
    try {
      const result = await putJson<SkillSaveResult>('/skills', {
        scope: skill.scope,
        projectId: skill.projectId,
        dir: skill.dir,
        name: values.name || skill.dir,
        description: values.description ?? '',
        descriptionZh: values.descriptionZh ?? '',
        body: values.body,
      });
      onSaved(result);
      message.success(
        result.verified
          ? result.reload?.ok
            ? '已保存并同步到 OpenCode'
            : '已保存，但 reload 有告警'
          : '已保存到 AgentBoard；项目未激活，暂未同步全局',
      );
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
    <Drawer
      title={
        <div className="flex items-center gap-2">
          <span className="text-[16px] font-semibold">编辑 Skill</span>
          {skill && (
            <Tag variant="filled" color={skill.scope === 'project' ? 'gold' : 'green'}>
              {skill.scope === 'project' ? '项目级' : '全局'}
            </Tag>
          )}
        </div>
      }
      size={680}
      open={open}
      onClose={onClose}
      maskClosable={!saving && !generating}
      closable={!saving && !generating}
      destroyOnHidden
      footer={
        <div className="flex items-center justify-between gap-3 py-1">
          <span className="text-[11px] text-muted">
            保存会备份原文件，并执行 opencode reload。
          </span>
          <div className="flex shrink-0 gap-2">
            <Button onClick={onClose} disabled={saving || generating}>
              取消
            </Button>
            <Button type="primary" loading={saving} onClick={save}>
              保存修改
            </Button>
          </div>
        </div>
      }
    >
      <Spin spinning={loading}>
        <Form form={form} layout="vertical" disabled={loading || saving || generating}>
          <div className="rounded-lg border border-line bg-white/60 px-3 py-2.5 text-[11px] leading-6 text-muted">
            <div>
              目录：<span className="ab-code">{skill?.dir ?? '—'}</span>
              {skill?.projectName ? ` · ${skill.projectName}` : ''}
            </div>
            <div className="ab-code break-all">{detail?.path ?? skill?.path ?? ''}</div>
          </div>

          <div className="mt-4 grid gap-4 sm:grid-cols-2">
            <Form.Item label="显示名称" name="name" extra="写入 frontmatter 的 name">
              <Input placeholder="例如 My Skill" autoComplete="off" />
            </Form.Item>
            <Form.Item label="中文描述" name="descriptionZh" extra="列表展示优先使用中文描述">
              <Input placeholder="这个 Skill 做什么、什么时候使用" />
            </Form.Item>
          </div>

          <Form.Item label="英文描述" name="description" extra="OpenCode 自动选择 Skill 时使用">
            <Input.TextArea rows={2} maxLength={1000} showCount />
          </Form.Item>

          <Form.Item
            label={
              <span className="flex items-center gap-2">
                SKILL.md 正文
                <Button
                  type="link"
                  size="small"
                  icon={<RobotOutlined />}
                  loading={generating}
                  disabled={saving}
                  onClick={generateBody}
                  className="!px-0 !text-[11px]"
                >
                  AI 生成 / 优化
                </Button>
                <Button
                  type="link"
                  size="small"
                  disabled={!generationJob}
                  onClick={() => setLogOpen(true)}
                  title={generationJob ? '查看本次 AI 生成过程' : '生成完成后可查看'}
                  className="!px-0 !text-[11px]"
                >
                  查看
                </Button>
              </span>
            }
            name="body"
            rules={[{ required: true, message: '请填写正文' }]}
            extra="已有正文会按原内容优化；生成后请检查再保存。"
          >
            <Input.TextArea rows={14} className="!font-mono !text-[12px]" />
          </Form.Item>
        </Form>
      </Spin>
    </Drawer>
    <GenerationLogModal
      open={logOpen}
      log={generationJob}
      onClose={() => setLogOpen(false)}
    />
    </>
  );
}