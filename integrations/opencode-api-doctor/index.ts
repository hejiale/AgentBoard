import { Plugin } from "@opencode/plugin"
import { execFile } from "node:child_process"
import { appendFile, mkdtemp, writeFile } from "node:fs/promises"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { promisify } from "node:util"
import { fileURLToPath } from "node:url"

const execFileAsync = promisify(execFile)
const PYTHON = "D:\\AgentBoard\\backend\\.venv\\Scripts\\python.exe"
const HOME = "D:\\AgentBoardData"
const LOG = "D:\\AgentBoardData\\logs\\opencode-api-doctor.log"

const API_TEXT =
  /(?:^|\n)\s*curl\b|Request\s+URL\s*:|Status\s*Code\s*:|--data-raw|--data-binary|接口[^\n]{0,20}(?:报错|失败|异常|超时)|(?:GET|POST|PUT|PATCH|DELETE)\s+\/\S+[^\n]{0,40}(?:4\d\d|5\d\d|报错|失败|异常|超时)/i

type PromptFile = { uri?: string; name?: string; description?: string }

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

async function diagnose(input: {
  imagePath?: string
  text: string
  directory: string
}): Promise<any | undefined> {
  const args = ["-m", "agentboard", "api-diagnose"]
  if (input.imagePath) {
    args.push(input.imagePath)
  } else {
    args.push("--text", input.text)
  }
  args.push("--save", "--json")
  try {
    const { stdout } = await execFileAsync(PYTHON, args, {
      cwd: input.directory,
      env: { ...process.env, AGENTBOARD_HOME: HOME },
      windowsHide: true,
      timeout: 120_000,
      maxBuffer: 30 * 1024 * 1024,
    })
    return JSON.parse(stdout)
  } catch (error) {
    await log(`diagnose failed: ${String(error)}`)
    return undefined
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
      `- 已自动保存到知识库：\`${savedNote.documentId}\`；不要重复调用 kb_save_note。`,
    )
  } else if (result?.saveError) {
    lines.push(`- 自动保存失败：${result.saveError}`)
  } else {
    lines.push("- 未自动保存（没有足够信号）；如确认是问题，请调用 kb_save_note 保存。")
  }

  lines.push(
    "",
    "### 请继续",
    "不要重复 OCR / 接口索引检索；直接基于以上预检结果阅读页面源码，确认调用链与根因，做最小修复并运行相关检查。",
  )
  return lines.join("\n")
}

export default Plugin.define({
  id: "agentboard.api-doctor",
  async setup(ctx) {
    await log("plugin loaded")
    await ctx.session.hook("prompt", async (event: any) => {
      try {
        const text = String(event?.prompt?.text ?? "")
        const files: PromptFile[] = Array.isArray(event?.prompt?.files) ? event.prompt.files : []
        const image = imageFile(files)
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
          try {
            await ctx.session.switchAgent({ sessionID, agent: "api-doctor" })
            await log("switched agent to api-doctor")
          } catch (error) {
            await log(`switchAgent failed: ${String(error)}`)
          }
        }
      } catch (error) {
        await log(`prompt hook failed: ${String(error)}`)
      }
    })
  },
})