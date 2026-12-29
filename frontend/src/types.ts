export type Scope = 'global' | 'project';
export type GlobalTargetId = 'opencode' | 'codex';

export interface GlobalTarget {
  id: GlobalTargetId;
  label: string;
  agentsDir: string;
  skillsDir: string;
}

export interface GlobalExportResult {
  target: GlobalTargetId;
  ok: boolean;
  status: 'written' | 'already-present' | 'already-synced' | string;
  path: string;
  backupId?: string;
  reload?: { ok: boolean; output: string };
  message?: string;
}

export interface GlobalExportResponse {
  ok: boolean;
  results: GlobalExportResult[];
  warnings: string[];
}

export interface ProjectItem {
  id: string;
  name: string;
  path: string;
  addedAt: string;
  exists?: boolean;
  active?: boolean;
}

export interface AgentProfile {
  capabilities: string[];
  triggers: string[];
  allowPaths: string[];
  denyPaths: string[];
  owner: string;
  version: string;
  routePriority?: number;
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
  profile: AgentProfile;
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
  profile: AgentProfile;
  body: string;
  owned: boolean;
}

export interface AgentPayload {
  id: string;
  scope: Scope;
  projectId?: string | null;
  originalScope?: Scope | null;
  originalProjectId?: string | null;
  description: string;
  mode: string;
  model: string | null;
  color: string | null;
  steps: number | null;
  hidden: boolean;
  permissions: PermissionRule[];
  skills?: AgentSkillRef[] | null;
  profile: AgentProfile;
  body: string;
}

export interface AgentRouteCandidate {
  agent: string;
  label: string;
  capabilities: string[];
  mode?: string;
  matched: boolean;
  blocked: boolean;
  available: boolean;
  reason: string;
}

export interface AgentRouteConflict {
  prompt: string;
  agents: string[];
}

export interface AgentRoutePreview {
  query: string;
  matched: AgentRouteCandidate | null;
  candidates: AgentRouteCandidate[];
  conflicts: AgentRouteConflict[];
}

export interface AgentRouteRecord {
  at: string;
  sessionID?: string;
  text: string;
  agent: string | null;
  label?: string;
  reason: string;
  image: boolean;
  imageKind?: string;
  candidates?: Array<{ agent: string; blocked: boolean }>;
}

export interface AgentRouteEvalCase {
  text: string;
  expected: string;
  actual: string;
  passed: boolean;
  reason: string;
}

export interface AgentRouteEvaluation {
  total: number;
  passed: number;
  failed: number;
  accuracy: number;
  cases: AgentRouteEvalCase[];
  fixturesSource: string;
  fixturesPath: string;
  routes: string[];
  generatedAt: string;
}

export interface GuardrailRule {
  id: string;
  title: string;
  enforcement: string;
  skill: string;
  enforced: boolean;
  enabledApps: string[];
}

export interface GuardrailCatalog {
  projectId: string;
  projectName: string;
  source: string;
  sourceExists: boolean;
  sourceHash: string;
  verified: boolean;
  verification: string;
  enabledApps: string[];
  rules: GuardrailRule[];
  count: number;
  note: string;
}

export interface GenerationLog {
  command: string;
  cwd: string;
  prompt: string;
  stdout: string;
  stderr: string;
  exitCode: number | null;
  durationMs: number;
}

export interface GenerationJob extends GenerationLog {
  id: string;
  kind: string;
  status: 'running' | 'done' | 'error';
  markdown: string | null;
  warnings?: string[];
  error: string | null;
  startedAt: string;
  finishedAt: string | null;
}

export interface SaveResult {
  ok: boolean;
  path: string;
  backupId: string;
  warnings: string[];
  verified: boolean;
  reload: { ok: boolean; output: string };
  agent: AgentDetail;
  routes?: { ok: boolean; path: string; count: number };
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
  validFrontmatter?: boolean;
  corrupted?: boolean;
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
  validFrontmatter?: boolean;
  corrupted?: boolean;
}

export interface SkillRepairResult {
  ok: boolean;
  skill: SkillItem;
  repairedFrom: string;
  checked: string[];
  backupId?: string;
  reload: { ok: boolean; output: string };
  verified?: boolean;
}

export interface SkillRepairAllResult {
  ok: boolean;
  checked: number;
  repaired: { dir: string; scope: Scope; projectId?: string | null; repairedFrom: string }[];
  failed: { dir: string; scope: Scope; projectId?: string | null; error: string }[];
  reload: { ok: boolean; output: string };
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
  resource?: string | null;
}

export interface Screenshot {
  file: string;
  url: string;
  bytes: number;
  fullPage: boolean;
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

export interface BrowserScanLogin {
  attempted: boolean;
  ok: boolean;
  message: string;
}

export interface BrowserScanPage {
  url: string;
  finalUrl: string | null;
  title: string | null;
  status: number | null;
  ok: boolean;
  hasIssues: boolean;
  hasNetworkIssues: boolean;
  error: string | null;
  durationMs: number;
  events: BrowserEvent[];
  consoleErrors: number;
  networkErrors: number;
  apiErrors: number;
  screenshot: Screenshot | null;
}

export interface TestCaseDraft {
  projectId: string;
  name: string;
  url: string;
  username?: string;
  password?: string;
  description?: string;
}

export interface TestCaseSummary {
  id: string;
  projectId: string;
  name: string;
  url: string;
  stepCount: number;
  username: string;
  hasPassword: boolean;
  tags?: string;
  createdAt: string;
  updatedAt: string;
}

export interface TestCaseDetail extends TestCaseSummary {
  description: string;
  steps: string;
}

export interface TestCaseList {
  cases: TestCaseSummary[];
  count: number;
}

export interface TestCaseSaveResult {
  ok: boolean;
  case: TestCaseDetail;
  warnings: string[];
}

export type TestRunStatus =
  | 'running'
  | 'passed'
  | 'failed'
  | 'error'
  | 'cancelled';

export interface TestRunStep {
  index: number;
  action: string;
  raw: string;
  status: string;
  durationMs: number;
  error: string;
}

export interface TestRunArtifact {
  kind: string;
  file: string;
  path: string;
  bytes: number;
  url: string;
}

export interface TestRun {
  id: string;
  caseId: string;
  projectId: string;
  status: TestRunStatus;
  startedAt: string;
  finishedAt: string | null;
  durationMs: number | null;
  error: string;
  pageUrl: string | null;
  httpStatus: number | null;
  login: { ok: boolean; message: string };
  page: { url: string | null; title: string | null; status: number | null };
  steps: TestRunStep[];
  events: BrowserEvent[];
  artifacts: TestRunArtifact[];
}

export interface TestRunSummary {
  id: string;
  caseId: string;
  projectId: string;
  status: TestRunStatus;
  startedAt: string;
  finishedAt: string | null;
  durationMs: number | null;
  error: string;
  pageUrl: string | null;
  httpStatus: number | null;
}

export interface BrowserScan {
  id: string;
  state: 'running' | 'done' | 'error' | 'cancelled';
  phase: string;
  message: string;
  url: string;
  projectId: string;
  projectName: string;
  projectPath: string;
  reportDir: string;
  screenshotDir: string;
  startedAt: string;
  finishedAt: string | null;
  durationMs: number | null;
  login: BrowserScanLogin;
  pages: BrowserScanPage[];
  visited: number;
  total: number;
  issues: number;
  networkErrors: number;
  consoleErrors: number;
  currentUrl: string | null;
  error: string | null;
}

export interface SettingsData {
  settings: {
    projectRoot?: string;
    projects: ProjectItem[];
    activeProjectId: string;
    opencodeConfigDir: string;
    generationModel?: string;
    browser: {
      executable?: string;
      port: number;
      viewport: { width: number; height: number };
    };
  };
  dataDir: string;
  homeSource: 'explicit' | 'env' | 'launcher' | 'default' | string;
  launcherPath: string;
  envHome: string;
  discovered: { configDir: string; referenceExists: boolean };
}

export interface LogData {
  name: string;
  path: string;
  exists: boolean;
  text: string;
  size: number;
  modifiedAt: string | null;
}

export interface ProjectsState {
  projects: ProjectItem[];
  activeProjectId: string;
}

export interface KbStats {
  projectId: string;
  collections: number;
  documents: number;
  chunks: number;
  runs: number;
  openErrors: number;
  annotations: number;
  tokenizer: string;
  lastSyncAt: string;
}

export interface KbSearchHit {
  chunkId: number;
  documentId: string;
  ordinal: number;
  heading: string;
  lineStart: number;
  lineEnd: number;
  text: string;
  snippet: string;
  sourceType: string;
  sourceRef: string;
  title: string;
  projectId: string;
  status: string;
  pageUrl: string;
  runId: string;
  stepIndex: number | null;
  stepAction: string;
  score: number;
  citation: string;
}

export interface KbSearchResult {
  query: string;
  mode: 'keyword' | 'like' | 'recent' | string;
  count: number;
  hits: KbSearchHit[];
}

export interface KbDocumentSummary {
  id: string;
  collectionId: string;
  projectId: string;
  sourceType: string;
  sourceRef: string;
  title: string;
  status: string;
  pageUrl: string;
  chunkCount: number;
  updatedAt: string;
}

export interface KbChunk {
  id: number;
  ordinal: number;
  heading: string;
  lineStart: number;
  lineEnd: number;
  text: string;
  tokens: number;
}

export interface KbAnnotation {
  id: string;
  runId: string;
  projectId: string;
  kind: 'root_cause' | 'fix' | 'note' | string;
  author: string;
  content: string;
  createdAt: string;
}

export interface KbDocumentDetail extends KbDocumentSummary {
  content: string;
  metadata: Record<string, unknown>;
  chunks: KbChunk[];
  annotations: KbAnnotation[];
}

export interface KbErrorSignature {
  id: number;
  projectId: string;
  signature: string;
  kind: string;
  level: string;
  text: string;
  sample: string;
  action: string;
  selector: string;
  pageUrl: string;
  status: 'open' | 'known' | 'fixed' | string;
  rootCause: string;
  fix: string;
  verifiedRunId: string | null;
  occurrences: number;
  runCount: number;
  lastSeenAt: string;
}

export interface KbSyncResult {
  ok: boolean;
  full: boolean;
  projectId: string;
  indexed: number;
  skipped: number;
  failed: number;
  errors: string[];
  durationMs: number;
  syncedAt: string;
  stats: KbStats;
}

export interface KbApiConfig {
  enabled: boolean;
  autoScan: boolean;
  apiDirs: string[];
  pageDirs: string[];
  serviceDirs: string[];
  swaggerDirs: string[];
  routerFiles: string[];
  exclude: string[];
}

export interface KbApiPageRef {
  app: string;
  pageFile: string;
  routePath: string;
  confidence: 'high' | 'medium' | 'low' | string;
  evidence: string;
}

export interface KbApiEndpoint {
  id: string;
  domain: string;
  method: string;
  path: string;
  operationId: string;
  summary: string;
  tags: string;
  serviceFile: string;
  serviceName: string;
  pageCount: number;
  pages: KbApiPageRef[];
}

export interface KbApiSearchResult {
  query: string;
  count: number;
  endpoints: KbApiEndpoint[];
}

export interface KbApiRun {
  id: string;
  status: string;
  stats: Record<string, number>;
  error: string;
  startedAt: string;
  finishedAt: string | null;
}

export interface KbApiStats {
  projectId: string;
  endpoints: number;
  mappedEndpoints: number;
  edges: number;
  pages: number;
  lastRun: KbApiRun | null;
}

export type PromptKind = 'snippet' | 'command';

export interface PromptEntry {
  id: string;
  projectId: string;
  scope: Scope;
  kind: PromptKind;
  commandId: string;
  title: string;
  description: string;
  tags: string;
  variables: string[];
  tokens: number;
  createdAt: string;
  updatedAt: string;
  body?: string;
  meta?: { agent?: string; model?: string; subagent?: boolean };
  markdown?: string;
  targetPath?: string | null;
}

export interface PromptVersion {
  id: number;
  body: string;
  description: string;
  hash: string;
  note: string;
  createdAt: string;
}

export interface PromptPayload {
  scope: Scope;
  projectId?: string | null;
  kind: PromptKind;
  commandId?: string | null;
  title: string;
  description: string;
  body: string;
  tags: string;
  meta?: { agent?: string; model?: string; subagent?: boolean };
}

export interface CloudBackupCounts {
  agents: number;
  skills: number;
  projects: number;
  files: number;
}

export interface CloudBackupResult {
  ok: boolean;
  remote: string;
  branch: string;
  commit: string;
  changed: boolean;
  pushed: boolean;
  counts: CloudBackupCounts;
  updatedAt: string;
}
