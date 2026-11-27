import type { AgentPayload, Scope } from './types';

export function shortPath(path: string, keep = 2): string {
  const parts = path.split(/[\\/]/).filter(Boolean);
  if (parts.length <= keep + 1) return path;
  return `…/${parts.slice(-keep).join('/')}`;
}

export function scopeLabel(scope: Scope | string): string {
  return scope === 'project' ? '项目级' : '全局';
}

export function formatVersion(value: string | null | undefined): string {
  if (!value) return '—';
  const cleaned = value.replace(/^opencode\s+/i, '').trim();
  return /^v/i.test(cleaned) ? cleaned : `v${cleaned}`;
}

export function formatTime(value: string): string {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  }).format(date);
}

export function agentPath(id: string): string {
  return id
    .split('/')
    .map((part) => encodeURIComponent(part))
    .join('/');
}

export function buildAgentPreview(values: Partial<AgentPayload>): string {
  const lines = ['---'];
  if (values.description) lines.push(`description: ${JSON.stringify(values.description)}`);
  lines.push(`mode: ${values.mode || 'primary'}`);
  if (values.model) lines.push(`model: ${values.model}`);
  if (values.color) lines.push(`color: ${JSON.stringify(values.color)}`);
  if (values.steps) lines.push(`steps: ${values.steps}`);
  if (values.hidden) lines.push('hidden: true');
  const permissions = values.permissions ?? [];
  if (permissions.length) {
    lines.push('permissions:');
    for (const rule of permissions) {
      lines.push(`  - action: ${JSON.stringify(rule.action)}`);
      lines.push(`    resource: ${JSON.stringify(rule.resource || '*')}`);
      lines.push(`    effect: ${rule.effect}`);
    }
  }
  lines.push('---', '');
  lines.push((values.body || '').trim());
  return `${lines.join('\n')}\n`;
}