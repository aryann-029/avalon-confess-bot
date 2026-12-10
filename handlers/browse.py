"""Step 3: /random, /latest, /search, /mine, /delete."""
from telegram import Update
from telegram.ext import CallbackQueryHandler, CommandHandler, ContextTypes, filters

import db
import keyboards as kb
from handlers import router
from utils import HTML, esc, fmt_confession, remove_from_channel, shorten

STATUS_ICON = {"pending": "⏳", "approved": "✅", "rejected": "❌", "removed": "🚫"}
SEP = "\n\n━━━━━━━━━━\n\n"


@router.on_menu("random")
async def random_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    c = db.random_approved()
    if not c:
        return await update.effective_message.reply_text("No confessions yet — be the first! /confess")
    await update.effective_message.reply_text(fmt_confession(c["public_no"], c["text"]),
                                              parse_mode=HTML, reply_markup=kb.random_again())


@router.on_menu("latest")
async def latest_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    rows = db.latest(5)
    if not rows:
        return await update.effective_message.reply_text("No confessions yet — be the first! /confess")
    await update.effective_message.reply_text(
        SEP.join(fmt_confession(c["public_no"], shorten(c["text"], 600)) for c in rows),
        parse_mode=HTML)


@router.on_menu("search")
async def search_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = " ".join(context.args or []).strip()
    if query:
        return await _do_search(update, query)
    router.set_state(context, "search")
    await update.effective_message.reply_text("🔍 What should I search for?", reply_markup=kb.cancel())


@router.on_state("search")
async def got_search(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str):
    router.clear_state(context)
    await _do_search(update, text.strip())


async def _do_search(update: Update, query: str):
    if len(query) < 3:
        return await update.effective_message.reply_text("Search needs at least 3 characters.")
    rows = db.search(query, 5)
    if not rows:
        return await update.effective_message.reply_text(f"Nothing found for “{query}”.")
    await update.effective_message.reply_text(
        f"🔍 Results for “{esc(query)}”" + SEP +
        SEP.join(fmt_confession(c["public_no"], shorten(c["text"], 500)) for c in rows),
        parse_mode=HTML)


@router.on_menu("mine")
async def mine_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    rows = db.user_confessions(update.effective_user.id, 10)
    if not rows:
        return await update.effective_message.reply_text("You haven't confessed anything yet. /confess")
    lines = []
    for c in rows:
        label = f"#{c['public_no']}" if c["public_no"] else f"ID {c['id']}"
        lines.append(f"{STATUS_ICON.get(c['status'], '•')} <b>{label}</b> — {esc(shorten(c['text'], 60))}")
    await update.effective_message.reply_text(
        "📂 <b>Your confessions</b> (only you can see this)\n\n" + "\n".join(lines) +
        "\n\n⏳ pending  ✅ posted  ❌ rejected  🚫 removed",
        parse_mode=HTML, reply_markup=kb.mine(rows))


async def delete_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text("Pick the confession to delete 👇")
    await mine_cmd(update, context)


async def delete_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query.data == "delno":
        await query.answer("Kept 👍")
        return await query.edit_message_reply_markup(None)

    action, cid = query.data.split(":")
    c = db.get_confession(int(cid))
    if not c or c["user_id"] != query.from_user.id or c["status"] not in ("pending", "approved"):
        return await query.answer("You can't delete this one.", show_alert=True)

    if action == "del":
        await query.answer()
        return await query.edit_message_reply_markup(kb.confirm_delete(c["id"]))

    # delok
    if c["status"] == "approved":
        await remove_from_channel(context.bot, c)
    db.set_status(c["id"], "deleted")
    await query.answer("🗑 Deleted.")
    await query.edit_message_text("🗑 Your confession was deleted.")


def register(app):
    private = filters.ChatType.PRIVATE
    app.add_handler(CommandHandler("random", random_cmd, filters=private))
    app.add_handler(CommandHandler("latest", latest_cmd, filters=private))
    app.add_handler(CommandHandler("search", search_cmd, filters=private))
    app.add_handler(CommandHandler("mine", mine_cmd, filters=private))
    app.add_handler(CommandHandler("delete", delete_cmd, filters=private))
    app.add_handler(CallbackQueryHandler(delete_cb, pattern=r"^(del:\d+|delok:\d+|delno)$"))
