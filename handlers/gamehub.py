"""Game help, dictionary requests, feedback, leaderboards and personal stats — shared by all games.

  /help (in groups) · /gameinfo · /wordseek · /chaininfo · /scrambleinfo · /troubleshoot
  /reqaddword w1 w2 … · /addword · /rejword word reason (owner) · /feedback text
  /leaderboard [group|global] [today|week|month|year|all] [wordseek|chain|scramble]
  /score [reply or user id] [group|global] [period] · /mystats
"""
import html

from telegram import InlineKeyboardButton as Btn
from telegram import InlineKeyboardMarkup as Markup
from telegram import Update
from telegram.constants import ChatType
from telegram.error import TelegramError
from telegram.ext import CallbackQueryHandler, CommandHandler, ContextTypes

import config
import db
import logs
import wordlists
from handlers import router, wordchain, wordseek
from handlers.games import (CUR, CURN, DROP_HINTS, DROP_TIMEOUT, SCRAMBLE_HINT_AFTER, SPEED_REWARDS,
                            _board, mention)
from utils import HTML, respond, safe_send

SCRAMBLE_INFO = (
    "🌟 <b>Scramble</b>\n\n"
    "Every hour, on the hour, a scrambled word drops into the group — any everyday English word, "
    "from easy to tricky. Type the right word first to win.\n\n"
    f"{CUR} <b>Faster = more {CURN}:</b> "
    + " · ".join(f"≤{s // 60}m: +{p}" if s >= 60 else f"≤{s}s: +{p}" for s, p in SPEED_REWARDS)
    + f"\n💡 Hints at {DROP_HINTS[0] // 60} and {DROP_HINTS[1] // 60} minutes · "
    f"unsolved words fade after {DROP_TIMEOUT // 60} minutes.\n\n"
    f"/scramble [rounds] — play rounds now (hint after {SCRAMBLE_HINT_AFTER}s)\n"
    "/drops on · /drops off — hourly drops (group admins)"
)

TROUBLESHOOT = (
    "🛠 <b>Troubleshooting</b>\n\n"
    "<b>The bot ignores guesses or words</b>\n"
    "→ Remove Avalon from the group and add it back, or make it a group admin.\n\n"
    "<b>The bot doesn't answer /new, /startclassic…</b>\n"
    "1. The bot isn't in the group or is muted → add or unmute it\n"
    "2. Slow mode is on → turn it off\n"
    "3. Lots of commands were spammed → Telegram is rate-limiting; wait a minute\n"
    "4. No reply to /ping → the bot may be restarting; try again shortly\n\n"
    "<b>\"A game is already running\"</b> → finish it or /end (WordSeek). Games with no activity for "
    "10 minutes close by themselves; admins can /stopgame\n"
    "<b>A real word isn't accepted</b> → check with /exists, then /reqaddword it\n\n"
    "Still stuck? /feedback your problem and it reaches the Avalon team."
)

REQ_RULES = (
    "📖 <b>Request new words</b>\n\n"
    "Before requesting, please check the word:\n"
    "• appears in a credible English dictionary (✔️ Merriam-Webster ❌ Urban Dictionary)\n"
    "• is not a proper noun (❌ names, brands, places)\n\n"
    "Usage: <code>/reqaddword word1 word2 …</code>"
)


def help_markup(private: bool = False):
    rows = [
        [Btn("🌙 WordSeek", callback_data="gh:seek"), Btn("🔗 Word Chain", callback_data="gh:chain")],
        [Btn("🌟 Scramble", callback_data="gh:scr"), Btn("🛠 Troubleshoot", callback_data="gh:fix")],
        [Btn("🏆 Scores & leaderboards", callback_data="gh:scores")],
    ]
    if private:
        rows.append([Btn("🌙 Home", callback_data="menu:home")])
    return Markup(rows)


def back_markup(private: bool = False):
    row = [Btn("‹ All games", callback_data="gh:menu")]
    if private:
        row.append(Btn("🌙 Home", callback_data="menu:home"))
    return Markup([row])


SCORES_INFO = (
    "🏆 <b>Scores & leaderboards</b>\n\n"
    f"Every game pays in {CUR} <b>{CURN}</b>.\n\n"
    "<code>/leaderboard [group|global] [today|week|month|year|all] [game]</code>\n"
    "e.g. <code>/leaderboard global week</code> · <code>/leaderboard chain month</code>\n"
    "Games: <code>wordseek</code> · <code>chain</code> · <code>scramble</code> · <code>daily</code>\n\n"
    "<code>/score</code> — yours (reply to someone to see theirs)\n"
    "<code>/top</code> — this group, with a 🌍 World button\n"
    "<code>/stardust</code> — your balance and world rank\n"
    "<code>/mystats</code> — games, wins, streaks, longest word"
)

HELP_OVERVIEW = (
    "🎲 <b>Avalon · Games</b>\n\n"
    "🌙 <b>WordSeek</b> — /new · /new4 · /new6 · /daily\n"
    "🔗 <b>Word Chain</b> — /startclassic and 8 more modes\n"
    "🌟 <b>Scramble</b> — every hour on the hour · /scramble\n\n"
    "/gameinfo · /leaderboard · /score · /mystats · /reqaddword · /feedback\n"
    "<i>Tap a game for its guide</i>"
)

PAGES = {"seek": lambda: wordseek.HOW_TO, "chain": lambda: wordchain.INFO, "scr": lambda: SCRAMBLE_INFO,
         "fix": lambda: TROUBLESHOOT, "scores": lambda: SCORES_INFO, "menu": lambda: HELP_OVERVIEW}


async def group_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(HELP_OVERVIEW, parse_mode=HTML, reply_markup=help_markup())


@router.on_menu("gamehelp")
async def help_page_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await respond(update, HELP_OVERVIEW, help_markup(update.effective_chat.type == ChatType.PRIVATE))


async def help_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    page = update.callback_query.data.split(":")[1]
    await update.callback_query.answer()
    private = update.effective_chat.type == ChatType.PRIVATE
    await respond(update, PAGES[page](), help_markup(private) if page == "menu" else back_markup(private))


def styled(text: str, data: str, style: str | None = None) -> Btn:
    """Inline button with a Telegram colour (Bot API 9.4: "success" = green; None = default grey)."""
    if not style:
        return Btn(text, callback_data=data)
    try:
        return Btn(text, callback_data=data, style=style)
    except TypeError:                      # older python-telegram-bot: send the field as-is
        return Btn(text, callback_data=data, api_kwargs={"style": style})


def info_pages() -> list[str]:
    return [wordseek.HOW_TO, wordchain.INFO, SCRAMBLE_INFO, SCORES_INFO]


def info_page(n: int) -> tuple[str, Markup]:
    pages = info_pages()
    n %= len(pages)
    text = f"{pages[n]}\n\n<i>Page {n + 1}/{len(pages)}</i>"
    prev_n, next_n = (n - 1) % len(pages), (n + 1) % len(pages)
    return text, Markup([[styled("‹ Previous", f"gi:{prev_n}"), styled("Next ›", f"gi:{next_n}", "success")]])


async def gameinfo_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text, markup = info_page(0)
    await update.effective_message.reply_text(text, parse_mode=HTML, reply_markup=markup)


async def gameinfo_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    text, markup = info_page(int(query.data.split(":")[1]))
    try:
        await query.edit_message_text(text, parse_mode=HTML, reply_markup=markup)
    except Exception as e:                 # same page tapped twice → "message is not modified"
        if "not modified" not in str(e).lower():
            raise


async def scrambleinfo_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(SCRAMBLE_INFO, parse_mode=HTML)


async def troubleshoot_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(TROUBLESHOOT, parse_mode=HTML)


# ---------------------------------------------------------------- dictionary requests

def _clean_words(args) -> list[str]:
    return list(dict.fromkeys(w.lower() for w in (args or []) if w.isalpha() and 2 <= len(w) <= 30))


REQUESTS_PER_DAY = 20      # per person, so nobody can flood the owner's DMs
FEEDBACK_EVERY = 60        # seconds between two /feedback messages from the same person


async def reqaddword_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    words = _clean_words(context.args)
    if not words:
        return await update.effective_message.reply_text(REQ_RULES, parse_mode=HTML)
    user = update.effective_user
    room = REQUESTS_PER_DAY - db.word_requests_since(user.id, db.now() - 86400)
    existing, rejected, pending, submitted, over = [], [], [], [], []
    for w in words[:20]:
        if wordlists.is_word(w):
            existing.append(w)
            continue
        st = db.word_request_status(w)
        if st and st["status"] == "rejected":
            rejected.append((w, st["reason"]))
        elif st and st["status"] == "pending":
            pending.append(w)
        elif st and st["status"] == "accepted":
            existing.append(w)
        elif len(submitted) >= room:
            over.append(w)
        else:
            db.add_word_request(w, user.id)
            submitted.append(w)
    lines = []
    if submitted:
        lines.append("📨 Submitted " + ", ".join(f"<i>{w.capitalize()}</i>" for w in submitted) + " for approval.")
    if existing:
        lines.append(", ".join(f"<i>{w.capitalize()}</i>" for w in existing) +
                     (" is" if len(existing) == 1 else " are") + " already in the word list.")
    if pending:
        lines.append(", ".join(f"<i>{w.capitalize()}</i>" for w in pending) + " — already waiting for review.")
    for w, reason in rejected:
        lines.append(f"<i>{w.capitalize()}</i> was rejected" + (f". Reason: {html.escape(reason)}." if reason else "."))
    if over:
        lines.append(f"⏳ You can request up to {REQUESTS_PER_DAY} words a day — try "
                     + ", ".join(f"<i>{w.capitalize()}</i>" for w in over) + " tomorrow.")
    await update.effective_message.reply_text("\n".join(lines), parse_mode=HTML)
    if submitted and config.OWNER_ID:
        # one message for the whole request, one Add/Reject row per word
        await safe_send(context.bot, config.OWNER_ID,
                        "📖 <b>Word request</b>: " + ", ".join(f"<code>{w}</code>" for w in submitted)
                        + f"\nfrom {logs.who_user(user)}",
                        reply_markup=Markup([[Btn(f"✅ {w}", callback_data=f"rw:a:{w}"),
                                              Btn(f"❌ {w}", callback_data=f"rw:r:{w}")] for w in submitted]))


def _accept(word: str):
    db.decide_word(word, True)
    wordlists.add_word(word)


def _reject(word: str, reason: str | None = None):
    db.decide_word(word, False, reason)
    wordlists.remove_word(word)


async def addword_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != config.OWNER_ID:
        return
    words = _clean_words(context.args)
    if not words:
        return await update.effective_message.reply_text("Usage: /addword word1 word2 …")
    for w in words:
        _accept(w)
    await update.effective_message.reply_text("✅ Added " + ", ".join(f"<i>{w.capitalize()}</i>" for w in words) +
                                              " to the word list.", parse_mode=HTML)


async def rejword_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != config.OWNER_ID:
        return
    if not context.args or not context.args[0].isalpha():
        return await update.effective_message.reply_text("Usage: /rejword word reason")
    w, reason = context.args[0].lower(), " ".join(context.args[1:]) or None
    _reject(w, reason)
    await update.effective_message.reply_text(f"❌ <i>{w.capitalize()}</i> rejected.", parse_mode=HTML)


async def word_decision_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if q.from_user.id != config.OWNER_ID:
        return await q.answer("Owner only.", show_alert=True)
    _, action, w = q.data.split(":")
    if action == "a":
        _accept(w)
    else:
        _reject(w)
    await q.answer(f"{'Added' if action == 'a' else 'Rejected'}: {w}")
    # mark that word's row as decided, keep the other words' buttons
    rows = [list(r) for r in (q.message.reply_markup.inline_keyboard if q.message and q.message.reply_markup else [])]
    rows = [[Btn(f"{'✅ added' if action == 'a' else '❌ rejected'}: {w}", callback_data="noop")]
            if any(b.callback_data in (f"rw:a:{w}", f"rw:r:{w}") for b in r) else r for r in rows]
    try:
        await q.edit_message_reply_markup(Markup(rows) if rows else None)
    except TelegramError:
        pass


# ---------------------------------------------------------------- feedback

async def feedback_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = " ".join(context.args or []).strip()
    if not text:
        return await update.effective_message.reply_text("💬 Usage: /feedback your message — it goes straight "
                                                         "to the Avalon team.")
    last = context.user_data.get("feedback_at", 0)
    if db.now() - last < FEEDBACK_EVERY:
        return await update.effective_message.reply_text("🤍 Got your last one — please wait a minute before "
                                                         "sending more feedback.")
    context.user_data["feedback_at"] = db.now()
    if config.OWNER_ID:
        chat = update.effective_chat
        where = "DM" if chat.type == ChatType.PRIVATE else html.escape(chat.title or str(chat.id))
        await safe_send(context.bot, config.OWNER_ID,
                        f"💬 <b>Feedback</b> · {where}\nfrom {logs.who_user(update.effective_user)}\n\n"
                        f"<blockquote>{html.escape(text[:3000])}</blockquote>")
    await update.effective_message.reply_text("🤍 Thank you — your feedback reached the Avalon team.")


# ---------------------------------------------------------------- leaderboards & scores

SCOPES, PERIODS = ("group", "global"), ("today", "week", "month", "year", "all")
GAMES = {"wordseek": "wordseek", "seek": "wordseek", "chain": "wordchain", "wordchain": "wordchain",
         "scramble": "scramble", "daily": "daily"}


def _parse(args, in_group: bool, default_period: str):
    scope = "group" if in_group else "global"
    period, game, target = default_period, None, None
    for a in (args or []):
        a = a.lower()
        if a in SCOPES:
            scope = a
        elif a in PERIODS:
            period = a
        elif a in GAMES:
            game = GAMES[a]
        elif a.isdigit():
            target = int(a)
    if not in_group:
        scope = "global"
    return scope, period, game, target


async def leaderboard_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    in_group = chat.type != ChatType.PRIVATE
    scope, period, game, _ = _parse(context.args, in_group, "today")
    rows = db.period_leaderboard(scope, period, chat.id, game)
    where = html.escape(chat.title or "this group") if scope == "group" else "🌍 World"
    label = {"today": "today", "week": "this week", "month": "this month", "year": "this year", "all": "all time"}[period]
    gname = {"wordseek": " · WordSeek", "wordchain": " · Word Chain", "scramble": " · Scramble",
             "daily": " · Daily"}.get(game, "")
    await update.effective_message.reply_text(
        _board(rows, f"🏆 <b>{where}</b> · {label}{gname}", "No Stardust earned yet — start a game! /games"),
        parse_mode=HTML)


async def score_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat, msg = update.effective_chat, update.effective_message
    in_group = chat.type != ChatType.PRIVATE
    scope, period, _, target = _parse(context.args, in_group, "all")
    replied = msg.reply_to_message
    if replied and msg.is_topic_message and replied.message_id == msg.message_thread_id:
        replied = None                       # that's just the topic header, not a real reply
    if replied and replied.from_user and not replied.from_user.is_bot:
        u = replied.from_user
        uid, name = u.id, u.first_name
    elif target:
        uid, name = target, "that player"
    else:
        uid, name = update.effective_user.id, update.effective_user.first_name
    s = db.user_period_score(uid, scope, period, chat.id)
    where = "this group" if scope == "group" else "everywhere"
    await msg.reply_text(f"{CUR} {mention(uid, name)} — <b>{s['points']}</b> {CURN} {where} "
                         f"({period}) · {s['wins']} 🏆", parse_mode=HTML)


async def mystats_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    rows = {r["game"]: r for r in db.user_game_stats(user.id)}
    sd = db.stardust(user.id)
    if not rows:
        return await update.effective_message.reply_text("📊 No games played yet — /games to start!")
    names = {"wordseek": "🌙 WordSeek", "wordchain": "🔗 Word Chain", "scramble": "🌟 Scramble", "daily": "📅 Daily"}
    lines = []
    for key, label in names.items():
        r = rows.get(key)
        if not r:
            continue
        line = f"{label}: {r['played']} played · {r['wins']} won"
        if key == "wordchain":
            line += f" · {r['words']} words" + (f" · longest <i>{r['longest_word']}</i>" if r["longest_word"] else "")
        if key in ("daily", "wordseek"):
            line += f" · 🔥 {r['cur_streak']} (best {r['best_streak']})"
        lines.append(line)
    await update.effective_message.reply_text(
        f"📊 <b>{html.escape(user.first_name)}'s stats</b>\n\n" + "\n".join(lines) +
        f"\n\n{CUR} {sd['total']} {CURN} · world rank #{sd['world_rank']}", parse_mode=HTML)


def register(app):
    from telegram.ext import filters
    app.add_handler(CommandHandler("help", group_help, filters=filters.ChatType.GROUPS))
    app.add_handler(CommandHandler("gameinfo", gameinfo_cmd))
    app.add_handler(CommandHandler("scrambleinfo", scrambleinfo_cmd))
    app.add_handler(CommandHandler("troubleshoot", troubleshoot_cmd))
    app.add_handler(CommandHandler(["reqaddword", "reqaddwords"], reqaddword_cmd))
    app.add_handler(CommandHandler(["addword", "addwords"], addword_cmd))
    app.add_handler(CommandHandler("rejword", rejword_cmd))
    app.add_handler(CommandHandler("feedback", feedback_cmd))
    app.add_handler(CommandHandler("leaderboard", leaderboard_cmd))
    app.add_handler(CommandHandler("score", score_cmd))
    app.add_handler(CommandHandler("mystats", mystats_cmd))
    app.add_handler(CallbackQueryHandler(gameinfo_cb, pattern=r"^gi:\d$"))
    app.add_handler(CallbackQueryHandler(help_cb, pattern=r"^gh:(seek|chain|scr|fix|scores|menu)$"))
    app.add_handler(CallbackQueryHandler(word_decision_cb, pattern=r"^rw:[ar]:[a-z]+$"))
