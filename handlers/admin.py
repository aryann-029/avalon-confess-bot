"""Step 5: moderator tools — /stats, /ban, /unban, /whois and the 'Ban sender' button.

The mod group never shows who anyone is; identities only appear in the log groups
(owner only). Refer to people by what you see:
  c42  -> author of confession ID 42
  m17  -> sender of anonymous message m17
  123456789 -> a Telegram user ID (shown in the logs)
"""
from telegram import Update
from telegram.ext import CallbackQueryHandler, CommandHandler, ContextTypes

import config
import db
import logs
from utils import esc, mark_done

USAGE = "Usage: /ban c42 (confession ID), /ban m17 (message) or /ban 123456789 (user ID)"


def _is_admin(update: Update) -> bool:
    return update.effective_user.id in config.ADMIN_IDS


def _resolve(ref: str) -> int | None:
    ref = ref.lower().lstrip("#")
    if ref.isdigit():
        return int(ref)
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
    user_id = _resolve(context.args[0])
    if user_id is None:
        return await update.effective_message.reply_text("Not found. " + USAGE)
    if user_id in config.ADMIN_IDS:
        return await update.effective_message.reply_text("That's a moderator 🙂")
    db.set_ban(user_id, banned)
    action = "🔨 Banned" if banned else "✅ Unbanned"
    # reply in the chat without identity (mods may be here); full details go to the mod log
    await update.effective_message.reply_text(f"{action} the person behind {context.args[0]}.")
    await logs.send(context.bot, "mod", f"{action} {logs.who(user_id)} (via {esc(context.args[0])})\n"
                                        f"by {logs.who_tg(update.effective_user)}")


async def ban_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _set_ban(update, context, True)


async def unban_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _set_ban(update, context, False)


async def whois_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Reveals identity, so it only works inside the log chats (owner only), never the mod group."""
    if not _is_admin(update):
        return
    if update.effective_chat.id not in {c for c in config.LOG_TARGETS.values() if c}:
        return await update.effective_message.reply_text("🔒 /whois only works in the log groups.")
    user_id = _resolve(context.args[0]) if context.args else None
    if user_id is None:
        return await update.effective_message.reply_text("Usage: /whois c42 or /whois m17")
    status = "🚫 banned" if db.is_banned(user_id) else "✅ active"
    await update.effective_message.reply_text(f"👤 {logs.who(user_id)}\nStatus: {status}",
                                              parse_mode="HTML")


async def stats_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _is_admin(update):
        return
    s = db.stats()
    await update.effective_message.reply_text(
        "📊 <b>Avalon stats</b>\n\n"
        f"👥 Users: {s['users']} (banned: {s['banned']})\n\n"
        f"🤫 Confessions\n"
        f"   ⏳ pending: {s.get('conf_pending', 0)}\n"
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
                                        f"{logs.who(m['sender_id'])}\nby {logs.who_tg(query.from_user)}")


def register(app):
    app.add_handler(CommandHandler("ban", ban_cmd))
    app.add_handler(CommandHandler("unban", unban_cmd))
    app.add_handler(CommandHandler("stats", stats_cmd))
    app.add_handler(CommandHandler("whois", whois_cmd))
    app.add_handler(CallbackQueryHandler(ban_sender_cb, pattern=r"^adm:banm:\d+$"))
