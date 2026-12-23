"""Avalon — anonymous confessions & anonymous inbox bot.  Run:  python main.py"""
import logging

from telegram import (BotCommand, BotCommandScopeAllGroupChats, BotCommandScopeAllPrivateChats,
                      BotCommandScopeChat, Update)
from telegram.error import TelegramError
from telegram.ext import Application

import config
import db
import logs
from handlers import admin, anon, browse, confess, core, gamehub, games, owner, wordchain, wordseek

# Each step of the project adds a module here (core must stay first).
MODULES = (core, confess, browse, anon, admin, owner, games, wordseek, wordchain, gamehub)

COMMANDS = [
    ("start", "Main menu"),
    ("confess", "Post an anonymous confession"),
    ("random", "A random confession"),
    ("latest", "Newest confessions"),
    ("search", "Search confessions"),
    ("mine", "Your confessions"),
    ("delete", "Delete one of your confessions"),
    ("mylink", "Your anonymous message link"),
    ("resetlink", "New link (old one stops working)"),
    ("pause", "Pause or resume your inbox"),
    ("link", "Share your Telegram profile with your chat partner"),
    ("privacy", "How your privacy is protected"),
    ("ping", "Check that Avalon is awake"),
    ("games", "Word games for your groups"),
    ("daily", "Daily WordSeek puzzle"),
    ("mystats", "Your game stats"),
    ("top", "World leaderboard"),
    ("stardust", "Your ✨ Stardust from group games"),
    ("help", "All commands"),
    ("rules", "Rules"),
    ("cancel", "Cancel what you are doing"),
]

MOD_COMMANDS = [
    ("pending", "Re-send confessions still waiting for review"),
    ("stats", "Confession and user numbers"),
    ("ban", "Ban the author/sender: /ban c42 or m17"),
    ("unban", "Undo a ban: /unban c42"),
    ("whois", "Owner: who is behind c42 / m17 / C12"),
]
GROUP_COMMANDS = [
    ("help", "All games and how to play"),
    ("new", "WordSeek — guess the 5-letter word"),
    ("new4", "WordSeek with 4 letters"),
    ("new6", "WordSeek with 6 letters"),
    ("end", "End the WordSeek game"),
    ("startclassic", "Word Chain — classic"),
    ("startelim", "Word Chain — elimination"),
    ("join", "Join the Word Chain lobby"),
    ("scramble", "Scramble rounds now"),
    ("leaderboard", "Leaderboards: /leaderboard global week"),
    ("top", "This group and the world"),
    ("score", "Your Stardust"),
    ("gameinfo", "Every game mode explained"),
    ("reqaddword", "Request a missing word"),
    ("stopgame", "Stop the current game"),
]

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("avalon")


async def post_init(app: Application):
    await app.bot.set_my_commands([BotCommand(c, d) for c, d in COMMANDS],
                                  scope=BotCommandScopeAllPrivateChats())
    await app.bot.set_my_commands([BotCommand(c, d) for c, d in GROUP_COMMANDS],
                                  scope=BotCommandScopeAllGroupChats())
    try:                                          # the review group gets the moderator commands
        await app.bot.set_my_commands([BotCommand(c, d) for c, d in MOD_COMMANDS],
                                      scope=BotCommandScopeChat(config.ADMIN_CHAT_ID))
    except TelegramError as e:
        log.warning("Couldn't set the review group's command menu: %s", e)
    log.info("Avalon is running as @%s", app.bot.username)
    if not config.ADMIN_IDS:
        log.warning("ADMIN_IDS is empty — nobody can approve confessions!")
    log.info("Owner configured: %s · moderators: %d", "yes" if config.OWNER_ID else "NO",
             len(config.ADMIN_IDS - {config.OWNER_ID}))
    app.bot_data["log_retry"] = games.spawn(logs.retry_loop(app.bot))
    app.bot_data["backup"] = games.spawn(owner.backup_loop(app.bot))
    app.bot_data["drops"] = games.spawn(games.drop_loop(app.bot))
    try:
        await games.notify_interrupted(app.bot)
    except Exception:
        log.exception("Could not notify interrupted games")
    try:
        await owner.startup_check(app.bot)
    except Exception:
        log.exception("Log-group startup check failed")


async def post_shutdown(app: Application):
    """Stop every background loop and game timer, and wait for them, so a restart leaves nothing
    half-finished ("Task was destroyed but it is pending" in the logs)."""
    await games.stop_all_tasks()


def main():
    db.init()
    app = Application.builder().token(config.BOT_TOKEN).post_init(post_init).post_shutdown(post_shutdown).build()
    for module in MODULES:
        module.register(app)
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)


if __name__ == "__main__":
    main()
