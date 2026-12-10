"""Step 1: start menu, help, rules, cancel, ban gatekeeper and the free-text router."""
import logging

from telegram import Update
from telegram.constants import ChatType
from telegram.ext import (ApplicationHandlerStop, CallbackQueryHandler, CommandHandler,
                          ContextTypes, MessageHandler, TypeHandler, filters)

import config
import db
import keyboards as kb
import texts
from handlers import router
from utils import HTML

log = logging.getLogger(__name__)
PRIVATE = filters.ChatType.PRIVATE


async def gatekeeper(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Runs before every other handler: registers the user and stops banned users."""
    user = update.effective_user
    if user is None or user.is_bot:
        return
    db.add_user(user.id)
    if user.id in config.ADMIN_IDS or not db.is_banned(user.id):
        return
    if update.callback_query:
        await update.callback_query.answer("🚫 You are banned from Avalon.", show_alert=True)
    elif update.effective_chat and update.effective_chat.type == ChatType.PRIVATE:
        await update.effective_message.reply_text("🚫 You are banned from Avalon.")
    raise ApplicationHandlerStop


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    router.clear_state(context)
    # /start <code> comes from someone opening an anonymous link
    if context.args and router.DEEP_LINK["handler"]:
        return await router.DEEP_LINK["handler"](update, context, context.args[0])
    await update.effective_message.reply_text(texts.WELCOME, parse_mode=HTML,
                                              reply_markup=kb.main_menu())


@router.on_menu("help")
async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(texts.HELP, parse_mode=HTML)


@router.on_menu("rules")
async def rules_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(texts.RULES, parse_mode=HTML)


async def id_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Setup helper: shows the chat ID (use it in the admin group to get ADMIN_CHAT_ID)."""
    await update.effective_message.reply_text(
        f"Chat ID: <code>{update.effective_chat.id}</code>\n"
        f"Your user ID: <code>{update.effective_user.id}</code>",
        parse_mode=HTML,
    )


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    router.clear_state(context)
    context.user_data.pop("draft", None)
    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.edit_message_text("✖️ Cancelled.")
    else:
        await update.effective_message.reply_text("✖️ Cancelled. /start for the menu.")


async def menu_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    router.clear_state(context)
    action = router.MENU_ACTIONS.get(query.data.split(":", 1)[1])
    if action:
        await action(update, context)
    else:
        await query.message.reply_text("Coming soon ✨")


async def text_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Every plain text message in private chat lands here and goes to whatever the
    user is currently doing (writing a confession, an anonymous message, a search...)."""
    state = router.get_state(context)
    if not state:
        return await update.message.reply_text("Use /start to open the menu 🌙")
    name, *args = state
    handler = router.STATE_HANDLERS.get(name)
    if handler is None:
        router.clear_state(context)
        return await update.message.reply_text("Something went wrong — use /start.")
    await handler(update, context, update.message.text, *args)


async def non_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if router.get_state(context):
        await update.message.reply_text("✍️ Only text is supported for now.")


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE):
    log.error("Unhandled error", exc_info=context.error)


def register(app):
    app.add_handler(TypeHandler(Update, gatekeeper), group=-1)
    app.add_handler(CommandHandler("start", start, filters=PRIVATE))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("rules", rules_cmd))
    app.add_handler(CommandHandler("id", id_cmd))
    app.add_handler(CommandHandler("cancel", cancel, filters=PRIVATE))
    app.add_handler(CallbackQueryHandler(menu_cb, pattern=r"^menu:"))
    app.add_handler(CallbackQueryHandler(cancel, pattern=r"^cancel$"))
    app.add_handler(MessageHandler(PRIVATE & filters.TEXT & ~filters.COMMAND, text_input))
    app.add_handler(MessageHandler(PRIVATE & ~filters.TEXT & ~filters.COMMAND, non_text))
    app.add_error_handler(on_error)
