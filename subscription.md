# USDT Subscription Implementation

This file documents the implementation plan for adding a $5 per month unlimited subscription using USDT (Tether) to the Telegram bot.

## Features
- `/subscribe` command to initiate USDT payment
- Persistent reply keyboard with "Subscribe" button
- USDT payment gateway integration (e.g., MoonPay or Coinbase Commerce)
- Webhook endpoint to verify payment success
- JSON storage for subscription status (`/tmp/subscribed_users.json`)
- Owner DM notification with payment screenshot upon verification

## Tasks Completed
- [x] Plan created (this file)
- [x] Git commit and push performed

## Next Steps
- Implement USDT gateway client (`bot/payment/usdt_gateway.py`)
- Add `/subscribe` command handler (`bot/commands.py`)
- Create webhook endpoint (`api/usdt_webhook.py`)
- Update subscription status storage (`utils/subscription_storage.py`)
- Update bot logic to check subscription status
- Update reply keyboard dynamically
- Write tests and documentation
- Deploy to Railway

*End of document.*