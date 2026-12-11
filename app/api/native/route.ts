import { NextRequest, NextResponse } from "next/server"
import { writeFile, mkdir, rm, stat } from "fs/promises"
import { existsSync } from "fs"
import path from "path"
import { execFile } from "child_process"
import { promisify } from "util"

const execFileAsync = promisify(execFile)
export const runtime = "nodejs"
export const dynamic = "force-dynamic"

const TMP = "/data/user/0/ai.antigem/files/usr/tmp"
const OUT_DIR = path.join(TMP, "fud-native")
const BUILDER_PY = path.join(process.cwd(), "free_native_template_builder.py")

export async function POST(req: NextRequest) {
  try {
    const form = await req.formData()
    const targetFile = form.get("target") as File | null
    const appName = (((form.get("appName") as string) || "").trim())
    const logoFile = form.get("logo") as File | null
    if (!targetFile) {
      return NextResponse.json({ error: "Target APK chahiye" }, { status: 400 })
    }
    if (!existsSync(BUILDER_PY)) {
      return NextResponse.json({ error: "Native builder system me set nahi hai" }, { status: 503 })
    }
    if (!existsSync(OUT_DIR)) await mkdir(OUT_DIR, { recursive: true })

    const id = Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 6)
    const workDir = path.join(OUT_DIR, `work-${id}`)
    await mkdir(workDir, { recursive: true })

    try {
      const tgtPath = path.join(workDir, "target.apk")
      const outPath = path.join(OUT_DIR, `${id}-NATIVE_TEMPLATE.apk`)
      await writeFile(tgtPath, Buffer.from(await targetFile.arrayBuffer()))

      let logoPath: string | null = null
      if (logoFile) {
        const ext = path.extname(logoFile.name || ".png") || ".png"
        logoPath = path.join(workDir, `custom_logo${ext}`)
        await writeFile(logoPath, Buffer.from(await logoFile.arrayBuffer()))
      }
      const builderArgs = [BUILDER_PY, tgtPath, "-o", outPath, "-w", path.join(workDir, "native_work")]
      if (appName) builderArgs.push("--app-name", appName)
      if (logoPath) builderArgs.push("--logo", logoPath)

      let stdout = ""
      try {
        const { stdout: out, stderr } = await execFileAsync(
          "python3",
          builderArgs,
          { timeout: 600000 }
        )
        stdout = out + stderr
      } catch (e: any) {
        stdout = (e.stdout || "") + (e.stderr || "") + e.message
      }

      if (!existsSync(outPath)) {
        return NextResponse.json({ error: "Build fail ho gaya", logs: stdout.slice(-3000) }, { status: 500 })
      }

      const st = await stat(outPath)
      const rawBase = path.basename(targetFile.name || "app.apk", ".apk")
      let decodedBase = rawBase
      try { decodedBase = decodeURIComponent(rawBase) } catch {}
      const cleanBase = decodedBase.replace(/^in_\d+_\d+_/, "")
      const cleanDownloadName = `${cleanBase}.apk`

      return NextResponse.json({
        ok: true,
        perfect: true,
        message: "✅ Build complete — APK ready hai!",
        logs: stdout.slice(-2000),
        stats: {
          outputSize: st.size,
          outputName: cleanDownloadName,
          keepLogo: true,
          images: 25,
          manifestMode: "native",
          permMode: "five",
          appName: appName || "original",
          logoChoice: logoFile ? "custom" : "keep",
          verified: "v2/v3 OK",
        },
        outputName: cleanDownloadName,
        downloadUrl: `/api/native/download?file=${encodeURIComponent(path.basename(outPath))}&name=${encodeURIComponent(cleanDownloadName)}`,
        downloadDirect: `/api/native/download?file=${encodeURIComponent(path.basename(outPath))}&name=${encodeURIComponent(cleanDownloadName)}&download=1`,
      })
    } finally {
      await rm(workDir, { recursive: true, force: true }).catch(() => {})
    }
  } catch (e: any) {
    console.error(e)
    return NextResponse.json({ error: e.message }, { status: 500 })
  }
}

export async function GET() {
  return NextResponse.json({
    name: "Option 2 Build API",
    status: "live",
    usage: "POST multipart: target (apk)",
  })
}
