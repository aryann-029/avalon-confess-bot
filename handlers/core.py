"""Step 1: home screen, help, rules, cancel, ban gatekeeper and the free-text router."""
import html
import logging
import traceback

from telegram import Update
from telegram.constants import ChatType
from telegram.ext import (ApplicationHandlerStop, CallbackQueryHandler, CommandHandler,
                          ContextTypes, MessageHandler, TypeHandler, filters)

import config
import db
import keyboards as kb
import logs
import texts
from handlers import router
from utils import HTML, channel_url, respond

log = logging.getLogger(__name__)
PRIVATE = filters.ChatType.PRIVATE


async def gatekeeper(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Runs before every other handler: registers the user (ID only) and stops banned users."""
    user = update.effective_user
    if user is None or user.is_bot:
        return
    if db.add_user(user.id):
        await logs.send(context.bot, "system",
                        f"👤 <b>New user</b> {logs.ref_html(user.id)} · total {db.stats()['users']}")
    if user.id in config.ADMIN_IDS or not db.is_banned(user.id):
        return
    if update.callback_query:
        await update.callback_query.answer("🚫 You are banned from Avalon.", show_alert=True)
    elif update.effective_chat and update.effective_chat.type == ChatType.PRIVATE:
        await update.effective_message.reply_text("🚫 You are banned from Avalon.")
    raise ApplicationHandlerStop


@router.on_menu("home")
async def home(update: Update, context: ContextTypes.DEFAULT_TYPE):
    router.clear_state(context)
    c = db.user_counts(update.effective_user.id)
    text = texts.WELCOME
    if c["confessions"] or c["received"]:
        text += (f"\n\n📊 <b>You:</b> {c['posted']} posted · {c['confessions']} written · "
                 f"{c['received']} messages received")
    await respond(update, text, kb.main_menu(channel_url()))


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    router.clear_state(context)
    # /start <code> comes from someone opening an anonymous link
    if context.args and router.DEEP_LINK["handler"]:
        return await router.DEEP_LINK["handler"](update, context, context.args[0])
    await home(update, context)


@router.on_menu("help")
async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = texts.HELP
    if config.COMMUNITY_GROUP:
        text += "\n\n" + texts.COMMUNITY.format(group=config.COMMUNITY_GROUP)
    await respond(update, text, kb.home())


@router.on_menu("privacy")
async def privacy_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await respond(update, texts.PRIVACY_DETAILS, kb.home())


@router.on_menu("rules")
async def rules_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await respond(update, texts.RULES, kb.home())


async def id_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Setup helper: shows the chat ID. Works in DMs, groups and channels."""
    text = f"Chat ID: <code>{update.effective_chat.id}</code>"
    if update.effective_user:
        text += f"\nYour user ID: <code>{update.effective_user.id}</code>"
    await update.effective_message.reply_text(text, parse_mode=HTML)


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    router.clear_state(context)
    context.user_data.pop("draft", None)
    if update.callback_query:
        await update.callback_query.answer("Cancelled")
    await home(update, context)


async def menu_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    router.clear_state(context)
    action = router.MENU_ACTIONS.get(query.data.split(":", 1)[1], home)
    await action(update, context)


async def noop_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()


async def text_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Every plain text message in private chat lands here and goes to whatever the
    user is currently doing (writing a confession, an anonymous message, a search...)."""
    state = router.get_state(context)
    if not state:
        return await home(update, context)
    name, *args = state
    handler = router.STATE_HANDLERS.get(name)
    if handler is None:
        return await home(update, context)
    await handler(update, context, update.message.text, *args)


async def non_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    state = router.get_state(context)
    if not state:
        return
    if state[0] in ("anon", "reply") and router.MEDIA["handler"]:
        return await router.MEDIA["handler"](update, context, state)
    await update.message.reply_text("✍️ Please send text here.")


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE):
    log.error("Unhandled error", exc_info=context.error)
    err = context.error
    tb = "".join(traceback.format_exception(type(err), err, err.__traceback__))[-1500:]
    await logs.send(context.bot, "system",
                    f"⚠️ <b>Error:</b> {html.escape(type(err).__name__)}: "
                    f"{html.escape(str(err))[:300]}\n<pre>{html.escape(tb)}</pre>")


def register(app):
    app.add_handler(TypeHandler(Update, gatekeeper), group=-1)
    app.add_handler(CommandHandler("start", start, filters=PRIVATE))
    app.add_handler(CommandHandler("help", help_cmd, filters=PRIVATE))
    app.add_handler(CommandHandler("rules", rules_cmd, filters=PRIVATE))
    app.add_handler(CommandHandler("privacy", privacy_cmd, filters=PRIVATE))
    app.add_handler(CommandHandler("id", id_cmd))
    app.add_handler(MessageHandler(filters.UpdateType.CHANNEL_POST & filters.Regex(r"^/id\b"), id_cmd))
    app.add_handler(CommandHandler("cancel", cancel, filters=PRIVATE))
    app.add_handler(CallbackQueryHandler(menu_cb, pattern=r"^menu:"))
    app.add_handler(CallbackQueryHandler(cancel, pattern=r"^cancel$"))
    app.add_handler(CallbackQueryHandler(noop_cb, pattern=r"^noop$"))
    app.add_handler(MessageHandler(PRIVATE & filters.TEXT & ~filters.COMMAND, text_input))
    app.add_handler(MessageHandler(PRIVATE & ~filters.TEXT & ~filters.COMMAND, non_text))
    app.add_error_handler(on_error)
