import { useEffect, useState } from 'react';
import { Alert, App as AntApp, Button, Skeleton, Tag } from 'antd';
import { ReloadOutlined } from '@ant-design/icons';
import { api } from '../api';
import type { CheckItem, DoctorResult } from '../types';
import PageHeader from '../components/PageHeader';

const STATUS_META: Record<
  CheckItem['status'],
  { label: string; dot: string; color?: 'green' | 'gold' | 'red' }
> = {
  ok: { label: '正常', dot: 'bg-accent', color: 'green' },
  warn: { label: '提醒', dot: 'bg-amber', color: 'gold' },
  error: { label: '错误', dot: 'bg-danger', color: 'red' },
};

export default function Doctor() {
  const { message } = AntApp.useApp();
  const [doctor, setDoctor] = useState<DoctorResult | null>(null);
  const [loading, setLoading] = useState(true);

  const load = () => {
    setLoading(true);
    api<DoctorResult>('/doctor')
      .then(setDoctor)
      .catch((err: Error) => message.error(err.message))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const checks = doctor?.checks ?? [];

  return (
    <div>
      <PageHeader
        eyebrow="Doctor"
        title="环境体检"
        description="检查 OpenCode CLI、配置目录、Agent / Skill 可见性与 Microsoft Edge，异常时给出具体路径和原因。"
        actions={
          <Button icon={<ReloadOutlined />} onClick={load} loading={loading}>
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
    </div>
  );
}