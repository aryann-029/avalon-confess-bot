"""Moderator logs. Every event goes to a log chat chosen by kind:

  confessions  every confession submitted, and deletions by authors
  inbox        anonymous-message activity (metadata only: no text, no media, no identities)
  mod          approvals, rejections, removals, reports, bans
  system       new-user count and bot errors

Logs never contain names, usernames or Telegram IDs. People appear as an anonymous code
like u-3f9a2c1b: the same person always gets the same code (so repeat abusers can be
spotted and banned with /ban u-3f9a2c1b), but the code can't be turned back into a
Telegram account by anyone reading the logs.

Configure with LOG_CHAT_ID (all kinds) or LOG_<KIND>_ID.
"""
import hashlib
import hmac

import config
from utils import safe_send


def ref(user_id: int | None) -> str:
    """Anonymous, stable code for a user (keyed hash — not reversible from the logs)."""
    if not user_id:
        return "u-unknown"
    digest = hmac.new(config.BOT_TOKEN.encode(), str(user_id).encode(), hashlib.sha256).hexdigest()
    return f"u-{digest[:8]}"


def ref_html(user_id: int | None) -> str:
    return f"<code>{ref(user_id)}</code>"


async def send(bot, kind: str, text: str) -> None:
    chat = config.LOG_TARGETS.get(kind)
    if chat:
        await safe_send(bot, chat, text)
