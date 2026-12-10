"""Step 2: /confess -> preview -> admin review -> channel post, plus reports on channel posts."""
import logging
import math

from telegram import Update
from telegram.error import TelegramError
from telegram.ext import CallbackQueryHandler, CommandHandler, ContextTypes, filters

import config
import db
import keyboards as kb
import texts
from handlers import router
from utils import HTML, esc, fmt_confession, mark_done, post_url, remove_from_channel, safe_send

log = logging.getLogger(__name__)


def cooldown_left(user_id: int) -> int:
    last = db.last_confession_time(user_id)
    return 0 if not last else max(0, last + config.CONFESS_COOLDOWN - db.now())


# ---------------------------------------------------------------- user side

@router.on_menu("confess")
async def confess_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    left = cooldown_left(update.effective_user.id)
    if left:
        return await update.effective_message.reply_text(
            f"⏳ You can confess again in {math.ceil(left / 60)} min.")
    router.set_state(context, "confess")
    await update.effective_message.reply_text(
        texts.CONFESS_PROMPT.format(min=config.MIN_LEN, max=config.MAX_LEN),
        parse_mode=HTML, reply_markup=kb.cancel())


@router.on_state("confess")
async def got_confession(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str):
    text = text.strip()
    if len(text) < config.MIN_LEN:
        return await update.message.reply_text(
            f"Too short — write at least {config.MIN_LEN} characters.", reply_markup=kb.cancel())
    if len(text) > config.MAX_LEN:
        return await update.message.reply_text(
            f"Too long ({len(text)}/{config.MAX_LEN}). Shorten it and send again.",
            reply_markup=kb.cancel())
    router.clear_state(context)
    context.user_data["draft"] = text
    await update.message.reply_text(
        f"👀 <b>Preview</b>\n\n{esc(text)}\n\nSend it for review?",
        parse_mode=HTML, reply_markup=kb.confirm_confession())


async def confirm_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query.data == "cf:cancel":
        context.user_data.pop("draft", None)
        await query.answer()
        return await query.edit_message_text("🗑 Confession discarded.")

    text = context.user_data.pop("draft", None)
    if not text:
        return await query.answer("This draft expired. Use /confess again.", show_alert=True)
    user_id = query.from_user.id
    if cooldown_left(user_id):
        return await query.answer("⏳ Cooldown is still active.", show_alert=True)

    cid = db.add_confession(user_id, text)
    msg = await safe_send(context.bot, config.ADMIN_CHAT_ID,
                          f"🆕 <b>Confession ID {cid}</b> — pending\n\n{esc(text)}",
                          reply_markup=kb.admin_review(cid))
    if msg:
        db.set_admin_msg(cid, msg.message_id)
    else:
        log.error("Could not deliver confession %s to admin chat — check ADMIN_CHAT_ID", cid)
    await query.answer()
    await query.edit_message_text(
        "✅ Submitted! A moderator will review it soon — I'll tell you when it's posted.")


# ---------------------------------------------------------------- moderator side

async def review_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """adm:ok / adm:no / adm:ban / adm:rm / adm:rmban : <confession id>"""
    query = update.callback_query
    if query.from_user.id not in config.ADMIN_IDS:
        return await query.answer("Admins only.", show_alert=True)
    _, action, cid = query.data.split(":")
    c = db.get_confession(int(cid))
    if not c:
        return await query.answer("Confession not found.", show_alert=True)
    who = esc(query.from_user.first_name)

    if action == "ok":
        no = db.reserve_approval(c["id"])
        if no is None:
            return await query.answer(f"Already {c['status']}.", show_alert=True)
        try:
            post = await context.bot.send_message(
                config.CHANNEL_ID, fmt_confession(no, c["text"]), parse_mode=HTML,
                reply_markup=kb.channel_post(c["id"], context.bot.username))
        except TelegramError as e:
            db.revert_approval(c["id"])
            return await query.answer(f"Couldn't post to the channel: {e}", show_alert=True)
        db.set_channel_msg(c["id"], post.message_id)
        await mark_done(query, f"✅ Approved by {who} → #{no}")
        await safe_send(context.bot, c["user_id"],
                        f"🎉 Your confession was approved and posted as <b>#{no}</b>.",
                        reply_markup=kb.view_post(post_url(post.message_id)))

    elif action == "no":
        if not db.set_status(c["id"], "rejected", only_from=("pending",)):
            return await query.answer(f"Already {c['status']}.", show_alert=True)
        await mark_done(query, f"❌ Rejected by {who}")
        await safe_send(context.bot, c["user_id"],
                        "😕 Your confession wasn't approved. It may have broken the /rules.")

    elif action == "ban":
        db.set_ban(c["user_id"], True)
        db.set_status(c["id"], "rejected", only_from=("pending",))
        await mark_done(query, f"🔨 Rejected and author banned by {who}")

    elif action in ("rm", "rmban"):
        if c["status"] == "approved":
            await remove_from_channel(context.bot, c)
            db.set_status(c["id"], "removed")
        note = "🗑 Removed"
        if action == "rmban":
            db.set_ban(c["user_id"], True)
            note += " and author banned"
        await mark_done(query, f"{note} by {who}")

    await query.answer()


# ---------------------------------------------------------------- reports from the channel

async def report_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    c = db.get_confession(int(query.data.split(":")[1]))
    if not c or c["status"] != "approved":
        return await query.answer("This confession is no longer available.")
    if not db.add_report(c["id"], query.from_user.id):
        return await query.answer("You already reported this one.", show_alert=True)
    await query.answer("🚩 Thanks — the moderators will take a look.", show_alert=True)

    count = db.report_count(c["id"])
    if count >= config.REPORT_THRESHOLD:
        await remove_from_channel(context.bot, c)
        db.set_status(c["id"], "removed")
        await safe_send(context.bot, config.ADMIN_CHAT_ID,
                        f"🚩 Confession #{c['public_no']} was <b>auto-removed</b> after "
                        f"{count} reports.\n\n{esc(c['text'])}",
                        reply_markup=kb.report_review(c["id"]))
    elif count == 1:
        await safe_send(context.bot, config.ADMIN_CHAT_ID,
                        f"🚩 Confession #{c['public_no']} was reported.\n\n{esc(c['text'])}",
                        reply_markup=kb.report_review(c["id"]))


def register(app):
    app.add_handler(CommandHandler("confess", confess_cmd, filters=filters.ChatType.PRIVATE))
    app.add_handler(CallbackQueryHandler(confirm_cb, pattern=r"^cf:"))
    app.add_handler(CallbackQueryHandler(review_cb, pattern=r"^adm:(ok|no|ban|rm|rmban):"))
    app.add_handler(CallbackQueryHandler(report_cb, pattern=r"^rep:\d+$"))
