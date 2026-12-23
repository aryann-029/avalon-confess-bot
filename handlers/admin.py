"""Step 5: moderator tools — /stats, /ban, /unban and the 'Ban sender' button.

No moderator tool reveals who anyone is. Refer to people by what you see; the bot looks
up the account internally:
  c42         -> author of confession ID 42
  m17         -> sender of anonymous message m17
  u-3f9a2c1b  -> anonymous code from older (v4) log messages
  123456789   -> a Telegram user ID (OWNER only — moderators never see IDs)
Owner-only tools (identities, conversations, log checks) live in handlers/owner.py.
"""
from telegram import Update
from telegram.ext import CallbackQueryHandler, CommandHandler, ContextTypes

import config
import db
import logs
from utils import esc, mark_done

USAGE = "Usage: /ban c42 (confession ID) or /ban m17 (message)"


def _is_admin(update: Update) -> bool:
    return update.effective_user.id in config.ADMIN_IDS


def _resolve(ref: str, owner: bool = False) -> int | None:
    ref = ref.lower().lstrip("#")
    if ref.isdigit():
        return int(ref) if owner else None
    if ref.startswith("u-"):
        return next((uid for uid in db.all_user_ids() if logs.ref(uid) == ref), None)
    if len(ref) < 2 or not ref[1:].isdigit():
        return None
    if ref[0] == "c":
        row = db.get_confession(int(ref[1:]))
        return row["user_id"] if row else None
    if ref[0] == "m":
        row = db.get_message(int(ref[1:]))
        return row["sender_id"] if row else None
    return None


async def _set_ban(update: Update, context: ContextTypes.DEFAULT_TYPE, banned: bool):
    if not _is_admin(update):
        return
    if not context.args:
        return await update.effective_message.reply_text(USAGE)
    user_id = _resolve(context.args[0], owner=update.effective_user.id == config.OWNER_ID)
    if user_id is None:
        return await update.effective_message.reply_text("Not found. " + USAGE)
    if user_id in config.ADMIN_IDS:
        return await update.effective_message.reply_text("That's a moderator 🙂")
    db.set_ban(user_id, banned)
    action = "🔨 Banned" if banned else "✅ Unbanned"
    # reply in the chat without identity (mods may be here); full details go to the mod log
    await update.effective_message.reply_text(f"{action} the person behind {context.args[0]}.")
    await logs.send(context.bot, "mod", f"{action} {logs.who(user_id)} (via {esc(context.args[0])})\n"
                                        f"by {logs.who(update.effective_user.id)}")


async def ban_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _set_ban(update, context, True)


async def unban_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _set_ban(update, context, False)


async def stats_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _is_admin(update):
        return
    s = db.stats()
    await update.effective_message.reply_text(
        "📊 <b>Avalon stats</b>\n\n"
        f"👥 Users: {s['users']} (banned: {s['banned']})\n\n"
        f"🤫 Confessions\n"
        f"   ⏳ pending: {s.get('conf_pending', 0)}"
        + (" — /pending to review them" if s.get("conf_pending") else "") + "\n"
        f"   ✅ posted: {s.get('conf_approved', 0)}\n"
        f"   ❌ rejected: {s.get('conf_rejected', 0)}\n"
        f"   🚫 removed: {s.get('conf_removed', 0)}\n"
        f"   🗑 deleted by author: {s.get('conf_deleted', 0)}\n\n"
        f"🔗 Active links: {s['links']}\n"
        f"📩 Anonymous messages: {s['messages']} (last 24h: {s['messages_24h']})",
        parse_mode="HTML",
    )


async def ban_sender_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query.from_user.id not in config.ADMIN_IDS:
        return await query.answer("Admins only.", show_alert=True)
    m = db.get_message(int(query.data.split(":")[2]))
    if not m:
        return await query.answer("Message not found.", show_alert=True)
    db.set_ban(m["sender_id"], True)
    await query.answer("🔨 Sender banned.")
    await mark_done(query, f"🔨 Sender banned by {esc(query.from_user.first_name)}")
    await logs.send(context.bot, "mod", f"🔨 <b>Banned</b> sender of m{m['id']}: "
                                        f"{logs.who(m['sender_id'])}\n"
                                        f"by {logs.who(query.from_user.id)}")


def register(app):
    app.add_handler(CommandHandler("ban", ban_cmd))
    app.add_handler(CommandHandler("unban", unban_cmd))
    app.add_handler(CommandHandler("stats", stats_cmd))
    app.add_handler(CallbackQueryHandler(ban_sender_cb, pattern=r"^adm:banm:\d+$"))
