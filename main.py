"""Avalon — anonymous confessions & anonymous inbox bot.  Run:  python main.py"""
import logging

from telegram import BotCommand, BotCommandScopeAllGroupChats, BotCommandScopeAllPrivateChats, Update
from telegram.ext import Application

import config
import db
import asyncio

import logs
from handlers import admin, anon, browse, confess, core, games, owner

# Each step of the project adds a module here (core must stay first).
MODULES = (core, confess, browse, anon, admin, owner, games)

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
    ("top", "World leaderboard"),
    ("stardust", "Your ✨ Stardust from group games"),
    ("help", "All commands"),
    ("rules", "Rules"),
    ("cancel", "Cancel what you are doing"),
]

GROUP_COMMANDS = [
    ("games", "Play a gentle word game"),
    ("moon", "Moonword — /moon 4 or /moon 5"),
    ("chain", "Letter Chain"),
    ("scramble", "Starlight Scramble rounds — /scramble 5"),
    ("top", "Leaderboards: this group and the world"),
    ("stardust", "Your ✨ Stardust"),
    ("groups", "Most active groups today"),
    ("drops", "Falling stars on/off (admins)"),
    ("stopgame", "Stop the current game"),
    ("ping", "Check that Avalon is awake"),
]

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("avalon")


async def post_init(app: Application):
    await app.bot.set_my_commands([BotCommand(c, d) for c, d in COMMANDS],
                                  scope=BotCommandScopeAllPrivateChats())
    await app.bot.set_my_commands([BotCommand(c, d) for c, d in GROUP_COMMANDS],
                                  scope=BotCommandScopeAllGroupChats())
    log.info("Avalon is running as @%s", app.bot.username)
    if not config.ADMIN_IDS:
        log.warning("ADMIN_IDS is empty — nobody can approve confessions!")
    log.info("Owner configured: %s · moderators: %d", "yes" if config.OWNER_ID else "NO",
             len(config.ADMIN_IDS - {config.OWNER_ID}))
    app.bot_data["log_retry"] = asyncio.get_running_loop().create_task(logs.retry_loop(app.bot))
    app.bot_data["backup"] = asyncio.get_running_loop().create_task(owner.backup_loop(app.bot))
    app.bot_data["drops"] = asyncio.get_running_loop().create_task(games.drop_loop(app.bot))
    try:
        await owner.startup_check(app.bot)
    except Exception:
        log.exception("Log-group startup check failed")


async def post_shutdown(app: Application):
    for key in ("log_retry", "backup", "drops"):
        task = app.bot_data.get(key)
        if task:
            task.cancel()


def main():
    db.init()
    app = Application.builder().token(config.BOT_TOKEN).post_init(post_init).post_shutdown(post_shutdown).build()
    for module in MODULES:
        module.register(app)
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)


if __name__ == "__main__":
    main()
