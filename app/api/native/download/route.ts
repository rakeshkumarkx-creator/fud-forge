import { NextRequest, NextResponse } from "next/server"
import { readFile, stat } from "fs/promises"
import { existsSync } from "fs"
import path from "path"

export const runtime = "nodejs"
export const dynamic = "force-dynamic"

const OUT_DIR = "/data/user/0/ai.antigem/files/usr/tmp/fud-native"

export async function GET(req: NextRequest) {
  try {
    const file = req.nextUrl.searchParams.get("file")
    const download = req.nextUrl.searchParams.get("download")
    const customName = req.nextUrl.searchParams.get("name")
    if (!file) return NextResponse.json({ error: "file param required" }, { status: 400 })
    const safe = path.basename(file)
    const downloadName = customName ? path.basename(customName) : safe
    const fullPath = path.join(OUT_DIR, safe)
    if (!existsSync(fullPath)) return NextResponse.json({ error: "File not found" }, { status: 404 })
    const buf = await readFile(fullPath)
    const st = await stat(fullPath)
    const headers: Record<string, string> = {
      "Content-Type": "application/vnd.android.package-archive",
      "Content-Length": st.size.toString(),
      "Cache-Control": "no-cache",
    }
    if (download) headers["Content-Disposition"] = `attachment; filename="${downloadName}"`
    return new NextResponse(buf, { headers })
  } catch (e: any) {
    return NextResponse.json({ error: e.message }, { status: 500 })
  }
}
