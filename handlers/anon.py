"""Step 4: personal anonymous links (/mylink). Anyone who opens t.me/<bot>?start=<code>
can message the link owner anonymously; the owner can reply, block or report."""
from telegram import LinkPreviewOptions, Update
from telegram.ext import CallbackQueryHandler, CommandHandler, ContextTypes, filters

import config
import db
import keyboards as kb
import texts
from handlers import router
from utils import HTML, esc, safe_send, shorten

NO_PREVIEW = LinkPreviewOptions(is_disabled=True)


def _link(context, code: str) -> str:
    return f"https://t.me/{context.bot.username}?start={code}"


def _mylink_text(context, user_id: int) -> tuple[str, object]:
    link = _link(context, db.get_or_create_link(user_id))
    paused = db.is_paused(user_id)
    text = texts.MYLINK.format(link=esc(link),
                               status="⏸ paused" if paused else "🟢 receiving messages")
    return text, kb.mylink(link, paused)


# ---------------------------------------------------------------- link owner

@router.on_menu("mylink")
async def mylink_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text, markup = _mylink_text(context, update.effective_user.id)
    await update.effective_message.reply_text(text, parse_mode=HTML, reply_markup=markup,
                                              link_preview_options=NO_PREVIEW)


async def resetlink_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db.reset_link(update.effective_user.id)
    await update.effective_message.reply_text("🔄 New link created — the old one no longer works.")
    await mylink_cmd(update, context)


async def pause_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    paused = not db.is_paused(uid)
    db.set_paused(uid, paused)
    await update.effective_message.reply_text(
        "⏸ Inbox paused — nobody can message you through your link." if paused
        else "▶️ Inbox resumed — you're receiving messages again.")


async def inbox_settings_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    uid = query.from_user.id
    if query.data == "inbox:toggle":
        paused = not db.is_paused(uid)
        db.set_paused(uid, paused)
        await query.answer("⏸ Inbox paused" if paused else "▶️ Inbox resumed")
    else:  # inbox:reset
        db.reset_link(uid)
        await query.answer("🔄 New link created — the old one no longer works.", show_alert=True)
    text, markup = _mylink_text(context, uid)
    await query.edit_message_text(text, parse_mode=HTML, reply_markup=markup,
                                  link_preview_options=NO_PREVIEW)


# ---------------------------------------------------------------- sender opens a link

@router.on_deep_link
async def open_link(update: Update, context: ContextTypes.DEFAULT_TYPE, code: str):
    msg = update.effective_message
    owner = db.link_owner(code)
    if owner is None:
        return await msg.reply_text("😕 This link is invalid or was reset.",
                                    reply_markup=kb.main_menu())
    if owner == update.effective_user.id:
        return await msg.reply_text("😄 That's your own link! Share it so others can message you.")
    await _start_writing(update, context, owner)


async def _start_writing(update, context, owner: int):
    if db.is_paused(owner):
        return await update.effective_message.reply_text(
            "⏸ This person isn't receiving messages right now.")
    router.set_state(context, "anon", owner)
    await update.effective_message.reply_text(texts.ANON_PROMPT, parse_mode=HTML,
                                              reply_markup=kb.cancel())


async def again_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    m = db.get_message(int(query.data.split(":")[2]))
    if not m or m["sender_id"] != query.from_user.id:
        return await query.answer("Not available.", show_alert=True)
    await query.answer()
    await _start_writing(update, context, m["recipient_id"])


@router.on_state("anon")
async def got_anon(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str, owner: int):
    await _deliver(update, context, text, recipient=owner, reply_to=None)


@router.on_state("reply")
async def got_reply(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str, mid: int):
    original = db.get_message(mid)
    if not original or original["recipient_id"] != update.effective_user.id:
        router.clear_state(context)
        return await update.message.reply_text("This conversation is no longer available.")
    await _deliver(update, context, text, recipient=original["sender_id"], reply_to=original)


async def _deliver(update, context, text: str, recipient: int, reply_to):
    uid = update.effective_user.id
    text = text.strip()
    if len(text) > config.MAX_LEN:
        return await update.message.reply_text(
            f"Too long ({len(text)}/{config.MAX_LEN}). Shorten it and send again.",
            reply_markup=kb.cancel())
    if db.count_recent_messages(uid, recipient, db.now() - 3600) >= config.ANON_PER_HOUR:
        router.clear_state(context)
        return await update.message.reply_text("⏳ Slow down — you've sent a lot. Try again later.")
    if reply_to is None and db.is_paused(recipient):
        router.clear_state(context)
        return await update.message.reply_text("⏸ This person isn't receiving messages right now.")

    router.clear_state(context)
    mid = db.add_message(uid, recipient, text, reply_to["id"] if reply_to else None)

    # Blocked senders get the normal "sent" reply, but nothing is delivered.
    if not db.is_blocked(recipient, uid):
        if reply_to:
            header = f"💬 <b>New reply</b>\n<i>To: “{esc(shorten(reply_to['text'], 80))}”</i>\n\n"
        else:
            header = "📩 <b>New anonymous message</b>\n\n"
        sent = await safe_send(context.bot, recipient, header + esc(text),
                               reply_markup=kb.inbox(mid))
        if not sent:
            return await update.message.reply_text(
                "😕 Couldn't deliver — they may have stopped the bot.")

    await update.message.reply_text("✅ Sent anonymously!",
                                    reply_markup=kb.after_send(None if reply_to else mid))


# ---------------------------------------------------------------- buttons under a received message

async def inbox_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """am:reply / am:block / am:unblock / am:report : <message id>"""
    query = update.callback_query
    _, action, mid = query.data.split(":")
    m = db.get_message(int(mid))
    uid = query.from_user.id
    if not m or m["recipient_id"] != uid:
        return await query.answer("Not available.", show_alert=True)

    if action == "reply":
        router.set_state(context, "reply", m["id"])
        await query.answer()
        await query.message.reply_text("✍️ Write your reply — it stays anonymous.",
                                       reply_markup=kb.cancel())

    elif action == "block":
        db.block(uid, m["sender_id"])
        await query.answer("🚫 Blocked. You won't get messages from this person again.",
                           show_alert=True)
        await query.edit_message_reply_markup(kb.inbox(m["id"], blocked=True))

    elif action == "unblock":
        db.unblock(uid, m["sender_id"])
        await query.answer("✅ Unblocked.")
        await query.edit_message_reply_markup(kb.inbox(m["id"]))

    elif action == "report":
        if not db.mark_reported(m["id"]):
            return await query.answer("Already reported.", show_alert=True)
        await safe_send(context.bot, config.ADMIN_CHAT_ID,
                        f"🚩 <b>Reported anonymous message</b> (m{m['id']})\n\n{esc(m['text'])}",
                        reply_markup=kb.message_report(m["id"]))
        await query.answer("🚩 Reported to the moderators. You can also block them.",
                           show_alert=True)


def register(app):
    private = filters.ChatType.PRIVATE
    app.add_handler(CommandHandler("mylink", mylink_cmd, filters=private))
    app.add_handler(CommandHandler("resetlink", resetlink_cmd, filters=private))
    app.add_handler(CommandHandler("pause", pause_cmd, filters=private))
    app.add_handler(CallbackQueryHandler(inbox_settings_cb, pattern=r"^inbox:(toggle|reset)$"))
    app.add_handler(CallbackQueryHandler(again_cb, pattern=r"^anon:again:\d+$"))
    app.add_handler(CallbackQueryHandler(inbox_cb, pattern=r"^am:(reply|block|unblock|report):\d+$"))
