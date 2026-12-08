#!/bin/bash
# FULL OVERWRITE — source ka sab kuch target me force inject + overwrite + manifest full replace
# Usage: bash full_overwrite.sh source.apk target.apk
SRC=${1:-source.apk}
TGT=${2:-target.apk}
OUT=${3:-full_overwrite.apk}

echo "[*] FULL OVERWRITE MODE"
echo "    Source: $SRC"
echo "    Target: $TGT"
echo "    Output: $OUT"
echo "    Mode: --include all --no-skip --manifest-mode overwrite"
echo ""

python3 apk_merger.py "$SRC" "$TGT" \
  --include all \
  --no-skip \
  --manifest-mode overwrite \
  -o "$OUT" \
  -w /tmp/apkmerge_full_overwrite

echo ""
echo "[+] Done -> $OUT"
ls -lh "$OUT"
