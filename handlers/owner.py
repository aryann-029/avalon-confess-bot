"""Owner-only tools. They answer ONLY the owner (OWNER_ID) and ONLY in the owner's private chat
with the bot or inside the log groups — never in the mod group or anywhere a moderator or
user could see the answer. For anyone else these commands don't exist (no reply at all).

  /whois c42 | m17 | r5 | C12 | <user id>   who is behind it
  /convo C12 [n] | m17 [n]                   last n messages of a conversation, with who said what
  /checklogs                                 verify the 4 log groups are private and owner-only
  /logqueue [retry]                          log delivery backlog (and retry dead ones)
  /botstats                                  users, activity, confessions, messages, health
  /backup                                    send a copy of the database to the owner's DM

The database is also sent to the owner's DM automatically every BACKUP_EVERY_HOURS hours.
"""
import asyncio
import os
import tempfile
import time
from datetime import datetime, timedelta, timezone
from telegram import Update
from telegram.ext import CommandHandler, ContextTypes

import config
import db
import logs
from utils import HTML, esc, shorten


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
    raw = (context.args or [""])[0]
    arg = raw.lower()
    lines = []
    if raw.startswith("C") and arg[1:].isdigit() and _pair_from(arg):   # C12 = conversation
        a, b = _pair_from(arg)
        lines = [f"💬 Conversation C{arg[1:]}", f"👥 {logs.who(a)}", f"👥 {logs.who(b)}"]
    elif raw.startswith("c") and arg[1:].isdigit() and db.get_confession(int(arg[1:])):
        c = db.get_confession(int(arg[1:]))
        status = {"pending": "⏳ waiting for review — /pending to bring it back", "approved": "✅ posted",
                  "rejected": "❌ rejected", "removed": "🚫 removed by a moderator",
                  "deleted": "🗑 deleted by its author"}.get(c["status"], c["status"])
        lines = [f"📝 Confession ID {c['id']}" + (f" (#{c['public_no']})" if c["public_no"] else ""),
                 f"✍️ {logs.who(c['user_id'])}", f"📌 {status}",
                 f"🕒 {logs.stamp(c['created_at'])}" if c["created_at"] else ""]
        lines = [x for x in lines if x]
    elif arg.startswith("m") and arg[1:].isdigit() and db.get_message(int(arg[1:])):
        m = db.get_message(int(arg[1:]))
        lines = [f"📩 m{m['id']} · {logs.conv(m['sender_id'], m['recipient_id'])}",
                 f"👤 from {logs.who(m['sender_id'])}", f"🎯 to {logs.who(m['recipient_id'])}"]
    elif arg.startswith("r") and arg[1:].isdigit() and db.get_pending(int(arg[1:])):
        p = db.get_pending(int(arg[1:]))
        lines = [f"📨 r{p['id']} · {p['kind']} · {p['status']}",
                 f"👤 from {logs.who(p['sender_id'])}", f"🎯 to {logs.who(p['recipient_id'])}"]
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
    lines, size = [], len(head) + 120
    for m in reversed(rows):                    # newest first while filling, so the latest always fit
        side = "🅰️" if m["sender_id"] == a else "🅱️"
        flags = "".join([" 📸" if m["media_kind"] == "photo" else " 🎬" if m["media_kind"] == "video" else "",
                         " ↩️unsent" if m["unsent"] else "", " 🚩" if m["reported"] else ""])
        line = f"{side} <b>m{m['id']}</b>{flags}: {esc(shorten(m['text'] or '', 200))}"
        if size + len(line) > 3900:             # stay under Telegram's 4096 limit without cutting tags
            lines.append("<i>… older messages hidden — use a smaller count</i>")
            break
        lines.append(line)
        size += len(line) + 1
    lines.reverse()
    text = head + "\n" + ("\n".join(lines) if lines else "<i>No messages.</i>")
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


STARTED = time.time()


def _uptime() -> str:
    s = int(time.time() - STARTED)
    d, s = divmod(s, 86400); h, s = divmod(s, 3600); m = s // 60
    return (f"{d}d " if d else "") + f"{h}h {m}m"


def _size(n: int) -> str:
    return f"{n / 1024 / 1024:.1f} MB" if n > 1024 * 1024 else f"{n / 1024:.0f} KB"


async def botstats_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _allowed(update):
        return
    s = db.owner_stats()
    c = s["conf"]
    q = db.log_queue_stats()
    last = db.get_meta("last_backup")
    last_txt = (datetime.fromtimestamp(float(last), timezone(timedelta(minutes=config.LOG_TZ_OFFSET_MIN)))
                .strftime("%d %b, %H:%M") if last else "never")
    version = os.getenv("RAILWAY_GIT_COMMIT_SHA", "")[:7] or "local"
    await _reply(update,
        "📊 <b>Avalon · owner stats</b>\n\n"
        f"👥 <b>Users</b>  {s['users']} opened the bot"
        + (f" · {s['group_only']} seen only in groups" if s["group_only"] else "") + "\n"
        f"   new today {s['new_24h']} · active today {s['active_24h']} · this week {s['active_7d']}\n"
        f"   banned {s['banned']}\n\n"
        f"🕊 <b>Confessions</b>  {sum(c.values())} (today {s['conf_24h']})\n"
        f"   ⏳ {c.get('pending', 0)} waiting review · ✅ {c.get('approved', 0)} posted\n"
        f"   ❌ {c.get('rejected', 0)} rejected · 🚫 {c.get('removed', 0)} removed · "
        f"🗑 {c.get('deleted', 0)} deleted\n"
        f"   🚩 {s['conf_reports']} reports\n\n"
        f"💌 <b>Anonymous chats</b>\n"
        f"   {s['messages']} messages (today {s['messages_24h']}) · {s['conversations']} conversations\n"
        f"   📸 {s['media']} media · ⏳ {s['media_waiting']} awaiting consent · "
        f"🙅 {s['media_declined']} declined\n"
        f"   🔗 {s['links']} active links · ↩️ {s['unsent']} unsent · 🚫 {s['blocks']} blocks · "
        f"🚩 {s['msg_reports']} reports\n\n"
        f"⚙️ <b>Health</b>\n"
        f"   uptime {_uptime()} · version {version}\n"
        f"   database {_size(s['db_bytes'])} · last backup {last_txt}\n"
        f"   logs: {q.get('pending', 0)} retrying · {q.get('dead', 0)} failed")


async def send_backup(bot, reason: str) -> bool:
    """Snapshot the database and send it to the OWNER's private chat only."""
    if not config.OWNER_ID:
        return False
    path = os.path.join(tempfile.gettempdir(), f"avalon-backup-{int(time.time())}.db")
    try:
        size = db.snapshot(path)
        stamp = datetime.now(timezone(timedelta(minutes=config.LOG_TZ_OFFSET_MIN))).strftime("%Y-%m-%d_%H%M")
        with open(path, "rb") as f:
            await bot.send_document(config.OWNER_ID, f, filename=f"avalon-backup-{stamp}.db",
                                    caption=f"🗄 <b>Avalon backup</b> · {reason} · {_size(size)}\n"
                                            "<i>Keep this private — it contains everything. "
                                            "Restore by placing it at DB_PATH.</i>",
                                    parse_mode=HTML)
        db.set_meta("last_backup", time.time())
        return True
    except Exception:
        import logging
        logging.getLogger("avalon").exception("Backup failed")
        return False
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


async def backup_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _allowed(update):
        return
    ok = await send_backup(context.bot, "on request")
    await _reply(update, "🗄 Backup sent to your private chat with the bot." if ok
                 else "⚠️ Backup failed — check the Railway logs.")


async def backup_loop(bot) -> None:
    """Send the owner a backup every BACKUP_EVERY_HOURS hours (checked hourly, survives restarts)."""
    if not config.BACKUP_EVERY_HOURS or not config.OWNER_ID:
        return
    while True:
        last = float(db.get_meta("last_backup", 0) or 0)
        if time.time() - last >= config.BACKUP_EVERY_HOURS * 3600:
            await send_backup(bot, "automatic")
        await asyncio.sleep(3600)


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
    app.add_handler(CommandHandler("botstats", botstats_cmd))
    app.add_handler(CommandHandler("backup", backup_cmd))
