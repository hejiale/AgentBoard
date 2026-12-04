import type { AgentPayload, AgentSkillOption, AgentSkillRef, Scope } from './types';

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

export function formatBuildTime(value: string): string {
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

export function formatBytes(value: number): string {
  if (!value) return '0 B';
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`;
  return `${(value / (1024 * 1024)).toFixed(1)} MB`;
}

export function agentPath(id: string): string {
  return id
    .split('/')
    .map((part) => encodeURIComponent(part))
    .join('/');
}

export function skillKey(skill: Pick<AgentSkillRef, 'scope' | 'projectId' | 'dir'>): string {
  return `${skill.scope}:${skill.projectId ?? 'global'}:${skill.dir}`;
}

const SKILLS_BLOCK_RE =
  /<!--\s*agentboard:skills:start\s*\{[\s\S]*?\}\s*-->\s*[\s\S]*?<!--\s*agentboard:skills:end\s*-->/g;

function oneLine(value: string | null | undefined, limit = 240): string {
  const text = String(value ?? '')
    .replace(/\s+/g, ' ')
    .trim();
  return text.length > limit ? `${text.slice(0, limit).trimEnd()}…` : text;
}

export function stripSkillsBlock(body: string): string {
  return (body || '').replace(SKILLS_BLOCK_RE, '').trim();
}

export function renderSkillsBlock(skills: AgentSkillOption[]): string {
  if (!skills.length) return '';
  const items = skills.map((skill) => ({
    scope: skill.scope,
    projectId: skill.projectId,
    dir: skill.dir,
  }));
  const lines = [
    '<!-- agentboard:skills:start',
    JSON.stringify({ items }),
    '-->',
    '## 可用 Skills',
    '',
  ];
  for (const skill of skills) {
    const name = oneLine(skill.name, 80);
    const description = oneLine(skill.descriptionZh || skill.description, 240);
    const scope =
      skill.scope === 'project'
        ? `项目级 · ${oneLine(skill.projectName || skill.projectId, 80)}`.replace(/ · $/, '')
        : '全局';
    let label = `\`${skill.runtimeId}\`（${scope}`;
    if (name && name !== skill.runtimeId) label += ` · ${name}`;
    label += '）';
    lines.push(`- ${label}${description ? ` — ${description}` : ''}`);
  }
  lines.push(
    '',
    '> 需要时使用 `skill` 工具按精确 ID 加载；不要调用未列出的 Skill。',
    '<!-- agentboard:skills:end -->',
  );
  return lines.join('\n');
}

export function buildAgentPreview(
  values: Partial<AgentPayload>,
  skills: AgentSkillOption[] = [],
): string {
  const lines = ['---'];
  if (values.description) lines.push(`description: ${JSON.stringify(values.description)}`);
  lines.push(`mode: ${values.mode || 'primary'}`);
  if (values.model) lines.push(`model: ${values.model}`);
  if (values.color) lines.push(`color: ${JSON.stringify(values.color)}`);
  if (values.steps) lines.push(`steps: ${values.steps}`);
  if (values.hidden) lines.push('hidden: true');
  const permissions = [...(values.permissions ?? [])];
  for (const skill of skills) {
    if (
      !permissions.some(
        (rule) =>
          rule.action === 'skill' &&
          rule.resource === skill.runtimeId &&
          rule.effect === 'allow',
      )
    ) {
      permissions.push({ action: 'skill', resource: skill.runtimeId, effect: 'allow' });
    }
  }
  if (permissions.length) {
    lines.push('permissions:');
    for (const rule of permissions) {
      lines.push(`  - action: ${JSON.stringify(rule.action)}`);
      lines.push(`    resource: ${JSON.stringify(rule.resource || '*')}`);
      lines.push(`    effect: ${rule.effect}`);
    }
  }
  lines.push('---', '');
  const body = [stripSkillsBlock(values.body || ''), renderSkillsBlock(skills)]
    .filter(Boolean)
    .join('\n\n');
  lines.push(body);
  return `${lines.join('\n')}\n`;
}