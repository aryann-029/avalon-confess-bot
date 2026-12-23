"""Owner-only logs.

The four log groups are for the OWNER ONLY. They contain identities (name, @username,
Telegram ID), full message text and the actual photos/videos. Moderators work in the mod
group, which never shows any of this.

  confessions  confession submissions (author + text), deletions by authors
  inbox        anonymous messages and replies, media (the real photo/video), media consent,
               /link profile shares, blocks, unsends — with sender, recipient, conversation ID
  mod          moderation actions and reports
  system       errors, log-delivery problems, the log-group privacy check

Only meaningful activity is logged — never /help, menus, browsing or button clicks. The one
exception is a single "New user" line in system logs the first time someone opens the bot.

Reliability: every log goes into the log_queue table first. If Telegram fails, it's retried
with back-off (honouring flood-wait) until delivered; after 50 attempts it's kept as 'dead'
(nothing is silently dropped) and the owner is told. /logqueue shows the state.
"""
import asyncio
import hashlib
import hmac
import logging
from datetime import datetime, timedelta, timezone

from telegram.error import RetryAfter, TelegramError

import config
import db
from utils import HTML, NO_PREVIEW, esc

log = logging.getLogger(__name__)
MAX_ATTEMPTS = 50
RETRY_EVERY = 20          # seconds between retry sweeps
CAPTION_LIMIT = 1024      # Telegram's limit for photo/video captions
_warned: set[str] = set()


# ---------------------------------------------------------------- formatting (owner-only)

def who(user_id: int | None) -> str:
    """Name, @username and Telegram ID — for the owner's log groups only."""
    if not user_id:
        return "unknown"
    u = db.get_user(user_id)
    name = esc((u["name"] if u else None) or "(name not seen yet)")
    username = f" @{esc(u['username'])}" if u and u["username"] else ""
    return f'<a href="tg://user?id={user_id}">{name}</a>{username} · <code>{user_id}</code>'


def who_user(user) -> str:
    """Like who(), but from a live Telegram user (works for people who only use Avalon in groups)."""
    username = f" @{esc(user.username)}" if user.username else ""
    return f'<a href="tg://user?id={user.id}">{esc(user.full_name)}</a>{username} · <code>{user.id}</code>'


def ref(user_id: int | None) -> str:
    """Anonymous code (used by v4 logs). Still accepted by /ban for old log messages."""
    if not user_id:
        return "u-unknown"
    digest = hmac.new(config.BOT_TOKEN.encode(), str(user_id).encode(), hashlib.sha256).hexdigest()
    return f"u-{digest[:8]}"


def stamp(ts: int | None = None) -> str:
    """Now (or a stored unix time) in the owner's time zone."""
    tz = timezone(timedelta(minutes=config.LOG_TZ_OFFSET_MIN))
    when = datetime.fromtimestamp(ts, tz) if ts else datetime.now(tz)
    return when.strftime("%d %b %Y, %H:%M")


def conv(a: int, b: int) -> str:
    return f"C{db.conversation_id(a, b)}"


# ---------------------------------------------------------------- reliable delivery

async def send(bot, kind: str, text: str, media_kind: str | None = None, file_id: str | None = None):
    """Queue a log and try to deliver it now. Never raises."""
    chat = config.LOG_TARGETS.get(kind)
    if not chat:
        return
    if media_kind and len(text) > CAPTION_LIMIT:
        # too long for a caption: full text as its own log, media with a short pointer
        await send(bot, kind, text)
        text = f"⬆️ {media_kind} for the log above"
    qid = db.enqueue_log(chat, kind, text, media_kind, file_id)
    await _deliver(bot, db.get_log(qid))


async def _deliver(bot, row) -> bool:
    chat = int(row["chat_id"]) if row["chat_id"].lstrip("-").isdigit() else row["chat_id"]
    try:
        if row["media_kind"] == "photo":
            await bot.send_photo(chat, row["file_id"], caption=row["text"], parse_mode=HTML)
        elif row["media_kind"] == "video":
            await bot.send_video(chat, row["file_id"], caption=row["text"], parse_mode=HTML)
        else:
            await bot.send_message(chat, row["text"], parse_mode=HTML, link_preview_options=NO_PREVIEW)
    except RetryAfter as e:
        r = e.retry_after                       # seconds, or a timedelta in newer versions
        wait = int(r.total_seconds() if hasattr(r, "total_seconds") else r) + 1
        db.log_failed(row["id"], wait, "flood wait", MAX_ATTEMPTS)
        return False
    except TelegramError as e:
        attempts = db.log_failed(row["id"], min(3600, 15 * 2 ** min(row["attempts"], 8)), str(e), MAX_ATTEMPTS)
        log.warning("Log to %s failed (attempt %s): %s", row["kind"], attempts, e)
        if attempts == 3 and row["kind"] not in _warned and config.OWNER_ID:
            _warned.add(row["kind"])
            try:
                await bot.send_message(config.OWNER_ID,
                                       f"⚠️ Avalon can't post to your <b>{row['kind']}</b> log group: "
                                       f"{esc(str(e))}\nLogs are kept and retried. Check the bot is "
                                       f"still in that group. /logqueue shows the backlog.",
                                       parse_mode=HTML)
            except TelegramError:
                pass
        return False
    db.log_sent(row["id"])
    _warned.discard(row["kind"])
    return True


async def retry_loop(bot) -> None:
    """Runs for the bot's whole life (started in main.post_init)."""
    while True:
        await asyncio.sleep(RETRY_EVERY)
        try:
            for row in db.due_logs():
                await _deliver(bot, row)
        except Exception:  # never let the retry loop die
            log.exception("Log retry sweep failed")


# ---------------------------------------------------------------- log-group privacy check

async def check_log_groups(bot) -> list[str]:
    """Verify every log chat is private and owner-only, as far as the Bot API allows:
    no public @username, only the owner and the bot as members, only owner/bot as admins.
    Returns problems found (empty = all good)."""
    problems, seen = [], set()
    for kind, chat_id in config.LOG_TARGETS.items():
        if not chat_id or chat_id in seen:
            continue
        seen.add(chat_id)
        try:
            chat = await bot.get_chat(chat_id)
            count = await bot.get_chat_member_count(chat_id)
            admins = await bot.get_chat_administrators(chat_id)
        except TelegramError as e:
            problems.append(f"{kind}: can't inspect the group ({e}) — is the bot still a member?")
            continue
        if getattr(chat, "username", None):
            problems.append(f"{kind}: group is PUBLIC (@{chat.username}) — make it private")
        bot_id = (await bot.get_me()).id
        allowed = {config.OWNER_ID, bot_id}
        others = [a.user.id for a in admins if a.user.id not in allowed]
        if others:
            problems.append(f"{kind}: {len(others)} admin(s) other than you and the bot")
        if count > 2:
            problems.append(f"{kind}: {count} members — should be only you and the bot "
                            f"({count - 2} extra)")
        if config.OWNER_ID and config.OWNER_ID not in [a.user.id for a in admins]:
            try:
                member = await bot.get_chat_member(chat_id, config.OWNER_ID)
                if member.status in ("left", "kicked"):
                    problems.append(f"{kind}: you (the owner) are not in this group")
            except TelegramError:
                problems.append(f"{kind}: couldn't confirm you're in this group")
    return problems
