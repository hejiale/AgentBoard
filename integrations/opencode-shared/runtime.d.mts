export type PromptFile = { uri?: string; name?: string; description?: string }

export type RouteConfig = {
  agent: string
  label?: string
  match: string
  flags?: string
  blockedBy?: string
}

export type Route = {
  agent: string
  label: string
  match: RegExp
  blockedBy?: RegExp
}

export type AgentBoardPaths = {
  home: string
  routeFile: string
  routeFixturesFile: string
  logsDir: string
  routeLog: string
  routerLog: string
  apiDoctorLog: string
}

export function resolveHome(
  env?: Record<string, string | undefined>,
  deps?: {
    existsSync?: (path: string) => boolean
    isDirectory?: (path: string) => boolean
    readTextFile?: (path: string) => string
  },
): string
export function agentboardPaths(
  env?: Record<string, string | undefined>,
  deps?: Parameters<typeof resolveHome>[1],
): AgentBoardPaths
export function resolveRepoRoot(
  pluginDir: string,
  env?: Record<string, string | undefined>,
): string
export function resolvePython(
  repoRoot: string,
  env?: Record<string, string | undefined>,
): string
export function appendLog(logPath: string, message: string): Promise<void>
export function runAgentboardCli(
  args: string[],
  options?: {
    cwd?: string
    timeout?: number
    maxBuffer?: number
    home?: string
    repoRoot: string
    env?: Record<string, string | undefined>
  },
): Promise<{ stdout: string; stderr: string }>
export function compileRoutes(
  configs: unknown,
  options?: { onInvalid?: (config: unknown, error: unknown) => void },
): Route[]
export function matchRoute(routes: Route[], text: string): Route | undefined
export function routeAgentForText(routes: Route[], text: string): string | undefined
export function evaluateRouteTable(
  routes: Route[] | RouteConfig[],
  cases: Array<{ text?: string; expected?: string }>,
): Array<{
  text: string
  expected: string
  actual: string
  passed: boolean
  reason: string
}>
export function createRouteStore(options: {
  routeFile: string
  log?: (message: string) => Promise<void> | void
}): {
  getRoutes(): Promise<Route[]>
  routeAgentForText(text: string): Promise<string | undefined>
}
export function imageFile(files: PromptFile[]): PromptFile | undefined
export function materializeImage(
  file: PromptFile,
  options?: { prefix?: string },
): Promise<string | undefined>
export function cleanupMaterializedImage(
  imagePath?: string,
  options?: { prefix?: string },
): Promise<void>
export function classifyImage(
  imagePath: string,
  options: {
    cwd?: string
    home?: string
    repoRoot: string
    env?: Record<string, string | undefined>
    log?: (message: string) => Promise<void> | void
    timeoutMs?: number
  },
): Promise<{ kind: string; reason: string } | undefined>
