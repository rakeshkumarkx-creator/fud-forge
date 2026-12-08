# FUD FORGE — APK Hardening Lab

Live web UI for `fud.py` — all-in-one hard APK obfuscator.

## Pipeline (from fud.py)
1. **apktool decode**
2. **Smali class renaming** (random 12-char per-build)
3. **Deep mode** — method/field renaming (lifecycle-safe)
4. **Runtime AES string encryption** — no plaintext URLs / metasploit strings in DEX
5. **Package rename** — random per build `com.xxx.yyy`
6. **Junk injection** — assets `.dat`, dummy SDK classes, decoy strings
7. **Permission stripping** — high-risk perms removed with whitelist
8. **Rebuild → zipalign → fresh RSA-2048 PKCS12 keystore → apksigner**

## Web App
- `/` — drag & drop APK, configure options, live log terminal, artifact panel
- `/api/harden` — POST multipart APK for real processing (requires host tools)
- Simulation mode if backend tools missing (apktool/zipalign/apksigner)

## Local Dev
```bash
pnpm install --allow-build=sharp
pnpm dev
# open http://localhost:3000
```

## Real backend (optional, Termux/Kali)
```bash
pkg install apktool zipalign apksigner openjdk-21
# or sudo apt install apktool zipalign apksigner default-jdk
pip install pycryptodome
python3 fud.py payload.apk -o hardened.apk --deep
```

## Deploy to Vercel
```bash
vercel --prod
# or push to GitHub and import
```
Uses `vercel.json` with `pnpm install --allow-build=sharp`.

## Files
- `app/page.tsx` — main UI (Tailwind, neon cyberpunk)
- `app/api/harden/route.ts` — API bridge to python
- `fud.py` — original obfuscator (bundled)
- `vercel.json` — Vercel build config
