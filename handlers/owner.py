"""Owner-only tools. They answer ONLY the owner (OWNER_ID) and ONLY in the owner's private chat
with the bot or inside the log groups — never in the mod group or anywhere a moderator or
user could see the answer. For anyone else these commands don't exist (no reply at all).

  /whois c42 | m17 | r5 | C12 | <user id>   who is behind it
  /convo C12 [n] | m17 [n]                   last n messages of a conversation, with who said what
  /checklogs                                 verify the 4 log groups are private and owner-only
  /logqueue [retry]                          log delivery backlog (and retry dead ones)
"""
from telegram import Update
from telegram.ext import CommandHandler, ContextTypes

import config
import db
import logs
from utils import HTML, esc, quote, shorten


def _allowed(update: Update) -> bool:
    user, chat = update.effective_user, update.effective_chat
    if not user or not config.OWNER_ID or user.id != config.OWNER_ID:
        return False
    log_chats = {c for c in config.LOG_TARGETS.values() if c}
    return chat.id == user.id or chat.id in log_chats


async def _reply(update: Update, text: str):
    await update.effective_message.reply_text(text, parse_mode=HTML)


def _pair_from(arg: str):
    arg = arg.lower()
    if arg.startswith("c") and arg[1:].isdigit():
        conv = db.get_conversation(int(arg[1:]))
        return (conv["user_lo"], conv["user_hi"]) if conv else None
    if arg.startswith("m") and arg[1:].isdigit():
        m = db.get_message(int(arg[1:]))
        return (m["sender_id"], m["recipient_id"]) if m else None
    return None


async def whois_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _allowed(update):
        return
    arg = (context.args or [""])[0].lower()
    lines = []
    if arg.startswith("c") and arg[1:].isdigit() and db.get_confession(int(arg[1:])):
        c = db.get_confession(int(arg[1:]))
        lines = [f"📝 Confession ID {c['id']}" + (f" (#{c['public_no']})" if c["public_no"] else ""),
                 f"✍️ {logs.who(c['user_id'])}"]
    elif arg.startswith("m") and arg[1:].isdigit() and db.get_message(int(arg[1:])):
        m = db.get_message(int(arg[1:]))
        lines = [f"📩 m{m['id']} · {logs.conv(m['sender_id'], m['recipient_id'])}",
                 f"👤 from {logs.who(m['sender_id'])}", f"🎯 to {logs.who(m['recipient_id'])}"]
    elif arg.startswith("r") and arg[1:].isdigit() and db.get_pending(int(arg[1:])):
        p = db.get_pending(int(arg[1:]))
        lines = [f"📨 r{p['id']} · {p['kind']} · {p['status']}",
                 f"👤 from {logs.who(p['sender_id'])}", f"🎯 to {logs.who(p['recipient_id'])}"]
    elif arg.startswith("c") and arg[1:].isdigit() and _pair_from(arg):
        a, b = _pair_from(arg)
        lines = [f"💬 Conversation {arg.upper()}", f"👥 {logs.who(a)}", f"👥 {logs.who(b)}"]
    elif arg.isdigit() and db.get_user(int(arg)):
        uid = int(arg)
        lines = [f"👤 {logs.who(uid)}", "🚫 banned" if db.is_banned(uid) else "✅ active"]
    if not lines:
        return await _reply(update, "Usage: /whois c42 · m17 · r5 · C12 · &lt;user id&gt;\n"
                                    "<i>(c = confession ID, m = message, r = media request, "
                                    "C = conversation)</i>")
    await _reply(update, "\n".join(lines))


async def convo_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _allowed(update):
        return
    args = context.args or []
    pair = _pair_from(args[0]) if args else None
    if not pair:
        return await _reply(update, "Usage: /convo C12 [count] or /convo m17 [count]")
    limit = min(int(args[1]), 50) if len(args) > 1 and args[1].isdigit() else 20
    a, b = pair
    rows = db.conversation_messages(a, b, limit)
    head = (f"💬 <b>Conversation {logs.conv(a, b)}</b> — last {len(rows)}\n"
            f"🅰️ {logs.who(a)}\n🅱️ {logs.who(b)}\n")
    lines = []
    for m in rows:
        side = "🅰️" if m["sender_id"] == a else "🅱️"
        flags = "".join([" 📸" if m["media_kind"] == "photo" else " 🎬" if m["media_kind"] == "video" else "",
                         " ↩️unsent" if m["unsent"] else "", " 🚩" if m["reported"] else ""])
        lines.append(f"{side} <b>m{m['id']}</b>{flags}: {esc(shorten(m['text'] or '', 200))}")
    text = head + "\n" + ("\n".join(lines) if lines else "<i>No messages.</i>")
    if len(text) > 4000:
        text = text[:3990] + "…"
    await _reply(update, text + "\n\n<i>Photos/videos themselves are in your Inbox Logs.</i>")


async def checklogs_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _allowed(update):
        return
    problems = await logs.check_log_groups(context.bot)
    if problems:
        await _reply(update, "⚠️ <b>Log groups need attention</b>\n\n" +
                     "\n".join(f"• {esc(p)}" for p in problems) +
                     "\n\n<i>The Bot API shows member counts and admins, not every member's name — "
                     "so remove anyone extra from the group's member list yourself.</i>")
    else:
        await _reply(update, "✅ <b>All log groups look owner-only</b>\n"
                             "Private, and the only members are you and the bot.")


async def logqueue_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _allowed(update):
        return
    revived = db.revive_dead_logs() if (context.args or [""])[0] == "retry" else 0
    s = db.log_queue_stats()
    await _reply(update, "📬 <b>Log delivery</b>\n"
                         f"✅ sent: {s.get('sent', 0)}\n⏳ waiting to retry: {s.get('pending', 0)}\n"
                         f"💀 gave up (kept): {s.get('dead', 0)}"
                         + (f"\n\n🔄 Requeued {revived}." if revived else
                            "\n\n<i>/logqueue retry to try the 'gave up' ones again.</i>"))


async def startup_check(bot) -> None:
    """Run at startup: verify log groups, tell the owner privately if something's wrong."""
    if not config.OWNER_ID:
        return
    problems = await logs.check_log_groups(bot)
    import logging
    logging.getLogger("avalon").info("Log-group privacy check: %s",
                                     "OK" if not problems else f"{len(problems)} problem(s)")
    if problems:
        try:
            await bot.send_message(config.OWNER_ID, "⚠️ <b>Avalon startup check — log groups</b>\n\n" +
                                   "\n".join(f"• {esc(p)}" for p in problems), parse_mode=HTML)
        except Exception:
            pass


def register(app):
    app.add_handler(CommandHandler("whois", whois_cmd))
    app.add_handler(CommandHandler("convo", convo_cmd))
    app.add_handler(CommandHandler("checklogs", checklogs_cmd))
    app.add_handler(CommandHandler("logqueue", logqueue_cmd))
