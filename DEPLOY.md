# Server par dalna — Guide (Railway / VPS)

Abhi bot + panel tumhare phone par chal raha hai (127.0.0.1:8765).
Server par dalne se phone band hone par bhi bot/panel 24x7 chalta rahega.

Is guide me sabse asaan rasta **Railway** ka hai (GitHub se deploy).

---

## Pehle kaam (ek baar)

### 1. Latest code GitHub par push karo
Phone ke Termux / AntiGem terminal me:

```bash
cd /data/user/0/ai.antigem/files/home/projects/fud-forge
git add .
git commit -m "server deploy ready - 2 options + subscription + native template"
git push origin main
```

> Agar push me password/token maange to GitHub ka personal token use karna.
> Bina push kiye Railway ko naya code nahi milega.

### 2. Railway par project banao
1. https://railway.app par login karo
2. **New Project** → **Deploy from GitHub repo**
3. Repo select karo: `rakeshkumarkx-creator/fud-forge`
4. Root Directory: **khali chhod do** (repo ka root hi fud-forge hai, Dockerfile wahi hai)
5. Railway khud Dockerfile dekh kar build karega (5-10 minute lag sakta hai, Android tools download hote hain)

### 3. Variables lagao (Railway → tumhara project → Variables)
| Variable | Value | Notes |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | BotFather wala token | Zaroori hai, iske bina bot nahi chalega |
| `FORCE_JOIN_CHANNEL` | Tumhara channel ID, jaise `-1001234567890` | Optional — force join ke liye |
| `FUD_OWNER` | `@fudkro` | Default hi hai, chaaho to rehne do |
| `TMPDIR` | `/tmp/fud-data` | Bot ka users record (users.json) yahan save hoga — neeche volume wali step ke saath |
| `FUD_KEYSTORE` | `/tmp/fud-data/fud_debug.keystore` | Signature key yahan save hogi — redeploy par bhi signature same rahegi, purani apps update ho jayengi |

`FUD_API_URL` mat lagana — Dockerfile use khud set kar deta hai (bot aur panel ek hi container me hain).

### 3.5 Volume lagao (users + signature pakka rakhne ke liye)

Railway project → **Settings** → **Volumes** → **New Volume** → Mount Path me likho: `/tmp/fud-data`

Is volume ki wajah se:
- Users ka record (`users.json`) redeploy par bhi bacha rahega — sabka free trial / VIP waisa hi rahega
- Signature keystore bachi rahegi — purani bani hui apps par nayi update install ho jayegi (signature change wala masla nahi ayega)

> Build outputs (bani hui APKs) volume par nahi hain — redeploy par purane download links kaam nahi karenge. Users ko bani hui APK turant download karni hogi, jaise abhi karti hain.

### 4. Deploy dabao aur domain lo
Deploy complete hone par Railway ek public link dega, jaise:
`https://fud-forge-production.up.railway.app`

Wahi tumhara **panel ka link** hai. Bot par `/start` dabao — naya server wala bot jawab dega to samajhna server chal gaya.

### 5. Phone wala purana bot band karo
Ek token par ek hi bot chal sakta hai. Server par bot chalne lage to phone par chal raha purana bot band kar dena, warna dono me conflict (409) ayega aur message atak jayenge.

---

## Dhyaan dene wali baatein

- **Data reset:** Railway ka container redeploy par khali ho jata hai. Upar wali **volume step (3.5)** lagayi hai to users record aur signature keystore pakke rahenge; volume nahi lagayi to har redeploy par users reset ho jayenge aur signature badal jayegi (purani apps par update nahi hoga, uninstall karke nayi lagani padegi).
- **Option 2 (Ghost / native template):** Image me Android NDK hai (aarch64 clang), isliye Ghost bhi server par chalega. Pehli build thodi lambi hogi (NDK download hota hai, 5-15 minute lag sakta hai).
- **Build fail ho to:** Railway me tumhara project → Deployments → Logs dekho. Zyadatar wajah token missing ya apktool/aapt2 download fail hona hai.

---

## VPS wala rasta (data pakka rakhna hai to)

Hetzner / Hostinger ka chhota sa server (2GB RAM) lo, phir:

```bash
# Server par (SSH se login karke)
apt-get update && apt-get install -y docker.io git
git clone https://github.com/rakeshkumarkx-creator/fud-forge.git
cd fud-forge
docker build -t fudforge .
docker run -d --restart unless-stopped \
  -e TELEGRAM_BOT_TOKEN="tumhara_token" \
  -e FORCE_JOIN_CHANNEL="-1001234567890" \
  -e FUD_KEYSTORE=/tmp/fud-data/fud.keystore \
  -v fuddata:/tmp/fud-data \
  -p 8765:8765 \
  fudforge
```

Volume (`fuddata`) lagane se users record aur signature keystore redeploy par bhi bache rahenge.

---

## Deploy ke baad test
1. Panel link kholo — PERFECT tab dikhna chahiye
2. Bot par `/start` dabao — account screen (7 din FREE offer) dikhna chahiye
3. Ek chhota APK bhej kar dono option try karo (Classic pehle, keringa to Ghost)
4. `/stats` command se users list dekho (sirf owner ke liye)
