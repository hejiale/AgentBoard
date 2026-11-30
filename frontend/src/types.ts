export type Scope = 'global' | 'project';

export interface ProjectItem {
  id: string;
  name: string;
  path: string;
  addedAt: string;
  exists?: boolean;
  active?: boolean;
}

export interface SessionInfo {
  token: string;
  version: string | null;
  dataDir: string;
  referenceRoot: string;
  projectRoot: string;
  activeProjectId: string;
  activeProjectPath: string;
  projects: ProjectItem[];
  configDir: string;
  browserPort: number;
}

export interface AgentSummary {
  id: string;
  scope: Scope;
  projectId: string | null;
  projectName: string | null;
  active: boolean;
  path: string;
  description: string;
  mode: 'primary' | 'subagent' | 'all' | string;
  model: string | null;
  color: string | null;
  hidden: boolean;
  bodyLength: number;
  skillCount: number;
  updatedAt: string;
  owned: boolean;
  validFrontmatter: boolean;
}

export interface AgentSkillRef {
  scope: Scope;
  projectId: string | null;
  dir: string;
}

export interface AgentSkillOption extends AgentSkillRef {
  runtimeId: string;
  projectName: string | null;
  name: string;
  description: string;
  descriptionZh?: string | null;
  active: boolean;
  path: string;
}

export interface PermissionRule {
  action: string;
  resource: string;
  effect: 'allow' | 'ask' | 'deny';
}

export interface AgentDetail {
  id: string;
  scope: Scope;
  projectId: string | null;
  projectName: string | null;
  path: string;
  description: string;
  mode: string;
  model: string | null;
  color: string | null;
  steps: number | null;
  hidden: boolean;
  permissions: PermissionRule[];
  skills: AgentSkillOption[];
  missingSkills: AgentSkillRef[];
  body: string;
  owned: boolean;
}

export interface AgentPayload {
  id: string;
  scope: Scope;
  projectId?: string | null;
  description: string;
  mode: string;
  model: string | null;
  color: string | null;
  steps: number | null;
  hidden: boolean;
  permissions: PermissionRule[];
  skills?: AgentSkillRef[] | null;
  body: string;
}

export interface SaveResult {
  ok: boolean;
  path: string;
  backupId: string;
  warnings: string[];
  verified: boolean;
  reload: { ok: boolean; output: string };
  agent: AgentDetail;
}

export interface CheckItem {
  key: string;
  label: string;
  status: 'ok' | 'warn' | 'error';
  detail: string;
}

export interface DoctorResult {
  checks: CheckItem[];
  warnings: number;
  errors: number;
}

export interface SkillItem {
  id: string;
  dir: string;
  runtimeId: string;
  scope: Scope;
  projectId: string | null;
  projectName: string | null;
  origin?: 'opencode' | 'agents' | 'project';
  active: boolean;
  path: string;
  description: string;
  descriptionZh?: string | null;
}

export interface SkillSaveResult {
  ok: boolean;
  skill: SkillItem;
  warnings: string[];
  reload: { ok: boolean; output: string };
  source?: string;
  verified?: boolean;
  backupId?: string;
}

export interface SkillDetail {
  id: string;
  dir: string;
  scope: Scope;
  projectId: string | null;
  path: string;
  description: string;
  descriptionZh?: string | null;
  body: string;
}

export interface BackupFile {
  path: string;
  existed: boolean;
  snapshot: string | null;
}

export interface BackupEntry {
  id: string;
  createdAt: string;
  op: string;
  label: string;
  files: BackupFile[];
  rolledBackAt?: string;
}

export interface BrowserEvent {
  kind: string;
  at: string;
  level: string;
  text: string;
  url?: string;
  line?: number;
  status?: number;
}

export interface Screenshot {
  file: string;
  url: string;
  bytes: number;
  fullPage: boolean;
}

export interface BrowserResult {
  ok: boolean;
  status?: number | null;
  warning?: string | null;
  url: string | null;
  title: string | null;
  executable?: string | null;
  events: BrowserEvent[];
  screenshot: Screenshot;
}

export interface BrowserStatus {
  running: boolean;
  cdp: boolean;
  port: number;
  executable: string | null;
  url: string | null;
  title: string | null;
  profileDir: string;
  events: number;
  lastShot: string | null;
}

export interface SettingsData {
  settings: {
    projectRoot?: string;
    projects: ProjectItem[];
    activeProjectId: string;
    opencodeConfigDir: string;
    browser: {
      executable?: string;
      port: number;
      viewport: { width: number; height: number };
    };
  };
  discovered: { configDir: string; referenceExists: boolean };
}

export interface ProjectsState {
  projects: ProjectItem[];
  activeProjectId: string;
}