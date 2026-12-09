#!/usr/bin/env python3
"""FudKro Telegram Bot — Local FUD Forge Perfect Stealth Server (127.0.0.1:8765).

Features:
1. Optional Force-Join check (set FORCE_JOIN_CHANNEL env or $TMPDIR/telegram_bot/force_join.txt).
2. Interactive APK build panel:
   - Upload .apk -> shows config card with optional App Name & optional Custom Logo
   - Pre-filled [🚀 START BUILD] button (runs immediately with defaults or custom options)
   - Clean output filename (no out_<timestamp>_ prefix)
   - Owner: @fudkro
"""

import html
import logging
import os
import time
from pathlib import Path
from typing import Any, Dict, Optional

import aiohttp
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatMemberStatus, ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    ChatMemberHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

TMPDIR = os.environ.get("TMPDIR", "/data/user/0/ai.antigem/files/usr/tmp")
WORK_DIR = Path(TMPDIR) / "telegram_bot"
WORK_DIR.mkdir(parents=True, exist_ok=True)

API_URL = os.environ.get("FUD_API_URL", "http://127.0.0.1:8765").rstrip("/")
OWNER = os.environ.get("FUD_OWNER", "@fudkro")
MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # Telegram Bot API download limit (20 MB)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("fudkro_bot")

# chat_id -> {
#   "apk_path": str, "apk_name": str,
#   "app_name": Optional[str], "logo_path": Optional[str],
#   "awaiting": Optional[str]  # None | "name" | "logo"
# }
_sessions: Dict[int, Dict[str, Any]] = {}


def owner_line() -> str:
    return f"Owner: {OWNER}"


def load_force_join_channel() -> str:
    ch = os.environ.get("FORCE_JOIN_CHANNEL", "").strip()
    if ch:
        return ch
    cfg = WORK_DIR / "force_join.txt"
    if cfg.exists():
        return cfg.read_text().strip()
    return ""


def load_force_join_url() -> str:
    u = os.environ.get("FORCE_JOIN_URL", "").strip()
    if u:
        return u
    cfg = WORK_DIR / "force_join_url.txt"
    if cfg.exists():
        return cfg.read_text().strip()
    return ""


def save_force_join_channel(chat_id_str: str) -> None:
    (WORK_DIR / "force_join.txt").write_text(chat_id_str.strip())
    logger.info("Saved force_join channel id: %s", chat_id_str.strip())


async def check_force_join(
    update: Update, context: ContextTypes.DEFAULT_TYPE, send_prompt: bool = True
) -> bool:
    """Return True if user is allowed (no channel set or user is a member)."""
    channel = load_force_join_channel()
    fallback_url = load_force_join_url()
    if not channel:
        return True
    user = update.effective_user
    if not user:
        return False

    try:
        member = await context.bot.get_chat_member(chat_id=channel, user_id=user.id)
        logger.info("Force-join check: user=%s chat=%s status=%s", user.id, channel, member.status)
        if member.status in (
            ChatMemberStatus.MEMBER,
            ChatMemberStatus.ADMINISTRATOR,
            ChatMemberStatus.OWNER,
        ) or (
            member.status == ChatMemberStatus.RESTRICTED
            and getattr(member, "is_member", False)
        ):
            return True
    except Exception as exc:
        logger.warning("Force-join check failed for %s (%s): %s", channel, user.id, exc)

    if not send_prompt:
        return False

    join_url = fallback_url or (
        f"https://t.me/{channel.lstrip('@')}"
        if not channel.startswith("http") and not channel.lstrip("-").isdigit()
        else ""
    )
    # Generate a fresh 24-hour invite link (without member_limit=1 so previews/retries never expire it)
    try:
        invite = await context.bot.create_chat_invite_link(
            chat_id=channel,
            expire_date=int(time.time()) + 86400,
        )
        if invite and invite.invite_link:
            join_url = invite.invite_link
    except Exception as exc:
        logger.warning("create_chat_invite_link failed (%s); using fallback URL", exc)

    rows = []
    if join_url:
        rows.append([InlineKeyboardButton("🚀 Join Our Channel", url=join_url)])
    rows.append([InlineKeyboardButton("✅ Joined — Start Bot", callback_data="check_join")])
    kb = InlineKeyboardMarkup(rows)
    text = (
        "🔐 <b>JOIN OUR CHANNEL</b>\n\n"
        "🚀 <i>Join our channel to start bot</i> 👇"
    )
    if update.callback_query and update.callback_query.message:
        await update.callback_query.message.reply_text(
            text, reply_markup=kb, parse_mode=ParseMode.HTML
        )
    elif update.message:
        await update.message.reply_text(
            text, reply_markup=kb, parse_mode=ParseMode.HTML
        )
    return False


async def track_my_chat_member(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Auto-capture private channel ID when @Fudkrobot is added as Admin."""
    mcm = update.my_chat_member
    if not mcm:
        return
    chat = mcm.chat
    new_status = mcm.new_chat_member.status
    if chat.type in ("channel", "supergroup", "group") and new_status in (
        ChatMemberStatus.ADMINISTRATOR,
        ChatMemberStatus.MEMBER,
    ):
        save_force_join_channel(str(chat.id))


async def setchannel_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    if not context.args:
        await update.message.reply_text(
            f"Current channel ID: {load_force_join_channel() or 'Not set'}\n"
            f"Invite URL: {load_force_join_url() or 'Not set'}\n\n"
            "Usage: /setchannel -100xxxxxxxxxx (ya channel ka message forward karein)"
        )
        return
    save_force_join_channel(context.args[0])
    await update.message.reply_text(f"✅ Force-join channel ID set: {context.args[0]}")


def _cleanup_file(path: Optional[str]) -> None:
    if not path:
        return
    try:
        p = Path(path)
        if p.exists() and p.is_file():
            p.unlink()
    except OSError:
        pass


def _clear_session(chat_id: int) -> None:
    sess = _sessions.pop(chat_id, None)
    if sess:
        _cleanup_file(sess.get("apk_path"))
        _cleanup_file(sess.get("logo_path"))


def _start_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("📤 Upload APK", callback_data="upload_apk"),
                InlineKeyboardButton("ℹ️ Help / Status", callback_data="help_info"),
            ],
            [
                InlineKeyboardButton("👤 Contact Owner", callback_data="contact_owner"),
            ],
        ]
    )


def _build_panel_text(sess: Dict[str, Any]) -> str:
    app_name = sess.get("app_name") or "Original Keep (Optional)"
    logo_label = "Custom Logo Set ✅" if sess.get("logo_path") else "Original Keep (Optional)"
    return (
        "⚙️ FudKro Perfect Stealth Panel\n\n"
        f"📦 Target APK: {sess['apk_name']}\n"
        f"🏷️ App Name: {app_name}\n"
        f"🖼️ App Logo: {logo_label}\n\n"
        "Naam aur Logo dono optional hain — aap chahein to set karein, ya seedha '🚀 START BUILD' dabayein.\n"
        f"{owner_line()}"
    )


def _build_panel_keyboard(sess: Dict[str, Any]) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton("✏️ Set App Name", callback_data="set_name"),
            InlineKeyboardButton("🖼️ Upload Logo", callback_data="set_logo"),
        ],
    ]
    reset_row = []
    if sess.get("app_name"):
        reset_row.append(InlineKeyboardButton("↩️ Original Name", callback_data="reset_name"))
    if sess.get("logo_path"):
        reset_row.append(InlineKeyboardButton("↩️ Original Logo", callback_data="reset_logo"))
    if reset_row:
        rows.append(reset_row)
    rows.append([InlineKeyboardButton("🚀 START BUILD", callback_data="start_build")])
    rows.append([InlineKeyboardButton("❌ Cancel", callback_data="cancel_build")])
    return InlineKeyboardMarkup(rows)


async def send_start_welcome(target_msg) -> None:
    text = (
        "🔥 FudKro Perfect Stealth Bot\n\n"
        "1) Target .apk file bhejo\n"
        "2) App Name aur Logo set karo (Optional)\n"
        "3) '🚀 START BUILD' dabao — Signed APK wapas milega\n\n"
        f"{owner_line()}"
    )
    await target_msg.reply_text(text, reply_markup=_start_keyboard())


async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    if not await check_force_join(update, context):
        return
    _clear_session(update.effective_chat.id)
    await send_start_welcome(update.message)


async def cancel_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    _clear_session(update.effective_chat.id)
    await update.message.reply_text("❌ Cancelled. Naya .apk bhejein ya /start karein.")


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    if not await check_force_join(update, context):
        return
    await update.message.reply_text(
        "ℹ️ FudKro Bot Help\n\n"
        "1) Target .apk bhejo (max 20 MB)\n"
        "2) Panel mein optional App Name / Custom Logo set karo\n"
        "3) '🚀 START BUILD' dabao -> Signed v2/v3 APK milega\n\n"
        "Commands: /start | /cancel | /help\n"
        f"{owner_line()}"
    )


async def call_local_perfect_api(
    apk_path: Path, app_name: Optional[str], logo_path: Optional[Path]
) -> tuple[Path, str]:
    """POST target APK + optional appName/logo to local 127.0.0.1:8765/api/perfect."""
    timeout = aiohttp.ClientTimeout(total=300)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        form = aiohttp.FormData()
        f_apk = open(apk_path, "rb")
        f_logo = open(logo_path, "rb") if logo_path and logo_path.exists() else None
        try:
            form.add_field(
                "target",
                f_apk,
                filename=apk_path.name,
                content_type="application/vnd.android.package-archive",
            )
            form.add_field("appName", app_name or "")
            form.add_field("logoChoice", "custom" if f_logo else "keep")
            if f_logo:
                form.add_field(
                    "logo",
                    f_logo,
                    filename=logo_path.name,
                    content_type="image/png",
                )
            form.add_field("images", "25")
            form.add_field("manifestMode", "skip")
            form.add_field("keepLogo", "true")

            async with session.post(f"{API_URL}/api/perfect", data=form) as resp:
                data = await resp.json(content_type=None)
                if resp.status != 200 or not data.get("ok"):
                    err = data.get("error") or f"API {resp.status}"
                    raise RuntimeError(str(err)[:500])
        finally:
            f_apk.close()
            if f_logo:
                f_logo.close()

        dl_path = data.get("downloadDirect") or data.get("downloadUrl")
        if not dl_path:
            raise RuntimeError("API did not return downloadUrl")

        clean_name = Path(data.get("outputName") or apk_path.name).name
        out_file = WORK_DIR / f"out_{int(time.time())}_{clean_name}"

        async with session.get(f"{API_URL}{dl_path}") as dl_resp:
            if dl_resp.status != 200:
                raise RuntimeError(f"Download failed: HTTP {dl_resp.status}")
            out_file.write_bytes(await dl_resp.read())

        return out_file, clean_name


async def run_build_for_chat(chat_id: int, reply_target, context: ContextTypes.DEFAULT_TYPE) -> None:
    sess = _sessions.pop(chat_id, None)
    if not sess:
        await reply_target.reply_text("⚠️ Koi pending APK nahi hai. Pehle .apk bhejein.")
        return

    apk_path = Path(sess["apk_path"])
    app_name = sess.get("app_name")
    logo_path = Path(sess["logo_path"]) if sess.get("logo_path") else None

    await reply_target.reply_text(
        "🔨 Building via FudKro Perfect Stealth...\n"
        f"📦 APK: {sess['apk_name']}\n"
        f"🏷️ Name: {app_name or 'Original'}\n"
        f"🖼️ Logo: {'Custom' if logo_path else 'Original'}"
    )

    out_file: Optional[Path] = None
    try:
        out_file, clean_name = await call_local_perfect_api(apk_path, app_name, logo_path)
        with open(out_file, "rb") as f:
            await context.bot.send_document(
                chat_id=chat_id,
                document=f,
                filename=clean_name,
                caption=f"✅ {clean_name} Ready!\n{owner_line()}",
            )
    except Exception as e:
        err = str(e)[:400].replace("<", "").replace(">", "")
        logger.error("Build failed: %s", err)
        await reply_target.reply_text(f"❌ Build failed:\n{err}")
    finally:
        _cleanup_file(str(apk_path))
        if logo_path:
            _cleanup_file(str(logo_path))
        if out_file:
            _cleanup_file(str(out_file))


async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.message:
        return

    chat_id = update.effective_chat.id
    data = query.data

    if data == "check_join":
        if await check_force_join(update, context, send_prompt=False):
            await query.answer("✅ Channel verified!")
            try:
                await query.message.delete()
            except Exception:
                pass
            _clear_session(chat_id)
            await send_start_welcome(query.message)
        else:
            await query.answer("⚠️ Abhi channel join nahi hua! Join karke dubara tap karein.", show_alert=True)
        return

    await query.answer()

    if not await check_force_join(update, context):
        return

    if data == "upload_apk":
        await query.message.reply_text("📤 Apna Target .apk file yahan bhejein (max 20 MB).")
        return
    if data == "help_info":
        await query.message.reply_text(
            f"ℹ️ FudKro Local Server: {API_URL}\n{owner_line()}"
        )
        return
    if data == "contact_owner":
        await query.message.reply_text(owner_line())
        return

    sess = _sessions.get(chat_id)
    if not sess:
        await query.message.reply_text("⚠️ Session expire ho gaya ya APK upload nahi hai. Naya .apk bhejein.")
        return

    if data == "set_name":
        sess["awaiting"] = "name"
        await query.message.reply_text("✏️ App ka naya display name likh kar bhejein:")
    elif data == "set_logo":
        sess["awaiting"] = "logo"
        await query.message.reply_text("🖼️ Custom logo image (Photo ya PNG/JPG file) bhejein:")
    elif data == "reset_name":
        sess["app_name"] = None
        sess["awaiting"] = None
        await query.message.edit_text(_build_panel_text(sess), reply_markup=_build_panel_keyboard(sess))
    elif data == "reset_logo":
        _cleanup_file(sess.get("logo_path"))
        sess["logo_path"] = None
        sess["awaiting"] = None
        await query.message.edit_text(_build_panel_text(sess), reply_markup=_build_panel_keyboard(sess))
    elif data == "cancel_build":
        _clear_session(chat_id)
        await query.message.edit_text("❌ Build cancelled. Naya .apk bhejein.")
    elif data == "start_build":
        await run_build_for_chat(chat_id, query.message, context)


async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.message
    if not msg or not msg.document:
        return
    if not await check_force_join(update, context):
        return

    chat_id = update.effective_chat.id
    doc = msg.document
    fname = Path(doc.file_name or "file.apk").name
    low = fname.lower()

    # Allow image document as custom logo when a session exists
    if low.endswith((".png", ".jpg", ".jpeg", ".webp")):
        sess = _sessions.get(chat_id)
        if not sess:
            await msg.reply_text("Pehle .apk file bhejein, phir custom logo upload karein.")
            return
        if doc.file_size and doc.file_size > MAX_UPLOAD_BYTES:
            await msg.reply_text("⛔ Logo max 20 MB.")
            return
        _cleanup_file(sess.get("logo_path"))
        logo_dest = WORK_DIR / f"logo_{chat_id}_{int(time.time())}{Path(fname).suffix or '.png'}"
        tg_file = await context.bot.get_file(doc.file_id)
        await tg_file.download_to_drive(custom_path=str(logo_dest))
        sess["logo_path"] = str(logo_dest)
        sess["awaiting"] = None
        await msg.reply_text(_build_panel_text(sess), reply_markup=_build_panel_keyboard(sess))
        return

    if not low.endswith(".apk"):
        await msg.reply_text("⛔ Sirf .apk (ya custom logo image) bhejo.")
        return

    if doc.file_size and doc.file_size > MAX_UPLOAD_BYTES:
        await msg.reply_text("⛔ Max 20 MB.")
        return

    _clear_session(chat_id)
    status_msg = await msg.reply_text(
        f"📥 Downloading <code>{html.escape(fname)}</code>…",
        parse_mode=ParseMode.HTML,
    )

    dest = WORK_DIR / f"in_{chat_id}_{int(time.time())}_{fname}"
    try:
        tg_file = await context.bot.get_file(doc.file_id)
        await tg_file.download_to_drive(custom_path=str(dest))
    except Exception as e:
        await status_msg.edit_text(f"❌ Download failed: {e}")
        return

    sess: Dict[str, Any] = {
        "apk_path": str(dest),
        "apk_name": fname,
        "app_name": None,
        "logo_path": None,
        "awaiting": None,
    }
    _sessions[chat_id] = sess
    await status_msg.edit_text(_build_panel_text(sess), reply_markup=_build_panel_keyboard(sess))


async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.message
    if not msg or not msg.photo:
        return
    if not await check_force_join(update, context):
        return

    chat_id = update.effective_chat.id
    sess = _sessions.get(chat_id)
    if not sess:
        await msg.reply_text("Pehle .apk file bhejein, phir custom logo photo bhejein.")
        return

    _cleanup_file(sess.get("logo_path"))
    logo_dest = WORK_DIR / f"logo_{chat_id}_{int(time.time())}.jpg"
    tg_file = await context.bot.get_file(msg.photo[-1].file_id)
    await tg_file.download_to_drive(custom_path=str(logo_dest))
    sess["logo_path"] = str(logo_dest)
    sess["awaiting"] = None
    await msg.reply_text(_build_panel_text(sess), reply_markup=_build_panel_keyboard(sess))


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.message
    if not msg:
        return
    # Auto-capture private channel ID if a channel post is forwarded to the bot
    fwd = getattr(msg, "forward_origin", None)
    if fwd and getattr(fwd, "chat", None) and getattr(fwd.chat, "type", "") == "channel":
        save_force_join_channel(str(fwd.chat.id))
        await msg.reply_text(
            f"✅ Private channel linked: {fwd.chat.title or fwd.chat.id} ({fwd.chat.id})\n"
            "Force-join + 5-min auto-expiring invite link active ho gaya hai!"
        )
        return
    if not msg.text:
        return
    if not await check_force_join(update, context):
        return

    chat_id = update.effective_chat.id
    text = msg.text.strip()
    sess = _sessions.get(chat_id)

    if sess and (sess.get("awaiting") == "name" or sess.get("awaiting") is None):
        if text.startswith("/"):
            await msg.reply_text("App ka display name bhejo ya '🚀 START BUILD' dabao.")
            return
        sess["app_name"] = text[:80]
        sess["awaiting"] = None
        await msg.reply_text(_build_panel_text(sess), reply_markup=_build_panel_keyboard(sess))
        return

    if sess and sess.get("awaiting") == "logo":
        await msg.reply_text("🖼️ Kripya logo ki image/photo bhejein, ya '🚀 START BUILD' dabao.")
        return

    await msg.reply_text("📤 Target .apk file bhejo, ya /start dabao.")


def load_bot_token() -> str:
    token = os.environ.get("BOT_TOKEN") or os.environ.get("TELEGRAM_BOT_TOKEN", "")
    if token:
        return token.strip()
    token_file = WORK_DIR / "bot_token.txt"
    if token_file.exists():
        return token_file.read_text().strip()
    return ""


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.warning("Telegram update error: %s", context.error)


def main() -> None:
    token = load_bot_token()
    if not token:
        raise SystemExit("BOT_TOKEN not set")

    logger.info("Starting FudKro Bot | API=%s | OWNER=%s", API_URL, OWNER)
    app = (
        Application.builder()
        .token(token)
        .connect_timeout(20.0)
        .read_timeout(30.0)
        .write_timeout(30.0)
        .build()
    )

    app.add_error_handler(on_error)
    app.add_handler(ChatMemberHandler(track_my_chat_member, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("cancel", cancel_cmd))
    app.add_handler(CommandHandler("setchannel", setchannel_cmd))
    app.add_handler(CallbackQueryHandler(button_callback))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_document))
    app.add_handler(MessageHandler(filters.PHOTO, handle_photo))
    app.add_handler(MessageHandler((filters.TEXT | filters.FORWARDED) & ~filters.COMMAND, handle_text))

    app.run_polling(
        allowed_updates=["message", "callback_query", "my_chat_member"],
        bootstrap_retries=-1,
    )


if __name__ == "__main__":
    main()
