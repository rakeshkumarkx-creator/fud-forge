#!/usr/bin/env python3
"""Telegram Bot client for the APK processing backend API.

Uses python-telegram-bot (v20+ async) and aiohttp to receive `.apk` files from
users, forward them to `{API_URL}/process`, and return the processed APK.
"""

import asyncio
import html
import logging
import os
import re
import tempfile
from pathlib import Path
from typing import Dict, Optional, Tuple
from urllib.parse import urljoin

import aiohttp
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.error import BadRequest, TelegramError
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

# ---------------------------------------------------------------------------
# 1. CONFIGURATION & ENVIRONMENT VARIABLES
# ---------------------------------------------------------------------------
BOT_TOKEN: str = os.environ.get("BOT_TOKEN") or os.environ.get("TELEGRAM_BOT_TOKEN", "")
API_URL: str = (
    os.environ.get("FUD_API_URL")
    or os.environ.get("API_URL")
    or "http://127.0.0.1:8765"
).rstrip("/")
API_KEY: str = os.environ.get("FUD_API_KEY") or os.environ.get("API_KEY", "")
DEFAULT_LANG: str = os.environ.get("DEFAULT_LANG", "en")
OWNER: str = os.environ.get("OWNER", "@fudkro")

MAX_TELEGRAM_FILE_BYTES = 50 * 1024 * 1024  # 50 MB standard Telegram Bot API limit
HEALTH_TIMEOUT_SECONDS = 5
PROCESS_TIMEOUT_SECONDS = int(os.environ.get("PROCESS_TIMEOUT_SECONDS", "300"))

TEMP_DIR = Path(os.environ.get("TMPDIR", tempfile.gettempdir())) / "fud_bot"
TEMP_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("fud_telegram_bot")

# State management: chat_id -> (apk_path, apk_name)
_pending: Dict[int, Tuple[str, str]] = {}


# ---------------------------------------------------------------------------
# 2. DYNAMIC BRANDING LOGIC (/health check)
# ---------------------------------------------------------------------------
async def refresh_branding() -> str:
    """Fetch /health from backend and update global OWNER if provided."""
    global OWNER
    if not API_URL:
        return OWNER

    timeout = aiohttp.ClientTimeout(total=HEALTH_TIMEOUT_SECONDS)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            headers = {"X-API-Key": API_KEY} if API_KEY else {}
            async with session.get(f"{API_URL}/health", headers=headers) as resp:
                if resp.status == 200:
                    data = await resp.json(content_type=None)
                    if isinstance(data, dict) and data.get("owner"):
                        OWNER = str(data["owner"]).strip()
                        logger.info("Updated OWNER from /health: %s", OWNER)
    except Exception as exc:
        logger.warning("refresh_branding() failed (%s); keeping OWNER=%s", exc, OWNER)

    return OWNER


# ---------------------------------------------------------------------------
# HELPERS
# ---------------------------------------------------------------------------
def _start_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("📤 Upload APK", callback_data="upload_apk"),
                InlineKeyboardButton("ℹ️ Status / Help", callback_data="help_info"),
            ],
            [
                InlineKeyboardButton("👤 Contact Owner", callback_data="contact_owner"),
            ],
        ]
    )


def _cleanup_file(path: Optional[str]) -> None:
    """Safely remove a temporary file if it exists."""
    if not path:
        return
    try:
        p = Path(path)
        if p.exists() and p.is_file():
            p.unlink()
    except OSError as exc:
        logger.warning("Failed to delete temp file %s: %s", path, exc)


def _clear_pending(chat_id: int) -> None:
    """Remove chat_id from _pending and delete any associated temp file."""
    entry = _pending.pop(chat_id, None)
    if entry:
        apk_path, _ = entry
        _cleanup_file(apk_path)


def _extract_filename_from_disposition(header_val: Optional[str], fallback: str) -> str:
    if not header_val:
        return fallback
    match = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";\r\n]+)"?', header_val, re.IGNORECASE)
    if match:
        candidate = Path(match.group(1).strip()).name
        if candidate:
            return candidate
    return fallback


def _help_text() -> str:
    return (
        "ℹ️ <b>How to Use This Bot</b>\n\n"
        "1. Send or forward a valid <code>.apk</code> file directly in this chat.\n"
        "2. Wait while the server analyzes and processes your APK.\n"
        "3. Receive your processed <code>.apk</code> file automatically.\n\n"
        "📦 <b>File Size Limit:</b> Max 50 MB (standard Telegram Bot API limit).\n"
        "🛑 Use /cancel anytime to clear a stuck task.\n\n"
        f"👤 <b>Support / Owner:</b> {html.escape(OWNER)}"
    )


async def _safe_edit_text(message, text: str, parse_mode: Optional[str] = ParseMode.HTML) -> None:
    try:
        await message.edit_text(text, parse_mode=parse_mode)
    except BadRequest as exc:
        if "message is not modified" not in str(exc).lower():
            logger.warning("Failed to edit message: %s", exc)
    except TelegramError as exc:
        logger.warning("Telegram error while editing message: %s", exc)


async def _submit_to_backend(
    apk_path: str,
    apk_name: str,
    chat_id: int,
    lang: str,
) -> Tuple[str, str]:
    """POST the APK to {API_URL}/process and return (processed_path, processed_name).

    Supports either a direct binary APK response or a JSON response containing
    a download link (`download_url`, `url`, or `file_url`).
    """
    headers = {"X-API-Key": API_KEY} if API_KEY else {}
    timeout = aiohttp.ClientTimeout(total=PROCESS_TIMEOUT_SECONDS)

    default_out_name = (
        apk_name[:-4] + "_processed.apk"
        if apk_name.lower().endswith(".apk")
        else f"{apk_name}_processed.apk"
    )
    out_path = str(TEMP_DIR / f"out_{chat_id}_{os.getpid()}_{Path(default_out_name).name}")

    async with aiohttp.ClientSession(timeout=timeout) as session:
        form = aiohttp.FormData()
        form.add_field("chat_id", str(chat_id))
        form.add_field("lang", lang)

        with open(apk_path, "rb") as f:
            form.add_field(
                "apk_file",
                f,
                filename=apk_name,
                content_type="application/vnd.android.package-archive",
            )
            async with session.post(f"{API_URL}/process", headers=headers, data=form) as resp:
                if resp.status != 200:
                    body = await resp.text()
                    raise RuntimeError(f"Backend returned HTTP {resp.status}: {body[:300]}")

                content_type = (resp.headers.get("Content-Type") or "").lower()
                if "application/json" in content_type:
                    payload = await resp.json()
                    download_url = (
                        payload.get("download_url")
                        or payload.get("url")
                        or payload.get("file_url")
                    )
                    if not download_url:
                        raise RuntimeError(
                            payload.get("error") or "Backend JSON response missing download URL"
                        )
                    if not str(download_url).startswith(("http://", "https://")):
                        download_url = urljoin(f"{API_URL}/", str(download_url).lstrip("/"))

                    processed_name = (
                        payload.get("filename")
                        or payload.get("processed_apk_name")
                        or default_out_name
                    )
                    processed_name = Path(str(processed_name)).name

                    async with session.get(download_url, headers=headers) as dl_resp:
                        if dl_resp.status != 200:
                            raise RuntimeError(
                                f"Failed to download processed APK (HTTP {dl_resp.status})"
                            )
                        with open(out_path, "wb") as out_f:
                            async for chunk in dl_resp.content.iter_chunked(65536):
                                out_f.write(chunk)

                    return out_path, processed_name

                # Direct binary file response
                processed_name = _extract_filename_from_disposition(
                    resp.headers.get("Content-Disposition"), default_out_name
                )
                with open(out_path, "wb") as out_f:
                    async for chunk in resp.content.iter_chunked(65536):
                        out_f.write(chunk)

                if os.path.getsize(out_path) == 0:
                    _cleanup_file(out_path)
                    raise RuntimeError("Backend returned an empty APK file")

                return out_path, processed_name


# ---------------------------------------------------------------------------
# 3. CHAT FLOW & COMMAND HANDLERS
# ---------------------------------------------------------------------------
async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Step A: /start command."""
    await refresh_branding()
    welcome_text = (
        "👋 Welcome! Send me your <code>.apk</code> file to start processing.\n\n"
        f"👤 Support / Owner: {html.escape(OWNER)}"
    )
    if update.message:
        await update.message.reply_text(
            welcome_text,
            parse_mode=ParseMode.HTML,
            reply_markup=_start_keyboard(),
        )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Step E: /help command."""
    await refresh_branding()
    if update.message:
        await update.message.reply_text(_help_text(), parse_mode=ParseMode.HTML)


async def cancel_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Step E: /cancel command."""
    chat_id = update.effective_chat.id
    _clear_pending(chat_id)
    if update.message:
        await update.message.reply_text("🚫 Current operation cancelled.")


async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle inline button presses from /start."""
    query = update.callback_query
    if not query:
        return
    await query.answer()

    data = query.data
    if data == "upload_apk":
        await query.message.reply_text(
            "📤 Please send your <code>.apk</code> file now (max 50 MB).",
            parse_mode=ParseMode.HTML,
        )
    elif data == "help_info":
        await refresh_branding()
        await query.message.reply_text(_help_text(), parse_mode=ParseMode.HTML)
    elif data == "contact_owner":
        await refresh_branding()
        await query.message.reply_text(
            f"👤 Support / Owner: {html.escape(OWNER)}",
            parse_mode=ParseMode.HTML,
        )


async def document_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Steps B, C, D: Receive APK document, send to backend, return result."""
    message = update.message
    if not message or not message.document:
        return

    chat_id = update.effective_chat.id
    doc = message.document
    apk_name = Path(doc.file_name or "upload.bin").name

    # Step B: Validate .apk extension
    if not apk_name.lower().endswith(".apk"):
        await message.reply_text(
            "❌ Invalid file format. Please upload a valid <code>.apk</code> file.",
            parse_mode=ParseMode.HTML,
        )
        return

    if doc.file_size and doc.file_size > MAX_TELEGRAM_FILE_BYTES:
        await message.reply_text(
            "❌ File is too large. Standard Telegram Bot API supports up to 50 MB.",
        )
        return

    if chat_id in _pending:
        await message.reply_text(
            "⚠️ You already have an operation in progress. Please wait or use /cancel.",
        )
        return

    apk_path = str(TEMP_DIR / f"in_{chat_id}_{message.message_id}_{apk_name}")
    out_path: Optional[str] = None
    status_msg = None

    try:
        # Step B.1 & B.2: Download locally and store in _pending
        tg_file = await context.bot.get_file(doc.file_id)
        await tg_file.download_to_drive(custom_path=apk_path)
        _pending[chat_id] = (apk_path, apk_name)

        # Step B.3: Initial confirmation message
        status_msg = await message.reply_text(
            f"📥 File received: <code>{html.escape(apk_name)}</code>\n"
            "⏳ Uploading and processing on server, please wait...",
            parse_mode=ParseMode.HTML,
        )

        # Step C: Progress update + POST to backend API
        await _safe_edit_text(
            status_msg,
            f"⚙️ Processing <code>{html.escape(apk_name)}</code>... "
            "(Step 1/2: Analyzing & Building)",
        )

        out_path, processed_apk_name = await _submit_to_backend(
            apk_path=apk_path,
            apk_name=apk_name,
            chat_id=chat_id,
            lang=DEFAULT_LANG,
        )

        # If user ran /cancel while backend was processing, abort delivery
        if chat_id not in _pending:
            _cleanup_file(out_path)
            return

        # Step D (Success): Remove status message and send processed APK
        try:
            await status_msg.delete()
        except TelegramError:
            pass

        caption = (
            "✅ Process Complete!\n"
            f"📦 File: <code>{html.escape(processed_apk_name)}</code>\n"
            f"👤 Powered by: {html.escape(OWNER)}"
        )
        with open(out_path, "rb") as processed_file:
            await message.reply_document(
                document=processed_file,
                filename=processed_apk_name,
                caption=caption,
                parse_mode=ParseMode.HTML,
            )

    except (aiohttp.ClientError, asyncio.TimeoutError, RuntimeError, TelegramError, OSError) as exc:
        logger.exception("Processing failed for chat_id=%s (%s): %s", chat_id, apk_name, exc)
        error_text = (
            "❌ Processing failed! Server error or timeout. "
            f"Please try again later or contact {html.escape(OWNER)}."
        )
        if status_msg is not None:
            await _safe_edit_text(status_msg, error_text)
        else:
            await message.reply_text(error_text, parse_mode=ParseMode.HTML)
    finally:
        # Step D.3 / Error cleanup: clean up temp files and clear _pending[chat_id]
        _cleanup_file(out_path)
        _clear_pending(chat_id)


def main() -> None:
    if not BOT_TOKEN:
        raise SystemExit("Error: BOT_TOKEN environment variable is not set.")

    application = Application.builder().token(BOT_TOKEN).build()
    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("cancel", cancel_command))
    application.add_handler(CallbackQueryHandler(button_callback))
    application.add_handler(MessageHandler(filters.Document.ALL, document_handler))

    logger.info("Bot starting... API_URL=%s, OWNER=%s", API_URL, OWNER)
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
