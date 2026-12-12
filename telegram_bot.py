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

import asyncio
import asyncio
import html
import json
import logging
import os
import time
from urllib.parse import unquote
from pathlib import Path
from typing import Any, Dict, Optional

import aiohttp
from telegram import BotCommand, BotCommandScopeChat, InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, MenuButtonCommands, ReplyKeyboardMarkup, Update, WebAppInfo
from telegram.constants import ChatMemberStatus, ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    ChatMemberHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    TypeHandler,
    filters,
)

TMPDIR = os.environ.get("TMPDIR", "/data/user/0/ai.antigem/files/usr/tmp")
WORK_DIR = Path(TMPDIR) / "telegram_bot"
WORK_DIR.mkdir(parents=True, exist_ok=True)

API_URL = os.environ.get("FUD_API_URL", "http://127.0.0.1:8765").rstrip("/")
MINIAPP_URL = os.environ.get("FUD_MINIAPP_URL", "http://127.0.0.1:8765").rstrip("/")
OWNER = os.environ.get("FUD_OWNER", "@fudkro")
MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # Telegram Bot API download limit (20 MB)
FREE_BUILD_LIMIT = 1
TRIAL_DAYS = 7
VIP_PRICE_TEXT = "$50 / month"
USERS_FILE = WORK_DIR / "users.json"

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


def _load_users() -> Dict[str, Any]:
    try:
        if USERS_FILE.exists():
            return json.loads(USERS_FILE.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}


def _save_users(users: Dict[str, Any]) -> None:
    try:
        WORK_DIR.mkdir(parents=True, exist_ok=True)
        USERS_FILE.write_text(json.dumps(users, indent=2), encoding="utf-8")
    except Exception as e:
        logger.warning("users save fail (non-fatal): %s", e)


def _ensure_user(user_id: int, username: Optional[str] = None) -> Dict[str, Any]:
    users = _load_users()
    uid = str(user_id)
    u = users.get(uid)
    if not u:
        u = {"username": username or "", "free_used": 0, "vip_until": 0, "created_at": int(time.time())}
        users[uid] = u
        _save_users(users)
    elif username and not u.get("username"):
        u["username"] = username
        _save_users(users)
    _maybe_save_owner(user_id, username)
    return u


def _get_user(user_id: int) -> Dict[str, Any]:
    return _load_users().get(str(user_id), {"username": "", "free_used": 0, "vip_until": 0})


def _is_vip(u: Dict[str, Any]) -> bool:
    try:
        return int(u.get("vip_until") or 0) > int(time.time())
    except Exception:
        return False


def _trial_active(u: Dict[str, Any]) -> bool:
    try:
        created = int(u.get("created_at") or time.time())
        return time.time() < created + TRIAL_DAYS * 86400
    except Exception:
        return False


def _trial_days_left(u: Dict[str, Any]) -> int:
    try:
        created = int(u.get("created_at") or time.time())
        left = created + TRIAL_DAYS * 86400 - int(time.time())
        return max(0, (left + 86399) // 86400)
    except Exception:
        return 0


def _has_access(u: Dict[str, Any]) -> bool:
    return _is_vip(u) or _trial_active(u)


def _record_build(user_id: int) -> None:
    users = _load_users()
    u = users.get(str(user_id))
    if u:
        u["free_used"] = int(u.get("free_used") or 0) + 1
        _save_users(users)


def _owner_id() -> Optional[int]:
    try:
        f = WORK_DIR / "owner_id.txt"
        if f.exists():
            return int(f.read_text(encoding="utf-8").strip())
    except Exception:
        pass
    return None


def _maybe_save_owner(user_id: int, username: Optional[str]) -> None:
    try:
        if username and username.lower() == OWNER.lstrip("@").lower():
            f = WORK_DIR / "owner_id.txt"
            if not f.exists() or f.read_text(encoding="utf-8").strip() != str(user_id):
                f.write_text(str(user_id), encoding="utf-8")
    except Exception:
        pass


async def _notify_owner(context, text: str) -> None:
    oid = _owner_id()
    if not oid:
        return
    try:
        await context.bot.send_message(chat_id=oid, text=text)
    except Exception as e:
        logger.warning("Owner notify fail (non-fatal): %s", e)


_owner_cmds_set = False


async def _apply_bot_commands(bot) -> None:
    """Telegram '/' command menu set karo: public sabke liye, stats/activity sirf owner chat ke liye."""
    global _owner_cmds_set
    try:
        await bot.set_my_commands([
            BotCommand("start", "🚀 Bot shuru karo — account/panel kholo"),
            BotCommand("help", "ℹ️ Help dekho"),
            BotCommand("cancel", "❌ Cancel karo"),
        ])
    except Exception as e:
        logger.warning("set_my_commands (public) fail: %s", e)
    try:
        await bot.set_chat_menu_button(menu_button=MenuButtonCommands())
    except Exception as e:
        logger.warning("set_chat_menu_button fail: %s", e)
    try:
        await bot.set_my_short_description("🚀 APK Builder Bot — Ghost/Classic modes | 🎁 7 din FREE trial")
    except Exception as e:
        logger.warning("set_my_short_description fail: %s", e)
    try:
        await bot.set_my_description(
            "👋 FUD APK Builder Bot\n\n"
            "📦 Apna Target .apk bhejo → 👻 Ghost ya 💀 Classic mode chuno → 🚀 START BUILD dabao. Ready APK yahi milega.\n\n"
            "🎁 Pehle 7 din FREE trial — unlimited builds\n"
            f"💎 Uske baad VIP {VIP_PRICE_TEXT} — unlimited builds\n\n"
            f"👨‍💻 Developer: {OWNER}"
        )
    except Exception as e:
        logger.warning("set_my_description fail: %s", e)
    oid = _owner_id()
    if oid and not _owner_cmds_set:
        try:
            await bot.set_my_commands([
                BotCommand("start", "🚀 Bot shuru karo — account/panel kholo"),
                BotCommand("help", "ℹ️ Help dekho"),
                BotCommand("stats", "📊 Owner stats (sirf owner)"),
                BotCommand("activity", "🕵️ User activity (sirf owner)"),
                BotCommand("cancel", "❌ Cancel karo"),
            ], scope=BotCommandScopeChat(chat_id=oid))
            _owner_cmds_set = True
        except Exception as e:
            logger.warning("set_my_commands (owner) fail: %s", e)


async def _post_init(app) -> None:
    await _apply_bot_commands(app.bot)


ACTIVITY_FILE = WORK_DIR / "activity.jsonl"
_act_seen: Dict[str, float] = {}


def _log_activity(uid: int, uname: str, name: str, kind: str, detail: str) -> None:
    try:
        entry = {"ts": int(time.time()), "uid": uid, "uname": uname or "", "name": name or "", "kind": kind, "detail": detail}
        with open(ACTIVITY_FILE, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass


async def _activity_observe(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Har user activity (message/photo/document/button) owner ko live alert + log me save."""
    try:
        user = update.effective_user
        chat = update.effective_chat
        if not user or not chat:
            return
        uid = chat.id
        uname = getattr(user, "username", None) or ""
        if uid == _owner_id() or (uname and uname.lower() == OWNER.lstrip("@").lower()):
            _maybe_save_owner(uid, uname)
            if not _owner_cmds_set:
                await _apply_bot_commands(context.bot)
            return
        name = " ".join(p for p in [getattr(user, "first_name", None), getattr(user, "last_name", None)] if p)
        msg = update.effective_message
        kind, detail = "", ""
        if update.callback_query:
            kind = "button"
            detail = update.callback_query.data or ""
        elif msg:
            if msg.document:
                kind = "document"
                detail = f"{msg.document.file_name or 'file'} ({(msg.document.file_size or 0) // 1024} KB)"
            elif msg.photo:
                kind = "photo"
                detail = f"{msg.photo[-1].width}x{msg.photo[-1].height}"
            elif msg.text:
                kind = "command" if msg.text.startswith("/") else "message"
                detail = msg.text[:500]
            elif getattr(msg, "voice", None):
                kind = "voice"
            elif getattr(msg, "video", None):
                kind = "video"
            elif getattr(msg, "animation", None):
                kind = "animation"
            elif getattr(msg, "sticker", None):
                kind = "sticker"
            else:
                kind = "other"
            if msg.caption and kind in ("document", "photo"):
                detail += f" | caption: {msg.caption[:200]}"
        else:
            return
        # spam throttle: same user+kind+detail 5 sec me dobara to alert skip
        _key = f"{uid}|{kind}|{detail[:80]}"
        _now = time.time()
        if _now - _act_seen.get(_key, 0) < 5:
            return
        _act_seen[_key] = _now
        _log_activity(uid, uname, name, kind, detail)
        who = f"@{uname}" if uname else (name or f"ID {uid}")
        lines = [f"🕵️ Activity — {kind}", f"👤 {who} ({uid})", f"🕐 {time.strftime('%H:%M:%S')}"]
        if detail:
            lines.append(f"💬 {detail}")
        await _notify_owner(context, "\n".join(lines))
        logger.info("ACTIVITY kind=%s user=%s detail=%s", kind, uname or uid, detail[:120])
    except Exception as e:
        logger.warning("Activity observe fail (non-fatal): %s", e)


def _who(u: Dict[str, Any], user_id: int) -> str:
    handle = f"@{u.get('username')}" if u.get("username") else f"ID {user_id}"
    return f"{handle} (ID: {user_id})"


def _account_text(u: Dict[str, Any], user_id: int) -> str:
    vip = _is_vip(u)
    used = int(u.get("free_used") or 0)
    handle = f"@{u.get('username')}" if u.get("username") else "—"
    if vip:
        sub = "VIP 💎"
        remaining = "Unlimited ♾️"
        offer = f"💎 VIP Pricing: {VIP_PRICE_TEXT} for unlimited builds."
    elif _trial_active(u):
        sub = f"Free Trial 🎁 ({_trial_days_left(u)} din baaki)"
        remaining = "Unlimited (Trial) ♾️"
        offer = "🎁✨ LIMITED OFFER: Pehle 7 din FREE — unlimited builds! ✨🎁"
    else:
        sub = "Expired ❌"
        remaining = "0"
        offer = f"🎁✨ Offer khatam — VIP lo: {VIP_PRICE_TEXT} unlimited builds ✨🎁"
    return (
        "📊 Account Overview & Balance\n\n"
        f"• User ID: {user_id}\n"
        f"• Username: {handle}\n"
        f"• Subscription: {sub}\n"
        f"• Builds Used: {used}\n"
        f"• Builds Remaining: {remaining}\n\n"
        f"{offer}\n"
        f"👨‍💻 Developer: {OWNER}"
    )



def _account_keyboard(u: Dict[str, Any]) -> InlineKeyboardMarkup:
    rows = []
    if not _is_vip(u):
        rows.append([InlineKeyboardButton("🎁💎 Buy VIP Subscription", callback_data="buy_vip")])
    rows.append([InlineKeyboardButton("🚀 START", callback_data="upload_apk")])
    rows.append([
        _channel_button(),
        InlineKeyboardButton("ℹ️ HELP", callback_data="help_info"),
        InlineKeyboardButton("❤️ SUPPORT", callback_data="contact_owner"),
    ])
    return InlineKeyboardMarkup(rows)


def _main_keyboard(u: Dict[str, Any]) -> ReplyKeyboardMarkup:
    """Hamesha dikhne wala reply keyboard — chat ke neeche START/HELP/SUPPORT buttons."""
    rows = [
        [KeyboardButton("🚀 START"), KeyboardButton("ℹ️ HELP")],
        [KeyboardButton("❤️ SUPPORT")],
    ]
    if not _is_vip(u):
        rows.append([KeyboardButton("🎁💎 BUY VIP")])
    try:
        return ReplyKeyboardMarkup(rows, resize_keyboard=True, is_persistent=True)
    except TypeError:
        return ReplyKeyboardMarkup(rows, resize_keyboard=True)


async def _send_account(target_msg, tg_user) -> None:
    uid = getattr(tg_user, "id", 0) or 0
    uname = getattr(tg_user, "username", None) or ""
    u = _ensure_user(uid, uname)
    await target_msg.reply_text(_account_text(u, uid), reply_markup=_main_keyboard(u))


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


def _channel_button() -> InlineKeyboardButton:
    url = load_force_join_url()
    if url:
        return InlineKeyboardButton("🔄 UPDATE", url=url)
    return InlineKeyboardButton("🔄 UPDATE", callback_data="update_channel")


def _persistent_row() -> list:
    return [
        InlineKeyboardButton("🏠 START", callback_data="back_start"),
        InlineKeyboardButton("❤️ SUPPORT", callback_data="contact_owner"),
        _channel_button(),
    ]


def _ensure_session(chat_id: int) -> Dict[str, Any]:
    sess = _sessions.get(chat_id)
    if not sess:
        sess = {
            "apk_path": None,
            "apk_name": "(koi APK nahi — pehle .apk bhejo)",
            "app_name": None,
            "logo_path": None,
            "awaiting": None,
            "perm_mode": "five",
            "build_option": "native",
            "stage": "name",
        }
        _sessions[chat_id] = sess
    return sess


def _miniapp_button() -> InlineKeyboardButton:
    # Telegram web_app buttons ko sirf HTTPS URL allow hai — http localhost par
    # 400 error aata hai aur poora message fail ho jata hai. HTTPS na ho to
    # callback button rakho jo panel link message me bhej dega.
    if MINIAPP_URL.startswith("https://"):
        return InlineKeyboardButton("📱 MINI APP", web_app=WebAppInfo(url=MINIAPP_URL))
    return InlineKeyboardButton("📱 MINI APP", callback_data="miniapp_info")


def _start_keyboard() -> InlineKeyboardMarkup:
    # Ek hi START (bada, poori row), neeche ek row me Official Update / Help / Support.
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("🚀 START", callback_data="upload_apk"),
            ],
            [
                _channel_button(),
                InlineKeyboardButton("ℹ️ HELP", callback_data="help_info"),
                InlineKeyboardButton("❤️ SUPPORT", callback_data="contact_owner"),
            ],
        ]
    )



def _opt_label(sess: Dict[str, Any]) -> str:
    return "👻✨ GHOST MODE" if sess.get("build_option") == "native" else "💀 CLASSIC MODE"


def _build_panel_text(sess: Dict[str, Any]) -> str:
    lines = [
        "⚙️ FudKro Builder\n",
        f"📦 APK: {sess['apk_name']}",
        f"🧩 {_opt_label(sess)}",
    ]
    if sess.get("app_name"):
        lines.append(f"🏷️ Name: {sess['app_name']}")
    if sess.get("logo_path"):
        lines.append("🖼️ Logo: Custom Set ✅")
    stage = sess.get("stage") or "name"
    if stage == "name":
        lines.append("\n👉 Step 1: Pehle app ka naam likho (ya Skip dabao)")
    elif stage == "logo":
        lines.append("\n👉 Step 2: Ab icon/image upload karo (ya Skip dabao)")
    else:
        lines.append("\n👉 Step 3: Mode chuno, fir START BUILD dabao — kuch der me APK milega.")
    lines.append(owner_line())
    return "\n".join(lines)


def _build_panel_keyboard(sess: Dict[str, Any]) -> InlineKeyboardMarkup:
    build_option = sess.get("build_option") or "native"
    stage = sess.get("stage") or "name"
    rows = []
    if stage == "name":
        rows.append([InlineKeyboardButton("👉 ✏️ Naam Likho", callback_data="set_name")])
        rows.append([InlineKeyboardButton("⏭️ Skip Naam", callback_data="skip_name")])
    elif stage == "logo":
        rows.append([InlineKeyboardButton("👉 🖼️ Icon / Image Upload Karo", callback_data="set_logo")])
        rows.append([InlineKeyboardButton("⏭️ Skip Icon", callback_data="skip_logo")])
    else:
        rows.append([
            InlineKeyboardButton(
                ("✅ " if build_option == "native" else "") + "👻✨ GHOST MODE",
                callback_data="opt_native",
            ),
            InlineKeyboardButton(
                ("✅ " if build_option == "old" else "") + "💀 CLASSIC MODE",
                callback_data="opt_old",
            ),
        ])
        rows.append([
            InlineKeyboardButton("✏️ Naam Badlo", callback_data="set_name"),
            InlineKeyboardButton("🖼️ Icon Badlo", callback_data="set_logo"),
        ])
        reset_row = []
        if sess.get("app_name"):
            reset_row.append(InlineKeyboardButton("↩️ Original Name", callback_data="reset_name"))
        if sess.get("logo_path"):
            reset_row.append(InlineKeyboardButton("↩️ Original Logo", callback_data="reset_logo"))
        if reset_row:
            rows.append(reset_row)
        rows.append([InlineKeyboardButton("🚀 START BUILD", callback_data="start_build")])
        rows.append([InlineKeyboardButton("❌ Cancel", callback_data="cancel_build")])
    rows.append(_persistent_row())
    return InlineKeyboardMarkup(rows)


async def send_start_welcome(target_msg) -> None:
    text = (
        "🔥 FudKro Builder\n\n"
        "1) 🚀 START dabao aur .apk bhejo\n"
        "2) Upload ke baad 💀 Classic ya 👻 Ghost chuno\n"
        "3) '🚀 START BUILD' dabao — APK yahi milega\n\n"
        f"{owner_line()}"
    )
    await target_msg.reply_text(text, reply_markup=_start_keyboard())


async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    if not await check_force_join(update, context):
        return
    _uid = update.effective_chat.id
    _is_new = str(_uid) not in _load_users()
    _clear_session(_uid)
    _maybe_save_owner(_uid, getattr(update.effective_user, "username", None) or "")
    await _apply_bot_commands(context.bot)
    await _send_account(update.message, update.effective_user)
    if _is_new and _owner_id() and _uid != _owner_id():
        await _notify_owner(context, f"🆕 Naya user bot par aaya\n👤 {_who(_get_user(_uid), _uid)}")


async def stats_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    uid = update.effective_chat.id
    uname = getattr(update.effective_user, "username", None) or ""
    if uid != _owner_id() and uname.lower() != OWNER.lstrip("@").lower():
        await update.message.reply_text("Sirf owner ke liye hai.")
        return
    _maybe_save_owner(uid, uname)
    users = _load_users()
    vip_count = sum(1 for u in users.values() if _is_vip(u))
    trial_count = sum(1 for u in users.values() if _trial_active(u) and not _is_vip(u))
    total_builds = sum(int(u.get("free_used") or 0) for u in users.values())
    lines = [
        "📊 Bot Stats (Owner)\n",
        f"• Total Users: {len(users)}",
        f"• VIP Users: {vip_count}",
        f"• Trial Users: {trial_count}",
        f"• Total Builds: {total_builds}",
        "",
        "Recent Users:",
    ]
    for uid_str, u in list(users.items())[-10:]:
        status = "VIP 💎" if _is_vip(u) else ("Trial 🎁" if _trial_active(u) else "Expired")
        lines.append(f"• {_who(u, int(uid_str))} — {status}, Builds: {int(u.get('free_used') or 0)}")
    await update.message.reply_text("\n".join(lines))


async def activity_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    uid = update.effective_chat.id
    uname = getattr(update.effective_user, "username", None) or ""
    if uid != _owner_id() and uname.lower() != OWNER.lstrip("@").lower():
        await update.message.reply_text("Sirf owner ke liye hai.")
        return
    _maybe_save_owner(uid, uname)
    try:
        lines_raw = ACTIVITY_FILE.read_text(encoding="utf-8").splitlines()[-20:] if ACTIVITY_FILE.exists() else []
    except Exception:
        lines_raw = []
    if not lines_raw:
        await update.message.reply_text("📋 Activity khaali hai — abhi tak koi user activity record nahi hui.")
        return
    out = [f"🕵️ Recent Activity (last {len(lines_raw)}):", ""]
    for raw in reversed(lines_raw):
        try:
            e = json.loads(raw)
        except Exception:
            continue
        when = time.strftime("%d %b %H:%M", time.localtime(int(e.get("ts", 0))))
        who = f"@{e.get('uname')}" if e.get("uname") else (e.get("name") or str(e.get("uid")))
        out.append(f"• {when} — {who} [{e.get('kind')}] {str(e.get('detail', ''))[:150]}")
    await update.message.reply_text("\n".join(out)[:4000])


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
    _u = _ensure_user(update.effective_chat.id, getattr(update.effective_user, "username", None) or "")
    await update.message.reply_text(
        "ℹ️ FudKro Bot Help\n\n"
        "1) .apk bhejo (max 20 MB)\n"
        "2) 👻 Ghost ya 💀 Classic chuno\n"
        "3) '🚀 START BUILD' dabao — APK yahi milega\n\n"
        "Commands: /start | /cancel | /help\n"
        f"{owner_line()}",
        reply_markup=_main_keyboard(_u),
    )


async def call_local_perfect_api(
    apk_path: Path, app_name: Optional[str], logo_path: Optional[Path], perm_mode: str = "five", build_option: str = "native", display_name: Optional[str] = None
) -> tuple[Path, str]:
    """Option 1 (purana) -> /api/perfect, Option 2 -> /api/native. Detail sirf server log me, user ko generic message."""
    timeout = aiohttp.ClientTimeout(total=300)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        form = aiohttp.FormData()
        f_apk = open(apk_path, "rb")
        f_logo = open(logo_path, "rb") if logo_path and logo_path.exists() else None
        try:
            # Output naam saaf rakho: andar wala temporary naam (in_<id>_<time>_...) aur %20 encoding hatao
            _up_name = display_name or apk_path.name
            _parts = _up_name.split("_", 3)
            if len(_parts) == 4 and _parts[0] == "in" and _parts[1].isdigit() and _parts[2].isdigit():
                _up_name = _parts[3]
            _up_name = unquote(_up_name)
            form.add_field(
                "target",
                f_apk,
                filename=_up_name,
                content_type="application/vnd.android.package-archive",
            )
            # Naam/logo dono options par bhejo (Ghost/native par bhi custom naam lagega)
            form.add_field("appName", app_name or "")
            form.add_field("logoChoice", "custom" if f_logo else "keep")
            if f_logo:
                form.add_field(
                    "logo",
                    f_logo,
                    filename=logo_path.name,
                    content_type="image/png",
                )
            if build_option == "native":
                endpoint = f"{API_URL}/api/native"
            else:
                endpoint = f"{API_URL}/api/perfect"
                form.add_field("images", "25")
                form.add_field("manifestMode", "skip")
                form.add_field("keepLogo", "true")
                form.add_field("permMode", "five" if perm_mode == "five" else "full")

            async with session.post(endpoint, data=form) as resp:
                data = await resp.json(content_type=None)
                if resp.status != 200 or not data.get("ok"):
                    logger.error("Build API error status=%s detail=%s", resp.status, str(data.get("error") or data)[:600])
                    raise RuntimeError("Build failed")
        finally:
            f_apk.close()
            if f_logo:
                f_logo.close()

        dl_path = data.get("downloadDirect") or data.get("downloadUrl")
        if not dl_path:
            logger.error("Build API response me download link nahi mila")
            raise RuntimeError("Build failed")

        clean_name = Path(data.get("outputName") or apk_path.name).name
        out_file = WORK_DIR / f"out_{int(time.time())}_{clean_name}"

        async with session.get(f"{API_URL}{dl_path}") as dl_resp:
            if dl_resp.status != 200:
                logger.error("Build download HTTP %s", dl_resp.status)
                raise RuntimeError("Build failed")
            out_file.write_bytes(await dl_resp.read())

        return out_file, clean_name


async def run_build_for_chat(chat_id: int, reply_target, context: ContextTypes.DEFAULT_TYPE) -> None:
    sess = _sessions.pop(chat_id, None)
    if not sess:
        await reply_target.reply_text("⚠️ Koi pending APK nahi hai. Pehle .apk bhejein.")
        return

    if not sess.get("apk_path"):
        _sessions[chat_id] = sess
        await reply_target.reply_text("⚠️ Pehle .apk bhejein, phir START BUILD dabayein.")
        return
    apk_path = Path(sess["apk_path"])
    app_name = sess.get("app_name")
    logo_path = Path(sess["logo_path"]) if sess.get("logo_path") else None

    _tg_user = getattr(reply_target, "from_user", None)
    _u = _ensure_user(chat_id, getattr(_tg_user, "username", None) or "")
    if not _has_access(_u):
        _cleanup_file(str(apk_path))
        if logo_path:
            _cleanup_file(str(logo_path))
        await reply_target.reply_text(
            "❌ Free trial khatam ho gaya.\n\n"
            f"• Subscription: Expired\n• Builds Remaining: 0\n\n"
            f"🎁✨ VIP lo — {VIP_PRICE_TEXT} unlimited builds ✨🎁\n"
            f"👨‍💻 Developer: {OWNER}",
            reply_markup=_account_keyboard(_u),
        )
        if chat_id != _owner_id():
            await _notify_owner(context, f"⛔ Trial khatam — build roka\n👤 {_who(_u, chat_id)}\n📦 {sess.get('apk_name')}")
        return

    _prog_msg = await reply_target.reply_text(
        "🔨 Build ho raha hai... ⏳\n"
        f"📦 APK: {sess['apk_name']}\n"
        f"🧩 {_opt_label(sess)}\n"
        "⏳ Kuch der ruko, APK yahi milega."
    )
    if chat_id != _owner_id():
        await _notify_owner(context, f"🔨 Build shuru\n👤 {_who(_u, chat_id)}\n📦 {sess.get('apk_name')}\n🧩 {_opt_label(sess)}")

    out_file: Optional[Path] = None
    _opt = sess.get("build_option") or "native"
    _used_opt = _opt
    _ghost_ok = False
    try:
        async def _build_with_anim(_o: str):
            _t = asyncio.create_task(call_local_perfect_api(apk_path, app_name, logo_path, sess.get("perm_mode") or "five", _o, sess.get("apk_name")))
            _frames = [
                "🔨 Build ho raha hai... ⏳\n\n⏳ Thoda ruko, APK ban raha hai...",
                "⚙️ Build ho raha hai... 🔧\n\n⏳ Thoda ruko, APK ban raha hai...",
                "🚀 Build ho raha hai... ✨\n\n⏳ Thoda ruko, APK ban raha hai...",
                "🛡️ Build ho raha hai... 🔒\n\n⏳ Thoda ruko, APK ban raha hai...",
            ]
            _fi = 0
            while not _t.done():
                try:
                    await _prog_msg.edit_text(_frames[_fi % len(_frames)])
                except Exception:
                    pass
                _fi += 1
                await asyncio.sleep(4)
            return await _t

        try:
            out_file, clean_name = await _build_with_anim(_opt)
        except Exception as _e1:
            if _opt == "native":
                # Ghost fail -> Classic automatic fallback (details sirf server log me)
                logger.error("Ghost build fail, Classic fallback try: %s", str(_e1)[:300])
                _used_opt = "old"
                try:
                    await _prog_msg.edit_text("👻 Ghost mode me dikkat aayi 😅\n\n💀 CLASSIC MODE try kar raha hun... 🔧\n\n⏳ Thoda ruko, APK ban raha hai...")
                except Exception:
                    pass
                out_file, clean_name = await _build_with_anim("old")
            else:
                raise
        size_mb = out_file.stat().st_size / (1024 * 1024)
        logger.info("Built %s (%.2f MB), uploading to Telegram...", clean_name, size_mb)
        with open(out_file, "rb") as f:
            await context.bot.send_document(
                chat_id=chat_id,
                document=f,
                filename=clean_name,
                caption=f"✅ {clean_name} Ready!\n{owner_line()}",
                reply_markup=_main_keyboard(_u),
                write_timeout=300,
                read_timeout=120,
            )
        _record_build(chat_id)
        if _used_opt == "native":
            # Ghost APK deliver ho gaya — install error aaye to Classic retry ke liye
            # session + uploaded file retain rakho (finally me cleanup skip hoga)
            _ghost_ok = True
            sess["build_option"] = "old"
            _sessions[chat_id] = sess
        if chat_id != _owner_id():
            _fb = " (Ghost fail -> Classic fallback)" if _used_opt != _opt else ""
            await _notify_owner(context, f"✅ Build complete{_fb}\n👤 {_who(_u, chat_id)}\n📦 {clean_name}")
        if _ghost_ok:
            await reply_target.reply_text(
                "📲 Install karke dekho.\n\nAgar install error aaye (package invalid), to neeche wala button dabao — wahi file CLASSIC mode se dobara ban jayegi 👇",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("💀 CLASSIC MODE SE DOBARA BANAO", callback_data="retry_classic")]]),
            )
    except Exception as e:
        logger.error("Build failed: %s", str(e)[:600])
        _ghost_ok = False
        await reply_target.reply_text(f"❌ Build fail ho gaya. Dobara try karo.\n{owner_line()}", reply_markup=_main_keyboard(_u))
    finally:
        if out_file:
            _cleanup_file(str(out_file))
        if _ghost_ok:
            _sessions[chat_id] = sess
        else:
            _cleanup_file(str(apk_path))
            if logo_path:
                _cleanup_file(str(logo_path))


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
            await _send_account(query.message, query.from_user)
        else:
            await query.answer("⚠️ Abhi channel join nahi hua! Join karke dubara tap karein.", show_alert=True)
        return

    await query.answer()

    if not await check_force_join(update, context):
        return

    if data == "miniapp_info":
        await query.message.reply_text(f"📱 Panel yahan khulega: {MINIAPP_URL}")
        return
    if data == "back_start":
        await _send_account(query.message, query.from_user)
        return
    if data == "set_name_early":
        _s = _sessions.get(chat_id)
        if not _s or not _s.get("apk_path"):
            await query.message.reply_text("Pehle .apk bhejo — uske baad naam likhne ka option aayega.")
            return
        _s["awaiting"] = "name"
        _s["stage"] = "name"
        await query.message.reply_text("✏️ App ka naam likh kar bhejein:")
        return
    if data == "set_logo_early":
        _s = _sessions.get(chat_id)
        if not _s or not _s.get("apk_path"):
            await query.message.reply_text("Pehle .apk bhejo — uske baad icon upload ka option aayega.")
            return
        _s["awaiting"] = "logo"
        _s["stage"] = "logo"
        await query.message.reply_text("🖼️ Logo image bhejein:")
        return
    if data == "update_channel":
        await query.message.reply_text(f"📢 Update Channel: {load_force_join_url() or owner_line()}")
        return
    if data == "upload_apk":
        await query.message.reply_text("📤 Apna Target .apk file yahan bhejein (max 20 MB).")
        return
    if data == "help_info":
        await query.message.reply_text(
            f"✅ Bot online hai\n{owner_line()}"
        )
        return
    if data == "contact_owner":
        await query.message.reply_text(owner_line())
        return
    if data == "buy_vip":
        await query.message.reply_text(
            "💎 VIP Subscription\n\n"
            "🎁✨ Pehle 7 din FREE offer — unlimited builds ✨🎁\n"
            f"💰 Uske baad {VIP_PRICE_TEXT} — unlimited builds\n"
            f"👨‍💻 Developer: {OWNER}\n\n"
            "Payment ke liye owner ko message karo — activate ho jayega."
        )
        if chat_id != _owner_id():
            _uname = getattr(query.from_user, "username", None) or ""
            await _notify_owner(context, f"💎 VIP lene ka button dabraya\n👤 {'@' + _uname if _uname else chat_id} (ID: {chat_id})")
        return

    sess = _sessions.get(chat_id)
    if not sess:
        await query.message.reply_text("⚠️ Session expire ho gaya ya APK upload nahi hai. Naya .apk bhejein.")
        return

    if data == "set_name":
        sess["awaiting"] = "name"
        sess["stage"] = "name"
        await query.message.reply_text("✏️ App ka naya display name likh kar bhejein:")
    elif data == "set_logo":
        sess["awaiting"] = "logo"
        sess["stage"] = "logo"
        await query.message.reply_text("🖼️ Custom logo image (Photo ya PNG/JPG file) bhejein:")
    elif data == "skip_name":
        sess["awaiting"] = None
        sess["stage"] = "logo"
        await query.message.edit_text(_build_panel_text(sess), reply_markup=_build_panel_keyboard(sess))
    elif data == "skip_logo":
        sess["awaiting"] = None
        sess["stage"] = "mode"
        await query.message.edit_text(_build_panel_text(sess), reply_markup=_build_panel_keyboard(sess))
    elif data == "reset_name":
        sess["app_name"] = None
        sess["awaiting"] = None
        sess["stage"] = "name"
        await query.message.edit_text(_build_panel_text(sess), reply_markup=_build_panel_keyboard(sess))
    elif data == "opt_old":
        sess["build_option"] = "old"
        sess["perm_mode"] = "five"
        sess["awaiting"] = None
        sess["stage"] = "mode"
        await query.message.edit_text(_build_panel_text(sess), reply_markup=_build_panel_keyboard(sess))
    elif data == "opt_native":
        sess["build_option"] = "native"
        sess["awaiting"] = None
        sess["stage"] = "mode"
        await query.message.edit_text(_build_panel_text(sess), reply_markup=_build_panel_keyboard(sess))
    elif data == "perm_full":
        sess["perm_mode"] = "full"
        sess["awaiting"] = None
        await query.message.edit_text(_build_panel_text(sess), reply_markup=_build_panel_keyboard(sess))
    elif data == "perm_five":
        sess["perm_mode"] = "five"
        sess["awaiting"] = None
        await query.message.edit_text(_build_panel_text(sess), reply_markup=_build_panel_keyboard(sess))
    elif data == "reset_logo":
        _cleanup_file(sess.get("logo_path"))
        sess["logo_path"] = None
        sess["awaiting"] = None
        sess["stage"] = "logo"
        await query.message.edit_text(_build_panel_text(sess), reply_markup=_build_panel_keyboard(sess))
    elif data == "cancel_build":
        _clear_session(chat_id)
        await query.message.edit_text("❌ Build cancelled. Naya .apk bhejein.")
    elif data == "start_build":
        await run_build_for_chat(chat_id, query.message, context)
    elif data == "retry_classic":
        # Ghost APK install nahi hua to wahi uploaded file Classic mode se dobara banao
        if not sess.get("apk_path") or not Path(sess["apk_path"]).exists():
            await query.message.reply_text("⚠️ Purani file ab available nahi hai. Naya .apk bhejein, CLASSIC MODE chun kar START BUILD dabayein.")
            return
        sess["build_option"] = "old"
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
    display_name = unquote(fname)
    low = fname.lower()

    # Logo tabhi aayega jab APK pehle upload ho chuka ho (naam ke baad wala step)
    if low.endswith((".png", ".jpg", ".jpeg", ".webp")):
        sess = _sessions.get(chat_id)
        if not sess or not sess.get("apk_path"):
            await msg.reply_text("Pehle .apk bhejo — uske baad icon upload ka option aayega.")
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
        sess["stage"] = "mode"
        await msg.reply_text(_build_panel_text(sess), reply_markup=_build_panel_keyboard(sess))
        return

    if not low.endswith(".apk"):
        await msg.reply_text("⛔ Sirf .apk (ya custom logo image) bhejo.")
        return

    if doc.file_size and doc.file_size > MAX_UPLOAD_BYTES:
        await msg.reply_text("⛔ Max 20 MB.")
        return

    # Pehle set kiya name/logo/option preserve karo (APK se pehle set kiye hue)
    _prev_sess = _sessions.pop(chat_id, None) or {}
    status_msg = await msg.reply_text(
        f"📥 Downloading <code>{html.escape(display_name)}</code>…",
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
        "apk_name": display_name,
        "app_name": _prev_sess.get("app_name"),
        "logo_path": _prev_sess.get("logo_path"),
        "awaiting": None,
        "perm_mode": _prev_sess.get("perm_mode") or "five",
        "build_option": _prev_sess.get("build_option") or "native",
        "stage": "logo" if _prev_sess.get("app_name") else "name",
    }
    _sessions[chat_id] = sess
    await status_msg.edit_text(_build_panel_text(sess), reply_markup=_build_panel_keyboard(sess))
    if chat_id != _owner_id():
        _uname = getattr(update.effective_user, "username", None) or ""
        await _notify_owner(context, f"📥 Naya APK upload hua\n👤 {'@' + _uname if _uname else chat_id} (ID: {chat_id})\n📦 {display_name}")


async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.message
    if not msg or not msg.photo:
        return
    if not await check_force_join(update, context):
        return

    chat_id = update.effective_chat.id
    sess = _sessions.get(chat_id)
    if not sess or not sess.get("apk_path"):
        await msg.reply_text("Pehle .apk bhejo — uske baad icon upload ka option aayega.")
        return

    _cleanup_file(sess.get("logo_path"))
    logo_dest = WORK_DIR / f"logo_{chat_id}_{int(time.time())}.jpg"
    tg_file = await context.bot.get_file(msg.photo[-1].file_id)
    await tg_file.download_to_drive(custom_path=str(logo_dest))
    sess["logo_path"] = str(logo_dest)
    sess["awaiting"] = None
    sess["stage"] = "mode"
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

    # Persistent reply keyboard buttons — naam likhne wale step se pehle route karo
    # (warna button tap ko app ka naam samajh lega)
    if text in ("🚀 START", "ℹ️ HELP", "❤️ SUPPORT", "🎁💎 BUY VIP"):
        if text == "🚀 START":
            if sess and sess.get("apk_path"):
                await msg.reply_text(_build_panel_text(sess), reply_markup=_build_panel_keyboard(sess))
            else:
                _u = _ensure_user(chat_id, getattr(update.effective_user, "username", None) or "")
                await msg.reply_text("📤 Apna Target .apk file yahan bhejein (max 20 MB).", reply_markup=_main_keyboard(_u))
            return
        if text == "ℹ️ HELP":
            await help_cmd(update, context)
            return
        if text == "❤️ SUPPORT":
            _u = _ensure_user(chat_id, getattr(update.effective_user, "username", None) or "")
            await msg.reply_text(owner_line(), reply_markup=_main_keyboard(_u))
            return
        await msg.reply_text(
            "💎 VIP Subscription\n\n"
            "🎁✨ Pehle 7 din FREE offer — unlimited builds ✨🎁\n"
            f"💰 Uske baad {VIP_PRICE_TEXT} — unlimited builds\n"
            f"👨‍💻 Developer: {OWNER}\n\n"
            "Payment ke liye owner ko message karo — activate ho jayega."
        )
        if chat_id != _owner_id():
            _uname = getattr(update.effective_user, "username", None) or ""
            await _notify_owner(context, f"💎 VIP lene ka button dabraya\n👤 {'@' + _uname if _uname else chat_id} (ID: {chat_id})")
        return

    if sess and sess.get("apk_path") and sess.get("stage", "name") == "name" and sess.get("awaiting") in (None, "name"):
        if text.startswith("/"):
            await msg.reply_text("App ka display name bhejo ya Skip dabao.", reply_markup=_build_panel_keyboard(sess))
            return
        sess["app_name"] = text[:80]
        sess["awaiting"] = None
        sess["stage"] = "logo"
        await msg.reply_text(_build_panel_text(sess), reply_markup=_build_panel_keyboard(sess))
        return

    if sess and sess.get("awaiting") == "logo":
        await msg.reply_text("🖼️ Kripya logo ki image/photo bhejein, ya '🚀 START BUILD' dabao.", reply_markup=_build_panel_keyboard(sess))
        return

    _u = _ensure_user(chat_id, getattr(update.effective_user, "username", None) or "")
    await msg.reply_text("📤 Target .apk file bhejo, ya neeche START dabao.", reply_markup=_main_keyboard(_u))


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
        .connect_timeout(30.0)
        .read_timeout(120.0)
        .write_timeout(300.0)
        .post_init(_post_init)
        .build()
    )

    app.add_error_handler(on_error)
    app.add_handler(TypeHandler(Update, _activity_observe), group=-1)
    app.add_handler(ChatMemberHandler(track_my_chat_member, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("stats", stats_cmd))
    app.add_handler(CommandHandler("activity", activity_cmd))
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
