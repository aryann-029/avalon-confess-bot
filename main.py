"""Avalon — anonymous confessions & anonymous inbox bot.  Run:  python main.py"""
import logging

from telegram import BotCommand, BotCommandScopeAllPrivateChats, Update
from telegram.ext import Application

import config
import db
from handlers import admin, anon, browse, confess, core

# Each step of the project adds a module here (core must stay first).
MODULES = (core, confess, browse, anon, admin)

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
    ("help", "All commands"),
    ("rules", "Rules"),
    ("cancel", "Cancel what you are doing"),
]

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("avalon")


async def post_init(app: Application):
    await app.bot.set_my_commands([BotCommand(c, d) for c, d in COMMANDS],
                                  scope=BotCommandScopeAllPrivateChats())
    log.info("Avalon is running as @%s", app.bot.username)
    if not config.ADMIN_IDS:
        log.warning("ADMIN_IDS is empty — nobody can approve confessions!")


def main():
    db.init()
    app = Application.builder().token(config.BOT_TOKEN).post_init(post_init).build()
    for module in MODULES:
        module.register(app)
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)


if __name__ == "__main__":
    main()
