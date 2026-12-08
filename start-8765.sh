#!/data/data/com.termux/files/usr/bin/bash
# FUD FORGE permanent live server on 127.0.0.1:8765
cd "$(dirname "$0")"
export TMPDIR=/data/user/0/ai.antigem/files/usr/tmp
# kill old
pkill -f "next.*8765" 2>/dev/null
pkill -f "next-server.*8765" 2>/dev/null
sleep 1
echo "[*] Building..."
pnpm build > /dev/null 2>&1
echo "[*] Starting FUD FORGE on 127.0.0.1:8765 (permanent)"
nohup ./node_modules/.bin/next start -p 8765 -H 127.0.0.1 > $TMPDIR/fud-8765.log 2>&1 &
sleep 3
cat $TMPDIR/fud-8765.log
echo ""
echo "[+] LIVE -> http://127.0.0.1:8765"
echo "[+] Logs -> $TMPDIR/fud-8765.log"
curl -s -I http://127.0.0.1:8765/ 2>&1 | head -5
