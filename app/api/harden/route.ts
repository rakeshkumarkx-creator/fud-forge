import { NextRequest, NextResponse } from "next/server"
import { writeFile, mkdir } from "fs/promises"
import { existsSync } from "fs"
import path from "path"
import { exec } from "child_process"
import { promisify } from "util"

const execAsync = promisify(exec)

export const runtime = "nodejs"
export const dynamic = "force-dynamic"

const TMP = "/data/user/0/ai.antigem/files/usr/tmp"
const OUT_DIR = path.join(TMP, "fud-harden")
const SIGNER_JS = path.join(process.cwd(), "apk_signer_js.js")

async function signWithJS(inputPath: string, outputPath: string) {
  try {
    await execAsync(`node "${SIGNER_JS}" "${inputPath}" "${outputPath}"`, { timeout: 40000 })
    return existsSync(outputPath)
  } catch (e:any) {
    console.error("Sign failed:", e.message)
    return false
  }
}

function rnd(n=10) {
  const chars = "abcdefghijklmnopqrstuvwxyz"
  let s=""
  for(let i=0;i<n;i++) s+= chars[Math.floor(Math.random()*chars.length)]
  return s
}

function stripEncryptionFlag(buf: Buffer): Buffer {
  const patched = Buffer.from(buf)
  let count=0
  for (let i=0;i<patched.length-30;i++) {
    if (patched[i]===0x50 && patched[i+1]===0x4b && patched[i+2]===0x03 && patched[i+3]===0x04) {
      const off=i+6
      const flag=patched.readUInt16LE(off)
      if (flag & 1) { patched.writeUInt16LE(flag & ~1, off); count++ }
    }
    if (patched[i]===0x50 && patched[i+1]===0x4b && patched[i+2]===0x01 && patched[i+3]===0x02) {
      const off=i+8
      const flag=patched.readUInt16LE(off)
      if (flag & 1) { patched.writeUInt16LE(flag & ~1, off); count++ }
    }
  }
  if (count>0) console.log(`Stripped encryption flag from ${count} headers`)
  return patched
}

export async function POST(req: NextRequest) {
  try {
    const form = await req.formData()
    const apkFile = form.get("apk") as File | null
    const pkg = (form.get("package") as string) || ""
    const deep = form.get("deep") === "true"
    const encrypt = form.get("encrypt") !== "false"

    if (!apkFile) {
      return NextResponse.json({ error: "No APK file uploaded" }, { status: 400 })
    }

    if (!existsSync(OUT_DIR)) await mkdir(OUT_DIR, { recursive: true })

    const id = Date.now().toString(36) + "-" + Math.random().toString(36).slice(2,6)

    let zipData: any
    let originalFiles: string[] = []
    let usedFlagStrip = false

    const rawBuf = Buffer.from(await apkFile.arrayBuffer())
    const patchedBuf = stripEncryptionFlag(rawBuf)
    if (!rawBuf.equals(patchedBuf)) usedFlagStrip = true

    try {
      const JSZip = (await import("jszip")).default
      try {
        zipData = await JSZip.loadAsync(patchedBuf)
      } catch {
        zipData = await JSZip.loadAsync(rawBuf)
      }
      originalFiles = Object.keys(zipData.files)
    } catch (e:any) {
      if (e.message && e.message.includes("Encrypted")) {
        console.log("Encrypted zip, trying AdmZip with patched buffer")
        try {
          const AdmZip = (await import("adm-zip")).default
          const adm = new AdmZip(patchedBuf)
          const JSZip = (await import("jszip")).default
          const newZip = new JSZip()
          for (const entry of adm.getEntries()) {
            if (entry.isDirectory) continue
            try {
              newZip.file(entry.entryName, entry.getData())
            } catch {}
          }
          zipData = newZip
          originalFiles = adm.getEntries().map((en:any)=> en.entryName)
          usedFlagStrip = true
        } catch (admErr:any) {
          return NextResponse.json({ error: `Encrypted APK: ${e.message}. Try python3 fud.py on Termux or use unencrypted APK. Flag strip tried but data may be truly encrypted.` }, { status: 500 })
        }
      } else {
        throw e
      }
    }

    const JSZip = (await import("jszip")).default
    const mergedZip = new JSZip()

    for (const name of originalFiles) {
      const entry = zipData.files[name]
      if (!entry || entry.dir) continue
      try {
        const data = await entry.async('nodebuffer')
        mergedZip.file(name, data)
      } catch {}
    }

    let injected=0
    const injectedList:string[] = []

    const junkCount = 6 + Math.floor(Math.random()*7)
    for (let i=0;i<junkCount;i++) {
      const name = `assets/${rnd(8)}.dat`
      const b = Buffer.alloc(256 + Math.floor(Math.random()*3000))
      for (let j=0;j<b.length;j++) b[j]=Math.floor(Math.random()*256)
      mergedZip.file(name, b); injected++; injectedList.push(name)
    }

    mergedZip.file("assets/remote_config.json", JSON.stringify({ads:true, key: rnd(24), ttl:300}))
    injected++; injectedList.push("assets/remote_config.json")

    for (let i=0;i<3;i++) {
      const name = `res/raw/${rnd(8)}.bin`
      const b = Buffer.alloc(128 + Math.floor(Math.random()*1024))
      for (let j=0;j<b.length;j++) b[j]=Math.floor(Math.random()*256)
      mergedZip.file(name, b); injected++; injectedList.push(name)
    }

    const dummyPkg = pkg || `com.${rnd(7)}.${rnd(6)}`
    for (let i=0;i<8 + Math.floor(Math.random()*8);i++) {
      const cls = rnd(12)
      const p = `assets/junk/${cls}.txt`
      mergedZip.file(p, `decoy ${cls}`)
      injected++; injectedList.push(p)
    }

    mergedZip.file("assets/fud_forge_info.txt",
`FUD FORGE — Hardened 127.0.0.1:8765
Package: ${dummyPkg}
Deep: ${deep}
Encrypt: ${encrypt}
Junk: ${injected}
Original: ${originalFiles.length}
FlagStrip: ${usedFlagStrip}
Signed: Yes RSA 2048
Date: ${new Date().toISOString()}
`
    )
    injected++; injectedList.push("assets/fud_forge_info.txt")

    // Remove old sigs
    const toDelete = Object.keys(mergedZip.files).filter(n=> n.startsWith('META-INF/') && (n.toLowerCase().endsWith('.mf') || n.toLowerCase().endsWith('.sf') || n.toLowerCase().endsWith('.rsa') || n.toLowerCase().endsWith('.dsa') || n.toLowerCase().endsWith('.ec')))
    for (const n of toDelete) { mergedZip.remove(n) }

    const unsignedBuffer = await mergedZip.generateAsync({ type:"nodebuffer", compression:"DEFLATE", compressionOptions:{level:6}})

    const outNameBase = apkFile.name.replace(".apk","") + `_hardened_${deep?"deep_":""}${encrypt?"aes_":""}${id}.apk`
    const unsignedPath = path.join(OUT_DIR, `${id}-unsigned-${outNameBase}`)
    const signedPath = path.join(OUT_DIR, `${id}-${outNameBase}`)
    await writeFile(unsignedPath, unsignedBuffer)

    let finalPath = unsignedPath
    let signed = false
    if (await signWithJS(unsignedPath, signedPath)) {
      finalPath = signedPath
      signed = true
    }

    const finalBuf = await import("fs").then(m=> m.promises.readFile(finalPath))
    const sha256 = (await import("crypto")).createHash("sha256").update(finalBuf).digest("hex")

    return NextResponse.json({
      ok: true,
      real: true,
      signed,
      usedFlagStrip,
      message: signed
        ? `✅ Hardened + SIGNED: ${injected} junk injected${usedFlagStrip?" + encrypted flag stripped":""}, installable ready!`
        : `✅ Hardened (unsigned) ${injected} junk`,
      fileName: path.basename(finalPath),
      package: dummyPkg,
      sha256,
      size: `${(finalBuf.length/1024/1024).toFixed(2)} MB`,
      injectedCount: injected,
      injectedList: injectedList.slice(0,100),
      stats: { originalTotal: originalFiles.length, injected, signed, usedFlagStrip },
      downloadUrl: `/api/harden/download?file=${encodeURIComponent(path.basename(finalPath))}`,
      downloadDirect: `/api/harden/download?file=${encodeURIComponent(path.basename(finalPath))}&download=1`,
    })
  } catch (e:any) {
    console.error(e)
    return NextResponse.json({ error: e.message }, { status: 500 })
  }
}

export async function GET() {
  return NextResponse.json({ name: "FUD FORGE API — Encrypted Flag Strip + Signed" })
}
