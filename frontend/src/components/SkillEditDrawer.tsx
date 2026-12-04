import { useCallback, useEffect, useState } from 'react';
import { Alert, App as AntApp, Button, Drawer, Form, Input, Spin, Tag } from 'antd';
import { RobotOutlined, SafetyCertificateOutlined } from '@ant-design/icons';
import { api, postJson, putJson } from '../api';
import type { SkillDetail, SkillItem, SkillRepairResult, SkillSaveResult } from '../types';
import { useGenerationJob } from '../hooks/useGenerationJob';
import GenerationLogModal from './GenerationLogModal';

interface Props {
  open: boolean;
  skill: SkillItem | null;
  onClose: () => void;
  onSaved: (result: SkillSaveResult) => void;
  onRepaired?: () => void;
}

export default function SkillEditDrawer({
  open,
  skill,
  onClose,
  onSaved,
  onRepaired,
}: Props) {
  const { message } = AntApp.useApp();
  const [form] = Form.useForm();
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [repairing, setRepairing] = useState(false);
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

  const loadDetail = useCallback(async () => {
    if (!skill) return;
    setLoading(true);
    const params = new URLSearchParams({ scope: skill.scope, dir: skill.dir });
    if (skill.projectId) params.set('projectId', skill.projectId);
    try {
      const data = await api<SkillDetail>(`/skills/detail?${params.toString()}`);
      setDetail(data);
      form.setFieldsValue({
        name: data.id,
        descriptionZh: data.descriptionZh ?? '',
        description: data.description,
        body: data.body,
      });
      if (data.corrupted) {
        message.warning('读取到的 SKILL.md 疑似乱码，可点「尝试修复」重新写入文件流');
      }
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setLoading(false);
    }
  }, [skill, form, message]);

  useEffect(() => {
    if (!open || !skill) return;
    setDetail(null);
    resetGeneration();
    setLogOpen(false);
    form.resetFields();
    void loadDetail();
  }, [open, skill, form, resetGeneration, loadDetail]);

  const repair = async () => {
    if (!skill || repairing) return;
    setRepairing(true);
    try {
      const result = await postJson<SkillRepairResult>('/skills/repair', {
        scope: skill.scope,
        projectId: skill.projectId,
        dir: skill.dir,
      });
      message.success(
        result.repairedFrom === 'current'
          ? '已重新写入文件，读取恢复正常'
          : `已从 ${result.repairedFrom} 恢复并重新写入文件`,
      );
      onRepaired?.();
      await loadDetail();
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setRepairing(false);
    }
  };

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
      maskClosable={!saving && !generating && !repairing}
      closable={!saving && !generating && !repairing}
      destroyOnHidden
      footer={
        <div className="flex items-center justify-between gap-3 py-1">
          <span className="text-[11px] text-muted">
            {detail?.corrupted
              ? '正文疑似乱码，请先尝试修复，或手动替换为正常正文再保存。'
              : '保存会备份原文件，并执行 opencode reload。'}
          </span>
          <div className="flex shrink-0 gap-2">
            <Button onClick={onClose} disabled={saving || generating || repairing}>
              取消
            </Button>
            <Button
              type="primary"
              loading={saving}
              disabled={repairing}
              onClick={save}
            >
              保存修改
            </Button>
          </div>
        </div>
      }
    >
      <Spin spinning={loading}>
        <Form
          form={form}
          layout="vertical"
          disabled={loading || saving || generating || repairing}
        >
          <div className="rounded-lg border border-line bg-white/60 px-3 py-2.5 text-[11px] leading-6 text-muted">
            <div>
              目录：<span className="ab-code">{skill?.dir ?? '—'}</span>
              {skill?.projectName ? ` · ${skill.projectName}` : ''}
            </div>
            <div className="ab-code break-all">{detail?.path ?? skill?.path ?? ''}</div>
          </div>

          {detail?.corrupted && (
            <Alert
              className="mt-3"
              type="error"
              showIcon
              message="SKILL.md 读取异常（疑似乱码 / 文件流未刷新）"
              description={
                <div className="text-[12px] leading-5">
                  文件本身可能正常，但当前客户端读到了未初始化的文件流。
                  <div className="mt-2 flex flex-wrap items-center gap-2">
                    <Button
                      size="small"
                      type="primary"
                      icon={<SafetyCertificateOutlined />}
                      loading={repairing}
                      onClick={repair}
                    >
                      尝试修复
                    </Button>
                    <span className="text-[11px] text-muted">
                      会从当前文件、项目源文件或最近备份里找一份正常内容并重写。
                    </span>
                  </div>
                </div>
              }
            />
          )}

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
                  disabled={saving || repairing}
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