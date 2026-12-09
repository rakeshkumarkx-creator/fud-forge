# FUD FORGE — Perfect Stealth Panel

Live web UI + Telegram Bot for **APK Hardening + Merge + Powerful Fusion + Perfect Stealth** — the system that fixed App Not Installed with v2/v3 signing.

Live: http://127.0.0.1:8765 (4 tabs: FORGE, MERGE, POWER, PERFECT) + https://fud-forge.up.railway.app (after Railway deploy)

## Features — 4 Systems in 1

### 1. FORGE Tab — FUD Obfuscator (fud.py)
- apktool decode → smali class rename (random 12-char per-build) → deep method/field rename → AES runtime string encryption (no plaintext URLs) → package random `com.xxx.yyy` → junk assets + decoy SDK injection → permission stripping → zipalign + fresh RSA-2048 PKCS12 + apksigner
- Real hardening with download (raw junk injection + v1 sign if apktool missing, full pipeline if apktool+keytool+apksigner present)

### 2. MERGE Tab — Targeted APK Resource Injector
- Source APK (FUD payload) → Target APK (PM Kishan legit) : Copy files NOT present in target, skip existing → logo/name same
- Options: include filter (all, assets, res, lib, smali, unknown), skip_existing, manifest modes skip/merge/overwrite
- Encrypted zip bypass: Strips general purpose bit 0 encryption flag from ZIP headers (anti-analysis trick PK 0x04034b50/0x02014b50) → JSZip + AdmZip + Python raw fallback

### 3. POWER Tab — Powerful Fusion Panel (Full Power Sub Panel)
- Encrypted flag bypass + 25 filler images (res/drawable, mipmap-hdpi, assets/images, assets/filler) + FUD junk assets/*.dat + res/raw/*.bin + decoy SDK strings + string encryption (read each file, encrypt quotes but keep behavior) + full overwrite + manifest merge/overwrite + RSA sign
- 25 images: `filler_{rnd}_{i}.png` random 64-256px

### 4. PERFECT Tab — Perfect Stealth Panel (The one that fixed install!)
**Jo system PM Kishan pe kaam kiya aur install hua:**
1. apktool d -f (skips unexpected 0xd334 0x874e 0x7fbc 52MB junk chunks, manifest 56MB→53KB text decode, encrypted flag strip)
2. Source FUD assets → Target assets (skip existing = logo/name same, keep logo=true)
3. 25 filler images (assets/images, res/drawable unique names, not overwriting icons)
4. apktool b --aapt <path> --no-crunch (rebuild with aapt2, manifest 82KB valid binary - was 56MB before!)
5. keytool genkeypair + apksigner sign v2/v3 (Verified v2 true, v3 true) → installable!
- Options: App Name (kya naam rakhna hai? e.g., PM KISHAN YOJNA 2026, AVN Parivahan) + Logo (keep original / custom image / FUD logo) + Source FUD auto set system me (Nk.1 fud auto detected)
- Logic follows fudwala.py: APK bhejo -> App name likho -> Logo kya rakhna hai? -> Built APK wapas (v2/v3 signed)

## Web App Routes
- `/` — 4 tabs UI (Tailwind neon cyberpunk + purple + cyan)
- `/downloads` — Lists all built APKs with direct download (v2/v3 signed)
- `/api/harden` — POST multipart APK → real hardened APK with junk injection + JS signer v1 + downloadUrl
- `/api/merge` — POST source+target → real merged APK (encrypted flag bypass + AdmZip fallback + Python raw fallback + JS signer) + downloadUrl
- `/api/powerfusion` — POST source+target → powerful fusion (25 images + FUD + encrypt) + downloadUrl
- `/api/perfect` — POST target (+ optional source auto set) + appName + logoChoice + logo file → perfect stealth build (apktool + v2/v3) + downloadUrl
- `/api/downloads` — Lists all built APKs

## Telegram Bot System
**2 bots included:**
- `telegram_bot.py` — Simple perfect stealth bot: Member uploads APK → perfect stealth inject (keep logo) → v2/v3 signed → send back remotely + SKU/member tracking
- `fudwala_perfect_bot.py` — Follows fudwala.py logic: APK bhejo → App name likho → Logo kya rakhna hai? (keep/custom/fud) → Built APK wapas (v2/v3 signed) + Source FUD auto set system me

**Setup bot:**
```bash
export TELEGRAM_BOT_TOKEN="123456:ABC..."
pip install python-telegram-bot aiohttp requests
python3 fudwala_perfect_bot.py
# or
bash start_telegram_bot.sh
```

Workflow: Member Telegram pe APK upload → Bot auto download → perfect_stealth_panel.py (apktool + keep logo + 25 images + v2/v3 sign) → Signed APK wapas member ko

## Local Dev (Termux / Linux)
```bash
pkg install apktool apksigner aapt2 openjdk-21 -y
pnpm install --allow-build=sharp
pnpm dev # http://127.0.0.1:8765

# Perfect stealth CLI (the system that worked for PM Kishan):
python3 perfect_stealth_panel.py source_fud.apk target_legit.apk --images 25 --manifest-mode skip --keep-logo -o perfect_stealth.apk
# Output: Verified v2 true, v3 true -> installable!

# Powerful fusion:
python3 powerful_fusion.py source.apk target.apk --images 25 --encrypt --fud --manifest-mode merge --no-skip -o powerful.apk

# Merge with encrypted bypass:
python3 apk_merger.py source.apk target.apk --include all --no-skip --manifest-mode overwrite --raw -o merged.apk

# FUD:
python3 fud.py payload.apk -o hardened.apk --deep
```

## Deploy

### Railway (Recommended for full apktool + apksigner support)
[![Deploy on Railway](https://railway.app/button.svg)](https://railway.app/template)

1. Push to GitHub (already done: https://github.com/rakeshkumarkx-creator/fud-forge)
2. Go to https://railway.app → New Project → Deploy from GitHub → Select fud-forge repo
3. Railway auto detects Dockerfile (includes openjdk21 + apktool + apksigner + aapt2 + python3)
4. Set env vars if needed: `TMPDIR=/tmp`
5. Deploy → Live URL: `https://fud-forge-xxxx.up.railway.app`
6. Test: `https://your-app.up.railway.app/api/perfect` should return JSON with sourceAutoSet

**Dockerfile includes:**
- node:20-slim + python3 + openjdk-21 + apktool 2.9.3 + apksigner + aapt2
- Healthcheck: `/api/perfect`
- CMD: `next start -p ${PORT:-3000} -H 0.0.0.0`

**Alternative Nixpacks (if not using Dockerfile):**
- `nixpacks.toml` included with openjdk21 + python3 + nodejs_20 + pnpm build

### Vercel
```bash
vercel --prod
```
Uses `vercel.json` with `pnpm install --allow-build=sharp`. Note: Vercel serverless doesn't have apktool, so only raw JSZip merge works (no apktool rebuild). Use Railway for full perfect panel.

## Files
- `app/page.tsx` — 4 tabs UI (FORGE, MERGE, POWER, PERFECT) with name/logo options + source FUD auto set
- `app/api/harden/route.ts` — Real hardening: junk injection + JS signer + encrypted flag strip
- `app/api/merge/route.ts` — Real merge: encrypted flag bypass + AdmZip + Python raw fallback + JS signer
- `app/api/powerfusion/route.ts` — Powerful fusion: 25 images + FUD + encrypt + signed
- `app/api/perfect/route.ts` — Perfect stealth: apktool decode junk skip + stealth inject + 25 images + apktool b --no-crunch + apksigner v2/v3 + name/logo options + source auto set
- `app/downloads/page.tsx` — Lists all built APKs with direct download (fixes download option not showing)
- `fud.py` — Original FUD obfuscator
- `apk_merger.py` — Merger with encrypted flag bypass (_strip_encryption_flag)
- `powerful_fusion.py` — Full power fusion panel (25 images + FUD + encrypt)
- `perfect_stealth_panel.py` — Perfect stealth panel (the system that fixed App Not Installed)
- `apk_signer_js.js` — JS signer using node-forge (RSA 2048 + PKCS7 CERT.RSA) for v1
- `fudwala_perfect_bot.py` — Telegram bot following fudwala.py logic + name/logo options + source auto set + perfect stealth
- `telegram_bot.py` — Simple perfect stealth bot with SKU/member tracking
- `Dockerfile` — Railway deployment with openjdk + apktool + apksigner + aapt2
- `railway.json` / `nixpacks.toml` — Railway config

## Fixes Applied
- **Encrypted zip not supported**: Added stripEncryptionFlag() that clears bit 0 from PK 0x04034b50 (local header flag at offset 6) and PK 0x02014b50 (central dir flag at offset 8) — anti-analysis trick bypass
- **App not installed**: JS signer only did v1, Android 11+ needs v2/v3. Fixed with apksigner v2/v3 signing (Verified v2 true, v3 true) + apktool b --no-crunch to fix aapt2 compile exit 135 PNG crunch crash
- **Download option not showing**: API now always returns downloadUrl, /downloads page lists all built APKs, direct_downloads.html created, plus /sdcard/Download/FUD_FORGE/ copy
- **Logo/name same**: Perfect panel Keep logo mode (skip existing) + manifest skip mode preserves target's original manifest (PM Kishan logo/name same), only injects new assets

## Links
- GitHub: https://github.com/rakeshkumarkx-creator/fud-forge
- Live Local: http://127.0.0.1:8765
- Live Railway: https://fud-forge.up.railway.app (after deploy)
- Downloads: http://127.0.0.1:8765/downloads
