"use client"
import { useEffect, useState } from "react"

type FileInfo = {
  name: string
  sizeMB: string
  mtime: string
  dir: string
  downloadUrl: string
  downloadUrlDirect: string
}

export default function DownloadsPage() {
  const [files, setFiles] = useState<FileInfo[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    fetch("/api/downloads")
      .then(r=>r.json())
      .then(data=> {
        setFiles(data.files || [])
        setLoading(false)
      })
      .catch(()=> setLoading(false))
  }, [])

  return (
    <main className="min-h-screen bg-[#050A06] text-[#E8F5E9] p-6">
      <div className="max-w-[1000px] mx-auto">
        <h1 className="text-[24px] font-black tracking-widest text-[#00CCFF]">📦 BUILT APK DOWNLOADS — ALL REAL BUILDS</h1>
        <div className="text-[11px] text-[#6BAF8A] mt-2">Har successful merge/forge/power/perfect build yaha save hota hai — direct download (v2/v3 signed, installable)</div>

        <div className="mt-6 flex gap-2">
          <a href="/" className="px-4 py-2 rounded-full bg-[#0A1410] border border-[#1E3A2E] text-[11px]">← BACK TO PANEL</a>
          <button onClick={()=>window.location.reload()} className="px-4 py-2 rounded-full bg-[#0A1410] border border-[#1E3A2E] text-[11px]">REFRESH</button>
        </div>

        {loading ? <div className="mt-8 text-[#6BAF8A]">Loading...</div> : (
          <div className="mt-6 grid gap-3">
            {files.map((f,i)=>(
              <div key={i} className="flex items-center justify-between p-4 rounded-xl bg-[#0A1410] border border-[#1E3A2E] hover:border-[#00CCFF50]">
                <div className="flex-1 min-w-0">
                  <div className="font-bold text-[13px] truncate text-white">{f.name}</div>
                  <div className="text-[10px] text-[#6BAF8A] mt-1">{f.sizeMB} • {f.dir} • {new Date(f.mtime).toLocaleString()}</div>
                </div>
                <div className="flex gap-2 ml-4">
                  <a href={f.downloadUrl} download className="px-4 py-2 rounded-lg bg-[#00CCFF] text-black font-black text-[11px] hover:bg-[#00AACC]">⬇️ DOWNLOAD</a>
                  <a href={f.downloadUrlDirect} target="_blank" className="px-3 py-2 rounded-lg border border-[#1E3A2E] text-[10px] text-[#6BAF8A]">OPEN</a>
                </div>
              </div>
            ))}
            {files.length===0 && <div className="text-[#3A5A4A] text-[11px] mt-8">No APKs built yet — go to Perfect panel and build one!</div>}
          </div>
        )}

        <div className="mt-8 p-4 rounded-xl bg-[#0A0A0A] border border-[#1E3A2E] text-[11px] text-[#8AB5A0] leading-relaxed">
          <b className="text-[#00CCFF]">Download nahi ho raha?</b><br/>
          1. Yaha se direct download button dabao (ye list har build ko dikhati hai)<br/>
          2. Agar fir bhi nahi to <b>/sdcard/Download/FUD_FORGE/</b> folder check karo — waha bhi copy hota hai<br/>
          3. Telegram bot me auto send back hota hai kaam khatam hone ke baad — waha se bhi download kar sakte ho<br/>
          4. API direct: <code className="bg-[#050A06] px-2 py-1 rounded">/api/perfect/download?file=NAME.apk&download=1</code>
        </div>
      </div>
    </main>
  )
}
