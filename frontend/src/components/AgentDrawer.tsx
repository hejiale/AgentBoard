import { useEffect, useMemo, useState } from 'react';
import {
  Alert,
  App as AntApp,
  AutoComplete,
  Button,
  Drawer,
  Form,
  Input,
  InputNumber,
  Radio,
  Select,
  Space,
  Tabs,
  Tag,
} from 'antd';
import { DeleteOutlined, PlusOutlined, RobotOutlined } from '@ant-design/icons';
import { api, postJson } from '../api';
import type {
  AgentDetail,
  AgentPayload,
  AgentProfile,
  AgentSkillOption,
  AgentSkillRef,
  PermissionRule,
  ProjectItem,
  SaveResult,
  Scope,
} from '../types';
import { agentPath, buildAgentPreview, shortPath, skillKey } from '../utils';
import { AGENT_TEMPLATES } from '../templates';
import { useGenerationJob } from '../hooks/useGenerationJob';
import GenerationLogModal from './GenerationLogModal';

interface PreviewResult {
  markdown: string;
  path: string;
  exists: boolean;
  warnings: string[];
  errors?: string[];
}

interface Props {
  open: boolean;
  mode: 'create' | 'edit';
  scope: Scope;
  projectId?: string | null;
  agentId?: string;
  projects: ProjectItem[];
  activeProjectId: string;
  onClose: () => void;
  onSaved: (result: SaveResult) => void;
}

const ACTIONS = [
  'read',
  'glob',
  'grep',
  'edit',
  'shell',
  'webfetch',
  'websearch',
  'skill',
  'subagent',
  'external_directory',
  '*',
];

const DEFAULT_RULES: PermissionRule[] = [
  { action: 'read', resource: '*', effect: 'allow' },
  { action: 'edit', resource: '*', effect: 'ask' },
  { action: 'shell', resource: '*', effect: 'ask' },
];

const DEFAULT_PROFILE: AgentProfile = {
  capabilities: [],
  triggers: [],
  allowPaths: [],
  denyPaths: [],
  owner: '',
  version: '1.0.0',
  routePriority: 0,
};

const CAPABILITY_OPTIONS = [
  { value: 'ui', label: 'UI · 页面 / 组件' },
  { value: 'api', label: 'API · 接口 / 类型' },
  { value: 'debug', label: 'Debug · 报错 / 排查' },
  { value: 'test', label: 'Test · 测试 / 回归' },
  { value: 'review', label: 'Review · 代码审查' },
  { value: 'i18n', label: 'i18n · 多语言' },
  { value: 'release', label: 'Release · 发布 / 合并' },
];

const splitLines = (value: unknown): string[] =>
  String(value ?? '')
    .split('\n')
    .map((item) => item.trim())
    .filter(Boolean);

const joinLines = (value: string[] | undefined): string => (value ?? []).join('\n');

const profileFields = (profile?: AgentProfile | null) => {
  const data = profile ?? DEFAULT_PROFILE;
  return {
    capabilities: data.capabilities,
    triggers: joinLines(data.triggers),
    allowPaths: joinLines(data.allowPaths),
    denyPaths: joinLines(data.denyPaths),
    owner: data.owner,
    version: data.version,
    routePriority: data.routePriority ?? 0,
  };
};

export default function AgentDrawer({
  open,
  mode,
  scope,
  projectId,
  agentId,
  projects,
  activeProjectId,
  onClose,
  onSaved,
}: Props) {
  const { message, modal } = AntApp.useApp();
  const [form] = Form.useForm();
  const [tab, setTab] = useState('form');
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [checking, setChecking] = useState(false);
  const [logOpen, setLogOpen] = useState(false);
  const [check, setCheck] = useState<PreviewResult | null>(null);
  const {
    job: generationJob,
    running: generating,
    start: startGeneration,
    reset: resetGeneration,
  } = useGenerationJob({
    kind: 'agent',
    onDone: (job) => {
      form.setFieldsValue({ body: job.markdown ?? '' });
      (job.warnings ?? []).forEach((warning) => message.warning(warning));
      message.success('AI 已生成 System Prompt，请检查后保存');
    },
    onError: (content) => message.error(content),
  });
  const [skillOptions, setSkillOptions] = useState<AgentSkillOption[]>([]);
  const [missingSkills, setMissingSkills] = useState<AgentSkillRef[]>([]);
  const [skillsLoading, setSkillsLoading] = useState(false);
  const [modelOptions, setModelOptions] = useState<string[]>([]);
  const [modelsLoading, setModelsLoading] = useState(false);
  const scopeValue = Form.useWatch('scope', form) as Scope | undefined;
  const projectIdValue = Form.useWatch('projectId', form) as string | null | undefined;
  const selectedSkillKeys = Form.useWatch('skills', form) as string[] | undefined;
  const hasProject = projects.length > 0;

  const watched = Form.useWatch([], form) as Partial<AgentPayload> | undefined;
  const previewSkills = useMemo(() => {
    const byKey = new Map(skillOptions.map((item) => [skillKey(item), item]));
    return (selectedSkillKeys ?? [])
      .map((key) => byKey.get(key))
      .filter((item): item is AgentSkillOption => Boolean(item));
  }, [selectedSkillKeys, skillOptions]);
  const preview = useMemo(
    () => buildAgentPreview(watched ?? {}, previewSkills),
    [watched, previewSkills],
  );
  const skillGroups = useMemo(() => {
    const toOption = (item: AgentSkillOption) => ({
      value: skillKey(item),
      label: `${item.runtimeId}${
        item.name && item.name !== item.runtimeId ? ` · ${item.name}` : ''
      }`,
      title: item.descriptionZh || item.description || item.path,
    });
    const projectSkills = skillOptions.filter((item) => item.scope === 'project');
    const globalSkills = skillOptions.filter((item) => item.scope === 'global');
    return [
      projectSkills.length
        ? {
            label: `项目级 · ${projectSkills[0].projectName ?? ''}`,
            options: projectSkills.map(toOption),
          }
        : null,
      globalSkills.length ? { label: '全局', options: globalSkills.map(toOption) } : null,
    ].filter((group): group is { label: string; options: ReturnType<typeof toOption>[] } =>
      Boolean(group),
    );
  }, [skillOptions]);

  useEffect(() => {
    if (!open) return;
    setTab('form');
    setCheck(null);
    setMissingSkills([]);
    resetGeneration();
    setLogOpen(false);
    form.resetFields();
    if (mode === 'edit' && agentId) {
      setLoading(true);
      const params = new URLSearchParams({ scope });
      if (projectId) params.set('projectId', projectId);
      api<AgentDetail>(`/agents/${agentPath(agentId)}?${params.toString()}`)
        .then((detail) => {
          form.setFieldsValue({
            id: detail.id,
            scope: detail.scope,
            projectId: detail.projectId,
            description: detail.description,
            mode: detail.mode,
            model: detail.model,
            color: detail.color,
            steps: detail.steps,
            hidden: detail.hidden,
            permissions: detail.permissions?.length ? detail.permissions : DEFAULT_RULES,
            skills: (detail.skills ?? []).map(skillKey),
            ...profileFields(detail.profile),
            body: detail.body,
          });
          setMissingSkills(detail.missingSkills ?? []);
        })
        .catch((err: Error) => message.error(err.message))
        .finally(() => setLoading(false));
    } else {
      form.setFieldsValue({
        scope,
        projectId:
          scope === 'project' ? projectId || activeProjectId || projects[0]?.id || null : null,
        mode: 'primary',
        color: '#2c7a63',
        permissions: DEFAULT_RULES,
        skills: [],
        ...profileFields(DEFAULT_PROFILE),
        body: '',
      });
    }
  }, [
    open,
    mode,
    agentId,
    scope,
    projectId,
    activeProjectId,
    projects,
    form,
    message,
    resetGeneration,
  ]);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    setModelsLoading(true);
    api<{ models: string[] }>('/models')
      .then((data) => {
        if (!cancelled) setModelOptions(data.models ?? []);
      })
      .catch(() => {
        if (!cancelled) setModelOptions([]);
      })
      .finally(() => {
        if (!cancelled) setModelsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const effectiveScope = scopeValue ?? scope;
    const effectiveProjectId =
      effectiveScope === 'project'
        ? projectIdValue || projectId || activeProjectId || projects[0]?.id || null
        : null;
    if (effectiveScope === 'project' && !effectiveProjectId) {
      setSkillOptions([]);
      return;
    }
    let cancelled = false;
    setSkillsLoading(true);
    const params = new URLSearchParams({ scope: effectiveScope });
    if (effectiveProjectId) params.set('projectId', effectiveProjectId);
    api<{ skills: AgentSkillOption[] }>(`/agents/skills?${params.toString()}`)
      .then((data) => {
        if (!cancelled) setSkillOptions(data.skills);
      })
      .catch((err: Error) => {
        if (!cancelled) {
          setSkillOptions([]);
          message.error(err.message);
        }
      })
      .finally(() => {
        if (!cancelled) setSkillsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [
    open,
    scopeValue,
    projectIdValue,
    scope,
    projectId,
    activeProjectId,
    projects,
    message,
  ]);

  const selectedSkillRefs = (keys: string[]): AgentSkillRef[] => {
    const byKey = new Map(skillOptions.map((item) => [skillKey(item), item]));
    return keys
      .map((key) => byKey.get(key))
      .filter((item): item is AgentSkillOption => Boolean(item))
      .map((item) => ({ scope: item.scope, projectId: item.projectId, dir: item.dir }));
  };

  const collect = async (): Promise<AgentPayload> => {
    const values = await form.validateFields();
    const selected = (values.skills ?? []) as string[];
    if (skillsLoading) {
      throw new Error('Skill 列表加载中，请稍候再保存');
    }
    if (selected.length > 0 && skillOptions.length === 0 && missingSkills.length === 0) {
      throw new Error('Skill 列表加载失败，请重试');
    }
    const skills = selectedSkillRefs(selected);
    if (selected.length !== skills.length) {
      message.warning('部分 Skill 当前不可用，已从本次保存中移除');
    }
    return {
      id: values.id,
      scope: values.scope,
      projectId: values.scope === 'project' ? values.projectId ?? null : null,
      originalScope: mode === 'edit' ? scope : null,
      originalProjectId:
        mode === 'edit' && scope === 'project' ? projectId ?? null : null,
      description: values.description ?? '',
      mode: values.mode,
      model: values.model || null,
      color: /^#[0-9a-fA-F]{6}$/.test(String(values.color ?? '')) ? values.color : null,
      steps: values.steps ?? null,
      hidden: Boolean(values.hidden),
      permissions: (values.permissions ?? []).map((rule: PermissionRule) => ({
        action: rule.action,
        resource: rule.resource || '*',
        effect: rule.effect,
      })),
      skills,
      profile: {
        capabilities: (values.capabilities ?? []) as string[],
        triggers: splitLines(values.triggers),
        allowPaths: splitLines(values.allowPaths),
        denyPaths: splitLines(values.denyPaths),
        owner: String(values.owner ?? '').trim(),
        version: String(values.version ?? '').trim() || '1.0.0',
        routePriority: Number(values.routePriority ?? 0) || 0,
      },
      body: values.body ?? '',
    };
  };

  const generateBody = async () => {
    const description = String(form.getFieldValue('description') ?? '').trim();
    if (!description) {
      message.warning('请先填写 Agent 描述，再让 AI 生成 System Prompt');
      return;
    }
    if (skillsLoading) {
      message.warning('Skill 列表加载中，请稍候');
      return;
    }
    const keys = (form.getFieldValue('skills') as string[] | undefined) ?? [];
    if (keys.length > 0 && skillOptions.length === 0 && missingSkills.length === 0) {
      message.warning('Skill 列表加载失败，请重试');
      return;
    }
    const payload = {
      id: String(form.getFieldValue('id') ?? ''),
      description,
      scope: (form.getFieldValue('scope') as Scope | undefined) ?? scope,
      projectId:
        form.getFieldValue('scope') === 'project'
          ? (form.getFieldValue('projectId') as string | undefined) ?? null
          : null,
      mode: String(form.getFieldValue('mode') ?? 'primary'),
      skills: selectedSkillRefs(keys),
      body: String(form.getFieldValue('body') ?? ''),
    };
    if (generating) return;
    setCheck(null);
    try {
      await startGeneration(payload);
      setLogOpen(true);
    } catch (err) {
      setLogOpen(false);
      message.error((err as Error).message);
    }
  };

  const validate = async () => {
    setChecking(true);
    try {
      const payload = await collect();
      const result = await postJson<PreviewResult>('/agents/preview', payload);
      setCheck(result);
      setTab('preview');
      if (result.errors?.length) {
        message.error(`发现 ${result.errors.length} 条阻断项，请先处理`);
      } else if (result.warnings.length) {
        message.warning(`校验通过，但有 ${result.warnings.length} 条提醒`);
      } else {
        message.success('校验通过');
      }
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setChecking(false);
    }
  };

  const save = async () => {
    setSaving(true);
    try {
      const payload = await collect();
      const result = await postJson<SaveResult>('/agents', payload);
      modal.success({
        title: result.verified ? '已写入并校验' : '已保存到 AgentBoard',
        width: 560,
        content: (
          <div className="text-[13px] leading-6">
            <div className="ab-code break-all text-[12px] text-muted">{result.path}</div>
            <div className="mt-2">
              备份点 <span className="ab-code">{result.backupId}</span>
              {result.verified
                ? result.reload?.ok
                  ? ' · 已同步到全局并 reload'
                  : ' · reload 有告警'
                : ' · 项目未激活，暂未同步到全局'}
            </div>
            {result.routes && (
              <div className="mt-1 text-[12px] text-muted">
                路由表{' '}
                {result.routes.ok
                  ? `已更新（${result.routes.count} 条）`
                  : '更新失败，请查看 warnings'}
              </div>
            )}
            {result.warnings.length > 0 && (
              <ul className="mb-0 mt-3 pl-4 text-amber">
                {result.warnings.map((warning) => (
                  <li key={warning}>{warning}</li>
                ))}
              </ul>
            )}
          </div>
        ),
        onOk: () => onSaved(result),
      });
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setSaving(false);
    }
  };

  const applyTemplate = (key: string) => {
    const template = AGENT_TEMPLATES.find((item) => item.key === key);
    if (!template) return;
    const { profile, ...rest } = template.payload;
    form.setFieldsValue({
      ...rest,
      ...profileFields(profile),
      id: form.getFieldValue('id') || template.key,
      scope: form.getFieldValue('scope') || scope,
    });
    setTab('form');
    message.success(`已套用模板：${template.label}`);
  };

  return (
    <>
    <Drawer
      open={open}
      size={780}
      onClose={onClose}
      destroyOnHidden
      title={
        <div className="flex items-center gap-2">
          <span className="text-[16px] font-semibold">
            {mode === 'edit' ? '编辑 Agent' : '新建 Agent'}
          </span>
          <Tag variant="filled" color={mode === 'edit' ? 'gold' : 'green'}>
            {mode === 'edit' ? '已有文件' : 'Markdown'}
          </Tag>
        </div>
      }
      footer={
        <div className="flex items-center justify-between py-1">
          <span className="text-[11px] text-muted">
            保存时会备份、写入 agents/&lt;id&gt;.md、reload 并校验可见性
          </span>
          <Space>
            <Button onClick={onClose} disabled={generating}>
              取消
            </Button>
            <Button loading={checking} disabled={generating} onClick={validate}>
              校验
            </Button>
            <Button type="primary" loading={saving} disabled={generating} onClick={save}>
              保存并应用
            </Button>
          </Space>
        </div>
      }
    >
      {mode === 'create' && (
        <div className="mb-4 flex items-center gap-2 rounded-lg border border-line bg-wash px-3 py-2.5">
          <span className="mono-label text-[9px] text-muted">Template</span>
          <Select
            size="small"
            placeholder="从模板开始（可选）"
            className="min-w-[220px]"
            options={AGENT_TEMPLATES.map((item) => ({
              value: item.key,
              label: item.label,
              title: item.summary,
            }))}
            onChange={applyTemplate}
          />
          <span className="text-[11px] text-muted">套用后可以继续修改</span>
        </div>
      )}

      {check && (
        <Alert
          className="mb-4"
          type={check.errors?.length ? 'error' : check.warnings.length ? 'warning' : 'success'}
          showIcon
          message={
            check.errors?.length
              ? `校验未通过，${check.errors.length} 条阻断项`
              : check.warnings.length
                ? `校验通过，${check.warnings.length} 条提醒`
                : '校验通过，可以保存'
          }
          description={
            <div className="text-[12px]">
              <div className="ab-code break-all">{check.path}</div>
              {check.exists && <div className="mt-1 text-amber">目标文件已存在，会先备份再覆盖</div>}
              {check.errors && check.errors.length > 0 && (
                <ul className="mb-0 mt-2 pl-4 text-red-500">
                  {check.errors.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              )}
              {check.warnings.length > 0 && (
                <ul className="mb-0 mt-2 pl-4">
                  {check.warnings.map((warning) => (
                    <li key={warning}>{warning}</li>
                  ))}
                </ul>
              )}
            </div>
          }
        />
      )}

      <Tabs
        activeKey={tab}
        onChange={setTab}
        items={[
          {
            key: 'form',
            label: '配置',
            children: (
              <Form form={form} layout="vertical" disabled={loading} className="pb-4">
                <div className="grid grid-cols-2 gap-x-4">
                  <Form.Item
                    label="Agent ID"
                    name="id"
                    rules={[
                      { required: true, message: '请填写 ID' },
                      {
                        pattern: /^[a-z0-9][a-z0-9._/-]*$/,
                        message: '小写字母、数字、- _ / .，不能以 / 开头',
                      },
                    ]}
                  >
                    <Input placeholder="bw-fe" disabled={mode === 'edit'} className="ab-code" />
                  </Form.Item>
                  <Form.Item label="作用域" name="scope" rules={[{ required: true }]}>
                    <Radio.Group
                      onChange={(event) => {
                        const nextScope = event.target.value as Scope;
                        setMissingSkills([]);
                        const patch: Record<string, unknown> = { skills: [] };
                        if (nextScope === 'global') patch.projectId = null;
                        if (nextScope === 'project' && !form.getFieldValue('projectId')) {
                          patch.projectId = activeProjectId || projects[0]?.id || null;
                        }
                        form.setFieldsValue(patch);
                      }}
                    >
                      <Radio.Button value="global">全局</Radio.Button>
                      <Radio.Button
                        value="project"
                        disabled={!hasProject}
                        title={hasProject ? '写入所选项目的 .opencode/agents' : '请先在「项目」页添加项目'}
                      >
                        项目级
                      </Radio.Button>
                    </Radio.Group>
                  </Form.Item>
                </div>

                {scopeValue === 'project' && (
                  <Form.Item
                    label="项目目录"
                    name="projectId"
                    rules={[{ required: true, message: '请选择项目目录' }]}
                    extra="保存时会移动到所选项目；切换项目或作用域需要重新选择关联 Skills"
                  >
                    <Select
                      disabled={!hasProject}
                      placeholder="选择已加入的项目"
                      onChange={() => {
                        setMissingSkills([]);
                        form.setFieldsValue({ skills: [] });
                      }}
                      options={projects.map((project) => ({
                        value: project.id,
                        label: `${project.name}${project.id === activeProjectId ? ' · 当前' : ''}`,
                      }))}
                    />
                  </Form.Item>
                )}

                <Form.Item label="描述" name="description">
                  <Input placeholder="一句话说明这个 Agent 负责什么" maxLength={400} />
                </Form.Item>

                {missingSkills.length > 0 && (
                  <Alert
                    className="mb-4"
                    type="warning"
                    showIcon
                    message="有关联的 Skill 已不存在"
                    description={
                      <div className="text-[12px]">
                        {missingSkills
                          .map((skill) => `${skill.scope}:${skill.dir}`)
                          .join('、')}
                        。保存时会移除这些失效引用。
                      </div>
                    }
                  />
                )}

                <Form.Item
                  label="关联 Skills"
                  name="skills"
                  extra="项目级 Agent 可选全局 + 所选项目的 Skill；保存时会写入 skill 权限和 system prompt 中的可用 Skills 区块。"
                >
                  <Select
                    mode="multiple"
                    allowClear
                    loading={skillsLoading}
                    placeholder="选择这个 Agent 可以调用的 Skill"
                    optionFilterProp="label"
                    options={skillGroups}
                  />
                </Form.Item>

                <div className="mb-4 rounded-lg border border-line bg-wash-strong p-3">
                  <div className="mb-2 text-[12px] font-semibold">能力与路由</div>
                  <div className="grid gap-3 sm:grid-cols-2">
                    <Form.Item
                      label="能力"
                      name="capabilities"
                      extra="用于路由、筛选和后续能力治理"
                    >
                      <Select
                        mode="tags"
                        allowClear
                        placeholder="ui / api / debug / test"
                        options={CAPABILITY_OPTIONS}
                      />
                    </Form.Item>
                    <Form.Item
                      label="版本"
                      name="version"
                      extra="Agent 配置版本，便于变更追踪"
                    >
                      <Input placeholder="1.0.0" />
                    </Form.Item>
                  </div>
                  <Form.Item
                    label="触发规则"
                    name="triggers"
                    extra="每行一个正则；保存后自动写入 agent-routes.json"
                  >
                    <Input.TextArea
                      rows={4}
                      className="ab-code"
                      placeholder={'UI\\s*图|设计稿\nswagger|openapi'}
                    />
                  </Form.Item>
                  <div className="grid gap-3 sm:grid-cols-2">
                    <Form.Item
                      label="允许路径"
                      name="allowPaths"
                      extra="每行一个 glob，例如 apps/*/src/pages/**"
                    >
                      <Input.TextArea rows={3} className="ab-code" />
                    </Form.Item>
                    <Form.Item
                      label="禁止路径"
                      name="denyPaths"
                      extra="每行一个 glob，例如 apps/*/src/api/**"
                    >
                      <Input.TextArea rows={3} className="ab-code" />
                    </Form.Item>
                  </div>
                  <div className="grid gap-3 sm:grid-cols-2">
                    <Form.Item label="负责人" name="owner" extra="变更追踪用">
                      <Input placeholder="例如 hejia" />
                    </Form.Item>
                    <Form.Item
                      label="路由优先级"
                      name="routePriority"
                      extra="数字越大越优先；同优先级按能力排序"
                    >
                      <InputNumber min={-1000} max={1000} className="!w-full" />
                    </Form.Item>
                  </div>
                </div>

                <Form.Item label="模式" name="mode" rules={[{ required: true }]}>
                  <Select
                    options={[
                      { value: 'primary', label: 'primary · 主入口' },
                      { value: 'subagent', label: 'subagent · 子代理' },
                      { value: 'all', label: 'all · 两者皆可' },
                    ]}
                  />
                </Form.Item>

                <div className="grid gap-3 sm:grid-cols-2">
                  <Form.Item
                    label="模型"
                    name="model"
                    extra={
                      modelsLoading
                        ? '正在读取 opencode models…'
                        : '来自 opencode models；也可以直接输入 provider/model#variant'
                    }
                  >
                    <AutoComplete
                      allowClear
                      options={modelOptions.map((value) => ({ value }))}
                      placeholder="例如 anthropic/claude-sonnet-4"
                      filterOption={(input, option) =>
                        String(option?.value ?? '')
                          .toLowerCase()
                          .includes(input.toLowerCase())
                      }
                    />
                  </Form.Item>
                  <Form.Item label="最大步骤数" name="steps">
                    <InputNumber min={1} max={200} className="!w-full" />
                  </Form.Item>
                  <Form.Item label="颜色" name="color" extra="可选，#rrggbb">
                    <Input placeholder="#2c7a63" />
                  </Form.Item>
                  <Form.Item label="列表可见性" name="hidden">
                    <Select
                      options={[
                        { value: false, label: '正常显示' },
                        { value: true, label: 'hidden · 不在列表展示' },
                      ]}
                    />
                  </Form.Item>
                </div>

                <Form.Item label="权限规则" className="!mb-2">
                  <div className="mb-1 text-[11px] text-muted">
                    后匹配的规则优先。常用：edit / shell / read / skill / subagent。
                  </div>
                </Form.Item>
                <Form.List name="permissions">
                  {(fields, { add, remove }) => (
                    <div className="mb-4 space-y-2">
                      {fields.map((field) => (
                        <div
                          key={field.key}
                          className="flex items-start gap-2 rounded-lg border border-line bg-wash px-2.5 py-2"
                        >
                          <Form.Item
                            name={[field.name, 'action']}
                            className="!mb-0 !w-[150px]"
                            rules={[{ required: true }]}
                          >
                            <Select
                              showSearch
                              options={ACTIONS.map((value) => ({ value }))}
                              placeholder="action"
                            />
                          </Form.Item>
                          <Form.Item
                            name={[field.name, 'resource']}
                            className="!mb-0 flex-1"
                            rules={[{ required: true }]}
                          >
                            <Input placeholder="* 或路径 / 命令模式" className="ab-code" />
                          </Form.Item>
                          <Form.Item
                            name={[field.name, 'effect']}
                            className="!mb-0 !w-[110px]"
                            rules={[{ required: true }]}
                          >
                            <Select
                              options={[
                                { value: 'allow', label: 'allow' },
                                { value: 'ask', label: 'ask' },
                                { value: 'deny', label: 'deny' },
                              ]}
                            />
                          </Form.Item>
                          <Button
                            type="text"
                            danger
                            icon={<DeleteOutlined />}
                            onClick={() => remove(field.name)}
                          />
                        </div>
                      ))}
                      <Button
                        type="dashed"
                        icon={<PlusOutlined />}
                        onClick={() => add({ action: 'read', resource: '*', effect: 'allow' })}
                      >
                        添加规则
                      </Button>
                    </div>
                  )}
                </Form.List>

                <Form.Item
                  label={
                    <span className="flex items-center gap-2">
                      System Prompt
                      <Button
                        type="link"
                        size="small"
                        icon={<RobotOutlined />}
                        loading={generating}
                        disabled={saving || checking}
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
                  rules={[{ required: true, message: '请填写 System Prompt' }]}
                  extra="根据描述和关联 Skills 生成；Markdown body 会被 OpenCode 当作该 Agent 的 system prompt。生成后请检查再保存。"
                >
                  <Input.TextArea
                    rows={16}
                    className="ab-code"
                    placeholder={'你是 bw-web 前端开发 Agent。\n\n1. 先用 ab-bw-catalog 确认 app / 命令…'}
                  />
                </Form.Item>
              </Form>
            ),
          },
          {
            key: 'preview',
            label: '预览',
            children: (
              <div>
                <div className="mb-3 flex items-center justify-between text-[11px] text-muted">
                  <span>将写入的内容（本地预览，尚未落盘）</span>
                  {check && <span className="ab-code">{shortPath(check.path, 3)}</span>}
                </div>
                <div className="mb-2 text-[11px] text-muted">
                  Agent Profile 会写入同目录的 &lt;id&gt;.agentboard.json，不进入 OpenCode frontmatter。
                </div>
                <pre className="ab-code m-0 max-h-[620px] overflow-auto whitespace-pre-wrap rounded-lg border border-line bg-wash-strong p-4 text-[12px] leading-6 text-ink">
                  {check?.markdown ?? preview}
                </pre>
              </div>
            ),
          },
        ]}
      />
    </Drawer>
    <GenerationLogModal
      open={logOpen}
      log={generationJob}
      onClose={() => setLogOpen(false)}
    />
    </>
  );
}