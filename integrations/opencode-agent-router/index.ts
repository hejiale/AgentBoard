import { appendFile, mkdir, readFile, stat, writeFile } from "node:fs/promises"
import { dirname, join } from "node:path"
import { fileURLToPath } from "node:url"
import { Plugin } from "@opencode/plugin"
import type { Agent } from "@opencode/plugin"
import {
  agentboardPaths,
  appendLog,
  classifyImage,
  cleanupMaterializedImage,
  createRouteStore,
  imageFile,
  materializeImage,
  matchRoute,
  resolveRepoRoot,
  type PromptFile,
} from "../opencode-shared/runtime.mjs"

/**
 * 根据用户输入内容，把当前会话自动切到对应的 primary agent。
 *
 * 路由规则只有一个来源：AgentBoard 的 Agent Profile 生成的
 * AGENTBOARD_HOME/agent-routes.json。插件不再内置重复的触发正则。
 *
 * 只有图片、没有文字时，调用 AgentBoard CLI `classify-image` 做本地 OCR
 * 分类：接口报错截图 -> api-doctor，UI 截图 -> bw-ui，无法判断保持当前 Agent。
 */
const PLUGIN_DIR = dirname(fileURLToPath(import.meta.url))
const REPO_ROOT = resolveRepoRoot(PLUGIN_DIR, process.env)
const PATHS = agentboardPaths(process.env)
const HOME = PATHS.home
const ROUTE_FILE = PATHS.routeFile
const LOG = PATHS.routerLog
const ROUTE_LOG = PATHS.routeLog
const MAX_ROUTE_LOG_BYTES = 512_000
const IMAGE_TMP_PREFIX = "agentboard-route-"

// 没有命中任何规则时，把由本插件切过去的会话还原到这个 agent。
// 设成空字符串可以关闭还原行为。
const RESET_TO = "build"

async function log(message: string): Promise<void> {
  await appendLog(LOG, message)
}

type RouteRecord = {
  sessionID?: string
  text: string
  agent: string | null
  label?: string
  reason: string
  image: boolean
  imageKind?: string
  candidates?: Array<{ agent: string; blocked: boolean }>
}

async function recordRoute(record: RouteRecord): Promise<void> {
  try {
    await mkdir(join(HOME, "logs"), { recursive: true })
    try {
      const info = await stat(ROUTE_LOG)
      if (info.size > MAX_ROUTE_LOG_BYTES) {
        const raw = await readFile(ROUTE_LOG, "utf8")
        const lines = raw.trim().split("\n").filter(Boolean).slice(-300)
        await writeFile(ROUTE_LOG, lines.length ? `${lines.join("\n")}\n` : "", "utf8")
      }
    } catch {
      // 文件还不存在，直接 append 即可
    }
    await appendFile(
      ROUTE_LOG,
      `${JSON.stringify({
        at: new Date().toISOString(),
        sessionID: record.sessionID,
        text: record.text.slice(0, 500),
        agent: record.agent,
        label: record.label,
        reason: record.reason,
        image: record.image,
        imageKind: record.imageKind,
        candidates: record.candidates ?? [],
      })}\n`,
      "utf8",
    )
  } catch {
    // 路由记录失败不能影响 prompt 提交流程
  }
}

// AgentBoard 每次保存 Agent 都会原子重写 agent-routes.json。插件进程长期存活，
// 只在 setup 时读一次会让新增 Agent 的路由一直不生效，所以按 mtime + size
// 判断文件是否变化，变化后热加载，不需要重启 OpenCode。
const routeStore = createRouteStore({ routeFile: ROUTE_FILE, log })

function getRoutes() {
  return routeStore.getRoutes()
}

function promptFiles(event: unknown): PromptFile[] {
  const files = (event as { prompt?: { files?: unknown } })?.prompt?.files
  return Array.isArray(files) ? (files as PromptFile[]) : []
}

export default Plugin.define({
  id: "agent-router",
  async setup(ctx) {
    // sessionID -> 本插件上一次切到的 agent
    const routed = new Map<string, string>()

    await ctx.session.hook("prompt", async (event) => {
      try {
        const text = String(event.prompt.text ?? "")
        const files = promptFiles(event)
        const image = imageFile(files)
        const routes = await getRoutes()
        let imageKind: string | undefined

        if (routes.length === 0) {
          await recordRoute({
            sessionID: event.sessionID,
            text,
            agent: null,
            reason: "routes-unavailable",
            image: Boolean(image),
          })
          return
        }

        const available = new Set(
          (await ctx.agent.list()).data.map((item) => item.id as string),
        )
        const candidates = routes
          .filter((route) => route.match.test(text))
          .map((route) => ({
            agent: route.agent,
            blocked: route.blockedBy?.test(text) ?? false,
          }))
        let hit = matchRoute(routes, text)

        // 文本未命中或只有图片时，用本地 OCR 分类图片作为补充信号。
        if (!hit && image) {
          const imagePath = await materializeImage(image, { prefix: IMAGE_TMP_PREFIX })
          if (imagePath) {
            try {
              const classification = await classifyImage(imagePath, {
                cwd: HOME,
                home: HOME,
                repoRoot: REPO_ROOT,
                log,
              })
              imageKind = classification?.kind
              if (classification) {
                await log(
                  `image classified kind=${classification.kind} reason=${classification.reason}`,
                )
              }
              if (classification?.kind === "api_error" || classification?.kind === "ui") {
                const target = classification.kind === "api_error" ? "api-doctor" : "bw-ui"
                const route = routes.find((item) => item.agent === target)
                if (route) {
                  hit = {
                    ...route,
                    label: `${route.label} (image:${classification.kind})`,
                  }
                }
              }
            } finally {
              await cleanupMaterializedImage(imagePath, { prefix: IMAGE_TMP_PREFIX })
            }
          }
        }

        if (hit) {
          if (!available.has(hit.agent)) {
            await log(`skip ${hit.agent}: not available in this project`)
            await recordRoute({
              sessionID: event.sessionID,
              text,
              agent: hit.agent,
              label: hit.label,
              reason: "unavailable",
              image: Boolean(image),
              imageKind,
              candidates,
            })
            return
          }

          const session = await ctx.session.get({ sessionID: event.sessionID })
          if ((session.agent as string | undefined) === hit.agent) {
            routed.set(event.sessionID, hit.agent)
            await log(`keep ${event.sessionID} -> ${hit.agent} (already active)`)
            await recordRoute({
              sessionID: event.sessionID,
              text,
              agent: hit.agent,
              label: hit.label,
              reason: "already-active",
              image: Boolean(image),
              imageKind,
              candidates,
            })
            return
          }

          await ctx.session.switchAgent({
            sessionID: event.sessionID,
            agent: hit.agent as Agent.ID,
          })
          routed.set(event.sessionID, hit.agent)
          await log(
            `switch ${event.sessionID} -> ${hit.agent} (${hit.label}) image=${Boolean(
              image,
            )} imageKind=${imageKind ?? "-"}`,
          )
          await recordRoute({
            sessionID: event.sessionID,
            text,
            agent: hit.agent,
            label: hit.label,
            reason: "matched",
            image: Boolean(image),
            imageKind,
            candidates,
          })
          return
        }

        const previous = routed.get(event.sessionID)
        if (!previous || !RESET_TO) {
          await recordRoute({
            sessionID: event.sessionID,
            text,
            agent: null,
            reason: "no-route",
            image: Boolean(image),
            imageKind,
            candidates,
          })
          return
        }
        routed.delete(event.sessionID)

        // 用户手动 Tab 换过 agent 就不还原，尊重手动选择。
        const session = await ctx.session.get({ sessionID: event.sessionID })
        if (session.agent && (session.agent as string) !== previous) {
          await recordRoute({
            sessionID: event.sessionID,
            text,
            agent: null,
            reason: "manual-override",
            image: Boolean(image),
            imageKind,
            candidates,
          })
          return
        }
        if (!available.has(RESET_TO)) {
          await recordRoute({
            sessionID: event.sessionID,
            text,
            agent: null,
            reason: "reset-unavailable",
            image: Boolean(image),
            imageKind,
            candidates,
          })
          return
        }

        await ctx.session.switchAgent({
          sessionID: event.sessionID,
          agent: RESET_TO as Agent.ID,
        })
        await log(`switch ${event.sessionID} -> ${RESET_TO} (no rule matched)`)
        await recordRoute({
          sessionID: event.sessionID,
          text,
          agent: RESET_TO,
          reason: "reset",
          image: Boolean(image),
          imageKind,
          candidates,
        })
      } catch (error) {
        await log(`error: ${error instanceof Error ? error.message : String(error)}`)
      }
    })
  },
})
