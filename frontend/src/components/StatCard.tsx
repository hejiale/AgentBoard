import type { ReactNode } from 'react';
import { ArrowRightOutlined } from '@ant-design/icons';

interface Props {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  tone?: 'default' | 'accent' | 'amber';
  onClick?: () => void;
}

const tones: Record<NonNullable<Props['tone']>, string> = {
  default: 'text-ink',
  accent: 'text-accent',
  amber: 'text-amber',
};

export default function StatCard({ label, value, hint, tone = 'default', onClick }: Props) {
  const body = (
    <>
      <div className="mono-label text-[9px] text-muted">{label}</div>
      <div className={`mt-2 text-[24px] font-semibold leading-none tracking-tight ${tones[tone]}`}>
        {value}
      </div>
      {hint && (
        <div className="mt-2 flex items-center gap-2">
          <span className="min-w-0 flex-1 truncate text-[11px] text-muted" title={String(hint)}>
            {hint}
          </span>
          {onClick && (
            <ArrowRightOutlined className="shrink-0 text-[10px] text-muted opacity-0 transition-all group-hover:translate-x-0.5 group-hover:text-accent group-hover:opacity-100" />
          )}
        </div>
      )}
    </>
  );

  if (onClick) {
    return (
      <button
        type="button"
        onClick={onClick}
        aria-label={`查看 ${label} 详情`}
        className="ab-card group w-full cursor-pointer rounded-xl px-5 py-4 text-left transition-colors hover:border-accent/40 hover:bg-wash-strong focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
      >
        {body}
      </button>
    );
  }

  return <div className="ab-card rounded-xl px-5 py-4">{body}</div>;
}