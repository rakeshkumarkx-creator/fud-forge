#!/bin/bash
# Start Perfect Stealth Telegram Bot System
export TMPDIR=/data/user/0/ai.antigem/files/usr/tmp
cd "$(dirname "$0")"

echo "=== Perfect Stealth Telegram Bot System ==="
echo "Work dir: $TMPDIR/telegram_bot"

# Check token
if [ -z "$TELEGRAM_BOT_TOKEN" ]; then
  if [ -f "$TMPDIR/telegram_bot/bot_token.txt" ]; then
    export TELEGRAM_BOT_TOKEN=$(cat $TMPDIR/telegram_bot/bot_token.txt)
    echo "Token loaded from file"
  else
    echo "Enter Telegram Bot Token from @BotFather:"
    read -r token
    if [ -n "$token" ]; then
      mkdir -p $TMPDIR/telegram_bot
      echo "$token" > $TMPDIR/telegram_bot/bot_token.txt
      export TELEGRAM_BOT_TOKEN="$token"
      echo "Token saved"
    else
      echo "No token - bot will run in test mode"
    fi
  fi
fi

# Install deps
echo "Installing deps..."
pip install python-telegram-bot aiohttp --quiet 2>&1 | tail -5

# Start web server 127.0.0.1:8765 if not running
if ! curl -s http://127.0.0.1:8765/ --max-time 2 > /dev/null 2>&1; then
  echo "Starting FUD Forge web server 127.0.0.1:8765..."
  nohup ./node_modules/.bin/next start -p 8765 -H 127.0.0.1 > $TMPDIR/fud-8765.log 2>&1 &
  sleep 3
  cat $TMPDIR/fud-8765.log | head -10
fi

echo "Starting Telegram bot..."
echo "Bot will: Member uploads APK -> perfect stealth inject (keep logo) -> v2/v3 signed -> send back"
echo "Press Ctrl+C to stop"
python3 telegram_bot.py

