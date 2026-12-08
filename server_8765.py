#!/usr/bin/env python3
# =============================================================================
# server_8765.py — 127.0.0.1:8765 Localhost Server
# FUD FORGE + APK MERGER with AndroidManifest targeting
# No external deps needed (except apktool for real builds, optional)
# Run: python3 server_8765.py
# Open: http://127.0.0.1:8765
# =============================================================================
import os, sys, json, shutil, time, random, string, hashlib, mimetypes, urllib.parse
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
import cgi
import traceback

# Try import merger core
BASE_DIR = Path(__file__).parent
try:
    sys.path.insert(0, str(BASE_DIR))
    import apk_merger
    HAS_MERGER_LIB = True
except:
    HAS_MERGER_LIB = False

PORT = 8765
HOST = "127.0.0.1"
OUTPUT_DIR = BASE_DIR / "output_8765"
OUTPUT_DIR.mkdir(exist_ok=True)

def rnd(n=8):
    import string as _s
    return "".join(random.choice(_s.ascii_lowercase) for _ in range(n))

HTML_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>FUD 8765 — 127.0.0.1:8765</title>
<style>
:root{--bg:#050A06;--panel:#0E1E17;--border:#1E3A2E;--neon:#00FF88;--yellow:#FFBD2E}
*{box-sizing:border-box scrollbar-width:thin;scrollbar-color:var(--border) transparent}
::-webkit-scrollbar{width:6px}
::-webkit-scrollbar-thumb{background:var(--border);border-radius:3px}
body{margin:0;background:radial-gradient(1000px 700px at 20% -10%, rgba(0,255,136,.12), transparent),radial-gradient(800px 600px at 90% 30%, rgba(255,189,46,.08), transparent), var(--bg);color:#E8F5E9;font-family:ui-monospace,Menlo,monospace;min-height:100vh}
a{color:var(--neon)}
.glass{background:linear-gradient(180deg,rgba(14,30,23,.9),rgba(10,20,16,.9));backdrop-filter:blur(12px);border:1px solid var(--border);border-radius:14px}
.header{position:sticky;top:0;z-index:30;border-bottom:1px solid var(--border);background:rgba(5,10,6,.9);backdrop-filter:blur(12px);padding:14px 20px;display:flex;justify-content:space-between;align-items:center}
.badge{display:inline-flex;align-items:center;gap:6px;font-size:10px;padding:4px 10px;border-radius:999px;background:#0A1410;border:1px solid var(--border);color:#6BAF8A}
.dot{width:7px;height:7px;border-radius:50%;background:var(--neon);box-shadow:0 0 8px var(--neon);animation:pulse 2s infinite}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.5}}
.container{max-width:1180px;margin:0 auto;padding:20px;display:grid;grid-template-columns:1.7fr .9fr;gap:18px}
@media(max-width:900px){.container{grid-template-columns:1fr}}
.drop{border:1px dashed var(--border);border-radius:12px;background:#040806;padding:18px;cursor:pointer;transition:.2s;min-height:150px;display:grid;place-items:center;text-align:center}
.drop:hover{border-color:var(--neon);background:#0A1410}
.drop.draft{border-color:var(--neon);background:rgba(0,255,136,.06)}
.btn{height:42px;border-radius:10px;border:1px solid var(--border);background:#0A1410;color:#8AB5A0;font-size:11px;letter-spacing:.15em;font-weight:800;cursor:pointer;transition:.2s;padding:0 16px}
.btn-primary{background:var(--neon);color:#000;border-color:var(--neon);font-weight:900}
.btn-primary:disabled{opacity:.4;cursor:not-allowed}
.btn-yellow{background:var(--yellow);color:#000;border-color:var(--yellow)}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:12px}
@media(max-width:600px){.grid2{grid-template-columns:1fr}}
.log{height:320px;overflow:auto;background:#040806;border-radius:10px;border:1px solid #112A1E;padding:12px;font-size:11px;line-height:20px}
.pill{font-size:10px;padding:4px 8px;border-radius:999px;border:1px solid var(--border);background:#0A1410;color:#6BAF8A;cursor:pointer}
.pill.active{background:rgba(0,255,136,.15);border-color:var(--neon);color:var(--neon)}
.tabs{display:flex;background:#0A1410;border:1px solid var(--border);border-radius:999px;padding:3px;gap:3px;width:fit-content}
.tab{padding:7px 16px;border-radius:999px;font-size:11px;letter-spacing:.12em;font-weight:800;cursor:pointer;color:#6BAF8A}
.tab.active{background:var(--neon);color:#000}
.kv{display:flex;justify-content:space-between;font-size:11px;padding:8px 10px;background:#050A06;border:1px solid #112A1E;border-radius:8px}
</style>
</head>
<body>
<div class="header">
  <div style="display:flex;align-items:center;gap:12px">
    <div style="width:34px;height:34px;background:var(--neon);color:#000;display:grid;place-items:center;font-weight:900;border-radius:8px">F</div>
    <div>
      <div style="font-weight:900;letter-spacing:.25em;font-size:14px">FUD 8765</div>
      <div style="font-size:9px;letter-spacing:.2em;color:#6BAF8A;margin-top:2px">127.0.0.1:8765 • FORGE + MERGE + MANIFEST</div>
    </div>
    <span class="badge"><span class="dot"></span> LIVE 8765</span>
  </div>
  <div style="display:flex;gap:8px;align-items:center">
    <span style="font-size:10px;color:#3A5A4A">python standalone</span>
    <a href="/api/status" target="_blank" style="font-size:11px">/api/status</a>
  </div>
</div>

<div style="max-width:1180px;margin:0 auto;padding:16px 20px 0;display:flex;gap:10px;align-items:center;flex-wrap:wrap">
  <div class="tabs">
    <div class="tab active" id="tab-merge" onclick="setTab('merge')">MERGE (with Manifest)</div>
    <div class="tab" id="tab-forge" onclick="setTab('forge')">FORGE (fud.py)</div>
  </div>
  <span style="font-size:10px;color:#5A7A6A">• source ka data target me • jo exist hai skip • Manifest: skip/overwrite/merge</span>
</div>

<div class="container">
  <div style="display:flex;flex-direction:column;gap:16px">
    <!-- MERGE UI -->
    <div id="panel-merge">
      <div class="grid2">
        <div class="glass" style="padding:4px">
          <div class="drop" id="drop-src"><div><div style="font-size:22px">📤</div><div style="font-size:11px;letter-spacing:.2em;margin-top:8px;color:#6BAF8A">SOURCE APK — JISKA DATA LENA HAI</div><div style="font-size:10px;color:#3A5A4A;margin-top:6px" id="src-info">click / drag .apk</div></div></div>
        </div>
        <div class="glass" style="padding:4px">
          <div class="drop" id="drop-tgt"><div><div style="font-size:22px">📥</div><div style="font-size:11px;letter-spacing:.2em;margin-top:8px;color:var(--yellow)">TARGET APK — JISME DALNA HAI</div><div style="font-size:10px;color:#3A5A4A;margin-top:6px" id="tgt-info">click / drag .apk</div></div></div>
        </div>
      </div>
      <input type="file" id="file-src" accept=".apk" style="display:none">
      <input type="file" id="file-tgt" accept=".apk" style="display:none">

      <div class="glass" style="padding:14px;margin-top:14px">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px">
          <div style="font-size:11px;letter-spacing:.15em;color:#6BAF8A">MERGE CONFIG — ANDROIDMANIFEST • SKIP-EXISTING LOGIC</div>
          <label style="font-size:11px;display:flex;align-items:center;gap:6px"><input type="checkbox" id="skipChk" checked style="accent-color:var(--neon)"> SKIP EXISTING</label>
        </div>
        <div style="margin-top:12px;display:flex;flex-wrap:wrap;gap:8px">
          <span class="pill active" data-inc="all" onclick="toggleInc(this)">ALL FILES</span>
          <span class="pill" data-inc="assets" onclick="toggleInc(this)">assets/</span>
          <span class="pill" data-inc="res" onclick="toggleInc(this)">res/</span>
          <span class="pill" data-inc="lib" onclick="toggleInc(this)">lib/.so</span>
          <span class="pill" data-inc="smali" onclick="toggleInc(this)">smali/</span>
        </div>
        <div style="margin-top:12px">
          <div style="font-size:10px;letter-spacing:.15em;color:#6BAF8A;margin-bottom:8px">ANDROIDMANIFEST.XML MODE</div>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            <button class="pill" id="m-skip" onclick="setManifestMode('skip')"><b>SKIP</b> — Manifest ko touch nahi</button>
            <button class="pill active" id="m-merge" onclick="setManifestMode('merge')"><b>MERGE ✦</b> — perms + activities add, package target ka</button>
            <button class="pill" id="m-overwrite" onclick="setManifestMode('overwrite')"><b>OVERWRITE</b> — Source Manifest pura copy</button>
          </div>
          <div style="margin-top:10px;display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px">
            <div style="font-size:10px;padding:10px;border-radius:8px;background:#050A06;border:1px solid #112A1E;color:#5A7A6A"><b style="color:#8AB5A0">SKIP</b><br>Manifest purana hi rahega, safe</div>
            <div style="font-size:10px;padding:10px;border-radius:8px;background:rgba(0,255,136,.08);border:1px solid rgba(0,255,136,.25);color:#8AB5A0"><b style="color:var(--neon)">MERGE (Recommended)</b><br>Target package keep, source ke perms+activities jo missing hai add</div>
            <div style="font-size:10px;padding:10px;border-radius:8px;background:rgba(255,95,86,.08);border:1px solid rgba(255,95,86,.25);color:#FF9A9A"><b>OVERWRITE</b><br>Source Manifest pura target pe — risky, package bhi change ho sakta</div>
          </div>
        </div>
        <div style="margin-top:12px;font-size:11px;line-height:18px;color:#8AB5A0;background:#040806;border:1px solid #112A1E;border-radius:8px;padding:10px">
          <b style="color:var(--neon)">Hindi flow:</b> Source APK decode → target decode → source ki har file check → agar target me nahi hai to copy, agar hai to <b>skip</b>. apktool.yml kabhi overwrite nahi. Manifest ka mode upar se select karo. Fir <b>apktool b --use-aapt2 → zipalign → fresh keystore → apksigner</b> se rebuild.
        </div>
      </div>

      <div class="glass" style="padding:0;overflow:hidden">
        <div style="padding:10px 14px;border-bottom:1px solid var(--border);background:#0A1410;display:flex;justify-content:space-between"><span style="font-size:11px;letter-spacing:.12em;color:#6BAF8A">merge.log — 127.0.0.1:8765</span><span style="font-size:10px;color:#3A5A4A" id="log-count">0 lines</span></div>
        <div class="log" id="log"></div>
        <div style="padding:10px;display:flex;gap:10px;background:#0A1410;border-top:1px solid var(--border)">
          <button class="btn btn-primary" id="btn-merge" style="flex:1">▶ MERGE NOW — 127.0.0.1:8765</button>
          <button class="btn" onclick="resetMerge()">RESET</button>
        </div>
      </div>
    </div>

    <!-- FORGE UI -->
    <div id="panel-forge" style="display:none">
      <div class="glass" style="padding:4px"><div class="drop" id="drop-forge"><div><div style="font-size:22px">↑</div><div style="font-size:11px;letter-spacing:.2em;margin-top:8px">FORGE APK DROP — FUD OBFUSCATOR</div><div style="font-size:10px;color:#3A5A4A;margin-top:6px" id="forge-info">click / drag .apk</div></div></div></div>
      <input type="file" id="file-forge" accept=".apk" style="display:none">
      <div class="glass" style="padding:14px;margin-top:14px;display:grid;grid-template-columns:1fr 1fr;gap:12px">
        <div><div style="font-size:10px;color:#6BAF8A;letter-spacing:.1em">NEW PACKAGE (random if empty)</div><input id="pkgInput" placeholder="com.my.brand.app" style="margin-top:6px;width:100%;background:#040806;border:1px solid var(--border);border-radius:8px;padding:10px;color:#fff;font-size:12px"></div>
        <div><div style="font-size:10px;color:#6BAF8A">OPTIONS</div><div style="margin-top:6px;display:flex;gap:8px"><label style="font-size:11px;display:flex;gap:6px;align-items:center"><input type="checkbox" id="deepChk"> DEEP</label><label style="font-size:11px;display:flex;gap:6px;align-items:center"><input type="checkbox" id="encChk" checked> AES ENCRYPT</label></div></div>
      </div>
      <div class="glass" style="padding:0;overflow:hidden;margin-top:14px"><div style="padding:10px 14px;border-bottom:1px solid var(--border);background:#0A1410;font-size:11px;color:#6BAF8A">forge.log</div><div class="log" id="log-forge"></div><div style="padding:10px;display:flex;gap:10px;background:#0A1410;border-top:1px solid var(--border)"><button class="btn btn-primary" id="btn-forge" style="flex:1">▶ FORGE NOW — fud.py</button></div></div>
    </div>
  </div>

  <div style="display:flex;flex-direction:column;gap:16px">
    <div class="glass" style="padding:14px">
      <div style="font-size:11px;letter-spacing:.15em;color:#6BAF8A">RESULT • 127.0.0.1:8765/output_8765/</div>
      <div id="result-box" style="margin-top:12px;height:300px;border:1px dashed var(--border);border-radius:10px;background:#040806;display:grid;place-items:center;text-align:center;padding:14px">
        <div><div style="font-size:20px;opacity:.3">◌</div><div style="font-size:11px;letter-spacing:.15em;color:#3A5A4A;margin-top:8px">NO MERGE YET</div><div style="font-size:10px;color:#2A4A3A;margin-top:4px;max-width:220px">Source + Target daalo, Manifest mode select karo, MERGE NOW dabao</div></div>
      </div>
      <div id="stats" style="display:none;margin-top:12px"></div>
    </div>

    <div class="glass" style="padding:14px">
      <div style="font-size:11px;letter-spacing:.15em;color:#6BAF8A">CLI — SAME SERVER 8765</div>
      <pre style="margin-top:10px;background:#040806;border:1px solid #112A1E;border-radius:8px;padding:12px;font-size:11px;line-height:18px;overflow:auto;color:#8AB5A0;white-space:pre-wrap">python3 server_8765.py
# open http://127.0.0.1:8765

# direct python:
python3 apk_merger.py source.apk target.apk -o merged.apk --manifest-mode merge
python3 apk_merger.py source.apk target.apk --manifest-mode overwrite
python3 apk_merger.py source.apk target.apk --manifest-mode skip

python3 fud.py payload.apk -o hardened.apk --deep</pre>
    </div>

    <div class="glass" style="padding:14px;background:rgba(255,189,46,.12);border-color:rgba(255,189,46,.3)">
      <div style="font-size:10px;letter-spacing:.2em;font-weight:900;color:#000">RUNNING AT 127.0.0.1:8765</div>
      <div style="font-size:11px;margin-top:6px;color:#000;font-weight:600;line-height:18px">Ye server Termux/Linux pe bina Node ke chalta hai. apktool/zipalign/apksigner ho to real rebuild, nahi ho to zip-level merge + stats.</div>
    </div>
  </div>
</div>

<script>
let srcFile=null, tgtFile=null, forgeFile=null
let incs=["all"]
let manifestMode="merge"
let skipExisting=true

function log(msg,lvl="info"){
  const t=new Date().toISOString().slice(11,19)
  const el=document.getElementById('log')
  const div=document.createElement('div')
  div.style.display='flex';div.style.gap='8px'
  div.innerHTML=`<span style="color:#2A4A3A">${t}</span><span style="color:${lvl==='ok'?'#00FF88':lvl==='warn'?'#FFBD2E':lvl==='err'?'#FF5F56':'#8AB5A0'}">[${lvl}] ${msg}</span>`
  el.appendChild(div); el.scrollTop=el.scrollHeight
  document.getElementById('log-count').innerText=el.children.length+' lines'
}
function forgeLog(msg,lvl="info"){
  const t=new Date().toISOString().slice(11,19)
  const el=document.getElementById('log-forge')
  const div=document.createElement('div')
  div.style.display='flex';div.style.gap='8px'
  div.innerHTML=`<span style="color:#2A4A3A">${t}</span><span style="color:${lvl==='ok'?'#00FF88':lvl==='warn'?'#FFBD2E':lvl==='err'?'#FF5F56':'#8AB5A0'}">[${lvl}] ${msg}</span>`
  el.appendChild(div); el.scrollTop=el.scrollHeight
}

function setTab(t){
  document.querySelectorAll('.tab').forEach(el=>el.classList.remove('active'))
  document.getElementById('tab-'+t).classList.add('active')
  document.getElementById('panel-merge').style.display=t==='merge'?'block':'none'
  document.getElementById('panel-forge').style.display=t==='forge'?'block':'none'
}
function toggleInc(el){
  const inc=el.dataset.inc
  if(inc==='all'){ incs=['all']; document.querySelectorAll('[data-inc]').forEach(e=>e.classList.remove('active')); el.classList.add('active'); return }
  let filtered=incs.filter(x=>x!=='all')
  if(filtered.includes(inc)){ filtered=filtered.filter(x=>x!==inc) } else { filtered=[...filtered,inc] }
  if(filtered.length===0) filtered=['all']
  incs=filtered
  document.querySelectorAll('[data-inc]').forEach(e=>{
    if(incs.includes(e.dataset.inc) || (e.dataset.inc==='all' && incs.includes('all'))) e.classList.add('active'); else e.classList.remove('active')
  })
  if(!incs.includes('all') && incs.length>0) document.querySelector('[data-inc="all"]').classList.remove('active')
}
function setManifestMode(m){
  manifestMode=m
  document.querySelectorAll('#m-skip,#m-merge,#m-overwrite').forEach(e=>e.classList.remove('active'))
  document.getElementById('m-'+m).classList.add('active')
  log(`Manifest mode → ${m.toUpperCase()}`, 'info')
}

function hookDrop(dropId, inputId, setter, infoId, label){
  const drop=document.getElementById(dropId)
  const inp=document.getElementById(inputId)
  drop.addEventListener('click',()=>inp.click())
  drop.addEventListener('dragover',e=>{e.preventDefault(); drop.classList.add('draft')})
  drop.addEventListener('dragleave',()=>drop.classList.remove('draft'))
  drop.addEventListener('drop',e=>{e.preventDefault(); drop.classList.remove('draft'); const f=e.dataTransfer.files[0]; if(f&&f.name.endsWith('.apk')){ setter(f); document.getElementById(infoId).innerText=`${f.name} • ${(f.size/1e6).toFixed(2)} MB`; log(`${label}: ${f.name}`,'ok')} })
  inp.addEventListener('change',e=>{const f=e.target.files[0]; if(f){ setter(f); document.getElementById(infoId).innerText=`${f.name} • ${(f.size/1e6).toFixed(2)} MB`; log(`${label}: ${f.name}`,'ok')} })
}
hookDrop('drop-src','file-src',f=>srcFile=f,'src-info','Source loaded')
hookDrop('drop-tgt','file-tgt',f=>tgtFile=f,'tgt-info','Target loaded')
hookDrop('drop-forge','file-forge',f=>forgeFile=f,'forge-info','Forge file loaded')

document.getElementById('skipChk').addEventListener('change',e=>skipExisting=e.target.checked)
document.getElementById('btn-merge').addEventListener('click',async()=>{
  if(!srcFile||!tgtFile){ log('Dono APK chahiye: source aur target','err'); return }
  const btn=document.getElementById('btn-merge'); btn.disabled=true; btn.innerText='MERGING...'
  log(`MERGE start: src=${srcFile.name} → tgt=${tgtFile.name} | inc=${incs.join(',')} | manifest=${manifestMode} | skip=${skipExisting}`,'info')
  try{
    const fd=new FormData()
    fd.append('source',srcFile); fd.append('target',tgtFile)
    fd.append('includes',incs.join(',')); fd.append('skipExisting',String(skipExisting)); fd.append('manifestMode',manifestMode)
    const r=await fetch('/api/merge',{method:'POST',body:fd})
    const data=await r.json()
    if(!r.ok) throw new Error(data.error||'failed')
    log(data.message,'ok')
    if(data.stats){
      log(`Source: ${data.stats.sourceTotal} files | Target: ${data.stats.targetTotal} | Copied: ${data.stats.copied} | Skipped: ${data.stats.skipped} | Manifest: ${data.stats.manifest}`,'ok')
      data.stats.details?.slice(0,20).forEach(f=>log(` + ${f}`,'info'))
      const box=document.getElementById('result-box')
      box.innerHTML=`<div style="text-align:left;width:100%"><div style="font-size:10px;letter-spacing:.15em;color:var(--neon)">MERGED APK READY — ${manifestMode.toUpperCase()}</div><div style="margin-top:8px;font-size:13px;font-weight:800">${data.outputName}</div><div style="margin-top:10px;display:grid;grid-template-columns:1fr 1fr;gap:8px"><div class="kv"><span>COPIED</span><b style="color:var(--neon)">${data.stats.copied}</b></div><div class="kv"><span>SKIPPED</span><b style="color:var(--yellow)">${data.stats.skipped}</b></div></div><div style="margin-top:10px;font-size:10px;color:#6BAF8A">Output: output_8765/${data.outputName}<br>Download: <a href="/download/${data.outputName}" target="_blank">/download/${data.outputName}</a></div></div>`
      const stats=document.getElementById('stats'); stats.style.display='block'
      stats.innerHTML=`<div style="font-size:10px;color:#6BAF8A;margin-bottom:6px">INJECTED FILES PREVIEW</div><div style="max-height:180px;overflow:auto;background:#040806;border:1px solid #112A1E;border-radius:8px;padding:8px;font-size:10px;color:#8AB5A0">${data.stats.details.map(f=>`+ ${f}`).join('<br>')}</div>`
    }
  }catch(e){ log('Error: '+e.message,'err') }
  finally{ btn.disabled=false; btn.innerText='▶ MERGE NOW — 127.0.0.1:8765' }
})

document.getElementById('btn-forge').addEventListener('click',async()=>{
  if(!forgeFile){ forgeLog('No APK','err'); return }
  forgeLog(`Forge: ${forgeFile.name} | deep=${document.getElementById('deepChk').checked} enc=${document.getElementById('encChk').checked}`,'info')
  try{
    const fd=new FormData(); fd.append('apk',forgeFile); fd.append('package',document.getElementById('pkgInput').value); fd.append('deep',document.getElementById('deepChk').checked); fd.append('encrypt',document.getElementById('encChk').checked)
    const r=await fetch('/api/harden',{method:'POST',body:fd}); const d=await r.json(); forgeLog(d.message||JSON.stringify(d).slice(0,400),'ok')
  }catch(e){ forgeLog(e.message,'err') }
})
function resetMerge(){ srcFile=null; tgtFile=null; document.getElementById('src-info').innerText='click / drag .apk'; document.getElementById('tgt-info').innerText='click / drag .apk'; document.getElementById('log').innerHTML=''; document.getElementById('result-box').innerHTML='<div><div style="font-size:20px;opacity:.3">◌</div><div style="font-size:11px;color:#3A5A4A;margin-top:8px">NO MERGE YET</div></div>'; log('Reset — awaiting APKs','info') }
log('Server 127.0.0.1:8765 ready — drop APKs','ok')
log('Manifest modes: skip=manifest touch nahi, merge=smart perms+components, overwrite=full replace','info')
</script>
</body>
</html>
"""

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/" or path == "/index.html":
            self.send_response(200)
            self.send_header("Content-type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(HTML_PAGE.encode())
            return

        if path == "/api/status":
            self.send_response(200)
            self.send_header("Content-type", "application/json")
            self.end_headers()
            has_apktool = shutil.which("apktool") is not None
            has_zipalign = shutil.which("zipalign") is not None
            self.wfile.write(json.dumps({
                "host": f"{HOST}:{PORT}",
                "status": "live",
                "cwd": str(BASE_DIR),
                "output_dir": str(OUTPUT_DIR),
                "tools": {"apktool": has_apktool, "zipalign": has_zipalign, "apksigner": shutil.which("apksigner") is not None, "merger_lib": HAS_MERGER_LIB},
                "endpoints": ["/api/merge POST", "/api/harden POST", "/download/<file> GET"],
                "manifest_modes": ["skip","merge","overwrite"]
            }, indent=2).encode())
            return

        if path.startswith("/download/"):
            fname = path[len("/download/"):]
            fname = os.path.basename(fname)  # prevent traversal
            fpath = OUTPUT_DIR / fname
            if fpath.exists():
                self.send_response(200)
                mime = mimetypes.guess_type(str(fpath))[0] or "application/octet-stream"
                self.send_header("Content-type", mime)
                self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
                self.send_header("Content-Length", str(fpath.stat().st_size))
                self.end_headers()
                with open(fpath, "rb") as fh:
                    shutil.copyfileobj(fh, self.wfile)
            else:
                self.send_response(404)
                self.send_header("Content-type", "text/plain")
                self.end_headers()
                self.wfile.write(b"File not found")
            return

        self.send_response(404)
        self.send_header("Content-type", "text/plain")
        self.end_headers()
        self.wfile.write(b"Not found - go to /")

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/api/merge":
            try:
                # parse multipart
                ctype, pdict = cgi.parse_header(self.headers.get('content-type'))
                if ctype != 'multipart/form-data':
                    raise ValueError("Need multipart/form-data")
                pdict['boundary'] = bytes(pdict['boundary'], "utf-8")
                pdict['CONTENT-LENGTH'] = int(self.headers.get('content-length', 0))
                form = cgi.FieldStorage(fp=self.rfile, headers=self.headers, environ={'REQUEST_METHOD':'POST', 'CONTENT_TYPE': self.headers.get('content-type')})

                source_field = form['source'] if 'source' in form else None
                target_field = form['target'] if 'target' in form else None
                if source_field is None or target_field is None:
                    raise ValueError("Need source and target files")

                includes = form.getvalue("includes", "all")
                skipExisting = form.getvalue("skipExisting", "true") == "true"
                manifestMode = form.getvalue("manifestMode", "merge")

                # save uploaded
                workdir = OUTPUT_DIR / f"work_{int(time.time())}_{rnd(4)}"
                workdir.mkdir(exist_ok=True)
                src_path = workdir / "source.apk"
                tgt_path = workdir / "target.apk"
                with open(src_path, "wb") as f:
                    f.write(source_field.file.read())
                with open(tgt_path, "wb") as f:
                    f.write(target_field.file.read())

                src_size = src_path.stat().st_size
                tgt_size = tgt_path.stat().st_size

                # try real merge if apktool available
                output_name = f"{tgt_path.stem}_merged_{manifestMode}.apk"
                output_path = OUTPUT_DIR / output_name

                has_apktool = shutil.which("apktool") is not None
                result_stats = None

                if has_apktool and HAS_MERGER_LIB:
                    try:
                        from apk_merger import APKMerge
                        import random as _rand
                        _rand.seed(time.time_ns())
                        inc_list = [x.strip() for x in includes.split(",") if x.strip()]
                        merger = APKMerge(
                            source=str(src_path),
                            target=str(tgt_path),
                            out=str(output_path),
                            workdir=str(workdir / "apktool_work"),
                            skip_existing=skipExisting,
                            includes=inc_list,
                            raw_fallback=False,
                            manifest_mode=manifestMode
                        )
                        merger.execute()
                        # collect stats via zip listing after merge
                        import zipfile
                        with zipfile.ZipFile(src_path) as zs:
                            src_list = zs.namelist()
                        with zipfile.ZipFile(output_path) as zo:
                            out_list = zo.namelist()
                        with zipfile.ZipFile(tgt_path) as zt:
                            tgt_list = zt.namelist()
                        copied = len([x for x in src_list if x not in tgt_list or manifestMode!="skip"])
                        result_stats = {
                            "sourceTotal": len(src_list),
                            "targetTotal": len(tgt_list),
                            "copied": copied,
                            "skipped": len(src_list)-copied,
                            "manifest": manifestMode,
                            "details": [x for x in src_list if x not in tgt_list][:200] + [f"[MANIFEST:{manifestMode.upper()}] AndroidManifest.xml -> {manifestMode}"]
                        }
                    except Exception as e:
                        traceback.print_exc()
                        # fallback to zip stats
                        has_apktool = False

                if not has_apktool or result_stats is None:
                    # zip-level stats simulation (does not produce real merged if no apktool? we still produce zip merge)
                    try:
                        import zipfile
                        with zipfile.ZipFile(tgt_path) as zt:
                            tgt_set = set(zt.namelist())
                            tgt_total = len(tgt_set)
                        with zipfile.ZipFile(src_path) as zs:
                            src_list = zs.namelist()
                            src_total = len(src_list)
                            # build output via raw merge logic respecting manifestMode
                            with zipfile.ZipFile(tgt_path, 'r') as zt_r, zipfile.ZipFile(output_path, 'w') as zo:
                                # copy existing target, handle manifest overwrite
                                for item in zt_r.infolist():
                                    if item.filename == "AndroidManifest.xml" and manifestMode == "overwrite":
                                        continue
                                    # For merge mode in raw zip we can't smart merge xml, so we keep target and will overwrite later if overwrite
                                    if item.filename == "AndroidManifest.xml" and manifestMode == "merge":
                                        # we will keep target for now, but note it as merged — real smart merge needs apktool decode, fallback is keep target
                                        pass
                                    zo.writestr(item, zt_r.read(item.filename))
                                copied = 0
                                skipped = 0
                                details = []
                                for item in zs.infolist():
                                    fn = item.filename
                                    if fn == "AndroidManifest.xml":
                                        if manifestMode == "skip":
                                            skipped += 1
                                            continue
                                        elif manifestMode == "overwrite":
                                            zo.writestr(item, zs.read(fn))
                                            copied += 1
                                            details.append(f"[MANIFEST:OVERWRITE] {fn}")
                                            continue
                                        elif manifestMode == "merge":
                                            # Raw fallback for merge = keep target but log, not real XML merge without apktool
                                            # We simulate by NOT overwriting but counting as merged conceptually
                                            skipped += 1  # actually keep target
                                            details.append(f"[MANIFEST:MERGE-RAW] {fn} -> keep target (install apktool for smart merge)")
                                            continue
                                    if fn == "apktool.yml":
                                        skipped += 1
                                        continue
                                    # include filter
                                    if "all" not in includes:
                                        incs = includes.split(",")
                                        ok = False
                                        if "assets" in incs and fn.startswith("assets/"): ok=True
                                        if "res" in incs and fn.startswith("res/"): ok=True
                                        if "lib" in incs and fn.startswith("lib/"): ok=True
                                        if "smali" in incs and fn.startswith("smali"): ok=True
                                        if not ok:
                                            continue
                                    if fn in tgt_set and skipExisting:
                                        skipped += 1
                                    else:
                                        zo.writestr(item, zs.read(fn))
                                        copied += 1
                                        details.append(fn)
                        result_stats = {
                            "sourceTotal": src_total,
                            "targetTotal": tgt_total,
                            "copied": copied,
                            "skipped": skipped,
                            "manifest": manifestMode,
                            "details": details[:300]
                        }
                    except Exception as e:
                        traceback.print_exc()
                        result_stats = {"sourceTotal": 0, "targetTotal": 0, "copied": 0, "skipped": 0, "manifest": manifestMode, "details": [f"Error: {e}"]}

                # cleanup workdir except output (keep for debug optional)
                try:
                    shutil.rmtree(workdir)
                except:
                    pass

                self.send_response(200)
                self.send_header("Content-type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({
                    "ok": True,
                    "message": f"Merge ({manifestMode}) done: {result_stats['copied']} copied, {result_stats['skipped']} skipped. Output: {output_name}",
                    "stats": result_stats,
                    "outputName": output_name,
                    "downloadUrl": f"/download/{output_name}",
                    "outputPath": str(output_path)
                }).encode())

            except Exception as e:
                traceback.print_exc()
                self.send_response(500)
                self.send_header("Content-type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"error": str(e), "trace": traceback.format_exc()[:2000]}).encode())
            return

        if path == "/api/harden":
            # reuse fud.py logic simulation
            self.send_response(200)
            self.send_header("Content-type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"message": "Forge API — use Next.js :3000 or run python3 fud.py locally. This 8765 server focuses on MERGE with Manifest.", "hint": "Upload via /api/merge with manifestMode"}).encode())
            return

        self.send_response(404)
        self.end_headers()
        self.wfile.write(b"Not found")

    def log_message(self, format, *args):
        # custom log
        sys.stdout.write(f"[{self.log_date_time_string()}] {format%args}\n")

def run():
    print(f"""
╔════════════════════════════════════════════════╗
║  FUD FORGE 8765 — 127.0.0.1:{PORT}                 ║
║  MERGE + MANIFEST (skip/merge/overwrite)      ║
╚════════════════════════════════════════════════╝
[*] Host: {HOST}:{PORT}
[*] Open: http://{HOST}:{PORT}
[*] API: http://{HOST}:{PORT}/api/status
[*] Output dir: {OUTPUT_DIR}
[*] Merger lib: {HAS_MERGER_LIB}
[*] apktool: {shutil.which('apktool') or 'not found (zip fallback)'}
[*] Press Ctrl+C to stop
""")
    server = HTTPServer((HOST, PORT), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[*] Stopping server...")
        server.shutdown()

if __name__ == "__main__":
    run()
