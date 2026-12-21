// Shared OpenCode plugin runtime: data-dir resolution, route matching and CLI helpers.
//
// This is the single source of truth for both OpenCode plugins and the route
// regression script. Keep it free of TypeScript syntax so plain `node` can
// import it directly in tests.

import { execFile } from "node:child_process"
import { existsSync, readFileSync, statSync } from "node:fs"
import { appendFile, mkdir, mkdtemp, readFile, rm, stat, writeFile } from "node:fs/promises"
import { homedir, tmpdir } from "node:os"
import { basename, dirname, join, resolve } from "node:path"
import { fileURLToPath } from "node:url"
import { promisify } from "node:util"

const execFileAsync = promisify(execFile)

function envValue(env, key) {
  return env && env[key] ? String(env[key]) : ""
}

function homeDir(env = process.env) {
  return envValue(env, "USERPROFILE") || envValue(env, "HOME") || homedir()
}

function localAppBase(env = process.env) {
  return envValue(env, "LOCALAPPDATA") || envValue(env, "APPDATA")
}

function expandHome(raw, env = process.env) {
  const value = String(raw || "").trim()
  if (!value) return ""
  if (value === "~") return homeDir(env)
  if (value.startsWith("~/") || value.startsWith("~\\")) {
    return join(homeDir(env), value.slice(2))
  }
  return value
}

function launcherConfigPath(env = process.env) {
  const base = localAppBase(env)
  if (base) return join(base, "AgentBoard", "launcher.json")
  return join(homeDir(env), ".agentboard", "launcher.json")
}

/**
 * Resolve the AgentBoard data dir with the exact order used by Settings:
 * AGENTBOARD_HOME -> launcher.json -> D:\AgentBoardData -> LOCALAPPDATA\AgentBoard.
 *
 * `deps` is injectable so tests can exercise the priority order without
 * touching the real drive or user profile.
 */
export function resolveHome(env = process.env, deps = {}) {
  const exists = deps.existsSync ?? existsSync
  const isDirectory =
    deps.isDirectory ??
    ((path) => {
      try {
        return statSync(path).isDirectory()
      } catch {
        return false
      }
    })
  const readText = deps.readTextFile ?? ((path) => readFileSync(path, "utf8"))

  const explicit = envValue(env, "AGENTBOARD_HOME").trim()
  if (explicit) return resolve(expandHome(explicit, env))

  const launcher = launcherConfigPath(env)
  try {
    if (exists(launcher)) {
      const data = JSON.parse(readText(launcher))
      if (data && typeof data.home === "string" && data.home.trim()) {
        return resolve(expandHome(data.home, env))
      }
    }
  } catch {
    // Unreadable launcher falls through to the remaining defaults.
  }

  if (isDirectory("D:\\") || isDirectory("D:/")) {
    return resolve("D:\\AgentBoardData")
  }
  const base = localAppBase(env)
  if (base) return resolve(join(base, "AgentBoard"))
  return resolve(join(homeDir(env), ".agentboard"))
}

export function agentboardPaths(env = process.env, deps = {}) {
  const home = resolveHome(env, deps)
  const routeOverride = envValue(env, "AGENTBOARD_AGENT_ROUTES").trim()
  const fixturesOverride = envValue(env, "AGENTBOARD_AGENT_ROUTE_FIXTURES").trim()
  return {
    home,
    routeFile: routeOverride
      ? resolve(expandHome(routeOverride, env))
      : join(home, "agent-routes.json"),
    routeFixturesFile: fixturesOverride
      ? resolve(expandHome(fixturesOverride, env))
      : join(home, "agent-routes.fixtures.json"),
    logsDir: join(home, "logs"),
    routeLog: join(home, "logs", "agent-routes.jsonl"),
    routerLog: join(home, "logs", "agent-router.log"),
    apiDoctorLog: join(home, "logs", "opencode-api-doctor.log"),
  }
}

export function resolveRepoRoot(pluginDir, env = process.env) {
  const override = envValue(env, "AGENTBOARD_ROOT").trim()
  if (override) return resolve(expandHome(override, env))
  const localRoot = resolve(pluginDir, "..", "..")
  if (
    existsSync(join(localRoot, "backend", "agentboard")) ||
    existsSync(join(localRoot, "AgentBoardCLI.exe")) ||
    existsSync(join(localRoot, "scripts", "agentboard-mcp.cmd"))
  ) {
    return localRoot
  }
  if (existsSync("D:\\AgentBoard")) return resolve("D:\\AgentBoard")
  return localRoot
}

export function resolvePython(repoRoot, env = process.env) {
  const candidates = [
    envValue(env, "AGENTBOARD_PYTHON").trim(),
    join(repoRoot, "backend", ".venv", "Scripts", "python.exe"),
    join(repoRoot, "backend", ".venv", "bin", "python"),
  ].filter(Boolean)
  return candidates.find((item) => existsSync(item)) ?? "python"
}

export async function appendLog(logPath, message) {
  try {
    await mkdir(dirname(logPath), { recursive: true })
    await appendFile(logPath, `${new Date().toISOString()} ${message}\n`, "utf8")
  } catch {
    // Plugin logging must never break a prompt.
  }
}

export async function runAgentboardCli(
  args,
  { cwd, timeout = 60_000, maxBuffer = 4 * 1024 * 1024, home, repoRoot, env = process.env } = {},
) {
  const cli = join(repoRoot, "AgentBoardCLI.exe")
  const python = resolvePython(repoRoot, env)
  const useCli = existsSync(cli)
  const command = useCli ? cli : python
  const commandArgs = useCli ? args : ["-m", "agentboard", ...args]
  return execFileAsync(command, commandArgs, {
    cwd,
    env: { ...env, AGENTBOARD_HOME: home || resolveHome(env) },
    windowsHide: true,
    timeout,
    maxBuffer,
  })
}

export function compileRoutes(configs, { onInvalid } = {}) {
  const routes = []
  for (const config of Array.isArray(configs) ? configs : []) {
    if (!config || typeof config.agent !== "string" || typeof config.match !== "string") {
      continue
    }
    try {
      // .test() cannot use g/y, otherwise lastIndex makes the same rule match
      // inconsistently between calls.
      const flags = String(config.flags || "i").replace(/[gy]/g, "")
      routes.push({
        agent: config.agent,
        label: String(config.label || config.agent),
        match: new RegExp(config.match, flags),
        blockedBy: config.blockedBy ? new RegExp(config.blockedBy, flags) : undefined,
      })
    } catch (error) {
      onInvalid?.(config, error)
    }
  }
  return routes
}

export function matchRoute(routes, text) {
  return routes.find(
    (route) => route.match.test(text) && !route.blockedBy?.test(text),
  )
}

export function routeAgentForText(routes, text) {
  if (!String(text ?? "").trim()) return undefined
  return matchRoute(routes, text)?.agent
}

export function evaluateRouteTable(routes, cases) {
  const compiled = routes.length > 0 && routes[0]?.match instanceof RegExp
    ? routes
    : compileRoutes(routes)
  return (Array.isArray(cases) ? cases : []).map((item) => {
    const text = String(item?.text ?? "")
    const expected = String(item?.expected ?? "no-route")
    const hit = matchRoute(compiled, text)
    const actual = hit?.agent || "no-route"
    return {
      text,
      expected,
      actual,
      passed: actual === expected,
      reason: hit ? "matched" : "no-route",
    }
  })
}

async function routeFileStamp(routeFile) {
  try {
    const info = await stat(routeFile)
    return `${info.mtimeMs}:${info.size}`
  } catch {
    return "missing"
  }
}

/**
 * Hot-reloading route table store keyed by mtime + size. Both plugins share
 * this so route parsing / matching stays identical.
 */
export function createRouteStore({ routeFile, log = async () => {} }) {
  let cachedRoutes = null
  let cachedStamp = ""

  async function loadRoutes() {
    try {
      const raw = await readFile(routeFile, "utf8")
      const parsed = JSON.parse(raw)
      if (!Array.isArray(parsed)) return []
      return compileRoutes(parsed, {
        onInvalid: (config, error) => {
          void log(
            `skip invalid route ${config?.agent ?? "unknown"}: ${
              error instanceof Error ? error.message : String(error)
            }`,
          )
        },
      })
    } catch (error) {
      await log(
        `route file unavailable (${error instanceof Error ? error.message : String(error)}); routing disabled`,
      )
      return []
    }
  }

  async function getRoutes() {
    const stamp = await routeFileStamp(routeFile)
    if (cachedRoutes && stamp === cachedStamp) return cachedRoutes
    const previous = cachedStamp
    const routes = await loadRoutes()
    if (routes.length > 0) {
      await log(`loaded ${routes.length} routes from ${routeFile}`)
    } else {
      await log("route file has no valid routes; routing disabled until rebuilt")
    }
    if (cachedRoutes && previous && previous !== stamp) {
      await log(`route file changed (${previous} -> ${stamp}), reloaded ${routes.length} routes`)
    }
    cachedRoutes = routes
    cachedStamp = stamp
    return routes
  }

  return {
    getRoutes,
    async routeAgentForText(text) {
      const routes = await getRoutes()
      return routeAgentForText(routes, text)
    },
  }
}

export function imageFile(files) {
  if (!Array.isArray(files)) return undefined
  return files.find((file) => {
    const name = `${file?.name ?? ""} ${file?.uri ?? ""}`.toLowerCase()
    return (
      name.includes("image/") ||
      /\.(png|jpe?g|webp|gif)(\?|$)/.test(name) ||
      name.startsWith("data:image/")
    )
  })
}

export async function materializeImage(file, { prefix = "agentboard-image-" } = {}) {
  const uri = file?.uri ?? ""
  if (uri.startsWith("file://")) {
    try {
      return fileURLToPath(uri)
    } catch {
      return undefined
    }
  }
  if (uri.startsWith("data:image/")) {
    const comma = uri.indexOf(",")
    if (comma < 0) return undefined
    const meta = uri.slice(0, comma)
    const data = uri.slice(comma + 1)
    const ext = meta.includes("jpeg") ? "jpg" : meta.includes("webp") ? "webp" : "png"
    const folder = await mkdtemp(join(tmpdir(), prefix))
    const filePath = join(folder, `prompt.${ext}`)
    await writeFile(filePath, Buffer.from(data, "base64"))
    return filePath
  }
  return undefined
}

export async function cleanupMaterializedImage(imagePath, { prefix = "agentboard-" } = {}) {
  if (!imagePath) return
  const tempRoot = resolve(tmpdir())
  const resolved = resolve(imagePath)
  const normalizedRoot = tempRoot.toLowerCase()
  const normalizedFile = resolved.toLowerCase()
  if (
    normalizedFile !== normalizedRoot &&
    !normalizedFile.startsWith(`${normalizedRoot}${process.platform === "win32" ? "\\" : "/"}`)
  ) {
    return
  }
  const folder = dirname(resolved)
  if (!basename(folder).startsWith(prefix)) return
  await rm(folder, { recursive: true, force: true }).catch(() => undefined)
}

export async function classifyImage(
  imagePath,
  { cwd, home, repoRoot, env = process.env, log, timeoutMs = 45_000 } = {},
) {
  try {
    const { stdout } = await runAgentboardCli(["classify-image", imagePath], {
      cwd,
      home,
      repoRoot,
      env,
      timeout: timeoutMs,
      maxBuffer: 4 * 1024 * 1024,
    })
    const parsed = JSON.parse(stdout)
    return { kind: String(parsed?.kind || "unknown"), reason: String(parsed?.reason || "") }
  } catch (error) {
    if (log) {
      await log(`classify image failed: ${error instanceof Error ? error.message : String(error)}`)
    }
    return undefined
  }
}
