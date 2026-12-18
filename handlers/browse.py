"""Step 3: read confessions page by page, search, and manage your own (/mine, /delete)."""
import random

from telegram import Update
from telegram.ext import CallbackQueryHandler, CommandHandler, ContextTypes, filters

import db
import keyboards as kb
import logs
import moods
from handlers import router
from utils import ago, esc, fmt_confession, quote, remove_from_channel, respond, shorten

STATUS = {"pending": "⏳ Pending", "approved": "✅ Posted", "rejected": "❌ Rejected",
          "removed": "🚫 Removed"}


async def show_page(update: Update, offset: int | None, mood: str | None = None):
    """One confession per screen with Newer / Older buttons. offset None = random."""
    mood = mood if mood in moods.MOODS else None
    total = db.approved_count(mood)
    if total == 0:
        where = f" in {moods.label(mood)}" if mood else ""
        return await respond(update, f"🌙 <b>It's quiet here{where}</b>\n\nNo confessions yet — "
                                     f"yours could be the first.",
                             kb.empty_feed())
    offset = random.randrange(total) if offset is None else max(0, min(offset, total - 1))
    c = db.approved_at(offset, mood)
    if c is None:                               # removed a moment ago: show the newest instead
        c, offset = db.approved_at(0, mood), 0
        if c is None:
            return await respond(update, "🌙 <b>It's quiet here</b>", kb.empty_feed())
    await respond(update,
                  f"{fmt_confession(c['public_no'], c['text'], c['mood'])}\n"
                  f"<i>🕒 {ago(c['created_at'])}</i>",
                  kb.browse(offset, total, c["id"], mood))


@router.on_menu("latest")
async def latest_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await show_page(update, 0)


@router.on_menu("random")
async def random_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await show_page(update, None)


async def browse_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    router.clear_state(context)
    if query.data == "brmoods":
        return await respond(update, "🎭 <b>Browse by mood</b>\n\nWhat do you feel like reading?",
                             kb.browse_moods())
    _, arg, *rest = query.data.split(":")
    await show_page(update, None if arg == "rand" else int(arg), rest[0] if rest else None)


# ---------------------------------------------------------------- search

@router.on_menu("search")
async def search_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = " ".join(context.args or []).strip()
    if query:
        return await _do_search(update, query)
    router.set_state(context, "search")
    await respond(update, "🔍 <b>Search confessions</b>\n\nType a word or phrase.", kb.cancel())


@router.on_state("search")
async def got_search(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str):
    router.clear_state(context)
    await _do_search(update, text.strip())


async def _do_search(update: Update, query: str):
    if len(query) < 3:
        return await respond(update, "🔍 Search needs at least 3 characters.", kb.search_done())
    rows = db.search(query, 8)
    if not rows:
        return await respond(update, f"🔍 Nothing found for “{esc(query)}”.", kb.search_done())
    items = "\n\n".join(f"<b>#{c['public_no']}</b> {moods.label(c['mood'])} · <i>{ago(c['created_at'])}</i>\n"
                        f"{quote(c['text'], 300)}" for c in rows)
    await respond(update, f"🔍 <b>{len(rows)} result(s) for “{esc(query)}”</b>\n\n{items}",
                  kb.search_done())


# ---------------------------------------------------------------- your confessions

@router.on_menu("mine")
async def mine_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    rows = db.user_confessions(update.effective_user.id, 10)
    if not rows:
        return await respond(update, "📂 <b>Your confessions</b>\n\nNothing here yet.",
                             kb.mine([]))
    lines = []
    for c in rows:
        label = f"#{c['public_no']}" if c["public_no"] else f"ID {c['id']}"
        lines.append(f"{STATUS.get(c['status'], c['status'])} · <b>{label}</b>\n"
                     f"<i>{esc(shorten(c['text'], 70))}</i>")
    await respond(update, "📂 <b>Your confessions</b> · only you can see this\n\n" +
                  "\n\n".join(lines), kb.mine(rows))


async def delete_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await mine_cmd(update, context)


async def delete_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    action, cid = query.data.split(":")
    c = db.get_confession(int(cid))
    if not c or c["user_id"] != query.from_user.id or c["status"] not in ("pending", "approved"):
        return await query.answer("You can't delete this one.", show_alert=True)

    label = f"#{c['public_no']}" if c["public_no"] else f"ID {c['id']}"
    if action == "del":
        await query.answer()
        return await respond(update, f"🗑 <b>Delete {label}?</b>\n\n{quote(c['text'], 300)}\n\n"
                                     "This removes it from the channel too.",
                             kb.confirm_delete(c["id"]))

    # delok
    if c["status"] == "approved":
        await remove_from_channel(context.bot, c)
    db.set_status(c["id"], "deleted")
    await logs.send(context.bot, "confessions",
                    f"🗑 <b>Deleted by author</b> · {label} (ID {c['id']})\n🕒 {logs.stamp()}\n"
                    f"✍️ {logs.who(c['user_id'])}\n\n{quote(c['text'], 500)}")
    await query.answer("🗑 Deleted")
    await mine_cmd(update, context)


def register(app):
    private = filters.ChatType.PRIVATE
    app.add_handler(CommandHandler("random", random_cmd, filters=private))
    app.add_handler(CommandHandler("latest", latest_cmd, filters=private))
    app.add_handler(CommandHandler("search", search_cmd, filters=private))
    app.add_handler(CommandHandler("mine", mine_cmd, filters=private))
    app.add_handler(CommandHandler("delete", delete_cmd, filters=private))
    app.add_handler(CallbackQueryHandler(browse_cb, pattern=r"^(br:(\d+|rand)(:[a-z]+)?|brmoods)$"))
    app.add_handler(CallbackQueryHandler(delete_cb, pattern=r"^(del|delok):\d+$"))
