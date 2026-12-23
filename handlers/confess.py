"""Step 2: /confess -> preview -> moderator review -> channel post, plus reports on posts."""
import logging
import math

from telegram import Update
from telegram.error import TelegramError
from telegram.ext import CallbackQueryHandler, CommandHandler, ContextTypes, filters

import config
import db
import keyboards as kb
import logs
import moods
import texts
from handlers import router
from utils import (HTML, NO_PREVIEW, esc, fmt_channel_post, mark_done, post_url, quote, remove_from_channel,
                   respond, safe_send)

log = logging.getLogger(__name__)


def cooldown_left(user_id: int) -> int:
    last = db.last_confession_time(user_id)
    return 0 if not last else max(0, last + config.CONFESS_COOLDOWN - db.now())


# ---------------------------------------------------------------- user side

@router.on_menu("confess")
async def confess_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    left = cooldown_left(update.effective_user.id)
    if left:
        return await respond(update, f"🕊 <b>Rest a moment</b>\n\nYou can share again in "
                                     f"{math.ceil(left / 60)} min.", kb.home())
    router.set_state(context, "confess")
    await respond(update, texts.CONFESS_PROMPT.format(min=config.MIN_LEN, max=config.MAX_LEN),
                  kb.cancel())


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
    context.user_data.pop("draft_mood", None)
    await _ask_mood(update, text)


async def _ask_mood(update, text: str):
    await respond(update, f"{quote(text, 400)}\n\n🎭 <b>How does it feel?</b>",
                  kb.pick_mood())


async def _show_preview(update, text: str, mood: str | None):
    tag = f" · {moods.label(mood)}" if mood else ""
    await respond(update,
                  f"👀 <b>Here's how it will look</b>\n\n"
                  f"🌙 <b>Confession #…</b>{tag}\n{quote(text)}\n"
                  f"🕊 <i>anonymous</i> {moods.hashtag(mood)}\n\n"
                  f"<i>{len(text)} characters · posted after a moderator reviews it</i>",
                  kb.confirm_confession())


async def confirm_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query.data in ("cf:pick",) or query.data.startswith("cf:mood:"):
        text = context.user_data.get("draft")
        if not text:
            return await query.answer("This draft expired. Use /confess again.", show_alert=True)
        await query.answer()
        if query.data == "cf:pick":
            return await _ask_mood(update, text)
        mood = query.data.split(":")[2]
        context.user_data["draft_mood"] = mood if mood in moods.MOODS else None
        return await _show_preview(update, text, context.user_data["draft_mood"])
    if query.data == "cf:cancel":
        context.user_data.pop("draft", None)
        await query.answer("Discarded")
        return await respond(update, "🗑 <b>Confession discarded.</b>", kb.home())
    if query.data == "cf:edit":
        context.user_data.pop("draft", None)
        context.user_data.pop("draft_mood", None)
        router.set_state(context, "confess")
        await query.answer()
        return await respond(update, "✏️ <b>Rewrite</b>\n\nSend the new version of your confession.",
                             kb.cancel())

    text = context.user_data.pop("draft", None)
    mood = context.user_data.pop("draft_mood", None)
    if not text:
        return await query.answer("This draft expired. Use /confess again.", show_alert=True)
    user = query.from_user
    if cooldown_left(user.id):
        return await query.answer("⏳ Cooldown is still active.", show_alert=True)

    cid = db.add_confession(user.id, text, mood)
    tag = f" · {moods.label(mood)}" if mood else ""
    if not await send_for_review(context.bot, db.get_confession(cid)):
        log.error("Could not deliver confession %s to admin chat — check ADMIN_CHAT_ID", cid)
        await logs.send(context.bot, "system",
                        f"⚠️ Confession ID {cid} couldn't reach the review group. "
                        f"Send /pending there to get it back.")
    await logs.send(context.bot, "confessions",
                    f"📝 <b>Confession submitted</b> · ID {cid}{tag}\n🕒 {logs.stamp()}\n"
                    f"✍️ {logs.who(user.id)}\n\n{quote(text)}")
    await query.answer("Submitted!")
    await respond(update,
                  f"🤍 <b>Thank you for sharing</b>\n\nIt's with a moderator now — I'll let you "
                  f"know when it's posted.\n\n<i>Confession ID {cid}</i>",
                  kb.submitted())


# ---------------------------------------------------------------- moderator side
async def send_for_review(bot, c, again: bool = False) -> bool:
    """Post a confession to the review group with Approve / Reject buttons."""
    tag = f" · {moods.label(c['mood'])}" if c["mood"] else ""
    head = "🔁 <b>Still waiting</b>" if again else "🆕 <b>New confession</b>"
    msg = await safe_send(bot, config.ADMIN_CHAT_ID, f"{head} · ID {c['id']}{tag}\n\n{quote(c['text'])}",
                          reply_markup=kb.admin_review(c["id"]))
    if msg:
        db.set_admin_msg(c["id"], msg.message_id)
    return bool(msg)


async def pending_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/pending — moderators: re-send every confession still waiting for review (buttons included).
    Useful when a review message was missed, deleted or never arrived."""
    if update.effective_user.id not in config.ADMIN_IDS:
        return
    total = db.count_pending_confessions()
    if not total:
        return await update.effective_message.reply_text("✨ No confessions are waiting for review.")
    sent = 0
    for c in db.pending_confessions(PENDING_BATCH):
        sent += await send_for_review(context.bot, c, again=True)
    more = f"\n{total - sent} more are waiting — send /pending again after reviewing these." if total > sent else ""
    where = "" if update.effective_chat.id == config.ADMIN_CHAT_ID else " to the review group"
    await update.effective_message.reply_text(f"📬 Re-sent {sent} waiting confession(s){where}.{more}")


PENDING_BATCH = 10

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
    mod = f"mod {logs.who(query.from_user.id)}"
    label = f"ID {c['id']}" + (f" (#{c['public_no']})" if c["public_no"] else "")

    if action == "ok":
        no = db.reserve_approval(c["id"])
        if no is None:
            return await query.answer(f"Already {c['status']}.", show_alert=True)
        try:
            post = await context.bot.send_message(
                config.CHANNEL_ID, fmt_channel_post(no, c["text"], c["mood"]), parse_mode=HTML,
                link_preview_options=NO_PREVIEW,
                reply_markup=kb.channel_post(c["id"], context.bot.username))
        except TelegramError as e:
            db.revert_approval(c["id"])
            return await query.answer(f"Couldn't post to the channel: {e}", show_alert=True)
        db.set_channel_msg(c["id"], post.message_id)
        await mark_done(query, f"✅ Approved by {who} → #{no}")
        await logs.send(context.bot, "mod", f"✅ <b>Approved</b> ID {c['id']} → #{no}\n"
                                            f"author {logs.who(c['user_id'])}\nby {mod}")
        await safe_send(context.bot, c["user_id"],
                        f"🌙 <b>Your confession is out in the world</b>\n\n"
                        f"It was posted as <b>#{no}</b>. Be gentle with yourself.",
                        reply_markup=kb.view_post(post_url(post.message_id)))

    elif action == "no":
        if not db.set_status(c["id"], "rejected", only_from=("pending",)):
            return await query.answer(f"Already {c['status']}.", show_alert=True)
        await mark_done(query, f"❌ Rejected by {who}")
        await logs.send(context.bot, "mod", f"❌ <b>Rejected</b> {label}\n"
                                            f"author {logs.who(c['user_id'])}\nby {mod}")
        await safe_send(context.bot, c["user_id"],
                        "🤍 <b>Your confession wasn't posted</b>\n\n"
                        "It may not fit the /rules. You're welcome to write it again.")

    elif action == "ban":
        db.set_ban(c["user_id"], True)
        db.set_status(c["id"], "rejected", only_from=("pending",))
        await mark_done(query, f"🔨 Rejected and author banned by {who}")
        await logs.send(context.bot, "mod", f"🔨 <b>Banned</b> author of {label}: "
                                            f"{logs.who(c['user_id'])}\nby {mod}")

    elif action in ("rm", "rmban"):
        if c["status"] == "approved":
            if not db.set_status(c["id"], "removed", only_from=("approved",)):
                return await query.answer("Already handled.", show_alert=True)
            await remove_from_channel(context.bot, c)
        elif action == "rm":
            return await query.answer(f"Already {c['status']}.", show_alert=True)
        note = "🗑 Removed" if c["status"] == "approved" else f"Already {c['status']} ·"
        if action == "rmban":
            db.set_ban(c["user_id"], True)
            note += " and author banned"
        await mark_done(query, f"{note} by {who}")
        await logs.send(context.bot, "mod", f"{note}: {label}, author {logs.who(c['user_id'])}\nby {mod}")

    await query.answer()


# ---------------------------------------------------------------- reports

async def report_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Report button on channel posts and in the in-bot reader."""
    query = update.callback_query
    c = db.get_confession(int(query.data.split(":")[1]))
    if not c or c["status"] != "approved":
        return await query.answer("This confession is no longer available.")
    if not db.add_report(c["id"], query.from_user.id):
        return await query.answer("You already reported this one.", show_alert=True)
    await query.answer("🚩 Thanks — the moderators will take a look.", show_alert=True)

    # Posts are never removed automatically (reports can be faked) — only a mod removes them.
    # To avoid floods, mods are alerted only twice per post: on the 1st report and when
    # it reaches REPORT_THRESHOLD. Every other report is just counted silently.
    count = db.report_count(c["id"])
    if count == 1:
        header = f"🚩 <b>Confession #{c['public_no']} was reported</b>"
    elif count == config.REPORT_THRESHOLD:
        header = (f"🚨 <b>Confession #{c['public_no']} has {count} reports</b> — "
                  f"please review it")
    else:
        return
    await safe_send(context.bot, config.ADMIN_CHAT_ID, f"{header}\n\n{quote(c['text'])}",
                    reply_markup=kb.report_review(c["id"]))
    await logs.send(context.bot, "mod",
                    f"{header}\n🕒 {logs.stamp()}\nauthor {logs.who(c['user_id'])}\n"
                    f"latest reporter {logs.who(query.from_user.id)}")


def register(app):
    app.add_handler(CommandHandler("confess", confess_cmd, filters=filters.ChatType.PRIVATE))
    app.add_handler(CommandHandler("pending", pending_cmd))
    app.add_handler(CallbackQueryHandler(confirm_cb, pattern=r"^cf:"))
    app.add_handler(CallbackQueryHandler(review_cb, pattern=r"^adm:(ok|no|ban|rm|rmban):"))
    app.add_handler(CallbackQueryHandler(report_cb, pattern=r"^rep:\d+$"))
