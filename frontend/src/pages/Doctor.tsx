import { useEffect, useState } from 'react';
import { Alert, App as AntApp, Button, Skeleton, Tag } from 'antd';
import { CopyOutlined, ReloadOutlined } from '@ant-design/icons';
import { api, postJson } from '../api';
import type { CheckItem, DoctorResult } from '../types';
import PageHeader from '../components/PageHeader';

interface IntegrationStatus {
  dataDir: string;
  configDir: string;
  repoRoot: string;
  mcp: { ok: boolean; raw: string };
  plugin: {
    path: string;
    exists: boolean;
    configured: boolean;
    log: string;
  };
  scripts: Record<string, { path: string; exists: boolean }>;
  installHint: string;
}

const STATUS_META: Record<
  CheckItem['status'],
  { label: string; dot: string; color?: 'green' | 'gold' | 'red' }
> = {
  ok: { label: '正常', dot: 'bg-accent', color: 'green' },
  warn: { label: '提醒', dot: 'bg-amber', color: 'gold' },
  error: { label: '错误', dot: 'bg-danger', color: 'red' },
};

export default function Doctor() {
  const { message, modal } = AntApp.useApp();
  const [doctor, setDoctor] = useState<DoctorResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [integrations, setIntegrations] = useState<IntegrationStatus | null>(null);
  const [integrationsLoading, setIntegrationsLoading] = useState(true);
  const [installing, setInstalling] = useState(false);
  const [installResults, setInstallResults] = useState<
    Array<{ name: string; ok: boolean; skipped: boolean; output: string }>
  >([]);

  const load = () => {
    setLoading(true);
    api<DoctorResult>('/doctor')
      .then(setDoctor)
      .catch((err: Error) => message.error(err.message))
      .finally(() => setLoading(false));
  };

  const loadIntegrations = () => {
    setIntegrationsLoading(true);
    api<IntegrationStatus>('/integrations')
      .then(setIntegrations)
      .catch((err: Error) => message.error(err.message))
      .finally(() => setIntegrationsLoading(false));
  };

  useEffect(() => {
    load();
    loadIntegrations();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const installMcp = () => {
    modal.confirm({
      title: '安装缺失的 ab-* MCP 服务？',
      content:
        '会调用 opencode mcp add 修改 OpenCode 全局配置，并在修改前备份 opencode.jsonc / opencode.json。已存在的服务会跳过。',
      okText: '开始安装',
      cancelText: '取消',
      onOk: async () => {
        setInstalling(true);
        try {
          const data = await postJson<{
            ok: boolean;
            results: Array<{ name: string; ok: boolean; skipped: boolean; output: string }>;
            backupDir: string;
          }>('/integrations/mcp/install', { names: [] });
          setInstallResults(data.results);
          if (data.ok) {
            message.success('MCP 安装完成');
          } else {
            message.warning('部分 MCP 安装失败，请查看结果');
          }
          loadIntegrations();
        } catch (err) {
          message.error((err as Error).message);
        } finally {
          setInstalling(false);
        }
      },
    });
  };

  const copyInstallHint = async () => {
    if (!integrations?.installHint) return;
    try {
      await navigator.clipboard.writeText(integrations.installHint);
      message.success('已复制安装命令；其余 ab-* 服务同理，替换名称和脚本即可');
    } catch {
      message.error('复制失败，请手动选择命令');
    }
  };

  const checks = doctor?.checks ?? [];

  return (
    <div>
      <PageHeader
        eyebrow="Doctor"
        title="环境体检"
        description="检查 OpenCode CLI、配置目录、Agent / Skill 可见性与 Microsoft Edge，异常时给出具体路径和原因。"
        actions={
          <Button
            icon={<ReloadOutlined />}
            onClick={() => {
              load();
              loadIntegrations();
            }}
            loading={loading || integrationsLoading}
          >
            重新检查
          </Button>
        }
      />

      <div className="mb-5 grid gap-4 sm:grid-cols-3">
        <div className="ab-card rounded-xl px-5 py-4">
          <div className="mono-label text-[9px] text-muted">Checks</div>
          <div className="mt-2 text-[24px] font-semibold leading-none tracking-tight text-ink">
            {loading || !doctor ? '—' : checks.length}
          </div>
          <div className="mt-2 text-[11px] text-muted">项环境检查</div>
        </div>
        <div className="ab-card rounded-xl px-5 py-4">
          <div className="mono-label text-[9px] text-muted">Warnings</div>
          <div
            className={`mt-2 text-[24px] font-semibold leading-none tracking-tight ${
              doctor?.warnings ? 'text-amber' : 'text-ink'
            }`}
          >
            {loading || !doctor ? '—' : doctor.warnings}
          </div>
          <div className="mt-2 text-[11px] text-muted">条提醒</div>
        </div>
        <div className="ab-card rounded-xl px-5 py-4">
          <div className="mono-label text-[9px] text-muted">Errors</div>
          <div
            className={`mt-2 text-[24px] font-semibold leading-none tracking-tight ${
              doctor?.errors ? 'text-amber' : 'text-ink'
            }`}
          >
            {loading || !doctor ? '—' : doctor.errors}
          </div>
          <div className="mt-2 text-[11px] text-muted">个阻塞问题</div>
        </div>
      </div>

      {!loading && doctor && doctor.errors > 0 && (
        <Alert
          type="error"
          showIcon
          className="mb-5"
          message={`有 ${doctor.errors} 项环境问题需要处理`}
          description={checks
            .filter((item) => item.status === 'error')
            .map((item) => `${item.label}: ${item.detail}`)
            .join('；')}
        />
      )}

      <section className="ab-card rounded-xl">
        <div className="flex items-center justify-between border-b border-line px-5 py-4">
          <div className="text-[15px] font-semibold">检查项</div>
          <div className="text-[11px] text-muted">
            {doctor
              ? `${doctor.errors} 错误 · ${doctor.warnings} 提醒 · ${checks.length} 项检查`
              : '正在检查环境'}
          </div>
        </div>
        <div className="p-2">
          {loading && <Skeleton active paragraph={{ rows: 6 }} className="p-3" />}
          {!loading &&
            checks.map((item) => {
              const meta = STATUS_META[item.status] ?? STATUS_META.warn;
              return (
                <div
                  key={item.key}
                  className="flex items-start gap-3 rounded-lg px-3 py-3 hover:bg-[#f8f5ec]"
                >
                  <span className={`mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full ${meta.dot}`} />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-[13px] font-medium">{item.label}</span>
                      <Tag variant="filled" color={meta.color} className="!m-0 !text-[10px]">
                        {meta.label}
                      </Tag>
                      <span className="mono-label text-[8px] text-muted">{item.key}</span>
                    </div>
                    <div className="ab-code mt-1 break-all text-[11px] leading-5 text-muted">
                      {item.detail || '—'}
                    </div>
                  </div>
                </div>
              );
            })}
          {!loading && checks.length === 0 && (
            <div className="px-3 py-8 text-center text-[12px] text-muted">没有检查结果。</div>
          )}
        </div>
      </section>

      <section className="ab-card mt-5 rounded-xl">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-5 py-4">
          <div>
            <div className="text-[15px] font-semibold">OpenCode 集成</div>
            <div className="mt-1 text-[11px] text-muted">
              MCP 服务与 api-doctor 插件的安装状态；这里只做检查，不修改配置。
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              loading={installing}
              disabled={!integrations}
              onClick={installMcp}
            >
              安装缺失 MCP
            </Button>
            <Button
              icon={<CopyOutlined />}
              disabled={!integrations?.installHint}
              onClick={copyInstallHint}
            >
              复制 MCP 安装命令
            </Button>
          </div>
        </div>
        <div className="space-y-3 p-4">
          {integrationsLoading && <Skeleton active paragraph={{ rows: 5 }} />}
          {!integrationsLoading && integrations && (
            <>
              <div className="rounded-lg border border-line bg-white/60 px-3 py-2.5">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-[12.5px] font-medium">MCP</span>
                  <Tag
                    variant="filled"
                    color={integrations.mcp.ok ? 'green' : 'red'}
                    className="!m-0 !text-[10px]"
                  >
                    {integrations.mcp.ok ? 'CLI 可读' : '读取失败'}
                  </Tag>
                  <span className="text-[10px] text-muted">
                    配置目录：{integrations.configDir}
                  </span>
                </div>
                <pre className="mt-2 max-h-[160px] overflow-auto whitespace-pre-wrap text-[10.5px] leading-5 text-muted">
                  {integrations.mcp.raw || '没有输出'}
                </pre>
              </div>

              <div className="rounded-lg border border-line bg-white/60 px-3 py-2.5">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-[12.5px] font-medium">api-doctor 插件</span>
                  <Tag
                    variant="filled"
                    color={integrations.plugin.configured ? 'green' : 'gold'}
                    className="!m-0 !text-[10px]"
                  >
                    {integrations.plugin.configured ? '已配置' : '未配置'}
                  </Tag>
                  <Tag
                    variant="filled"
                    color={integrations.plugin.exists ? 'green' : 'red'}
                    className="!m-0 !text-[10px]"
                  >
                    {integrations.plugin.exists ? '文件存在' : '文件缺失'}
                  </Tag>
                </div>
                <div className="ab-code mt-1 break-all text-[10.5px] text-muted">
                  {integrations.plugin.path}
                </div>
                <div className="mt-1 break-all text-[10.5px] text-muted">
                  日志：{integrations.plugin.log}
                </div>
              </div>

              <div className="rounded-lg border border-line bg-white/60 px-3 py-2.5">
                <div className="text-[12.5px] font-medium">MCP 启动脚本</div>
                <div className="mt-2 grid gap-1.5 sm:grid-cols-2">
                  {Object.entries(integrations.scripts).map(([name, item]) => (
                    <div
                      key={name}
                      className="flex items-center gap-2 rounded border border-line/70 px-2 py-1.5"
                    >
                      <span className="ab-code text-[11px]">{name}</span>
                      <Tag
                        variant="filled"
                        color={item.exists ? 'green' : 'red'}
                        className="!m-0 !text-[9px]"
                      >
                        {item.exists ? 'ready' : 'missing'}
                      </Tag>
                      <span className="min-w-0 flex-1 truncate text-[10px] text-muted">
                        {item.path}
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              {installResults.length > 0 && (
                <div className="rounded-lg border border-line bg-white/60 px-3 py-2.5">
                  <div className="text-[12.5px] font-medium">最近一次安装结果</div>
                  <div className="mt-2 space-y-1.5">
                    {installResults.map((item) => (
                      <div key={item.name} className="flex flex-wrap items-center gap-2">
                        <Tag
                          variant="filled"
                          color={item.ok ? 'green' : 'red'}
                          className="!m-0 !text-[10px]"
                        >
                          {item.ok ? (item.skipped ? '跳过' : '成功') : '失败'}
                        </Tag>
                        <span className="ab-code text-[11px]">{item.name}</span>
                        <span className="min-w-0 flex-1 truncate text-[10px] text-muted">
                          {item.output || '—'}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <Alert
                type="info"
                showIcon
                message="安装方式"
                description={
                  <div className="text-[11px] leading-6">
                    当前需要在终端执行
                    <span className="ab-code mx-1">opencode mcp add</span>
                    ；按钮只复制第一条命令，其余服务替换名称和脚本即可。独立客户端已内置
                    <span className="ab-code mx-1">scripts</span>
                    和
                    <span className="ab-code mx-1">AgentBoardCLI.exe</span>
                    ，仍需本机安装 opencode CLI。
                  </div>
                }
              />
            </>
          )}
        </div>
      </section>
    </div>
  );
}