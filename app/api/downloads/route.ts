import { NextResponse } from "next/server"
import { readdir, stat } from "fs/promises"
import { existsSync } from "fs"
import path from "path"

export const runtime = "nodejs"
export const dynamic = "force-dynamic"

const DIRS = [
  "/data/user/0/ai.antigem/files/usr/tmp/fud-perfect",
  "/data/user/0/ai.antigem/files/usr/tmp/fud-merge",
  "/data/user/0/ai.antigem/files/usr/tmp/fud-harden",
  "/data/user/0/ai.antigem/files/usr/tmp/fud-power",
]

export async function GET() {
  try {
    const allFiles: any[] = []
    for (const dir of DIRS) {
      if (!existsSync(dir)) continue
      const files = await readdir(dir)
      for (const f of files) {
        if (!f.endsWith(".apk")) continue
        const full = path.join(dir, f)
        try {
          const st = await stat(full)
          if (st.size < 1000) continue
          const apiType = dir.includes("perfect") ? "perfect" : dir.includes("merge") ? "merge" : dir.includes("harden") ? "harden" : "other"
          allFiles.push({
            name: f,
            size: st.size,
            sizeMB: (st.size/1024/1024).toFixed(2) + " MB",
            mtime: st.mtime,
            dir: path.basename(dir),
            downloadUrl: `/api/${apiType}/download?file=${encodeURIComponent(f)}&download=1`,
            downloadUrlDirect: `/api/${apiType}/download?file=${encodeURIComponent(f)}`,
            path: full
          })
        } catch {}
      }
    }
    // Sort by mtime desc
    allFiles.sort((a,b)=> b.mtime.getTime() - a.mtime.getTime())
    return NextResponse.json({ count: allFiles.length, files: allFiles.slice(0, 50) })
  } catch (e:any) {
    return NextResponse.json({ error: e.message }, { status: 500 })
  }
}
