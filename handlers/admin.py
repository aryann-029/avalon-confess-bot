"""Step 5: moderator tools — /stats, /ban, /unban and the 'Ban sender' button on reports.

Moderators never see user IDs. They ban by what they *can* see:
  /ban c42  -> author of confession ID 42 (the ID shown in the review queue)
  /ban m17  -> sender of anonymous message m17 (shown on message reports)
"""
from telegram import Update
from telegram.ext import CallbackQueryHandler, CommandHandler, ContextTypes

import config
import db
from utils import esc, mark_done

USAGE = "Usage: /ban c42 (confession ID) or /ban m17 (reported message)"


def _is_admin(update: Update) -> bool:
    return update.effective_user.id in config.ADMIN_IDS


def _resolve(ref: str) -> int | None:
    ref = ref.lower().lstrip("#")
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
    await update.effective_message.reply_text(
        f"🔨 Banned the author of {context.args[0]}." if banned
        else f"✅ Unbanned the author of {context.args[0]}.")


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


def register(app):
    app.add_handler(CommandHandler("ban", ban_cmd))
    app.add_handler(CommandHandler("unban", unban_cmd))
    app.add_handler(CommandHandler("stats", stats_cmd))
    app.add_handler(CallbackQueryHandler(ban_sender_cb, pattern=r"^adm:banm:\d+$"))
