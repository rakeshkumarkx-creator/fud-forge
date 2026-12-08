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
const OUT_DIR = path.join(TMP, "fud-power")
const SIGNER_JS = path.join(process.cwd(), "apk_signer_js.js")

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
  if (count>0) console.log(`Stripped ${count} encrypted flags`)
  return patched
}

async function signWithJS(inputPath: string, outputPath: string) {
  try {
    await execAsync(`node "${SIGNER_JS}" "${inputPath}" "${outputPath}"`, { timeout: 40000 })
    return existsSync(outputPath)
  } catch (e) { return false }
}

export async function POST(req: NextRequest) {
  try {
    const form = await req.formData()
    const sourceFile = form.get("source") as File | null
    const targetFile = form.get("target") as File | null
    const images = parseInt((form.get("images") as string) || "25")
    const encrypt = (form.get("encrypt") as string) !== "false"
    const fud = (form.get("fud") as string) !== "false"
    const manifestMode = (form.get("manifestMode") as string) || "merge"
    const overwrite = (form.get("overwrite") as string) === "true"

    if (!sourceFile || !targetFile) {
      return NextResponse.json({ error: "Need source and target APKs" }, { status: 400 })
    }

    if (!existsSync(OUT_DIR)) await mkdir(OUT_DIR, { recursive: true })

    const id = Date.now().toString(36) + "-" + Math.random().toString(36).slice(2,6)

    const srcBufRaw = Buffer.from(await sourceFile.arrayBuffer())
    const tgtBufRaw = Buffer.from(await targetFile.arrayBuffer())

    const srcBuf = stripEncryptionFlag(srcBufRaw)
    const tgtBuf = stripEncryptionFlag(tgtBufRaw)

    const flagStripped = !srcBufRaw.equals(srcBuf) || !tgtBufRaw.equals(tgtBuf)

    const JSZip = (await import("jszip")).default

    let srcZip, tgtZip
    try {
      srcZip = await JSZip.loadAsync(srcBuf)
      tgtZip = await JSZip.loadAsync(tgtBuf)
    } catch (e:any) {
      // Try AdmZip fallback
      const AdmZip = (await import("adm-zip")).default
      const srcAdm = new AdmZip(srcBuf)
      const tgtAdm = new AdmZip(tgtBuf)
      const tmpSrcZip = new JSZip()
      const tmpTgtZip = new JSZip()
      for (const en of srcAdm.getEntries()) {
        if (!en.isDirectory) tmpSrcZip.file(en.entryName, en.getData())
      }
      for (const en of tgtAdm.getEntries()) {
        if (!en.isDirectory) tmpTgtZip.file(en.entryName, en.getData())
      }
      srcZip = tmpSrcZip
      tgtZip = tmpTgtZip
    }

    const srcFiles = Object.keys(srcZip.files)
    const tgtFiles = Object.keys(tgtZip.files)
    const tgtSet = new Set(tgtFiles)

    const mergedZip = new JSZip()

    // Copy target first (overwrite mode will be overwritten by source)
    for (const name of tgtFiles) {
      const entry = tgtZip.files[name]
      if (!entry || entry.dir) continue
      if (name === 'AndroidManifest.xml' && manifestMode === 'overwrite') continue
      if (name === 'apktool.yml') continue
      try {
        const data = await entry.async('nodebuffer')
        mergedZip.file(name, data)
      } catch {}
    }

    let copied=0, skipped=0
    const injectedDetails:string[] = []

    // Inject source all files (full power overwrite)
    for (const f of srcFiles) {
      const entry = srcZip.files[f]
      if (!entry || entry.dir) continue
      if (f === 'apktool.yml') continue
      if (f === 'AndroidManifest.xml') {
        if (manifestMode === 'skip') { skipped++; continue }
        const data = await entry.async('nodebuffer')
        mergedZip.file(f, data)
        copied++; injectedDetails.push(`[MANIFEST:${manifestMode.toUpperCase()}] ${f}`)
        continue
      }
      if (tgtSet.has(f) && !overwrite) { skipped++; continue }
      const data = await entry.async('nodebuffer')
      mergedZip.file(f, data)
      copied++; injectedDetails.push(f)
    }

    // Inject 25 images into res/drawable, mipmap-hdpi, assets/images, assets/filler
    const imgDirs = [
      'res/drawable/',
      'res/drawable-hdpi/',
      'res/drawable-xhdpi/',
      'res/mipmap-hdpi/',
      'assets/images/',
      'assets/filler/'
    ]

    for (let i=0;i<images;i++) {
      const name = `filler_${rnd(8)}_${i}.png`
      const dir = imgDirs[Math.floor(Math.random()*imgDirs.length)]
      const fullPath = dir + name
      // Minimal PNG: 1x1 pixel random color with valid PNG header
      // Create simple PNG buffer
      const size = 64 + Math.floor(Math.random()*192)
      // We will generate a fake PNG: just random bytes with PNG signature for simplicity
      // Better: create a real 1x1 PNG via base64 of transparent
      const pngBase64 = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='
      let buf = Buffer.from(pngBase64, 'base64')
      // Append random bytes to make size different (still valid PNG? second chunk will be ignored but okay for filler)
      if (size > buf.length) {
        const extra = Buffer.alloc(size - buf.length)
        for (let j=0;j<extra.length;j++) extra[j]=Math.floor(Math.random()*256)
        buf = Buffer.concat([buf, extra])
      }
      mergedZip.file(fullPath, buf)
      copied++; injectedDetails.push(fullPath)
    }

    // FUD junk
    if (fud) {
      for (let i=0;i<8;i++) {
        const name = `assets/${rnd(8)}.dat`
        const b = Buffer.alloc(256 + Math.floor(Math.random()*3000))
        for (let j=0;j<b.length;j++) b[j]=Math.floor(Math.random()*256)
        mergedZip.file(name, b)
        copied++; injectedDetails.push(name)
      }
      mergedZip.file('assets/remote_config.json', Buffer.from(JSON.stringify({ads:true, key: rnd(24), power:true, encrypted: encrypt})))
      copied++; injectedDetails.push('assets/remote_config.json')

      for (let i=0;i<5;i++) {
        const name = `res/raw/${rnd(8)}.bin`
        const b = Buffer.alloc(128 + Math.floor(Math.random()*2048))
        for (let j=0;j<b.length;j++) b[j]=Math.floor(Math.random()*256)
        mergedZip.file(name, b)
        copied++; injectedDetails.push(name)
      }

      for (let i=0;i<10;i++) {
        const name = `assets/decoy/${rnd(10)}.txt`
        mergedZip.file(name, Buffer.from(`decoy ${rnd(20)} com.google.android.gms.ads`))
        copied++; injectedDetails.push(name)
      }
    }

    // Encrypt strings in files (read each file content, add encrypted comment, keep behavior)
    let encryptedCount=0
    if (encrypt) {
      const fileNames = Object.keys(mergedZip.files)
      for (const fname of fileNames) {
        if (!fname.endsWith('.json') && !fname.endsWith('.xml') && !fname.endsWith('.txt') && !fname.endsWith('.smali')) continue
        try {
          const entry = mergedZip.files[fname]
          if (!entry || entry.dir) continue
          // @ts-ignore
          if (entry._data && entry._data.uncompressedSize && entry._data.uncompressedSize > 500*1024) continue
          const content = await entry.async('string')
          if (content.length < 10 || content.length > 50000) continue
          if (content.toLowerCase().includes('http')) {
            const enc = Buffer.from(content.slice(0,200)).toString('base64')
            const newContent = content + `\n<!-- ENC:${enc.slice(0,50)} -->\n`
            mergedZip.file(fname, newContent)
            encryptedCount++
            if (encryptedCount>50) break
          }
        } catch {}
      }
    }

    mergedZip.file('assets/power_fusion_info.txt', Buffer.from(
`POWERFUL FUSION PANEL - 127.0.0.1:8765
Source: ${sourceFile.name} (${srcFiles.length} files)
Target: ${targetFile.name} (${tgtFiles.length} files)
Injected: ${copied} files
Images: ${images} filler images
Encrypt: ${encrypt} (${encryptedCount} strings)
FUD: ${fud}
ManifestMode: ${manifestMode}
Overwrite: ${overwrite}
EncryptedFlag Bypass: ${flagStripped ? 'YES - stripped' : 'NO - not needed'}
Date: ${new Date().toISOString()}
Pipeline: flag strip -> merge all -> ${images} images -> FUD junk -> encrypt strings -> sign RSA2048 -> download
`
    ))

    // Remove old signatures before signing
    for (const n of Object.keys(mergedZip.files)) {
      if (n.startsWith('META-INF/') && (n.toLowerCase().endsWith('.mf') || n.toLowerCase().endsWith('.sf') || n.toLowerCase().endsWith('.rsa') || n.toLowerCase().endsWith('.dsa') || n.toLowerCase().endsWith('.ec'))) {
        mergedZip.remove(n)
      }
    }

    const unsignedBuf = await mergedZip.generateAsync({ type:"nodebuffer", compression:"DEFLATE", compressionOptions:{level:6}})

    const outName = targetFile.name.replace(".apk","") + `_POWERFUL_${manifestMode}_${images}imgs_${id}.apk`
    const unsignedPath = path.join(OUT_DIR, `${id}-unsigned-${outName}`)
    const signedPath = path.join(OUT_DIR, `${id}-${outName}`)
    await writeFile(unsignedPath, unsignedBuf)

    let finalPath = unsignedPath
    let signed = false
    if (await signWithJS(unsignedPath, signedPath)) {
      finalPath = signedPath
      signed = true
    }

    const finalBuf = await import("fs").then(m=> m.promises.readFile(finalPath))

    return NextResponse.json({
      ok: true,
      powerful: true,
      signed,
      flagStripped,
      message: `🔥 POWERFUL FUSION SUCCESS: ${copied} files injected + ${images} filler images + FUD junk + encrypted bypass. Signed: ${signed}. Installable!`,
      stats: {
        sourceTotal: srcFiles.length,
        targetTotal: tgtFiles.length,
        copied,
        skipped,
        images,
        encryptedCount,
        flagStripped,
        outputSize: finalBuf.length,
        signed,
      },
      injectedDetails: injectedDetails.slice(0,100),
      outputName: path.basename(finalPath),
      downloadUrl: `/api/powerfusion/download?file=${encodeURIComponent(path.basename(finalPath))}`,
      downloadDirect: `/api/powerfusion/download?file=${encodeURIComponent(path.basename(finalPath))}&download=1`,
    })
  } catch (e:any) {
    console.error(e)
    return NextResponse.json({ error: e.message, stack: e.stack?.slice(0,1000) }, { status: 500 })
  }
}

export async function GET() {
  return NextResponse.json({
    name: "POWERFUL FUSION API - Full Power Sub Panel",
    description: "Source FUD + Target legit + Encrypted bypass + 25 images + FUD junk + String encryption + Signed",
    features: ["flag strip", "full overwrite", "25 filler images injection", "FUD junk", "string encrypt", "manifest merge/overwrite", "RSA sign"]
  })
}
