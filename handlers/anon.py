"""Step 4: personal anonymous links (/mylink). Anyone who opens t.me/<bot>?start=<code>
can message the link owner anonymously; the owner can reply, block or report."""
from telegram import Update
from telegram.error import TelegramError
from telegram.ext import CallbackQueryHandler, CommandHandler, ContextTypes, filters

import config
import db
import keyboards as kb
import logs
import texts
from handlers import router
from utils import esc, quote, respond, safe_send, shorten


def _link(context, code: str) -> str:
    return f"https://t.me/{context.bot.username}?start={code}"


# ---------------------------------------------------------------- link owner

@router.on_menu("mylink")
async def mylink_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    link = _link(context, db.get_or_create_link(uid))
    paused = db.is_paused(uid)
    text = texts.MYLINK.format(link=esc(link), received=db.user_counts(uid)["received"],
                               status="⏸ paused" if paused else "🟢 open")
    await respond(update, text, kb.mylink(link, paused))


async def resetlink_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db.reset_link(update.effective_user.id)
    await update.effective_message.reply_text("🔄 New link created — the old one no longer works.")
    await mylink_cmd(update, context)


async def pause_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    db.set_paused(uid, not db.is_paused(uid))
    await mylink_cmd(update, context)


async def inbox_settings_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    uid = query.from_user.id
    if query.data == "inbox:toggle":
        paused = not db.is_paused(uid)
        db.set_paused(uid, paused)
        await query.answer("⏸ Inbox paused" if paused else "▶️ Inbox open again")
    else:  # inbox:reset
        db.reset_link(uid)
        await query.answer("🔄 New link created — the old one no longer works.", show_alert=True)
    await mylink_cmd(update, context)


# ---------------------------------------------------------------- sender opens a link

@router.on_deep_link
async def open_link(update: Update, context: ContextTypes.DEFAULT_TYPE, code: str):
    if code.startswith("cr-") and code[3:].isdigit():   # "💌 Reply to author" on a channel post
        return await _reply_to_confession(update, context, int(code[3:]))
    owner = db.link_owner(code)
    if owner is None:
        return await respond(update, "😕 <b>This link doesn't work</b>\n\nIt's invalid or was reset.",
                             kb.home())
    if owner == update.effective_user.id:
        return await respond(update, "😄 <b>That's your own link!</b>\n\nShare it so others can "
                                     "message you.", kb.after_send(None))
    await _start_writing(update, context, owner)


async def _start_writing(update, context, owner: int, confession=None):
    if db.is_paused(owner):
        return await respond(update, "⏸ This person isn't receiving messages right now.", kb.home())
    if confession:
        router.set_state(context, "anon", owner, confession["id"])
        return await respond(update,
                             f"💌 <b>Reply to the author of Confession #{confession['public_no']}</b>\n"
                             f"{quote(confession['text'], 300)}\n"
                             "Type your message. They won't see who you are.\n\n"
                             "<i>Be kind — they can block and report you, and the Avalon admin "
                             "can see who sent it.</i>", kb.cancel())
    router.set_state(context, "anon", owner)
    await respond(update, texts.ANON_PROMPT, kb.cancel())


async def _reply_to_confession(update, context, cid: int):
    c = db.get_confession(cid)
    if not c or c["status"] != "approved":
        return await respond(update, "😕 This confession is no longer available.", kb.home())
    if c["user_id"] == update.effective_user.id:
        return await respond(update, "😄 That's your own confession!", kb.home())
    await _start_writing(update, context, c["user_id"], confession=c)


async def reply_confession_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """💌 Reply to author button in the in-bot reader."""
    await update.callback_query.answer()
    await _reply_to_confession(update, context, int(update.callback_query.data.split(":")[1]))


async def again_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    m = db.get_message(int(query.data.split(":")[2]))
    if not m or m["sender_id"] != query.from_user.id:
        return await query.answer("Not available.", show_alert=True)
    await query.answer()
    c = db.get_confession(m["confession_id"]) if m["confession_id"] else None
    await _start_writing(update, context, m["recipient_id"], confession=c)


@router.on_state("anon")
async def got_anon(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str, owner: int,
                   confession_id: int | None = None):
    c = db.get_confession(confession_id) if confession_id else None
    await _deliver(update, context, text, recipient=owner, reply_to=None, confession=c)


@router.on_state("reply")
async def got_reply(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str, mid: int):
    original = db.get_message(mid)
    if not original or original["recipient_id"] != update.effective_user.id:
        router.clear_state(context)
        return await update.message.reply_text("This conversation is no longer available.")
    await _deliver(update, context, text, recipient=original["sender_id"], reply_to=original)


async def _deliver(update, context, text: str, recipient: int, reply_to, confession=None):
    uid = update.effective_user.id
    text = text.strip()
    if len(text) > config.MAX_LEN:
        return await update.message.reply_text(
            f"Too long ({len(text)}/{config.MAX_LEN}). Shorten it and send again.",
            reply_markup=kb.cancel())
    if db.count_recent_messages(uid, recipient, db.now() - 3600) >= config.ANON_PER_HOUR:
        router.clear_state(context)
        return await respond(update, "⏳ <b>Slow down</b>\n\nYou've sent a lot of messages to this "
                                     "person. Try again later.", kb.home())
    if reply_to is None and db.is_paused(recipient):
        router.clear_state(context)
        return await respond(update, "⏸ This person isn't receiving messages right now.", kb.home())

    router.clear_state(context)
    mid = db.add_message(uid, recipient, text, reply_to["id"] if reply_to else None,
                         confession["id"] if confession else None)
    blocked = db.is_blocked(recipient, uid)

    status = "🚫 blocked — not delivered" if blocked else "delivered"
    if not blocked:
        if reply_to:
            header = f"💬 <b>New reply</b>\n<i>to: “{esc(shorten(reply_to['text'], 80))}”</i>\n\n"
        elif confession:
            header = (f"💌 <b>Someone replied to your Confession #{confession['public_no']}</b>\n"
                      f"<i>“{esc(shorten(confession['text'], 80))}”</i>\n\n")
        else:
            header = "📩 <b>New anonymous message</b>\n\n"
        sent = await safe_send(context.bot, recipient, header + quote(text),
                               reply_markup=kb.inbox(mid))
        if sent:
            db.set_delivered(mid, sent.message_id)
        else:
            status = "⚠️ failed — recipient stopped the bot"

    kind = ("Reply" if reply_to else
            f"Reply to Confession #{confession['public_no']}" if confession else "Anonymous message")
    await logs.send(context.bot, "inbox",
                    f"📩 <b>{kind}</b> · m{mid} · {status}\n"
                    f"from {logs.who(uid)}\nto {logs.who(recipient)}\n\n{quote(text)}")

    if status.startswith("⚠️"):
        return await respond(update, "😕 Couldn't deliver — they may have stopped the bot.",
                             kb.home())
    # Blocked senders see the normal confirmation, so they don't know they're blocked.
    await respond(update, "✅ <b>Sent anonymously!</b>\n\n<i>Changed your mind? You can unsend it "
                          "for the next 48 hours.</i>", kb.after_send(mid, again=not reply_to))


UNSEND_WINDOW = 48 * 3600   # Telegram only lets bots delete messages for 48 hours


async def unsend_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    m = db.get_message(int(query.data.split(":")[1]))
    if not m or m["sender_id"] != query.from_user.id:
        return await query.answer("Not available.", show_alert=True)
    if m["unsent"]:
        return await query.answer("Already unsent.", show_alert=True)
    if db.now() - m["created_at"] > UNSEND_WINDOW:
        return await query.answer("⏳ Too late — messages can only be unsent within 48 hours.",
                                  show_alert=True)
    if m["delivered_msg_id"]:
        try:
            await context.bot.delete_message(m["recipient_id"], m["delivered_msg_id"])
        except TelegramError:
            try:
                await context.bot.edit_message_text("↩️ <i>This message was unsent.</i>",
                                                    chat_id=m["recipient_id"],
                                                    message_id=m["delivered_msg_id"], parse_mode="HTML")
            except TelegramError:
                pass
    db.mark_unsent(m["id"])
    await logs.send(context.bot, "inbox", f"↩️ <b>Unsent</b> m{m['id']} by {logs.who(m['sender_id'])}")
    await query.answer("↩️ Unsent")
    await respond(update, "↩️ <b>Message unsent.</b>\n\nIt was removed from their chat.", kb.home())


# ---------------------------------------------------------------- buttons under a received message

async def inbox_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """am:reply / am:block / am:unblock / am:report : <message id>"""
    query = update.callback_query
    _, action, mid = query.data.split(":")
    m = db.get_message(int(mid))
    uid = query.from_user.id
    if not m or m["recipient_id"] != uid or m["unsent"]:
        return await query.answer("Not available.", show_alert=True)

    if action == "reply":
        router.set_state(context, "reply", m["id"])
        await query.answer()
        await query.message.reply_text("✍️ <b>Write your reply</b>\n\nIt stays anonymous.",
                                       parse_mode="HTML", reply_markup=kb.cancel())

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
                        f"🚩 <b>Reported anonymous message</b> · m{m['id']}\n\n{quote(m['text'])}",
                        reply_markup=kb.message_report(m["id"]))
        await logs.send(context.bot, "mod",
                        f"🚩 <b>Message report</b> m{m['id']}\nsender {logs.who(m['sender_id'])}\n"
                        f"by {logs.who(uid)}")
        await query.answer("🚩 Reported to the moderators. You can also block them.",
                           show_alert=True)


def register(app):
    private = filters.ChatType.PRIVATE
    app.add_handler(CommandHandler("mylink", mylink_cmd, filters=private))
    app.add_handler(CommandHandler("resetlink", resetlink_cmd, filters=private))
    app.add_handler(CommandHandler("pause", pause_cmd, filters=private))
    app.add_handler(CallbackQueryHandler(inbox_settings_cb, pattern=r"^inbox:(toggle|reset)$"))
    app.add_handler(CallbackQueryHandler(again_cb, pattern=r"^anon:again:\d+$"))
    app.add_handler(CallbackQueryHandler(reply_confession_cb, pattern=r"^cr:\d+$"))
    app.add_handler(CallbackQueryHandler(unsend_cb, pattern=r"^un:\d+$"))
    app.add_handler(CallbackQueryHandler(inbox_cb, pattern=r"^am:(reply|block|unblock|report):\d+$"))
