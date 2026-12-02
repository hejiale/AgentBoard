import { useEffect, useState } from 'react';
import {
  Alert,
  App as AntApp,
  Button,
  Drawer,
  Form,
  Input,
  Radio,
  Select,
  Tabs,
  Tag,
} from 'antd';
import type { FormInstance } from 'antd';
import { RobotOutlined } from '@ant-design/icons';
import { postJson } from '../api';
import type { ProjectItem, Scope, SkillSaveResult } from '../types';
import { useGenerationJob } from '../hooks/useGenerationJob';
import GenerationLogModal from './GenerationLogModal';

interface Props {
  open: boolean;
  tab: 'create' | 'import';
  scope: Scope;
  projectId: string | null;
  projects: ProjectItem[];
  activeProjectId: string;
  onClose: () => void;
  onSaved: (scope: Scope, result: SkillSaveResult) => void;
}

const BODY_TEMPLATE = `## When to use

描述什么场景下使用这个 Skill。

## Steps

1. 第一步
2. 第二步

## Notes

- 注意事项
`;

const DIR_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._-]*$/;

function ScopeField({
  form,
  projects,
  activeProjectId,
}: {
  form: FormInstance;
  projects: ProjectItem[];
  activeProjectId: string;
}) {
  const scope = Form.useWatch('scope', form) as Scope | undefined;
  const hasProject = projects.length > 0;
  return (
    <>
      <Form.Item
        label="作用域"
        name="scope"
        rules={[{ required: true }]}
        extra={hasProject ? undefined : '还没有添加项目，只能写入全局。请先在「项目」页添加项目目录。'}
      >
        <Radio.Group
          optionType="button"
          buttonStyle="solid"
          onChange={(event) => {
            if (event.target.value === 'project' && !form.getFieldValue('projectId')) {
              form.setFieldsValue({ projectId: activeProjectId || projects[0]?.id || null });
            }
          }}
        >
          <Radio.Button value="global">全局</Radio.Button>
          <Radio.Button value="project" disabled={!hasProject}>
            项目级
          </Radio.Button>
        </Radio.Group>
      </Form.Item>
      {scope === 'project' && (
        <Form.Item
          label="项目目录"
          name="projectId"
          rules={[{ required: true, message: '请选择项目目录' }]}
          extra="项目级内容保存在 AgentBoard，切换当前项目时同步到全局 OpenCode"
        >
          <Select
            placeholder="选择已加入的项目"
            options={projects.map((project) => ({
              value: project.id,
              label: `${project.name}${project.id === activeProjectId ? ' · 当前' : ''}`,
            }))}
          />
        </Form.Item>
      )}
    </>
  );
}

export default function SkillDrawer({
  open,
  tab,
  scope,
  projectId,
  projects,
  activeProjectId,
  onClose,
  onSaved,
}: Props) {
  const { message, modal } = AntApp.useApp();
  const [active, setActive] = useState<'create' | 'import'>(tab);
  const [createForm] = Form.useForm();
  const [importForm] = Form.useForm();
  const [busy, setBusy] = useState(false);
  const [logOpen, setLogOpen] = useState(false);
  const hasProject = projects.length > 0;
  const {
    job: generationJob,
    running: generating,
    start: startGeneration,
    reset: resetGeneration,
  } = useGenerationJob({
    kind: 'skill',
    onDone: (job) => {
      createForm.setFieldsValue({ body: job.markdown ?? '' });
      (job.warnings ?? []).forEach((warning) => message.warning(warning));
      message.success('AI 已生成正文，请检查后保存');
    },
    onError: (content) => message.error(content),
  });

  useEffect(() => {
    if (!open) return;
    setActive(tab);
    resetGeneration();
    setLogOpen(false);
    const initialScope = scope === 'project' && hasProject ? 'project' : 'global';
    const initialProject =
      initialScope === 'project' ? projectId || activeProjectId || projects[0]?.id || null : null;
    createForm.resetFields();
    createForm.setFieldsValue({
      scope: initialScope,
      projectId: initialProject,
      body: BODY_TEMPLATE,
    });
    importForm.resetFields();
    importForm.setFieldsValue({ scope: initialScope, projectId: initialProject });
  }, [
    open,
    tab,
    scope,
    projectId,
    projects,
    activeProjectId,
    hasProject,
    createForm,
    importForm,
    resetGeneration,
  ]);

  const finish = (savedScope: Scope, result: SkillSaveResult) => {
    onSaved(savedScope, result);
    if (result.warnings?.length) {
      modal.info({
        title: '已写入，但有注意事项',
        content: (
          <ul className="m-0 list-disc pl-5 text-[12px] leading-6">
            {result.warnings.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        ),
        okText: '知道了',
      });
    } else {
      message.success(
        result.verified
          ? result.reload?.ok
            ? `${skillLabel(savedScope, result.skill?.dir ?? '')} 已写入并同步到全局`
            : `${skillLabel(savedScope, result.skill?.dir ?? '')} 已写入，但 reload 有告警`
          : `${skillLabel(savedScope, result.skill?.dir ?? '')} 已保存到 AgentBoard；项目未激活，暂未同步全局`,
      );
    }
  };

  const generateBody = async () => {
    const descriptionZh = String(createForm.getFieldValue('descriptionZh') ?? '').trim();
    const description = String(createForm.getFieldValue('description') ?? '').trim();
    if (!descriptionZh && !description) {
      message.warning('请先填写中文或英文描述');
      return;
    }
    const currentBody = String(createForm.getFieldValue('body') ?? '');
    const bodyForPrompt =
      currentBody.trim() === BODY_TEMPLATE.trim() ? '' : currentBody;
    if (generating) return;
    try {
      await startGeneration({
        name: createForm.getFieldValue('name') ?? '',
        description,
        descriptionZh,
        body: bodyForPrompt,
      });
      setLogOpen(true);
    } catch (err) {
      setLogOpen(false);
      message.error((err as Error).message);
    }
  };

  const create = async () => {
    const values = await createForm.validateFields();
    setBusy(true);
    try {
      const result = await postJson<SkillSaveResult>('/skills', {
        dir: values.dir,
        name: values.name || values.dir,
        description: values.description ?? '',
        descriptionZh: values.descriptionZh ?? '',
        body: values.body,
        scope: values.scope,
        projectId: values.scope === 'project' ? values.projectId ?? null : null,
      });
      finish(values.scope, result);
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const importRemote = async () => {
    const values = await importForm.validateFields();
    setBusy(true);
    try {
      const result = await postJson<SkillSaveResult>('/skills/import', {
        url: values.url,
        subpath: values.subpath || null,
        dir: values.dir || null,
        descriptionZh: values.descriptionZh || null,
        scope: values.scope,
        projectId: values.scope === 'project' ? values.projectId ?? null : null,
      });
      finish(values.scope, result);
    } catch (err) {
      message.error((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
    <Drawer
      title="Skill 管理"
      size={680}
      open={open}
      onClose={onClose}
      maskClosable={!busy}
      closable={!busy}
      destroyOnHidden
      footer={
        <div className="flex items-center justify-between gap-3 py-1">
          <span className="text-[11px] text-muted">
            写入后会执行 opencode reload；远程内容只复制，不执行任何脚本。
          </span>
          <div className="flex shrink-0 gap-2">
            <Button onClick={onClose} disabled={busy}>
              取消
            </Button>
            <Button
              type="primary"
              loading={busy}
              onClick={active === 'create' ? create : importRemote}
            >
              {active === 'create' ? '创建 Skill' : '开始导入'}
            </Button>
          </div>
        </div>
      }
    >
      <Tabs
        activeKey={active}
        onChange={(key) => setActive(key as 'create' | 'import')}
        items={[
          {
            key: 'create',
            label: '本地新建',
            children: (
              <Form form={createForm} layout="vertical" disabled={busy || generating}>
                <div className="grid gap-4 sm:grid-cols-2">
                  <Form.Item
                    label="目录名"
                    name="dir"
                    rules={[
                      { required: true, message: '请填写目录名' },
                      {
                        pattern: DIR_PATTERN,
                        message: '只能包含字母、数字、点、下划线、短横线，且不能以特殊字符开头',
                      },
                    ]}
                    extra="对应 skills/<目录名>/SKILL.md"
                  >
                    <Input placeholder="例如 my-skill" autoComplete="off" />
                  </Form.Item>
                  <Form.Item
                    label="显示名称"
                    name="name"
                    extra="写入 frontmatter 的 name；留空使用目录名"
                  >
                    <Input placeholder="例如 My Skill" autoComplete="off" />
                  </Form.Item>
                </div>

                <ScopeField form={createForm} projects={projects} activeProjectId={activeProjectId} />

                <Form.Item
                  label="中文描述"
                  name="descriptionZh"
                  rules={[{ required: true, message: '请填写中文描述' }]}
                  extra="用于 AgentBoard 列表展示，写入 description_zh"
                >
                  <Input.TextArea
                    rows={3}
                    maxLength={1000}
                    showCount
                    placeholder="这个 Skill 做什么、什么时候使用；Agent 也会据此判断是否调用。"
                  />
                </Form.Item>

                <Form.Item
                  label="英文描述（可选）"
                  name="description"
                  extra="留空则直接使用中文描述作为 OpenCode 的 description"
                >
                  <Input.TextArea
                    rows={2}
                    maxLength={1000}
                    showCount
                    placeholder="English description for OpenCode routing (optional)"
                  />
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
                        disabled={busy}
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
                  extra="填写中文描述后可让 AI 生成；已有正文时会按原内容优化。生成后请检查再保存。"
                >
                  <Input.TextArea rows={12} className="!font-mono !text-[12px]" />
                </Form.Item>
              </Form>
            ),
          },
          {
            key: 'import',
            label: '从远程导入',
            children: (
              <Form form={importForm} layout="vertical" disabled={busy}>
                <Alert
                  type="info"
                  showIcon
                  className="mb-4"
                  message="支持 GitHub 仓库 / 目录、SKILL.md 原始地址、zip / tar.gz"
                  description={
                    <div className="text-[12px] leading-6">
                      只复制 Skill 目录下的静态文件，不执行脚本、不安装依赖。整仓有多个
                      SKILL.md 时，请在「远程子目录」里指定其中一个。
                    </div>
                  }
                />
                <Form.Item
                  label="远程地址"
                  name="url"
                  rules={[
                    { required: true, message: '请填写远程地址' },
                    { type: 'url', message: '请填写 http/https 地址' },
                  ]}
                  extra="例如 https://github.com/owner/repo/tree/main/skills/code-review"
                >
                  <Input placeholder="https://github.com/..." autoComplete="off" />
                </Form.Item>

                <div className="grid gap-4 sm:grid-cols-2">
                  <Form.Item
                    label="远程子目录（可选）"
                    name="subpath"
                    extra="仓库里定位 Skill 的相对路径"
                  >
                    <Input placeholder="例如 skills/code-review" autoComplete="off" />
                  </Form.Item>
                  <Form.Item
                    label="本地目录名（可选）"
                    name="dir"
                    rules={[
                      {
                        pattern: DIR_PATTERN,
                        message: '只能包含字母、数字、点、下划线、短横线，且不能以特殊字符开头',
                      },
                    ]}
                    extra="留空使用远程目录名或 Skill 名称"
                  >
                    <Input placeholder="例如 code-review" autoComplete="off" />
                  </Form.Item>
                </div>

                <ScopeField form={importForm} projects={projects} activeProjectId={activeProjectId} />

                <Form.Item
                  label="中文描述（可选）"
                  name="descriptionZh"
                  extra="导入后写入 description_zh，仅用于 AgentBoard 展示；不填则沿用 SKILL.md"
                >
                  <Input.TextArea
                    rows={3}
                    maxLength={1000}
                    showCount
                    placeholder="给这个第三方 Skill 起一个中文说明。"
                  />
                </Form.Item>

                <div className="rounded-lg border border-line bg-white/60 px-3 py-2.5 text-[11px] leading-6 text-muted">
                  <Tag variant="filled" className="!m-0 mr-2">
                    Security
                  </Tag>
                  脚本、二进制和 package.json 只会被复制，不会执行；导入完成后请自行审查再使用。
                </div>
              </Form>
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

function skillLabel(scope: Scope, dir: string): string {
  return `${scope === 'project' ? '项目级' : '全局'} Skill ${dir || ''}`.trim();
}