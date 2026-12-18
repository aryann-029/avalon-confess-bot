import html
import logging
import time

from telegram import LinkPreviewOptions
from telegram.constants import ParseMode
from telegram.error import BadRequest, TelegramError

import config

log = logging.getLogger(__name__)
HTML = ParseMode.HTML
NO_PREVIEW = LinkPreviewOptions(is_disabled=True)


def esc(text: str) -> str:
    return html.escape(text or "")


def shorten(text: str, limit: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def quote(text: str, limit: int | None = None) -> str:
    """User text inside a blockquote; long text collapses (tap to expand)."""
    text = shorten(text, limit) if limit else (text or "")
    tag = "blockquote expandable" if len(text) > 500 else "blockquote"
    return f"<{tag}>{esc(text)}</blockquote>"


def fmt_confession(no: int, text: str, mood: str | None = None) -> str:
    """In-bot view of a confession."""
    import moods
    tag = f" · {moods.label(mood)}" if moods.label(mood) else ""
    return f"🌙 <b>Confession #{no}</b>{tag}\n{quote(text)}"


def fmt_channel_post(no: int, text: str, mood: str | None = None) -> str:
    """Clean card for the public channel."""
    import moods
    tags = " ".join(t for t in (f"#confession{no}", moods.hashtag(mood)) if t)
    return f"{fmt_confession(no, text, mood)}\n🕊 <i>anonymous</i> · {tags}"


def ago(ts: int) -> str:
    diff = max(0, int(time.time()) - int(ts or 0))
    if diff < 60:
        return "just now"
    if diff < 3600:
        return f"{diff // 60}m ago"
    if diff < 86400:
        return f"{diff // 3600}h ago"
    return f"{diff // 86400}d ago"


def channel_url() -> str | None:
    ch = config.CHANNEL_ID
    return f"https://t.me/{ch[1:]}" if isinstance(ch, str) and ch.startswith("@") else None


def post_url(channel_msg_id: int | None) -> str | None:
    """Link to a channel post, if we can build one."""
    if not channel_msg_id:
        return None
    ch = config.CHANNEL_ID
    if isinstance(ch, str) and ch.startswith("@"):
        return f"https://t.me/{ch[1:]}/{channel_msg_id}"
    if isinstance(ch, int) and str(ch).startswith("-100"):
        return f"https://t.me/c/{str(ch)[4:]}/{channel_msg_id}"
    return None


async def safe_send(bot, chat_id, text, **kwargs):
    """Send a message; return None instead of crashing if the user blocked the bot etc."""
    kwargs.setdefault("parse_mode", HTML)
    kwargs.setdefault("link_preview_options", NO_PREVIEW)
    try:
        return await bot.send_message(chat_id, text, **kwargs)
    except TelegramError as e:
        log.warning("Could not send to %s: %s", chat_id, e)
        return None


async def respond(update, text: str, markup=None, **kwargs):
    """Show a screen. From a button: edit that message in place (app-like navigation).
    From a typed message or command: send a new message."""
    kwargs.setdefault("parse_mode", HTML)
    kwargs.setdefault("link_preview_options", NO_PREVIEW)
    query = update.callback_query
    if query and query.message and getattr(query.message, "is_accessible", True):
        if getattr(query.message, "photo", None):   # the banner card: change its caption in place
            if len(text) <= 1024:
                try:
                    return await query.edit_message_caption(caption=text, reply_markup=markup,
                                                            parse_mode=kwargs["parse_mode"])
                except BadRequest as e:
                    if "not modified" in str(e).lower():
                        return None
                except TelegramError:
                    pass
            try:                         # too long for a caption: replace the card with text
                await query.message.delete()
            except TelegramError:
                pass
            return await query.get_bot().send_message(update.effective_chat.id, text,
                                                      reply_markup=markup, **kwargs)
        try:
            return await query.edit_message_text(text, reply_markup=markup, **kwargs)
        except BadRequest as e:
            if "not modified" in str(e).lower():
                return None
        except TelegramError:
            pass
    if update.effective_message and getattr(update.effective_message, "is_accessible", True):
        return await update.effective_message.reply_text(text, reply_markup=markup, **kwargs)
    return await safe_send(query.get_bot(), update.effective_chat.id, text, reply_markup=markup, **kwargs)


async def remove_from_channel(bot, confession) -> None:
    """Delete a confession's channel post; if Telegram refuses, overwrite it instead."""
    msg_id = confession["channel_msg_id"]
    if not msg_id:
        return
    try:
        await bot.delete_message(config.CHANNEL_ID, msg_id)
    except TelegramError:
        try:
            await bot.edit_message_text(
                "🗑 <i>This confession was removed.</i>",
                chat_id=config.CHANNEL_ID, message_id=msg_id, parse_mode=HTML,
            )
        except TelegramError as e:
            log.warning("Could not remove channel post %s: %s", msg_id, e)


async def mark_done(query, note: str) -> None:
    """Append a note to a moderator message and remove its buttons (text or photo/video message)."""
    msg = query.message
    try:
        if msg is None or not getattr(msg, "is_accessible", True):
            await query.edit_message_reply_markup(None)
        elif msg.photo or msg.video:            # captions are short: note it as a reply instead
            await query.edit_message_reply_markup(None)
            await msg.reply_text(f"<i>{note}</i>", parse_mode=HTML)
        else:
            await query.edit_message_text(f"{msg.text_html}\n\n<i>{note}</i>",
                                          parse_mode=HTML, link_preview_options=NO_PREVIEW)
    except TelegramError as e:
        log.warning("Could not edit admin message: %s", e)
