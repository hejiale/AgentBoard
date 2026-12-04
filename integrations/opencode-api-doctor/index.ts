import { Plugin } from "@opencode/plugin"
import { execFile } from "node:child_process"
import { createHash } from "node:crypto"
import { existsSync, readFileSync } from "node:fs"
import { appendFile, mkdtemp, rm, writeFile } from "node:fs/promises"
import { tmpdir } from "node:os"
import { dirname, join, resolve } from "node:path"
import { promisify } from "node:util"
import { fileURLToPath } from "node:url"

const execFileAsync = promisify(execFile)
const PLUGIN_DIR = dirname(fileURLToPath(import.meta.url))
const REPO_ROOT = process.env.AGENTBOARD_ROOT
  ? resolve(process.env.AGENTBOARD_ROOT)
  : resolve(PLUGIN_DIR, "..", "..")

function resolvePython(): string {
  const candidates = [
    process.env.AGENTBOARD_PYTHON,
    join(REPO_ROOT, "backend", ".venv", "Scripts", "python.exe"),
    join(REPO_ROOT, "backend", ".venv", "bin", "python"),
  ].filter((item): item is string => Boolean(item))
  return candidates.find((item) => existsSync(item)) ?? "python"
}

function resolveHome(): string {
  if (process.env.AGENTBOARD_HOME) return process.env.AGENTBOARD_HOME
  const base = process.env.LOCALAPPDATA || process.env.APPDATA
  if (base) {
    const launcher = join(base, "AgentBoard", "launcher.json")
    if (existsSync(launcher)) {
      try {
        const data = JSON.parse(readFileSync(launcher, "utf8")) as { home?: string }
        if (data.home) return data.home
      } catch {
        // fall through to defaults
      }
    }
  }
  const preferred = "D:\\AgentBoardData"
  if (existsSync(preferred)) return preferred
  if (base) return join(base, "AgentBoard")
  return join(process.env.USERPROFILE || process.env.HOME || ".", ".agentboard")
}

const PYTHON = resolvePython()
const CLI = join(REPO_ROOT, "AgentBoardCLI.exe")
const HOME = resolveHome()
const LOG = join(HOME, "logs", "opencode-api-doctor.log")
const MIN_FINAL_CHARS = 80
const MAX_FINAL_CHARS = 40_000

const API_TEXT =
  /(?:^|\n)\s*curl\b|Request\s+URL\s*:|Status\s+Code\s*:|--data-raw|--data-binary|接口[^\n]{0,20}(?:报错|失败|异常|超时)|(?:GET|POST|PUT|PATCH|DELETE)\s+\/\S+[^\n]{0,40}(?:4\d\d|5\d\d|报错|失败|异常|超时)/i

// 明确的接口错误信号：出现这些词时，即使同时提到 UI，也优先走 api-doctor。
const API_ERROR_TEXT =
  /(报错|错误|异常|失败|超时|状态码|\b(?:4\d\d|5\d\d)\b|request\s+url|status\s+code|curl|--data-raw|接口[^\n]{0,20}(?:报错|失败|异常|超时))/i

// UI 设计 / UI 走查 / UI bug 的信号：没有接口错误信号时，不进入 api-doctor。
const UI_TEXT =
  /(UI\s*图|UI\s*稿|UI\s*设计|界面设计|页面设计|设计稿|设计图|界面图|页面截图|UI\s*截图|原型图|高保真|视觉还原|figma|mockup|design\s*spec|还原\s*(?:页面|UI|界面)|实现\s*(?:一下|一个)?\s*(?:页面|UI|界面)|画\s*(?:一下|一个)?\s*(?:页面|UI|界面)|做\s*(?:一下|一个)?\s*(?:页面|UI|界面)|新建\s*(?:一个)?页面|改造\s*(?:页面|UI)|修改\s*(?:页面|UI)|改\s*(?:一下)?\s*(?:页面|UI)|优化\s*(?:页面|UI|样式|布局)|调整\s*(?:页面|UI|样式|布局)|页面\s*(?:UI|样式|布局)|菜单|按钮|弹窗|抽屉|下拉|表单|布局|样式|间距|对齐|颜色|图标|字体|交互|点击|展开|收起|无法点击|没反应|不生效|遮挡|错位|换行|滚动|hover|focus|disabled|白屏|卡死)/i

type PromptFile = { uri?: string; name?: string; description?: string }
type PendingSession = {
  directory: string
  runId?: string
  precheckHash?: string
  savedHashes: Set<string>
}

async function log(message: string): Promise<void> {
  try {
    await appendFile(LOG, `${new Date().toISOString()} ${message}\n`, "utf8")
  } catch {
    // plugin logging must never break a prompt
  }
}

function isApiLike(text: string): boolean {
  return API_TEXT.test(text)
}

function imageFile(files: PromptFile[]): PromptFile | undefined {
  return files.find((file) => {
    const name = `${file.name ?? ""} ${file.uri ?? ""}`.toLowerCase()
    return (
      name.includes("image/") ||
      /\.(png|jpe?g|webp|gif)(\?|$)/.test(name) ||
      name.startsWith("data:image/")
    )
  })
}

async function materializeImage(file: PromptFile): Promise<string | undefined> {
  const uri = file.uri ?? ""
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
    const folder = await mkdtemp(join(tmpdir(), "agentboard-ocr-"))
    const path = join(folder, `prompt.${ext}`)
    await writeFile(path, Buffer.from(data, "base64"))
    return path
  }
  return undefined
}

async function runAgentboard(args: string[], cwd: string, timeout: number, maxBuffer: number) {
  const command = existsSync(CLI) ? CLI : PYTHON
  const commandArgs = existsSync(CLI) ? args : ["-m", "agentboard", ...args]
  return execFileAsync(command, commandArgs, {
    cwd,
    env: { ...process.env, AGENTBOARD_HOME: HOME },
    windowsHide: true,
    timeout,
    maxBuffer,
  })
}

async function diagnose(input: {
  imagePath?: string
  text: string
  directory: string
}): Promise<any | undefined> {
  const args = ["api-diagnose"]
  if (input.imagePath) {
    args.push(input.imagePath)
  } else {
    args.push("--text", input.text)
  }
  args.push("--save", "--json")
  try {
    const { stdout } = await runAgentboard(
      args,
      input.directory,
      120_000,
      30 * 1024 * 1024,
    )
    return JSON.parse(stdout)
  } catch (error) {
    await log(`diagnose failed: ${String(error)}`)
    return undefined
  }
}

function textPartsOf(message: any): string[] {
  const parts = Array.isArray(message?.content)
    ? message.content
    : Array.isArray(message?.parts)
      ? message.parts
      : []
  const content = parts.filter(Boolean)
  const lastTool = content.reduce(
    (index: number, part: any, current: number) => (part?.type === "tool" ? current : index),
    -1,
  )
  const tail = lastTool >= 0 ? content.slice(lastTool + 1) : content
  const collect = (items: any[]) =>
    items
      .filter((part: any) => part?.type === "text" && typeof part.text === "string")
      .map((part: any) => String(part.text).trim())
      .filter(Boolean)

  const texts = collect(tail)
  if (texts.length > 0) return texts

  // A final message may end with a tool call; fall back to all visible text.
  const allTexts = collect(content)
  if (allTexts.length > 0) return allTexts

  // Some message shapes flatten the final text instead of using content parts.
  if (typeof message?.text === "string" && message.text.trim()) return [message.text.trim()]
  return []
}

function extractFinalMarkdown(messages: any[]): string {
  for (let index = messages.length - 1; index >= 0; index -= 1) {
    const message = messages[index]
    const role = message?.role ?? message?.type
    if (role !== "assistant") continue
    const text = textPartsOf(message).join("\n\n").trim()
    if (text) return text
  }
  return ""
}

function titleOf(markdown: string): string {
  const heading = markdown.match(/^#{1,3}\s+(.+)$/m)?.[1]?.trim()
  return heading || "api-doctor 排查记录"
}

function hashOf(text: string): string {
  return createHash("sha1").update(text).digest("hex")
}

function looksLikeFinding(markdown: string): boolean {
  if (markdown.length < MIN_FINAL_CHARS) return false
  const signals = [
    "根因",
    "修复",
    "结论",
    "证据",
    "验证",
    "建议",
    "run:",
    "页面",
    "接口",
    "错误",
    "root cause",
    "fix",
    "evidence",
    "verify",
    "verification",
    "suggestion",
    "endpoint",
    "page",
    "error",
  ]
  const lower = markdown.toLowerCase()
  return signals.filter((signal) => lower.includes(signal.toLowerCase())).length >= 2
}

function eventSessionID(event: any): string {
  return String(
    event?.data?.sessionID ??
      event?.sessionID ??
      event?.properties?.sessionID ??
      event?.properties?.info?.sessionID ??
      "",
  )
}

async function saveFinalNote(input: {
  markdown: string
  directory: string
  runId?: string
}): Promise<any | undefined> {
  const markdown = input.markdown.slice(0, MAX_FINAL_CHARS).trim()
  if (!markdown) return undefined

  const folder = await mkdtemp(join(tmpdir(), "agentboard-note-"))
  const file = join(folder, "note.md")
  await writeFile(file, markdown, "utf8")

  const args = [
    "save-note",
    "--file",
    file,
    "--title",
    titleOf(markdown),
    "--author",
    "api-doctor",
    "--json",
  ]
  if (input.runId) args.push("--run-id", input.runId)

  try {
    const { stdout } = await runAgentboard(
      args,
      input.directory,
      60_000,
      10 * 1024 * 1024,
    )
    return JSON.parse(stdout)
  } catch (error) {
    await log(`save final note failed: ${String(error)}`)
    return undefined
  } finally {
    await rm(folder, { recursive: true, force: true }).catch(() => undefined)
  }
}

function render(result: any): string {
  const summary = result?.diagnosis?.summary ?? "未识别到接口"
  const endpoints = Array.isArray(result?.endpoints) ? result.endpoints : []
  const similar = Array.isArray(result?.similar) ? result.similar : []
  const errors = Array.isArray(result?.errors) ? result.errors : []
  const tips = Array.isArray(result?.diagnosis?.tips) ? result.diagnosis.tips : []

  const lines = [
    "## AgentBoard API 排障预检",
    "",
    `识别结果：${summary}`,
    "",
    "### 接口与页面",
  ]
  if (!endpoints.length) {
    lines.push("- 未匹配到接口")
  }
  for (const endpoint of endpoints.slice(0, 4)) {
    lines.push(`- ${endpoint.method} ${endpoint.path}`)
    for (const page of (endpoint.pages ?? []).slice(0, 4)) {
      lines.push(`  - ${page.routePath || "全局组件"} — ${page.pageFile}`)
    }
  }

  if (similar.length) {
    lines.push("", "### 相似失败")
    for (const item of similar.slice(0, 4)) {
      lines.push(`- ${item.title} — ${item.citation}`)
    }
  }

  if (errors.length) {
    lines.push("", "### 错误签名 / 已知修复")
    for (const item of errors.slice(0, 4)) {
      lines.push(`- [${item.kind}/${item.level}] ${item.text}`)
      if (item.rootCause) lines.push(`  - 根因：${item.rootCause}`)
      if (item.fix) lines.push(`  - 修复：${item.fix}`)
    }
  }

  if (tips.length) {
    lines.push("", "### 排查建议")
    for (const tip of tips.slice(0, 8)) lines.push(`- ${tip}`)
  }

  const savedNote = result?.savedNote
  lines.push("", "### 保存")
  if (savedNote?.documentId) {
    lines.push(
      `- 预检已自动保存到知识库：\`${savedNote.documentId}\`；本轮结束后插件还会自动保存最终结论，不要重复调用 kb_save_note。`,
    )
  } else if (result?.saveError) {
    lines.push(`- 预检自动保存失败：${result.saveError}`)
  } else {
    lines.push(
      "- 预检未自动保存（没有足够信号）；如确认是问题，可在本轮结束后由插件保存最终结论，或手动调用 kb_save_note。",
    )
  }

  lines.push(
    "",
    "### 请继续",
    "不要重复 OCR / 接口索引检索；直接基于以上预检结果阅读页面源码，确认调用链与根因，做最小修复并运行相关检查。最终结论由插件在本轮结束后自动保存，不需要调用 kb_save_note。",
  )
  return lines.join("\n")
}

export default Plugin.define({
  id: "agentboard.api-doctor",
  async setup(ctx) {
    await log("plugin loaded")

    const pending = new Map<string, PendingSession>()
    let stopped = false
    const controller = new AbortController()

    const rememberSession = (sessionID: string, result: any) => {
      const similar = Array.isArray(result?.similar) ? result.similar : []
      const runId = similar.find((item: any) => item?.runId)?.runId
      pending.set(sessionID, {
        directory: String(ctx.location.directory),
        runId: runId ? String(runId) : undefined,
        precheckHash: result?.markdown ? hashOf(String(result.markdown)) : undefined,
        savedHashes: new Set(),
      })
    }

    await ctx.session.hook("prompt", async (event: any) => {
      try {
        const text = String(event?.prompt?.text ?? "")
        const files: PromptFile[] = Array.isArray(event?.prompt?.files) ? event.prompt.files : []
        const image = imageFile(files)

        // UI 设计图 / UI bug 截图交给 agent-router 的 bw-ui 路由；
        // 只有同时存在明确的接口错误信号时，才让 api-doctor 介入。
        if (UI_TEXT.test(text) && !API_ERROR_TEXT.test(text)) {
          await log(`skip api-doctor: UI work text=${text.slice(0, 120)}`)
          return
        }

        if (!image && !isApiLike(text)) return

        const imagePath = image ? await materializeImage(image) : undefined
        if (image && !imagePath) {
          await log("image attachment had no readable uri")
          return
        }
        await log(`hook triggered image=${imagePath ?? "no"} text=${text.slice(0, 120)}`)
        const result = await diagnose({
          imagePath,
          text,
          directory: String(ctx.location.directory),
        })
        if (!result) return
        const summary = String(result?.diagnosis?.summary ?? "")
        const hasSignal =
          (result?.endpoints?.length ?? 0) > 0 ||
          (result?.errors?.length ?? 0) > 0 ||
          Boolean(result?.hints?.status) ||
          (summary && !summary.includes("未识别"))
        if (!hasSignal) {
          await log("diagnosis had no API signal; prompt unchanged")
          return
        }

        const block = render(result)
        event.prompt.text = `${text}\n\n${block}`
        // The OCR text already carries the screenshot evidence. Removing the
        // image lets text-only models handle screenshots without provider errors.
        if (image && Array.isArray(event.prompt.files)) {
          event.prompt.files = event.prompt.files.filter((item: PromptFile) => item !== image)
        }
        const sessionID = event?.sessionID
        if (sessionID) {
          rememberSession(String(sessionID), result)
          // Agent routing is owned by agent-router. This plugin only diagnoses
          // and injects the precheck; it must not switch agents itself.
          await log("precheck injected; agent switch is owned by agent-router")
        }
      } catch (error) {
        await log(`prompt hook failed: ${String(error)}`)
      }
    })

    // Manual fallback: /ab-save writes the last assistant reply of the current
    // session to the knowledge base even when the automatic save missed.
    try {
      await ctx.command.transform((editor) => {
        editor.add({
          name: "ab-save",
          description: "把当前会话最后一条助手回复保存到 AgentBoard 知识库",
          execute: async ({ sessionID }) => {
            const messages = Array.from(await ctx.session.context({ sessionID }))
            const markdown = extractFinalMarkdown(messages as any[])
            if (!markdown) throw new Error("当前会话没有可保存的助手回复")
            const item = pending.get(String(sessionID))
            const saved = await saveFinalNote({
              markdown,
              directory: item?.directory ?? String(ctx.location.directory),
              runId: item?.runId,
            })
            if (!saved) throw new Error("保存失败，详情见 opencode-api-doctor.log")
            pending.delete(String(sessionID))
            await log(`manual note saved session=${sessionID}`)
          },
        })
      })
    } catch (error) {
      await log(`register /ab-save failed: ${String(error)}`)
    }

    // When the api-doctor execution finishes, persist the final assistant
    // answer as a KB note. A similar run, when found during the precheck,
    // makes this a note attached to that run.
    void (async () => {
      try {
        const stream: any = (ctx.event as any).subscribe({ signal: controller.signal })
        for await (const event of stream) {
          if (stopped) break
          const type = String(event?.type ?? "")
          if (type === "session.execution.failed") {
            await log(`execution failed session=${eventSessionID(event)}`)
            continue
          }
          if (type !== "session.execution.succeeded") continue

          const sessionID = eventSessionID(event)
          if (!sessionID) continue
          const item = pending.get(sessionID)
          if (!item) continue

          let messages: any[] = []
          try {
            messages = Array.from(await ctx.session.context({ sessionID }))
          } catch (error) {
            await log(`read session context failed: ${String(error)}`)
            continue
          }

          const markdown = extractFinalMarkdown(messages)
          if (!looksLikeFinding(markdown)) {
            await log(`final note skipped: not a finding (${markdown.length} chars) session=${sessionID}`)
            continue
          }

          const hash = hashOf(markdown)
          if (hash === item.precheckHash || item.savedHashes.has(hash)) {
            await log(`final note skipped: duplicate session=${sessionID}`)
            continue
          }

          const saved = await saveFinalNote({
            markdown,
            directory: String(event?.location?.directory ?? item.directory),
            runId: item.runId,
          })
          if (!saved) continue

          item.savedHashes.add(hash)
          pending.delete(sessionID)
          await log(
            `final note saved ${saved.documentId ?? saved.id ?? ""} session=${sessionID} run=${item.runId ?? "-"}`,
          )
        }
      } catch (error) {
        await log(`event subscription failed: ${String(error)}`)
      }
    })()

    return () => {
      stopped = true
      controller.abort()
      pending.clear()
    }
  },
})