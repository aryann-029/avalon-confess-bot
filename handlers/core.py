"""Step 1: home screen, help, rules, cancel, ban gatekeeper and the free-text router."""
import html
import logging
import os
import traceback

from telegram import Update
from telegram.constants import ChatType
from telegram.error import BadRequest, Forbidden, NetworkError, TelegramError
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
    """Runs before every other handler: keeps the owner-only name mapping current and stops
    banned users. Logs one "New user" line the first time someone uses the bot privately; opening
    menus and browsing are not logged."""
    user = update.effective_user
    if user is None or user.is_bot:
        return
    chat = update.effective_chat
    if chat and chat.type == ChatType.PRIVATE:
        db.add_user(user.id, user.username, user.full_name)
    else:
        # groups/channels: don't collect everyone who chats there — only keep known names fresh
        db.refresh_user(user.id, user.username, user.full_name)
    if chat and chat.type == ChatType.PRIVATE and db.mark_started(user.id):
        msg = update.effective_message
        text = (msg.text or "") if msg else ""
        how = "opened a link" if text.startswith("/start ") and text.split(maxsplit=1)[1:] else "started the bot"
        await logs.send(context.bot, "system",
                        f"👤 <b>New user</b> · {how}\n{logs.who(user.id)}\n"
                        f"🕒 {logs.stamp()} · users: <b>{db.started_count()}</b>")
    if user.id in config.ADMIN_IDS or not db.is_banned(user.id):
        return
    if update.callback_query:
        await update.callback_query.answer("🚫 You are banned from Avalon.", show_alert=True)
    elif update.effective_chat and update.effective_chat.type == ChatType.PRIVATE:
        await update.effective_message.reply_text("🚫 You are banned from Avalon.")
    raise ApplicationHandlerStop


BANNER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "banner.jpg")


@router.on_menu("home")
async def home(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Home = the Avalon banner with a short caption. Menus then change this same card."""
    router.clear_state(context)
    received = db.user_counts(update.effective_user.id)["received"]
    text = texts.WELCOME + (texts.WELCOME_INBOX.format(n=received) if received else "") + texts.WELCOME_FOOT
    markup = kb.main_menu()
    query = update.callback_query
    if query and getattr(query.message, "photo", None):
        return await respond(update, text, markup)
    if query and query.message and getattr(query.message, "is_accessible", True):   # leaving a text screen
        try:
            await query.message.delete()
        except TelegramError:
            pass
    banner = context.bot_data.get("banner_id")
    try:
        if banner:
            sent = await context.bot.send_photo(update.effective_chat.id, banner, caption=text,
                                                parse_mode=HTML, reply_markup=markup)
        else:
            with open(BANNER, "rb") as f:
                sent = await context.bot.send_photo(update.effective_chat.id, f, caption=text,
                                                    parse_mode=HTML, reply_markup=markup)
            context.bot_data["banner_id"] = sent.photo[-1].file_id   # upload once, reuse after
    except (TelegramError, OSError):
        await context.bot.send_message(update.effective_chat.id, text, parse_mode=HTML,
                                       reply_markup=markup)


@router.on_menu("more")
async def more(update: Update, context: ContextTypes.DEFAULT_TYPE):
    community = (f"https://t.me/{config.COMMUNITY_GROUP.lstrip('@')}" if config.COMMUNITY_GROUP else None)
    await respond(update, texts.MORE, kb.more(channel_url(), community))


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
    await respond(update, text, kb.back_more())


@router.on_menu("privacy")
async def privacy_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await respond(update, texts.PRIVACY_DETAILS, kb.back_more())


@router.on_menu("rules")
async def rules_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await respond(update, texts.RULES, kb.back_more())


async def id_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Setup helper: shows the chat ID. Works in DMs, groups and channels."""
    text = f"Chat ID: <code>{update.effective_chat.id}</code>"
    if update.effective_user:
        text += f"\nYour user ID: <code>{update.effective_user.id}</code>"
    await update.effective_message.reply_text(text, parse_mode=HTML)


async def ping_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Anyone: is the bot alive, and how fast is it answering?"""
    import time
    started = time.perf_counter()
    msg = await update.effective_message.reply_text("🏓 …")
    ms = (time.perf_counter() - started) * 1000
    mood = "smooth as moonlight 🌙" if ms < 300 else "a little sleepy 🌫" if ms < 1000 else "slow right now 🐢"
    try:
        await msg.edit_text(f"🏓 <b>Pong!</b> · {ms:.0f} ms\n<i>Avalon is awake — {mood}</i>", parse_mode=HTML)
    except TelegramError:
        pass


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


_net_errors: list[float] = []


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE):
    err = context.error
    if isinstance(err, (BadRequest, Forbidden)) and any(
            s in str(err).lower() for s in ("not enough rights", "chat_write_forbidden", "bot was kicked",
                                            "bot is not a member", "have no rights to send")):
        # a group muted or removed Avalon — nothing to fix on our side
        log.info("Can't post in a chat (muted or removed): %s", err)
        return
    # BadRequest is a subclass of NetworkError in python-telegram-bot, but it means a real bug:
    # only true connection problems count as blips
    if isinstance(err, NetworkError) and not isinstance(err, BadRequest):
        # Telegram connection blips (Bad Gateway, timeouts). The bot retries by itself, so
        # these don't go to System Logs — unless they keep happening (a real outage).
        import time
        now = time.time()
        _net_errors[:] = [t for t in _net_errors if now - t < 600] + [now]
        log.warning("Telegram network blip: %s", err)
        if len(_net_errors) == 10:
            await logs.send(context.bot, "system", "⚠️ <b>Telegram connection trouble</b>\n"
                                                   "10 network errors in 10 minutes — the bot keeps retrying.")
        return
    log.error("Unhandled error", exc_info=err)
    tb = "".join(traceback.format_exception(type(err), err, err.__traceback__))[-1500:]
    where = ""
    chat, user = getattr(update, "effective_chat", None), getattr(update, "effective_user", None)
    if chat or user:
        query, msg = getattr(update, "callback_query", None), getattr(update, "effective_message", None)
        what = query.data if query else ((getattr(msg, "text", None) or "")[:40] if msg else "")
        where = (f"\n📍 {html.escape(chat.type if chat else '?')} <code>{chat.id if chat else '?'}</code>"
                 f" · user <code>{user.id if user else '?'}</code> · <code>{html.escape(what or '-')}</code>")
    await logs.send(context.bot, "system",
                    f"⚠️ <b>Error:</b> {html.escape(type(err).__name__)}: "
                    f"{html.escape(str(err))[:300]}{where}\n<pre>{html.escape(tb)}</pre>")


def register(app):
    app.add_handler(TypeHandler(Update, gatekeeper), group=-1)
    app.add_handler(CommandHandler("start", start, filters=PRIVATE))
    app.add_handler(CommandHandler("help", help_cmd, filters=PRIVATE))
    app.add_handler(CommandHandler("rules", rules_cmd, filters=PRIVATE))
    app.add_handler(CommandHandler("privacy", privacy_cmd, filters=PRIVATE))
    app.add_handler(CommandHandler("id", id_cmd))
    app.add_handler(CommandHandler("ping", ping_cmd))
    app.add_handler(MessageHandler(filters.UpdateType.CHANNEL_POST & filters.Regex(r"^/id\b"), id_cmd))
    app.add_handler(CommandHandler("cancel", cancel, filters=PRIVATE))
    app.add_handler(CallbackQueryHandler(menu_cb, pattern=r"^menu:"))
    app.add_handler(CallbackQueryHandler(cancel, pattern=r"^cancel$"))
    app.add_handler(CallbackQueryHandler(noop_cb, pattern=r"^noop$"))
    # UpdateType.MESSAGE: edited messages are ignored (they'd re-run the last step or crash)
    new = filters.UpdateType.MESSAGE
    app.add_handler(MessageHandler(PRIVATE & new & filters.TEXT & ~filters.COMMAND, text_input))
    app.add_handler(MessageHandler(PRIVATE & new & ~filters.TEXT & ~filters.COMMAND, non_text))
    app.add_error_handler(on_error)
