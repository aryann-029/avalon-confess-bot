"""Step 4: anonymous conversations.

* /mylink — personal link; anyone who opens t.me/<bot>?start=<code> can message the owner.
* 💌 Reply to author — message the writer of a confession (deep link cr-<id> or reader button).
* Text, plus photos/videos with consent: media is held until the recipient taps "Yes", per
  conversation (= the pair of users). Either side can stop media again at any time.
* /link — voluntarily share your own Telegram profile with the person you're talking to.
* Reply, block, report and unsend on every message.

Privacy: users never see each other's identity (unless they choose /link) and moderators
never see identities or private chats. The OWNER's private Inbox Logs get every message with
sender, recipient, conversation ID, full text and the actual photo/video (see logs.py).
Callback buttons carry message/request numbers only, never Telegram user IDs.
"""
from telegram import Update
from telegram.error import TelegramError
from telegram.ext import CallbackQueryHandler, CommandHandler, ContextTypes, filters

import config
import db
import keyboards as kb
import logs
import texts
from handlers import router
from utils import HTML, esc, quote, respond, safe_send, shorten

UNSEND_WINDOW = 48 * 3600        # Telegram only lets bots delete messages for 48 hours
MEDIA_REQUEST_TTL = 24 * 3600    # unanswered media requests expire after a day
MEDIA_LABEL = {"photo": "📸 photo", "video": "🎬 video"}
CAPTION_MAX = 800                # Telegram allows 1024 visible characters; leave room for the header


def _link(context, code: str) -> str:
    return f"https://t.me/{context.bot.username}?start={code}"


def _set_peer(context, peer_id: int) -> None:
    """Remember who this user is currently talking to (for /link). Stored in memory only."""
    context.user_data["peer"] = peer_id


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


# ---------------------------------------------------------------- opening a conversation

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
    _set_peer(context, owner)
    if confession:
        router.set_state(context, "anon", owner, confession["id"])
        return await respond(update,
                             f"💌 <b>Reply to the author of Confession #{confession['public_no']}</b>\n"
                             f"{quote(confession['text'], 300)}\n"
                             f"{texts.ANON_REPLY_NOTE}\n\n{texts.CHAT_TIPS}", kb.cancel())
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


def _target(update, context, state):
    """Who is this user writing to right now? -> (recipient, reply_to_row, confession_row) or None."""
    name, *args = state
    if name == "anon":
        owner, *rest = args
        return owner, None, (db.get_confession(rest[0]) if rest and rest[0] else None)
    if name == "reply":
        original = db.get_message(args[0])
        if original and original["recipient_id"] == update.effective_user.id and not original["unsent"]:
            return original["sender_id"], original, None
    return None


def _log_head(label: str, sender: int, recipient: int, ref: str = "", status: str = "") -> str:
    """Header for an owner-only inbox log entry."""
    return (f"{label} · {logs.conv(sender, recipient)}{' · ' + ref if ref else ''}\n"
            f"🕒 {logs.stamp()}\n"
            f"👤 from {logs.who(sender)}\n"
            f"🎯 to {logs.who(recipient)}"
            + (f"\n📌 {status}" if status else ""))


def _rate_limited(uid: int, recipient: int) -> bool:
    since = db.now() - 3600
    return (db.count_recent_messages(uid, recipient, since) +
            db.count_recent_pending(uid, recipient, since)) >= config.ANON_PER_HOUR


def _header(reply_to, confession, kind: str | None = None) -> str:
    what = {"photo": "📸 <b>Anonymous photo</b>", "video": "🎬 <b>Anonymous video</b>"}.get(kind)
    if reply_to:
        return (f"💬 <b>New reply</b>{' · ' + MEDIA_LABEL[kind] if kind else ''}\n"
                f"<i>to: “{esc(shorten(reply_to['text'] or MEDIA_LABEL.get(reply_to['media_kind'], ''), 80))}”</i>\n\n")
    if confession:
        return (f"💌 <b>Someone replied to your Confession #{confession['public_no']}</b>"
                f"{' · ' + MEDIA_LABEL[kind] if kind else ''}\n"
                f"<i>“{esc(shorten(confession['text'], 80))}”</i>\n\n")
    return (what or "💌 <b>Someone wrote to you</b>") + "\n\n"


# ---------------------------------------------------------------- text messages

@router.on_state("anon")
async def got_anon(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str, owner: int,
                   confession_id: int | None = None):
    c = db.get_confession(confession_id) if confession_id else None
    await _deliver(update, context, text, recipient=owner, reply_to=None, confession=c)


@router.on_state("reply")
async def got_reply(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str, mid: int):
    original = db.get_message(mid)
    if not original or original["recipient_id"] != update.effective_user.id or original["unsent"]:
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
    if _rate_limited(uid, recipient):
        router.clear_state(context)
        return await respond(update, "🕊 <b>Let's pause here</b>\n\nYou've sent a lot to this "
                                     "person. Try again a little later.", kb.home())
    if reply_to is None and db.is_paused(recipient):
        router.clear_state(context)
        return await respond(update, "⏸ This person isn't receiving messages right now.", kb.home())

    router.clear_state(context)
    _set_peer(context, recipient)
    mid = db.add_message(uid, recipient, text, reply_to["id"] if reply_to else None,
                         confession["id"] if confession else None)
    blocked = db.is_blocked(recipient, uid)

    status = "blocked by recipient — not delivered" if blocked else "delivered"
    if not blocked:
        sent = await safe_send(context.bot, recipient, _header(reply_to, confession) + quote(text),
                               reply_markup=kb.inbox(mid))
        if sent:
            db.set_delivered(mid, sent.message_id)
        else:
            status = "failed — recipient stopped the bot"

    kind = ("Reply" if reply_to else
            f"Reply to Confession #{confession['public_no']}" if confession else "Anonymous message")
    await logs.send(context.bot, "inbox",
                    _log_head(f"📩 <b>{kind}</b>", uid, recipient, f"m{mid}", status) + f"\n\n{quote(text)}")

    if status.startswith("failed"):
        return await respond(update, "😕 Couldn't deliver — they may have stopped the bot.",
                             kb.home())
    # Blocked senders see the normal confirmation, so they don't know they're blocked.
    await respond(update, "🤍 <b>Sent anonymously</b>\n\n<i>Changed your mind? You can unsend it "
                          "within 48 hours.</i>", kb.after_send(mid, again=not reply_to))


# ---------------------------------------------------------------- photos & videos (with consent)

@router.on_media
async def got_media(update: Update, context: ContextTypes.DEFAULT_TYPE, state):
    msg = update.message
    if msg.photo:
        kind, file_id = "photo", msg.photo[-1].file_id
    elif msg.video:
        kind, file_id = "video", msg.video.file_id
    else:
        return await msg.reply_text("✍️ You can send text, photos and videos.")
    caption = (msg.caption or "").strip()
    if len(caption) > CAPTION_MAX:
        return await msg.reply_text(f"Caption too long ({len(caption)}/{CAPTION_MAX}). Send it again "
                                    "with a shorter caption, or send the text as its own message.",
                                    reply_markup=kb.cancel())

    target = _target(update, context, state)
    router.clear_state(context)
    if not target:
        return await msg.reply_text("This conversation is no longer available.")
    recipient, reply_to, confession = target
    uid = update.effective_user.id
    if _rate_limited(uid, recipient):
        return await respond(update, "🕊 <b>Let's pause here</b>\n\nYou've sent a lot to this person. "
                                     "Try again a little later.", kb.home())
    if reply_to is None and db.is_paused(recipient):
        return await respond(update, "⏸ This person isn't receiving messages right now.", kb.home())

    _set_peer(context, recipient)
    pid = db.add_pending_media(uid, recipient, kind, file_id, caption,
                               reply_to["id"] if reply_to else None,
                               confession["id"] if confession else None)

    if db.is_blocked(recipient, uid):
        db.claim_pending(pid, "dropped")    # blocked: nothing is ever sent, sender isn't told
        await _log_media(context, db.get_pending(pid), "blocked by recipient — not delivered")
        return await respond(update, texts.MEDIA_WAITING, kb.home())

    if db.media_allowed(uid, recipient):
        mid = await _deliver_media(context, db.get_pending(pid), log_media=True)
        if mid:
            return await respond(update, f"✅ <b>{MEDIA_LABEL[kind].capitalize()} sent anonymously!</b>",
                                 kb.after_send(mid, again=False, stop_media=True))
        return await respond(update, "😕 Couldn't deliver — they may have stopped the bot.", kb.home())

    # Ask for consent — once per conversation; further media just waits in the queue.
    if not db.open_prompt(uid, recipient, db.now() - MEDIA_REQUEST_TTL):
        prompt = await safe_send(context.bot, recipient, texts.MEDIA_CONSENT_PROMPT.format(
                                     what="a photo" if kind == "photo" else "a video"),
                                 reply_markup=kb.media_consent(pid))
        if not prompt:
            db.claim_pending(pid, "failed")
            return await respond(update, "😕 Couldn't deliver — they may have stopped the bot.",
                                 kb.home())
        db.set_prompt(pid, prompt.message_id)
    await _log_media(context, db.get_pending(pid), "consent requested — waiting")
    await respond(update, texts.MEDIA_WAITING, kb.home())


async def _log_media(context, p, status: str, mid: int | None = None) -> None:
    """Owner log with the ACTUAL photo/video, identities and caption."""
    label = f"{'📸' if p['kind'] == 'photo' else '🎬'} <b>Anonymous {p['kind']}</b>"
    ref = f"r{p['id']}" + (f" → m{mid}" if mid else "")
    text = _log_head(label, p["sender_id"], p["recipient_id"], ref, status)
    if p["caption"]:
        text += f"\n\n{quote(p['caption'], 600)}"
    await logs.send(context.bot, "inbox", text, media_kind=p["kind"], file_id=p["file_id"])


async def _deliver_media(context, p, log_media: bool = False) -> int | None:
    """Deliver one pending photo/video exactly once. Returns the message number or None.
    log_media=True also logs the media itself (when it wasn't logged at request time)."""
    if not p or not db.claim_pending(p["id"], "delivered"):
        return None
    if db.is_blocked(p["recipient_id"], p["sender_id"]) or db.is_banned(p["sender_id"]):
        db._run("UPDATE pending_media SET status = 'dropped' WHERE id = ?", (p["id"],))
        await logs.send(context.bot, "inbox", _log_head("📨 <b>Queued media dropped</b>", p["sender_id"],
                        p["recipient_id"], f"r{p['id']}", "sender blocked or banned"))
        return None
    reply_to = db.get_message(p["reply_to"]) if p["reply_to"] else None
    confession = db.get_confession(p["confession_id"]) if p["confession_id"] else None
    mid = db.add_message(p["sender_id"], p["recipient_id"], p["caption"] or "", p["reply_to"],
                         p["confession_id"], p["kind"], p["file_id"])
    caption = _header(reply_to, confession, p["kind"]) + (quote(p["caption"], CAPTION_MAX) if p["caption"] else "")
    send = context.bot.send_photo if p["kind"] == "photo" else context.bot.send_video
    try:
        sent = await send(p["recipient_id"], p["file_id"], caption=caption, parse_mode=HTML,
                          reply_markup=kb.inbox(mid, media=True))
    except TelegramError:
        db._run("UPDATE pending_media SET status = 'failed' WHERE id = ?", (p["id"],))
        db.mark_unsent(mid)
        if log_media:
            await _log_media(context, p, "failed — recipient stopped the bot", mid)
        else:
            await logs.send(context.bot, "inbox", _log_head(f"📨 <b>{p['kind'].capitalize()} failed</b>",
                            p["sender_id"], p["recipient_id"], f"r{p['id']}", "recipient stopped the bot"))
        return None
    db.set_delivered(mid, sent.message_id)
    if log_media:
        await _log_media(context, p, "delivered (consent already given)", mid)
    else:
        await logs.send(context.bot, "inbox", _log_head(f"📨 <b>{p['kind'].capitalize()} delivered</b>",
                        p["sender_id"], p["recipient_id"], f"r{p['id']} → m{mid}", "delivered after consent"))
    return mid


async def consent_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """mc:y:<request> / mc:n:<request> — only the intended recipient may answer."""
    query = update.callback_query
    _, answer, pid = query.data.split(":")
    p = db.get_pending(int(pid))
    if not p or p["recipient_id"] != query.from_user.id:
        return await query.answer("This isn't for you.", show_alert=True)
    if p["status"] != "pending":
        await query.answer("Already answered.")
        return await query.edit_message_reply_markup(None)
    sender, me = p["sender_id"], p["recipient_id"]
    fresh_since = db.now() - MEDIA_REQUEST_TTL
    waiting = db.pending_between(sender, me)
    for item in waiting:                          # expire anything too old
        if item["created_at"] < fresh_since:
            db.claim_pending(item["id"], "expired")
    if p["created_at"] < fresh_since:
        await query.answer("⌛ This request expired.", show_alert=True)
        return await respond(update, "⌛ <i>This media request expired.</i>", None)

    if answer == "y":
        db.grant_media(me, sender)
        delivered = 0
        for item in db.pending_between(sender, me):
            if await _deliver_media(context, item):
                delivered += 1
        await query.answer("✅ Accepted")
        await respond(update, "✅ <b>You accepted photos and videos in this chat.</b>\n\n"
                              "You can stop them anytime with 🚫 <b>Stop media</b> under any media "
                              "message, or block the sender.", None)
        await safe_send(context.bot, sender,
                        f"✅ They accepted — {delivered} item(s) delivered anonymously.")
        await logs.send(context.bot, "inbox", _log_head("✅ <b>Media consent ACCEPTED</b>", sender, me,
                        f"r{p['id']}", f"{delivered} item(s) delivered"))
    else:
        for item in db.pending_between(sender, me):
            db.claim_pending(item["id"], "declined")
        await query.answer("Declined")
        await respond(update, "❌ <b>Declined.</b> Nothing was delivered.\n\n"
                              "<i>If they keep sending things you don't want, block them under any of "
                              "their messages.</i>", None)
        await safe_send(context.bot, sender,
                        "🙅 The recipient isn't comfortable receiving media. Nothing was delivered.")
        await logs.send(context.bot, "inbox", _log_head("❌ <b>Media consent DECLINED</b>", sender, me,
                        f"r{p['id']}", "nothing delivered"))


async def stop_media_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """mw:<message> — either participant of that message's conversation stops media."""
    query = update.callback_query
    m = db.get_message(int(query.data.split(":")[1]))
    uid = query.from_user.id
    if not m or uid not in (m["sender_id"], m["recipient_id"]):
        return await query.answer("Not available.", show_alert=True)
    db.withdraw_media(m["sender_id"], m["recipient_id"])
    other = m["recipient_id"] if uid == m["sender_id"] else m["sender_id"]
    await logs.send(context.bot, "inbox", _log_head("🚫 <b>Media consent WITHDRAWN</b>", uid, other,
                    f"via m{m['id']}", "withdrawn by the 'from' user"))
    await query.answer("🚫 Media stopped in this chat. A new request will be needed to send any more.",
                       show_alert=True)


# ---------------------------------------------------------------- /link: share your own profile

async def link_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    peer = context.user_data.get("peer")
    if not peer:
        return await respond(update, texts.LINK_NO_CHAT, kb.home())
    if not update.effective_user.username:
        return await respond(update, texts.LINK_NO_USERNAME, kb.home())
    last = db.last_message_between(update.effective_user.id, peer)
    context.user_data["link_pending"] = peer
    where = (f"\n\n<i>Chat: “{esc(shorten(last['text'] or MEDIA_LABEL.get(last['media_kind'], ''), 60))}”</i>"
             if last else "")
    await respond(update, texts.LINK_CONFIRM + where, kb.confirm_link())


async def link_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    peer = context.user_data.pop("link_pending", None)   # per-user: nobody else can confirm it
    if query.data == "lk:no" or not peer:
        await query.answer("Cancelled" if peer or query.data == "lk:no" else "Expired")
        return await respond(update, "👍 Your profile stays private.", kb.home())
    username = query.from_user.username   # read live from Telegram, never stored
    if not username:
        await query.answer()
        return await respond(update, texts.LINK_NO_USERNAME, kb.home())
    if not db.is_blocked(peer, query.from_user.id):
        last = db.last_message_between(query.from_user.id, peer)
        where = (f"\n<i>Chat: “{esc(shorten(last['text'] or MEDIA_LABEL.get(last['media_kind'], ''), 60))}”</i>"
                 if last else "")
        sent = await safe_send(context.bot, peer,
                               "🔗 <b>The person you're chatting with has shared their Telegram "
                               f"profile!</b>{where}", reply_markup=kb.view_profile(username))
        if not sent:
            await query.answer()
            return await respond(update, "😕 Couldn't reach them — they may have stopped the bot.",
                                 kb.home())
    await logs.send(context.bot, "inbox", _log_head("🔗 <b>Profile shared with /link</b>", query.from_user.id,
                    peer, "", f"shared https://t.me/{esc(username)}"))
    await query.answer("Shared")
    await respond(update, "✅ <b>Profile shared.</b> They can now open your Telegram profile.",
                  kb.home())


# ---------------------------------------------------------------- unsend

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
                                                    message_id=m["delivered_msg_id"], parse_mode=HTML)
            except TelegramError:
                pass
    db.mark_unsent(m["id"])
    await logs.send(context.bot, "inbox", _log_head("↩️ <b>Message unsent</b>", m["sender_id"],
                    m["recipient_id"], f"m{m['id']}", "removed from recipient's chat (kept in database)"))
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
    media = bool(m["media_kind"])

    if action == "reply":
        router.set_state(context, "reply", m["id"])
        _set_peer(context, m["sender_id"])
        await query.answer()
        await query.message.reply_text(f"✍️ <b>Write your reply</b>\n\n{texts.ANON_REPLY_NOTE}\n\n"
                                       f"{texts.CHAT_TIPS}", parse_mode=HTML, reply_markup=kb.cancel())

    elif action == "block":
        db.block(uid, m["sender_id"])
        db.withdraw_media(uid, m["sender_id"])
        for item in db.pending_between(m["sender_id"], uid):
            db.claim_pending(item["id"], "dropped")
        await query.answer("🚫 Blocked. You won't get messages from this person again.",
                           show_alert=True)
        await query.edit_message_reply_markup(kb.inbox(m["id"], blocked=True, media=media))
        await logs.send(context.bot, "inbox", _log_head("🚫 <b>Blocked</b>", uid, m["sender_id"],
                        f"via m{m['id']}", "'from' user blocked the 'to' user"))

    elif action == "unblock":
        db.unblock(uid, m["sender_id"])
        await query.answer("✅ Unblocked.")
        await query.edit_message_reply_markup(kb.inbox(m["id"], media=media))
        await logs.send(context.bot, "inbox", _log_head("✅ <b>Unblocked</b>", uid, m["sender_id"],
                        f"via m{m['id']}"))

    elif action == "report":
        if not db.mark_reported(m["id"]):
            return await query.answer("Already reported.", show_alert=True)
        label = MEDIA_LABEL.get(m["media_kind"], "message")
        report = f"🚩 <b>Reported anonymous {label}</b> · m{m['id']}"
        body = f"\n\n{quote(m['text'], 700)}" if m["text"] else ""
        # Owner: full report with identities and the content/media, in the private Mod Logs.
        owner_text = (_log_head(report, m["sender_id"], m["recipient_id"], "", "reported by the 'to' user")
                      + body + f"\n\nBan sender: <code>/ban m{m['id']}</code>")
        await logs.send(context.bot, "mod", owner_text,
                        media_kind=m["media_kind"] if media else None,
                        file_id=m["media_file_id"] if media else None)
        # Moderators: content (never identities) only if the owner allowed it.
        if config.MODS_SEE_REPORTED_MESSAGES:
            if media:
                send = context.bot.send_photo if m["media_kind"] == "photo" else context.bot.send_video
                try:
                    await send(config.ADMIN_CHAT_ID, m["media_file_id"], caption=report + body,
                               parse_mode=HTML, reply_markup=kb.message_report(m["id"]))
                except TelegramError:
                    await safe_send(context.bot, config.ADMIN_CHAT_ID, report + " (media unavailable)",
                                    reply_markup=kb.message_report(m["id"]))
            else:
                await safe_send(context.bot, config.ADMIN_CHAT_ID, report + body,
                                reply_markup=kb.message_report(m["id"]))
        await query.answer("🚩 Reported to the moderators. You can also block them.",
                           show_alert=True)


def register(app):
    private = filters.ChatType.PRIVATE
    app.add_handler(CommandHandler("mylink", mylink_cmd, filters=private))
    app.add_handler(CommandHandler("resetlink", resetlink_cmd, filters=private))
    app.add_handler(CommandHandler("pause", pause_cmd, filters=private))
    app.add_handler(CommandHandler("link", link_cmd, filters=private))
    app.add_handler(CallbackQueryHandler(inbox_settings_cb, pattern=r"^inbox:(toggle|reset)$"))
    app.add_handler(CallbackQueryHandler(again_cb, pattern=r"^anon:again:\d+$"))
    app.add_handler(CallbackQueryHandler(reply_confession_cb, pattern=r"^cr:\d+$"))
    app.add_handler(CallbackQueryHandler(unsend_cb, pattern=r"^un:\d+$"))
    app.add_handler(CallbackQueryHandler(consent_cb, pattern=r"^mc:[yn]:\d+$"))
    app.add_handler(CallbackQueryHandler(stop_media_cb, pattern=r"^mw:\d+$"))
    app.add_handler(CallbackQueryHandler(link_cb, pattern=r"^lk:(yes|no)$"))
    app.add_handler(CallbackQueryHandler(inbox_cb, pattern=r"^am:(reply|block|unblock|report):\d+$"))
