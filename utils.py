import html
import logging

from telegram.constants import ParseMode
from telegram.error import TelegramError

import config

log = logging.getLogger(__name__)
HTML = ParseMode.HTML


def esc(text: str) -> str:
    return html.escape(text or "")


def shorten(text: str, limit: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def fmt_confession(no: int, text: str) -> str:
    return f"🌙 <b>Confession #{no}</b>\n\n{esc(text)}"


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
    try:
        return await bot.send_message(chat_id, text, **kwargs)
    except TelegramError as e:
        log.warning("Could not send to %s: %s", chat_id, e)
        return None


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
    """Append a note to an admin message and remove its buttons."""
    try:
        await query.edit_message_text(
            f"{query.message.text_html}\n\n<i>{note}</i>", parse_mode=HTML
        )
    except TelegramError as e:
        log.warning("Could not edit admin message: %s", e)
