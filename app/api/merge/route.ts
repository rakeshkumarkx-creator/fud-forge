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
const OUT_DIR = path.join(TMP, "fud-merge")
const SIGNER_JS = path.join(process.cwd(), "apk_signer_js.js")
const MERGER_PY = path.join(process.cwd(), "apk_merger.py")

async function signWithJS(inputPath: string, outputPath: string) {
  try {
    const { stdout } = await execAsync(`node "${SIGNER_JS}" "${inputPath}" "${outputPath}"`, { timeout: 40000 })
    return existsSync(outputPath)
  } catch (e:any) {
    console.error("JS sign failed:", e.message)
    return false
  }
}

// Strip encryption flag from ZIP — anti-analysis trick where APK sets bit 0 but data is not actually encrypted
function stripEncryptionFlag(buf: Buffer): Buffer {
  // Make a copy
  const patched = Buffer.from(buf)
  let count = 0

  // Local file header: PK\x03\x04, flag at offset 6 (2 bytes LE)
  // Central dir header: PK\x01\x02, flag at offset 8 (2 bytes LE)
  // We'll scan for signatures

  for (let i=0; i < patched.length - 30; i++) {
    // Local file header signature 0x04034b50 little endian bytes: 0x50 0x4b 0x03 0x04
    if (patched[i]===0x50 && patched[i+1]===0x4b && patched[i+2]===0x03 && patched[i+3]===0x04) {
      const flagOffset = i + 6
      if (flagOffset + 1 < patched.length) {
        const flag = patched.readUInt16LE(flagOffset)
        if (flag & 0x0001) {
          patched.writeUInt16LE(flag & ~0x0001, flagOffset)
          count++
        }
      }
    }
    // Central dir header signature 0x02014b50 -> 50 4b 01 02, flag at offset 8
    if (patched[i]===0x50 && patched[i+1]===0x4b && patched[i+2]===0x01 && patched[i+3]===0x02) {
      const flagOffset = i + 8
      if (flagOffset + 1 < patched.length) {
        const flag = patched.readUInt16LE(flagOffset)
        if (flag & 0x0001) {
          patched.writeUInt16LE(flag & ~0x0001, flagOffset)
          count++
        }
      }
    }
  }

  console.log(`[*] Stripped encryption flag from ${count} headers`)
  return patched
}

async function mergeWithAdmZip(sourceBuf: Buffer, targetBuf: Buffer, includes: string, skipExisting: boolean, manifestMode: string) {
  // @ts-ignore
  const AdmZip = (await import("adm-zip")).default || require("adm-zip")
  const targetZip = new AdmZip(targetBuf)
  const sourceZip = new AdmZip(sourceBuf)

  const targetEntries = new Set(targetZip.getEntries().map((e:any)=> e.entryName))
  const sourceEntries = sourceZip.getEntries()

  let copied=0, skipped=0
  const details:string[] = []
  const outZip = new AdmZip()

  for (const entry of targetZip.getEntries()) {
    if (entry.entryName.endsWith('/')) continue
    if (entry.entryName === 'AndroidManifest.xml' && manifestMode === 'overwrite') continue
    if (entry.entryName === 'apktool.yml') continue
    try {
      outZip.addFile(entry.entryName, entry.getData())
    } catch (e) {
      console.log(`AdmZip skip target entry ${entry.entryName}: ${e}`)
    }
  }

  const incl = includes.split(',').map((s:string)=>s.trim())

  for (const entry of sourceEntries) {
    const name = entry.entryName
    if (!name || entry.isDirectory) continue
    if (name === 'apktool.yml') { skipped++; continue }
    if (name === 'AndroidManifest.xml') {
      if (manifestMode === 'skip') { skipped++; continue }
      try {
        outZip.addFile(name, entry.getData())
        copied++; details.push(`[MANIFEST:${manifestMode.toUpperCase()}] ${name}`)
      } catch (e) { skipped++; }
      continue
    }
    if (!incl.includes('all')) {
      let ok=false
      if (incl.includes('assets') && name.startsWith('assets/')) ok=true
      if (incl.includes('res') && name.startsWith('res/')) ok=true
      if (incl.includes('lib') && name.startsWith('lib/')) ok=true
      if (incl.includes('smali') && (name.includes('smali') || name.endsWith('.dex'))) ok=true
      if (incl.includes('unknown') && name.startsWith('unknown/')) ok=true
      if (!ok) continue
    }
    if (targetEntries.has(name) && skipExisting) { skipped++; continue }
    try {
      outZip.addFile(name, entry.getData())
      copied++; details.push(name)
    } catch (e) {
      console.log(`AdmZip skip source entry ${name}: ${e}`)
      skipped++
    }
  }

  return { zip: outZip, copied, skipped, details, sourceTotal: sourceEntries.length, targetTotal: targetEntries.size }
}

async function mergeWithPythonRaw(sourcePath: string, targetPath: string, outputPath: string, includes: string, skipExisting: boolean, manifestMode: string) {
  const noSkipFlag = skipExisting ? "" : "--no-skip"
  const cmd = `python3 "${MERGER_PY}" "${sourcePath}" "${targetPath}" -o "${outputPath}" --include ${includes} --manifest-mode ${manifestMode} --raw ${noSkipFlag} 2>&1`
  console.log(`[*] Trying Python raw fallback: ${cmd}`)
  try {
    const { stdout, stderr } = await execAsync(cmd, { timeout: 60000 })
    console.log(stdout, stderr)
    return existsSync(outputPath)
  } catch (e:any) {
    console.error("Python raw merge failed:", e.message, e.stdout, e.stderr)
    return false
  }
}

export async function POST(req: NextRequest) {
  try {
    const form = await req.formData()
    const sourceFile = form.get("source") as File | null
    const targetFile = form.get("target") as File | null
    const includes = (form.get("includes") as string) || "all"
    const skipExisting = (form.get("skipExisting") as string) !== "false"
    const manifestMode = (form.get("manifestMode") as string) || "merge"

    if (!sourceFile || !targetFile) {
      return NextResponse.json({ error: "Need both source and target APKs" }, { status: 400 })
    }

    if (!existsSync(OUT_DIR)) await mkdir(OUT_DIR, { recursive: true })

    const id = Date.now().toString(36) + "-" + Math.random().toString(36).slice(2,8)

    const srcArrayBuf = await sourceFile.arrayBuffer()
    const tgtArrayBuf = await targetFile.arrayBuffer()

    let srcBufPatched = stripEncryptionFlag(Buffer.from(srcArrayBuf))
    let tgtBufPatched = stripEncryptionFlag(Buffer.from(tgtArrayBuf))

    let mergedBuffer: Buffer | null = null
    let stats: any = {}
    let method = "jszip"
    let usedAdmZip = false
    let usedPythonFallback = false
    let usedFlagStrip = false

    // Check if original had encryption flag
    const hadEncryptedFlag = !Buffer.from(srcArrayBuf).equals(srcBufPatched) || !Buffer.from(tgtArrayBuf).equals(tgtBufPatched)
    if (hadEncryptedFlag) usedFlagStrip = true

    try {
      const JSZip = (await import("jszip")).default
      // Try patched buffers first
      let srcZip, tgtZip
      try {
        srcZip = await JSZip.loadAsync(srcBufPatched)
        tgtZip = await JSZip.loadAsync(tgtBufPatched)
      } catch (firstErr:any) {
        // Try original buffers if patched fails
        console.log("Patched buffers failed, trying original")
        srcZip = await JSZip.loadAsync(srcArrayBuf)
        tgtZip = await JSZip.loadAsync(tgtArrayBuf)
      }

      const srcFiles = Object.keys(srcZip.files)
      const tgtSet = new Set(Object.keys(tgtZip.files))

      let copied=0, skipped=0
      const details:string[] = []
      const mergedZip = new JSZip()

      for (const name of Object.keys(tgtZip.files)) {
        const entry = tgtZip.files[name]
        if (entry.dir) continue
        if (name === 'AndroidManifest.xml' && manifestMode === 'overwrite') continue
        try {
          const data = await entry.async('nodebuffer')
          mergedZip.file(name, data)
        } catch (e) { console.log(`skip tgt ${name}`) }
      }

      const incl = includes.split(',').map(s=>s.trim())
      for (const f of srcFiles) {
        const entry = srcZip.files[f]
        if (!entry || entry.dir) continue
        if (f === 'apktool.yml') { skipped++; continue }
        if (f === 'AndroidManifest.xml') {
          if (manifestMode === 'skip') { skipped++; continue }
          const data = await entry.async('nodebuffer')
          mergedZip.file(f, data)
          copied++; details.push(`[MANIFEST:${manifestMode.toUpperCase()}] ${f}`)
          continue
        }
        if (!incl.includes('all')) {
          let ok=false
          if (incl.includes('assets') && f.startsWith('assets/')) ok=true
          if (incl.includes('res') && f.startsWith('res/')) ok=true
          if (incl.includes('lib') && f.startsWith('lib/')) ok=true
          if (incl.includes('smali') && (f.startsWith('smali') || f.includes('smali/'))) ok=true
          if (incl.includes('unknown') && f.startsWith('unknown/')) ok=true
          if (!ok) continue
        }
        if (tgtSet.has(f) && skipExisting) { skipped++; continue }
        const data = await entry.async('nodebuffer')
        mergedZip.file(f, data)
        copied++; details.push(f)
      }

      mergedBuffer = await mergedZip.generateAsync({ type:"nodebuffer", compression:"DEFLATE", compressionOptions:{level:6}})
      stats = { sourceTotal: srcFiles.length, targetTotal: tgtSet.size, copied, skipped, details: details.slice(0,300) }

    } catch (e:any) {
      console.error("JSZip failed:", e.message, " — trying AdmZip with flag-stripped buffers")
      try {
        const admResult = await mergeWithAdmZip(srcBufPatched, tgtBufPatched, includes, skipExisting, manifestMode)
        mergedBuffer = admResult.zip.toBuffer()
        stats = { sourceTotal: admResult.sourceTotal, targetTotal: admResult.targetTotal, copied: admResult.copied, skipped: admResult.skipped, details: admResult.details.slice(0,300) }
        usedAdmZip = true
        method = "adm-zip-flag-stripped"
      } catch (admErr:any) {
        console.error("AdmZip also failed:", admErr.message, " — trying Python raw fallback")
        // Python fallback
        const tmpSrc = path.join(OUT_DIR, `${id}-src.apk`)
        const tmpTgt = path.join(OUT_DIR, `${id}-tgt.apk`)
        const tmpOut = path.join(OUT_DIR, `${id}-py-raw.apk`)
        await writeFile(tmpSrc, srcBufPatched)
        await writeFile(tmpTgt, tgtBufPatched)

        const pyOk = await mergeWithPythonRaw(tmpSrc, tmpTgt, tmpOut, includes, skipExisting, manifestMode)
        if (pyOk && existsSync(tmpOut)) {
          const { readFile } = await import("fs/promises")
          mergedBuffer = await readFile(tmpOut) as Buffer
          stats = { sourceTotal: 0, targetTotal: 0, copied: 0, skipped: 0, details: [`Python raw merge used: ${tmpOut}`] }
          usedPythonFallback = true
          method = "python-raw"
        } else {
          return NextResponse.json({
            error: `Merge failed: JSZip error "${e.message}" and AdmZip fallback "${admErr.message}" and Python fallback failed. APK is protected with real encryption/password, not just flag trick.`,
            fixes: `Try: 1) Unzip with password if you know it 2) Use apktool d --force to decode first 3) Use original unencrypted APK 4) Python: python3 apk_merger.py source.apk target.apk --raw --manifest-mode ${manifestMode} --no-skip`,
            hadEncryptedFlag: usedFlagStrip
          }, { status: 500 })
        }
      }
    }

    if (!mergedBuffer) {
      return NextResponse.json({ error: "Failed to create merged buffer" }, { status: 500 })
    }

    const outNameBase = targetFile.name.replace(".apk","") + `_merged_${manifestMode}_${skipExisting?"skip":"overwrite"}.apk`
    const unsignedPath = path.join(OUT_DIR, `${id}-unsigned-${outNameBase}`)
    const signedPath = path.join(OUT_DIR, `${id}-${outNameBase}`)
    await writeFile(unsignedPath, mergedBuffer)

    let finalPath = unsignedPath
    let signed = false
    const signOk = await signWithJS(unsignedPath, signedPath)
    if (signOk && existsSync(signedPath)) {
      finalPath = signedPath
      signed = true
    }

    const finalBuffer = await import("fs").then(m=> m.promises.readFile(finalPath))

    return NextResponse.json({
      ok: true,
      merged: true,
      signed,
      method,
      usedAdmZip,
      usedPythonFallback,
      usedFlagStrip,
      message: signed
        ? `✅ Merge SUCCESS + SIGNED: ${stats.copied || 0} files injected (manifest ${manifestMode}), ${stats.skipped || 0} skipped. Installable APK ready! ${usedFlagStrip?"[Encrypted flag stripped — anti-analysis trick bypassed]":""}`
        : `✅ Merge SUCCESS (unsigned): ${stats.copied || 0} files. Signing failed.`,
      stats: {
        ...stats,
        manifest: manifestMode,
        outputSize: finalBuffer.length,
        outputName: path.basename(finalPath),
        signed,
        method,
        hadEncryptedFlag: usedFlagStrip
      },
      outputName: path.basename(finalPath),
      downloadUrl: `/api/merge/download?file=${encodeURIComponent(path.basename(finalPath))}`,
      downloadDirect: `/api/merge/download?file=${encodeURIComponent(path.basename(finalPath))}&download=1`,
    })
  } catch (e:any) {
    console.error(e)
    return NextResponse.json({ error: e.message, stack: e.stack?.slice(0,1000) }, { status: 500 })
  }
}

export async function GET() {
  return NextResponse.json({
    name: "APK Merger API — Encrypted Zip Fix + Signing",
    fixes: {
      encryptedFlag: "Strips general purpose bit 0 encryption flag (anti-analysis trick) from PK 0x04034b50 and 0x02014b50 headers before parsing",
      admZipFallback: "If JSZip fails, tries AdmZip with patched buffers",
      pythonFallback: "If both JS zip libs fail, tries python3 apk_merger.py --raw"
    }
  })
}
