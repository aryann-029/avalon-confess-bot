"""Moderator logs. Every event goes to a log chat chosen by kind:

  confessions  every confession submitted, with its author
  inbox        every anonymous message and reply, with sender and recipient
  mod          approvals, rejections, removals, reports, bans
  system       new users and bot errors

Logs are for moderators only and are the ONLY place (with the mod group) where
identities appear. Configure with LOG_CHAT_ID (all kinds) or LOG_<KIND>_ID.
"""
import config
import db
from utils import esc, safe_send


def who(user_id: int | None) -> str:
    """Clickable name + @username + ID, for moderators."""
    if not user_id:
        return "unknown"
    u = db.get_user(user_id)
    name = esc((u["name"] if u else None) or "Unknown")
    username = f" @{esc(u['username'])}" if u and u["username"] else ""
    return f'<a href="tg://user?id={user_id}">{name}</a>{username} · <code>{user_id}</code>'


def who_tg(user) -> str:
    """Same as who(), straight from a Telegram User object."""
    username = f" @{esc(user.username)}" if user.username else ""
    return f'<a href="tg://user?id={user.id}">{esc(user.full_name)}</a>{username} · <code>{user.id}</code>'


async def send(bot, kind: str, text: str) -> None:
    chat = config.LOG_TARGETS.get(kind)
    if chat:
        await safe_send(bot, chat, text)
