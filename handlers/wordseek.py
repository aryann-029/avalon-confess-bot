"""🌙 WordSeek — Avalon's take on the WordSeek group game (mechanics modelled on
binamralamsal/WordSeek, MIT; code written for Avalon).

  /new  /new4 /new5 /new6  (/new 4)   start a game   — aliases: /moon /word /moonword
  /end                                 end it (group admin or the starter; otherwise players vote)
  /daily  /pausedaily                  one puzzle a day in private chat, 6 tries, streaks
  /wordseek                            how to play

The whole group shares 30 guesses. Feedback: 🟩 right spot · 🟨 wrong spot · 🟥 not in the word.
The winner earns 30 minus the guesses already made, in ✨ Stardust.
"""
import asyncio
import datetime as dt
import hashlib
import html
import random

from telegram import Update
from telegram.constants import ChatType
from telegram.error import TelegramError
from telegram.ext import CommandHandler, ContextTypes, filters

import config
import db
import wordbank
import wordlists
from handlers import router
from handlers.games import (CUR, CURN, GAME_IDLE, _card, _later, _say, game_busy, game_over, reply, set_thread,
                            touch)
from utils import HTML

GAME = "wordseek"
MAX_GUESSES = 30
DAILY_TRIES = 6
DAILY_RESET_HOUR_IST = 6
SHOW_ROWS = 8
END_VOTES = 3
GROUPS = filters.ChatType.GROUPS

HOW_TO = (
    "🌙 <b>WordSeek</b>\n\n"
    "1. Start with /new (5 letters), /new4, /new5 or /new6\n"
    "2. Everyone guesses the hidden word by typing it in the chat\n"
    "3. 🟩 right letter, right spot · 🟨 in the word, wrong spot · 🟥 not in the word\n"
    f"4. The group shares {MAX_GUESSES} guesses — first to find it wins\n\n"
    f"{CUR} <b>Reward:</b> {MAX_GUESSES} minus the guesses already made\n\n"
    "/end — stop the game (admins, the starter, or a vote)\n"
    f"/daily — one puzzle a day in private chat, {DAILY_TRIES} tries, keep your streak 🔥\n"
    "/leaderboard · /score · /mystats"
)


def _answers(length: int) -> list[str]:
    t = wordbank.tiers()
    pool = t["easy"] + t["medium"] if length <= 5 else t["medium"] + t["hard"]
    return [w for w in pool if len(w) == length]


def colours(guess: str, answer: str) -> list[str]:
    """WordSeek colouring with repeated letters handled correctly."""
    out, left = ["🟥"] * len(answer), {}
    for i, (g, a) in enumerate(zip(guess, answer)):
        if g == a:
            out[i] = "🟩"
        else:
            left[a] = left.get(a, 0) + 1
    for i, g in enumerate(guess):
        if out[i] != "🟩" and left.get(g, 0) > 0:
            out[i] = "🟨"
            left[g] -= 1
    return out


def _row(word: str, answer: str) -> str:
    return f"{''.join(colours(word, answer))}  <code>{' '.join(word.upper())}</code>"


# ---------------------------------------------------------------- group game

async def new_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if chat.type == ChatType.PRIVATE:
        return await update.effective_message.reply_text(
            "🌙 WordSeek is played in groups — add me to one and type /new there.\n"
            "Here you can play the daily puzzle: /daily")
    cmd = (update.effective_message.text or "/new").split()[0].split("@")[0].lower()
    arg = (context.args or [""])[0]
    length = int(cmd[-1]) if cmd[-1] in "456" else int(arg) if arg in ("4", "5", "6") else 5
    await start_seek(update, context, length)


async def start_seek(update: Update, context: ContextTypes.DEFAULT_TYPE, length: int):
    """Start a WordSeek game (from /new… or a games-menu button)."""
    chat = update.effective_chat
    if await game_busy(update, context):
        return
    recent = set(db.recent_words(chat.id))
    choices = [w for w in _answers(length) if w not in recent] or _answers(length)
    answer = random.choice(choices)
    db.touch_group(chat.id, chat.title, getattr(chat, "username", None), count_message=False)
    db.push_recent_word(chat.id, answer)
    g = {"kind": "seek", "answer": answer, "length": length, "guesses": [],
         "players": set(), "starter": update.effective_user.id, "votes": set()}
    context.chat_data["game"] = g
    _keep_alive(context, chat.id, g)
    db.game_started(chat.id, "WordSeek")
    set_thread(chat.id, update.effective_message)
    await _card(context.bot, chat.id, "moon",
                f"🌙 <b>WordSeek</b> · {length} letters\n\n"
                f"Guess the hidden word — just type any {length}-letter word.\n"
                f"The whole group shares {MAX_GUESSES} guesses.\n\n"
                f"<code>{' '.join('_' * length)}</code>\n\n"
                "🟩 right spot · 🟨 wrong spot · 🟥 not in it\n"
                "<i>/end to stop · /wordseek for help</i>")


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE, g: dict, text: str):
    word = text.strip().lower()
    if len(word) != g["length"] or not word.isalpha():
        return
    if not wordlists.is_word(word):
        return await reply(update, f"<b>{html.escape(word)}</b> is not a valid {g['length']}-letter word.")
    if word in g["guesses"]:
        return await reply(update, "Someone has already guessed that word — try another one!")
    user, chat_id = update.effective_user, update.effective_chat.id
    g["players"].add(user.id)
    _keep_alive(context, chat_id, g)

    if word == g["answer"]:
        # claim the win before any await, so two simultaneous correct answers can't both be paid
        if context.chat_data.get("game") is not g:
            return
        context.chat_data.pop("game", None)
        game_over(chat_id)
        pts = max(1, MAX_GUESSES - len(g["guesses"]))
        db.add_game_points(chat_id, user.id, user.first_name, pts, win=True, game=GAME)
        for uid in g["players"]:
            db.record_game(uid, GAME, won=(uid == user.id))
        return await reply(update, f"<blockquote>🎉 <b>Congrats!</b> You found it.\nCorrect word: "
                                   f"<b>{word.upper()}</b>\n<b>+{pts}</b> {CUR} {CURN}</blockquote>\n"
                                   f"Play again with /new{g['length']}")

    g["guesses"].append(word)
    if len(g["guesses"]) >= MAX_GUESSES:
        context.chat_data.pop("game", None)
        game_over(chat_id)
        for uid in g["players"]:
            db.record_game(uid, GAME, won=False)
        return await reply(update, f"🌫 <b>Game over!</b> The word was <b>{g['answer'].upper()}</b>.\n"
                                   f"Start again with /new{g['length']}")
    rows = "\n".join(_row(w, g["answer"]) for w in g["guesses"][-SHOW_ROWS:])
    hidden = len(g["guesses"]) - SHOW_ROWS
    await _say(context.bot, chat_id,
               f"🌙 <b>{g['length']}-letter WordSeek</b> · <i>{len(g['guesses'])}/{MAX_GUESSES} guesses</i>\n"
               + (f"<i>…{hidden} earlier</i>\n" if hidden > 0 else "") + rows)


def _keep_alive(context, chat_id, g) -> None:
    """(Re)start the quiet-game timer: no valid guess for GAME_IDLE seconds closes the game."""
    touch(g)
    _later(g, _close_if_quiet(context, chat_id, g))


async def _close_if_quiet(context, chat_id, g):
    await asyncio.sleep(GAME_IDLE)
    if context.chat_data.get("game") is not g:
        return
    context.chat_data.pop("game", None)
    for uid in g["players"]:
        db.record_game(uid, GAME, won=False)
    await _say(context.bot, chat_id, f"🌫 WordSeek closed after {GAME_IDLE // 60} quiet minutes. "
                                     f"The word was <b>{g['answer'].upper()}</b>.\n"
                                     f"Start again with /new{g['length']}")
    game_over(chat_id)


async def end_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    g = context.chat_data.get("game")
    if not g or g.get("kind") != "seek":
        return await update.effective_message.reply_text("🌙 No WordSeek game is running.")
    user, chat = update.effective_user, update.effective_chat
    allowed = user.id == g["starter"] or user.id == config.OWNER_ID
    if not allowed:
        try:
            m = await context.bot.get_chat_member(chat.id, user.id)
            allowed = m.status in ("administrator", "creator")
        except TelegramError:
            pass
    if not allowed:
        if user.id not in g["players"]:
            return await update.effective_message.reply_text("Only players can vote to end the game.")
        g["votes"].add(user.id)
        need = min(END_VOTES, max(1, len(g["players"])))
        if len(g["votes"]) < need:
            return await update.effective_message.reply_text(f"🗳 {len(g['votes'])}/{need} votes to end this game.")
    context.chat_data.pop("game", None)
    game_over(chat.id)
    await reply(update, f"🌫 Game ended. The word was <b>{g['answer'].upper()}</b>.\n"
                        f"Start again with /new{g['length']}")


async def wordseek_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(HOW_TO, parse_mode=HTML)


# ---------------------------------------------------------------- /daily (private)

def daily_day(now: dt.datetime | None = None) -> str:
    """Puzzle day in IST; a new one unlocks at 06:00 IST."""
    ist = (now or dt.datetime.now(dt.timezone.utc)) + dt.timedelta(hours=5, minutes=30)
    return (ist - dt.timedelta(hours=DAILY_RESET_HOUR_IST)).date().isoformat()


def daily_word(day: str) -> str:
    pool = sorted(_answers(5))
    seed = hashlib.sha256((config.BOT_TOKEN + ":daily:" + day).encode()).digest()
    return pool[int.from_bytes(seed[:8], "big") % len(pool)]


def _daily_board(guesses: list[str], answer: str) -> str:
    return "\n".join(_row(w, answer) for w in guesses)


@router.on_menu("daily")
async def daily_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type != ChatType.PRIVATE:
        return await update.effective_message.reply_text("🌙 /daily is played in private chat with me.")
    uid, day = update.effective_user.id, daily_day()
    row = db.daily_get(uid, day)
    guesses = [w for w in (row["guesses"].split(",") if row else []) if w]
    answer = daily_word(day)
    if row and row["done"]:
        router.clear_state(context)
        return await update.effective_message.reply_text(
            f"🌙 <b>Daily WordSeek · {day}</b>\n\n{_daily_board(guesses, answer)}\n\n"
            + ("🎉 You solved today's puzzle." if row["won"] else f"The word was <b>{answer.upper()}</b>.")
            + f"\n<i>A new puzzle unlocks at {DAILY_RESET_HOUR_IST}:00 AM IST.</i>", parse_mode=HTML)
    router.set_state(context, "daily")
    board = f"\n{_daily_board(guesses, answer)}\n" if guesses else ""
    await update.effective_message.reply_text(
        f"🌙 <b>Daily WordSeek · {day}</b>\n{board}\n"
        f"Type a 5-letter word. {DAILY_TRIES - len(guesses)} tries left.\n"
        "<i>/pausedaily to stop for now</i>", parse_mode=HTML)


@router.on_state("daily")
async def daily_guess(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str):
    word = text.strip().lower()
    uid, day = update.effective_user.id, daily_day()
    answer = daily_word(day)
    if len(word) != 5 or not word.isalpha():
        return await update.message.reply_text("🌙 Send a 5-letter word — or /pausedaily to stop.")
    if not wordlists.is_word(word):
        return await update.message.reply_text(f"<b>{word.upper()}</b> is not a valid word.", parse_mode=HTML)
    row = db.daily_get(uid, day)
    if row and row["done"]:
        router.clear_state(context)
        return await daily_cmd(update, context)
    guesses = [w for w in (row["guesses"].split(",") if row else []) if w]
    if word in guesses:
        return await update.message.reply_text("You've already guessed this word. Try a different one!")
    guesses.append(word)
    won = word == answer
    done = won or len(guesses) >= DAILY_TRIES
    db.daily_save(uid, day, guesses, done, won)
    board = _daily_board(guesses, answer)
    if not done:
        left = DAILY_TRIES - len(guesses)
        return await update.message.reply_text(f"{board}\n\n{left} {'try' if left == 1 else 'tries'} left",
                                               parse_mode=HTML)
    router.clear_state(context)
    cur, best = db.daily_finish_streak(uid, day, won)
    share = "\n".join("".join(colours(w, answer)) for w in guesses)
    if won:
        pts = DAILY_TRIES + 1 - len(guesses)
        db.add_game_points(uid, uid, update.effective_user.first_name, pts, win=True, game="daily")
        text = (f"{board}\n\n🎉 <b>Solved in {len(guesses)}/{DAILY_TRIES}!</b> +{pts} {CUR}\n"
                f"🔥 Streak: {cur} · ⭐ Best: {best}")
    else:
        text = f"{board}\n\n🌫 The word was <b>{answer.upper()}</b>.\n💔 Streak reset · ⭐ Best: {best}"
    await update.message.reply_text(
        text + f"\n\n<i>Share:</i>\n<code>Avalon Daily {day} {len(guesses) if won else 'X'}/{DAILY_TRIES}\n"
        f"{share}</code>\n<i>New puzzle at {DAILY_RESET_HOUR_IST}:00 AM IST.</i>", parse_mode=HTML)


async def pausedaily_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    router.clear_state(context)
    await update.effective_message.reply_text("⏸ Daily paused — /daily to continue anytime today.")


def register(app):
    app.add_handler(CommandHandler(["new", "new4", "new5", "new6", "moon", "word", "moonword"], new_cmd))
    app.add_handler(CommandHandler("end", end_cmd, filters=GROUPS))
    app.add_handler(CommandHandler("wordseek", wordseek_help))
    app.add_handler(CommandHandler("daily", daily_cmd))
    app.add_handler(CommandHandler("pausedaily", pausedaily_cmd))
