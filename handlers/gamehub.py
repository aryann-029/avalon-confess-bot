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
from telegram.ext import CallbackQueryHandler, CommandHandler, ContextTypes

import config
import db
import logs
import wordlists
from handlers import router, wordchain, wordseek
from handlers.games import CUR, CURN, DROP_TIMEOUT, SPEED_REWARDS, _board, mention
from utils import HTML, respond, safe_send

SCRAMBLE_INFO = (
    "🌟 <b>Scramble</b>\n\n"
    "Every hour, on the hour, a scrambled word drops into the group — any everyday English word, "
    "from easy to tricky. Type the right word first to win.\n\n"
    f"{CUR} <b>Faster = more {CURN}:</b> "
    + " · ".join(f"≤{s // 60}m: +{p}" if s >= 60 else f"≤{s}s: +{p}" for s, p in SPEED_REWARDS)
    + f"\nUnsolved words fade after {DROP_TIMEOUT // 60} minutes.\n\n"
    "/scramble [rounds] — play rounds now (hint after 20s)\n"
    "/drops on · /drops off — hourly drops (group admins)"
)

TROUBLESHOOT = (
    "🛠 <b>Troubleshooting</b>\n\n"
    "<b>The bot ignores guesses or words</b>\n"
    "→ Make Avalon a group admin, or in @BotFather send /setprivacy → Disable.\n\n"
    "<b>The bot doesn't answer /new, /startclassic…</b>\n"
    "1. The bot isn't in the group or is muted → add or unmute it\n"
    "2. Slow mode is on → turn it off\n"
    "3. Lots of commands were spammed → Telegram is rate-limiting; wait a minute\n"
    "4. No reply to /ping → the bot may be restarting; try again shortly\n\n"
    "<b>\"Another game is running\"</b> → finish it, or /end (WordSeek) · /stopgame\n"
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


def help_markup():
    return Markup([
        [Btn("🌙 WordSeek", callback_data="gh:seek"), Btn("🔗 Word Chain", callback_data="gh:chain")],
        [Btn("🌟 Scramble", callback_data="gh:scr"), Btn("🛠 Troubleshoot", callback_data="gh:fix")],
        [Btn("🏆 Scores & leaderboards", callback_data="gh:scores")],
    ])


def back_markup():
    return Markup([[Btn("‹ All games", callback_data="gh:menu")]])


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
    await respond(update, HELP_OVERVIEW, help_markup())


async def help_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    page = update.callback_query.data.split(":")[1]
    await update.callback_query.answer()
    await respond(update, PAGES[page](), help_markup() if page == "menu" else back_markup())


GAMEINFO = (
    "🎮 <b>Avalon Games</b>\n\n"
    "🌙 <b>WordSeek</b> — guess the hidden word\n"
    "/new · /new4 · /new6 · /daily\n\n"
    "🔗 <b>Word Chain</b> — next word starts with the last letter\n"
    "/startclassic · /starthard · /startchaos\n"
    "/startcfl · /startrfl · /startbl · /startrl\n"
    "/startelim · /startmelim\n\n"
    "🌟 <b>Scramble</b> — unscramble the word\n"
    "/scramble · drops every hour\n\n"
    "📖 Full guides: /wordseek · /chaininfo · /scrambleinfo"
)


async def gameinfo_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(GAMEINFO, parse_mode=HTML)


async def scrambleinfo_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(SCRAMBLE_INFO, parse_mode=HTML)


async def troubleshoot_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(TROUBLESHOOT, parse_mode=HTML)


# ---------------------------------------------------------------- dictionary requests

def _clean_words(args) -> list[str]:
    return list(dict.fromkeys(w.lower() for w in (args or []) if w.isalpha() and 2 <= len(w) <= 30))


async def reqaddword_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    words = _clean_words(context.args)
    if not words:
        return await update.effective_message.reply_text(REQ_RULES, parse_mode=HTML)
    user = update.effective_user
    existing, rejected, pending, submitted = [], [], [], []
    for w in words[:20]:
        if wordlists.is_word(w):
            existing.append(w)
            continue
        st = db.word_request_status(w)
        if st and st["status"] == "rejected":
            rejected.append((w, st["reason"]))
        elif st and st["status"] == "pending":
            pending.append(w)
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
    await update.effective_message.reply_text("\n".join(lines), parse_mode=HTML)
    if submitted and config.OWNER_ID:
        for w in submitted:
            await safe_send(context.bot, config.OWNER_ID,
                            f"📖 <b>Word request</b>: <code>{w}</code>\nfrom {logs.who(user.id)}",
                            reply_markup=Markup([[Btn("✅ Add", callback_data=f"rw:a:{w}"),
                                                  Btn("❌ Reject", callback_data=f"rw:r:{w}")]]))


def _accept(word: str):
    db.decide_word(word, True)
    wordlists.add_word(word)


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
    db.decide_word(w, False, reason)
    await update.effective_message.reply_text(f"❌ <i>{w.capitalize()}</i> rejected.", parse_mode=HTML)


async def word_decision_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if q.from_user.id != config.OWNER_ID:
        return await q.answer("Owner only.", show_alert=True)
    _, action, w = q.data.split(":")
    if action == "a":
        _accept(w)
    else:
        db.decide_word(w, False)
    await q.answer("Added" if action == "a" else "Rejected")
    try:
        await q.edit_message_text(f"{'✅ Added' if action == 'a' else '❌ Rejected'}: <code>{w}</code>", parse_mode=HTML)
    except Exception:
        pass


# ---------------------------------------------------------------- feedback

async def feedback_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = " ".join(context.args or []).strip()
    if not text:
        return await update.effective_message.reply_text("💬 Usage: /feedback your message — it goes straight "
                                                         "to the Avalon team.")
    if config.OWNER_ID:
        chat = update.effective_chat
        where = "DM" if chat.type == ChatType.PRIVATE else html.escape(chat.title or str(chat.id))
        await safe_send(context.bot, config.OWNER_ID,
                        f"💬 <b>Feedback</b> · {where}\nfrom {logs.who(update.effective_user.id)}\n\n"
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
    if msg.reply_to_message and msg.reply_to_message.from_user:
        u = msg.reply_to_message.from_user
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
    app.add_handler(CallbackQueryHandler(help_cb, pattern=r"^gh:(seek|chain|scr|fix|scores|menu)$"))
    app.add_handler(CallbackQueryHandler(word_decision_cb, pattern=r"^rw:[ar]:[a-z]+$"))
