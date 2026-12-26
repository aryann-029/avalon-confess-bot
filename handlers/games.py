"""Step 6: group games hub — 🌟 Scramble + hourly drops, menus, /top, /stardust, /groups,
/stopgame, and message routing. WordSeek lives in handlers/wordseek.py, Word Chain in
handlers/wordchain.py; they share the cards, Stardust and one-game-per-group rule defined here.

Add the bot to a group, then /games. One game per group at a time; /stopgame ends it
(group admins or whoever started it).

🌟 Scramble drops: every hour on the hour (IST), 24/7, a scrambled everyday word drops in every
group with drops on (skipping groups silent for 3 days). It fades after 10 minutes. Faster
answers earn more Stardust. Admins: /drops off (or on).

Points: /top shows this group's leaderboard and the 🌍 world leaderboard. /groups lists the
10 most active groups in the last 24 hours (private groups are never named publicly).

The bot's privacy mode is off, so it sees plain-text guesses in groups. A group that added
Avalon before that change needs to re-add it (or make it an admin).

Game activity is never written to the owner logs (it's play, not moderation).
"""
import asyncio
import html
import os
import random
import time

from telegram import InlineKeyboardButton as Btn
from telegram import InlineKeyboardMarkup as Markup
from telegram import Update
from telegram.constants import ChatType
from telegram.error import Forbidden, TelegramError
from telegram.ext import (CallbackQueryHandler, ChatMemberHandler, CommandHandler, ContextTypes,
                          MessageHandler, filters)

import config
import db
import keyboards as kb
import wordbank
import wordlists
from handlers import router
from utils import HTML, NO_PREVIEW, respond

# Timings (seconds) — module constants so they're easy to tune
SCRAMBLE_HINT_AFTER = 15
SCRAMBLE_REVEAL_AFTER = 25
SCRAMBLE_GAP = 3
DROP_TIMEOUT = 10 * 60            # a scramble drop fades after 10 minutes
DROP_ACTIVE_WINDOW = 3 * 86400    # skip groups with no messages for 3 days
DROP_CHECK_EVERY = 20
IST = 330 * 60
# faster answers earn more: (answered within N seconds, Stardust)
SPEED_REWARDS = [(30, 5), (120, 4), (300, 3), (DROP_TIMEOUT, 2)]
# how often each difficulty is picked
TIER_WEIGHTS = {"easy": 65, "medium": 30, "hard": 5}
# hourly drops: first-letter hint, then first + last letter (seconds after posting)
DROP_HINTS = (120, 300)
DROPS: dict[int, dict] = {}       # chat_id -> active scramble drop
TASKS: set[asyncio.Task] = set()  # every game timer/loop, so shutdown can stop them cleanly
THREADS: dict[int, int] = {}      # chat_id -> forum topic the current game is played in


def spawn(coro) -> asyncio.Task:
    """Start a background task that's tracked for a clean shutdown."""
    task = asyncio.get_running_loop().create_task(coro)
    TASKS.add(task)
    task.add_done_callback(TASKS.discard)
    return task


async def stop_all_tasks() -> None:
    """Cancel and wait for every game timer (called on shutdown, so nothing is left pending)."""
    tasks = [t for t in TASKS if not t.done() and t is not asyncio.current_task()]
    for t in tasks:
        t.cancel()
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)


def set_thread(chat_id: int, message) -> None:
    """Remember the forum topic a game was started in, so its messages go there too."""
    tid = getattr(message, "message_thread_id", None) if getattr(message, "is_topic_message", False) else None
    if tid:
        THREADS[chat_id] = tid
    else:
        THREADS.pop(chat_id, None)


_SAME = object()                  # "use the game's topic" (default for _say/_card)

GROUPS = filters.ChatType.GROUPS
CUR = config.CURRENCY_EMOJI          # ✨
CURN = config.CURRENCY               # Stardust

# Aurora cards (assets/*.jpg); uploaded once, then reused by Telegram file_id
_ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
CARD_IDS: dict[str, str] = {}


async def reply(update, text, markup=None):
    """Reply in the same chat/topic as the message; never raises."""
    try:
        return await update.effective_message.reply_text(text, parse_mode=HTML, reply_markup=markup,
                                                         link_preview_options=NO_PREVIEW)
    except TelegramError:
        return None


def _thread_kw(chat_id, thread) -> dict:
    tid = THREADS.get(chat_id) if thread is _SAME else thread
    return {"message_thread_id": tid} if tid else {}


async def _send_card(bot, chat_id, key: str, caption: str, markup=None, thread=_SAME):
    """Send an aurora picture card. Raises TelegramError / OSError."""
    kw = _thread_kw(chat_id, thread)
    if key in CARD_IDS:
        return await bot.send_photo(chat_id, CARD_IDS[key], caption=caption, parse_mode=HTML,
                                    reply_markup=markup, **kw)
    with open(os.path.join(_ASSETS, f"{key}.jpg"), "rb") as f:
        msg = await bot.send_photo(chat_id, f, caption=caption, parse_mode=HTML, reply_markup=markup, **kw)
    CARD_IDS[key] = msg.photo[-1].file_id
    return msg


async def _card(bot, chat_id, key: str, caption: str, markup=None, thread=_SAME):
    """Send an aurora picture card with a caption; falls back to plain text."""
    try:
        return await _send_card(bot, chat_id, key, caption, markup, thread)
    except (TelegramError, OSError):
        return await _say(bot, chat_id, caption, markup, thread=thread)


# ---------------------------------------------------------------- helpers

def mention(user_id: int, name: str) -> str:
    return f'<a href="tg://user?id={user_id}">{html.escape(name or "someone")}</a>'


def _game(context):
    return context.chat_data.get("game")


GAME_IDLE = 600                   # a game with no activity for 10 minutes counts as abandoned
GAME_NAMES = {"seek": "WordSeek", "chain": "Word Chain", "scr": "Scramble"}
_HOW_TO_END = {"seek": "keep guessing, or /end to vote it closed",
               "chain": "wait for it to finish",
               "scr": "play along — it ends after its rounds"}


def touch(g) -> None:
    """Mark a game as active right now."""
    g["active"] = time.time()


def _stale(g) -> bool:
    task = g.get("task")
    if g.get("kind") in ("chain", "scr") and task is not None and task.done():
        return True                                  # its game loop has stopped
    return time.time() - g.get("active", 0) > GAME_IDLE


async def game_busy(update, context) -> bool:
    """Called before starting a game. A game that went quiet is closed so the new one can start
    (returns False); a live game blocks it and the player is told how to end it (returns True)."""
    g = _game(context)
    if not g:
        return False
    name = GAME_NAMES.get(g.get("kind"), "game")
    query = update.callback_query
    if _stale(g):
        _end(context, update.effective_chat.id)
        word = g.get("answer") if g.get("kind") == "seek" or not g.get("solved", True) else None
        reveal = f" The word was <b>{word.upper()}</b>." if word else ""
        await reply(update, f"🌫 The last {name} game had gone quiet, so I closed it.{reveal}")
        return False
    text = (f"A {name} game is already running — {_HOW_TO_END.get(g.get('kind'), 'finish it first')}. "
            f"Quiet games close by themselves after {GAME_IDLE // 60} minutes; admins can /stopgame.")
    if query:
        await query.answer(text[:200], show_alert=True)
    else:
        await reply(update, "🌙 " + text)
    return True


def _end(context, chat_id=None):
    g = context.chat_data.pop("game", None)
    t = g.get("task") if g else None
    if t and not t.done() and t is not asyncio.current_task():
        t.cancel()
    if g and chat_id:
        game_over(chat_id)
    return g


def game_over(chat_id: int) -> None:
    """Bookkeeping shared by every way a game can end."""
    db.game_ended(chat_id)
    THREADS.pop(chat_id, None)


def _later(g, coro):
    """Run coro in the background, replacing the game's current timer."""
    old = g.get("task")
    if old and not old.done() and old is not asyncio.current_task():
        old.cancel()
    g["task"] = spawn(coro)


async def _say(bot, chat_id, text, markup=None, thread=_SAME):
    try:
        return await bot.send_message(chat_id, text, parse_mode=HTML, reply_markup=markup,
                                      link_preview_options=NO_PREVIEW, **_thread_kw(chat_id, thread))
    except TelegramError:
        return None


def menu_markup():
    return Markup([
        [Btn("🌙 WordSeek 4", callback_data="g:mw4"), Btn("🌙 5", callback_data="g:mw5"),
         Btn("🌙 6", callback_data="g:mw6")],
        [Btn("🔗 Word Chain", callback_data="g:chain"), Btn("🌟 Scramble", callback_data="g:scr")],
        [Btn("❓ How to play", callback_data="gh:menu")],
        [Btn("🏆 Leaderboards", callback_data="g:lb")],
    ])


def again(callback: str, label: str):
    return Markup([[Btn(label, callback_data=callback), Btn("🎲 Games", callback_data="g:menu")]])


MENU_TEXT = (
    "🎲 <b>Avalon · Games</b>\n"
    "<i>gentle games for the night</i>\n\n"
    "🌙 <b>WordSeek</b> · /new · guess the hidden 4, 5 or 6 letter word\n"
    "🔗 <b>Word Chain</b> · /startclassic · 9 modes, see /chaininfo\n"
    "🌟 <b>Scramble</b> · /scramble · and a surprise word every hour\n\n"
    f"<i>Every win earns {CUR} {CURN} · /top for the leaderboards · /stardust for yours</i>"
)


# ---------------------------------------------------------------- menu, leaderboard, stop

@router.on_menu("games")
async def games_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if chat.type == ChatType.PRIVATE:
        add = f"https://t.me/{context.bot.username}?startgroup=games"
        return await respond(update,
            "🎲 <b>Gentle games for your groups</b>\n\n"
            "🌙 WordSeek · 🔗 Word Chain · 🌟 Scramble\n\n"
            "Add me to a group, then type /games there.\n"
            "<i>Make me an admin so I can see everyone's guesses.</i>",
            Markup([[Btn("➕ Add Avalon to a group", url=add)], [kb.home_btn()]]))
    await _card(context.bot, chat.id, "games", MENU_TEXT, menu_markup())


def _board(rows, title: str, empty: str) -> str:
    if not rows:
        return f"{title}\n\n<i>{empty}</i>"
    medals = ["🥇", "🥈", "🥉"] + [f"{n}." for n in range(4, 11)]
    lines = [f"{medals[i]} {mention(r['user_id'], r['name'])} — <b>{r['points']}</b> {CUR}"
             + (f" · {r['wins']} 🏆" if r["wins"] else "")
             for i, r in enumerate(rows)]
    return f"{title}\n\n" + "\n".join(lines) + f"\n\n<i>{CUR} {CURN} · 🏆 wins</i>"


def _top_markup(showing: str, in_group: bool):
    if not in_group:
        return None
    other = ("g:top:world", "🌍 World") if showing == "group" else ("g:top:group", "🏠 This group")
    return Markup([[Btn(other[1], callback_data=other[0])]])


def _top_text(chat, showing: str) -> str:
    if showing == "world":
        return _board(db.world_leaderboard(10), "🌍 <b>World leaderboard</b> · brightest stars everywhere",
                      "No points anywhere yet — start a game with /games 🌙")
    return _board(db.game_leaderboard(chat.id, 10),
                  f"🏆 <b>Leaderboard · {html.escape(chat.title or 'this group')}</b>",
                  "No points yet — start a game with /games 🌙")


async def leaderboard_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/top and /leaderboard: this group's board (with a World button); in DMs, the world board."""
    chat = update.effective_chat
    in_group = chat.type != ChatType.PRIVATE
    showing = "group" if in_group else "world"
    await _card(context.bot, chat.id, "top", _top_text(chat, showing), _top_markup(showing, in_group))


async def top_toggle_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    showing = query.data.split(":")[2]
    await query.answer()
    text, markup = _top_text(update.effective_chat, showing), _top_markup(showing, True)
    try:
        if getattr(query.message, "photo", None):
            await query.edit_message_caption(caption=text, parse_mode=HTML, reply_markup=markup)
        else:
            await query.edit_message_text(text, parse_mode=HTML, reply_markup=markup)
    except TelegramError:
        pass


async def stardust_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/stardust — your balance (here and everywhere) and world rank."""
    user, chat = update.effective_user, update.effective_chat
    in_group = chat.type != ChatType.PRIVATE
    s = db.stardust(user.id, chat.id if in_group else None)
    if not s["total"]:
        return await update.effective_message.reply_text(
            f"{CUR} <b>No {CURN} yet</b>\n\nSolve a 🌟 scramble or win a game to earn some.", parse_mode=HTML)
    here = f"\n🏠 Here: <b>{s['here']}</b> {CUR}" if in_group else ""
    await update.effective_message.reply_text(
        f"{CUR} <b>{html.escape(user.first_name)}'s {CURN}</b>\n{here}\n🌍 Everywhere: <b>{s['total']}</b> {CUR}"
        f"\n🏆 Wins: {s['wins']} · world rank <b>#{s['world_rank']}</b>", parse_mode=HTML)


async def groups_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """10 most active groups in the last 24h. Private groups are never named, except to the owner
    in their DM."""
    import config
    rows = db.most_active_groups(24, 10)
    owner_view = (update.effective_user and update.effective_user.id == config.OWNER_ID
                  and update.effective_chat.type == ChatType.PRIVATE)
    if not rows:
        return await update.effective_message.reply_text("🌙 No group activity in the last 24 hours.")
    lines = []
    for i, r in enumerate(rows, 1):
        if r["username"]:
            label = f'<a href="https://t.me/{html.escape(r["username"])}">{html.escape(r["title"] or r["username"])}</a>'
        elif owner_view:
            label = f"{html.escape(r['title'] or 'untitled')} · <code>{r['chat_id']}</code>"
        else:
            label = "🔒 a private group"
        lines.append(f"{i}. {label} — {r['messages']} msgs")
    await update.effective_message.reply_text("🌍 <b>Most active groups · last 24h</b>\n\n" + "\n".join(lines),
                                              parse_mode=HTML, link_preview_options=NO_PREVIEW)


async def stopgame_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    g = _game(context)
    if not g:
        return await update.effective_message.reply_text("🌙 No game is running.")
    user = update.effective_user
    allowed = user.id == g.get("starter")
    if not allowed:
        try:
            member = await context.bot.get_chat_member(update.effective_chat.id, user.id)
            allowed = member.status in ("administrator", "creator")
        except TelegramError:
            pass
    if not allowed:
        return await update.effective_message.reply_text("Only the person who started the game or a group admin can stop it.")
    _end(context, update.effective_chat.id)
    reveal = f" The word was <b>{g['answer'].upper()}</b>." if g.get("answer") else ""
    await reply(update, f"🌫 Game stopped.{reveal}", menu_markup())


async def menu_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if update.effective_chat.type == ChatType.PRIVATE:
        return await query.answer("Games are played in groups 🌙", show_alert=True)
    action = query.data.split(":")[1]
    if action not in ("menu", "lb") and await game_busy(update, context):
        return
    await query.answer()
    if action == "menu":
        return await _card(context.bot, update.effective_chat.id, "games", MENU_TEXT, menu_markup())
    if action == "lb":
        return await leaderboard_cmd(update, context)
    if action in ("mw4", "mw5", "mw6"):
        from handlers import wordseek
        await wordseek.start_seek(update, context, int(action[2]))
    elif action == "scr":
        await start_scramble(update, context, 5)
    elif action == "chain":
        from handlers import wordchain
        await wordchain.open_lobby(update, context, "classic")


# ---------------------------------------------------------------- ✨ Starlight Scramble

def scramble(word: str) -> str:
    letters = list(word)
    for _ in range(20):
        random.shuffle(letters)
        if "".join(letters) != word:
            break
    return " ".join(letters).upper()


def pick_word(chat_id: int) -> str:
    """Any everyday word (4–10 letters) by difficulty weight, avoiding this group's recent words."""
    tiers = wordbank.tiers()
    tier = random.choices(list(TIER_WEIGHTS), weights=list(TIER_WEIGHTS.values()))[0]
    recent = set(db.recent_words(chat_id))
    pool = [w for w in tiers[tier] if w not in recent] or tiers[tier]
    word = random.choice(pool)
    db.push_recent_word(chat_id, word)
    return word


def speed_reward(seconds: float) -> int:
    for limit, pts in SPEED_REWARDS:
        if seconds <= limit:
            return pts
    return SPEED_REWARDS[-1][1]


def fmt_time(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 60}m {s % 60}s" if s >= 60 else f"{s}s"


def challenge_text(word: str, header: str = "🌟 <b>Scrambled Word Challenge!</b> 🌟") -> str:
    return (f"{header}\n\n🔤 Word: <b>{scramble(word).replace(' ', '')}</b>\n\n"
            "🎯 Be the first to unscramble the letters to form a meaningful word!\n\n"
            f"⏰ The faster you solve it, the more {CUR} {CURN} you earn!")


def is_answer(guess: str, target: str) -> bool:
    """The intended word, or any real word using exactly the same letters (repeats included)."""
    guess = guess.strip().lower()
    return guess == target or (sorted(guess) == sorted(target) and wordlists.is_word(guess))


async def scramble_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type == ChatType.PRIVATE:
        return await update.effective_message.reply_text("🌟 Scramble is played in groups — add me to one!")
    if await game_busy(update, context):
        return
    arg = (context.args or [""])[0]
    rounds = max(1, min(15, int(arg))) if arg.isdigit() else 5
    await start_scramble(update, context, rounds)


async def start_scramble(update, context, rounds: int):
    chat = update.effective_chat
    db.touch_group(chat.id, chat.title, getattr(chat, "username", None), count_message=False)
    g = {"kind": "scr", "round": 0, "rounds": rounds, "answer": None, "scores": {},
         "starter": update.effective_user.id, "solved": True}
    touch(g)
    context.chat_data["game"] = g
    set_thread(chat.id, update.effective_message)
    db.game_started(chat.id, "Scramble")
    await _card(context.bot, chat.id, "star",
                f"🌟 <b>Scramble</b> · {rounds} rounds\n\n"
                "Unscramble the letters — the first right answer wins the round.\n"
                f"<i>Faster answers earn more {CUR} · a hint appears after {SCRAMBLE_HINT_AFTER}s</i>")
    await _scramble_next(context, chat.id, g)


async def _scramble_next(context, chat_id, g):
    if context.chat_data.get("game") is not g:
        return
    if g["round"] >= g["rounds"]:
        return await _scramble_finish(context, chat_id, g)
    word = pick_word(chat_id)
    g["round"] += 1
    touch(g)
    base = challenge_text(word, f"🌟 <b>Round {g['round']}/{g['rounds']}</b> 🌟")
    g.update(answer=word, solved=False, hinted=False, posted=time.time(), base=base, hints=[])
    g["msg"] = await _say(context.bot, chat_id, base)
    _later(g, _scramble_timer(context, chat_id, g, g["round"]))


async def _scramble_timer(context, chat_id, g, round_no):
    await asyncio.sleep(SCRAMBLE_HINT_AFTER)
    if context.chat_data.get("game") is not g or g["round"] != round_no or g["solved"]:
        return
    g["hinted"] = True
    w = g["answer"]
    m = await _say(context.bot, chat_id, f"💡 <b>Hint:</b> <code>{hint_pattern(w)}</code>")
    if m:
        g["hints"].append(m)
    await asyncio.sleep(SCRAMBLE_REVEAL_AFTER)
    if context.chat_data.get("game") is not g or g["round"] != round_no or g["solved"]:
        return
    g["solved"] = True
    await _delete(context.bot, chat_id, g["hints"])
    if not await _reveal(context.bot, chat_id, g.get("msg"), g["base"],
                         f"🌫 Correct word: <b>{w.upper()}</b> · nobody got this one"):
        await _say(context.bot, chat_id, f"🌫 It was <b>{w.upper()}</b>.")
    await asyncio.sleep(SCRAMBLE_GAP)
    await _scramble_next(context, chat_id, g)


async def _scramble_guess(update, context, g, text: str):
    if g["solved"] or not g["answer"] or not is_answer(text, g["answer"]):
        return
    if not fits_hint(text, g["answer"], 1 if g.get("hinted") else 0):
        return await _wrong_after_hint(update, g["answer"], 1)
    g["solved"] = True                       # claimed before any await: one winner per round
    user, chat_id = update.effective_user, update.effective_chat.id
    took = time.time() - g["posted"]
    pts = max(1, speed_reward(took) - (2 if g["hinted"] else 0))
    name, total = g["scores"].get(user.id, (user.first_name, 0))
    g["scores"][user.id] = (user.first_name, total + pts)
    db.add_game_points(chat_id, user.id, user.first_name, pts, game="scramble")
    word, also = solved_word(text, g["answer"])
    hints, msg, base = g.get("hints", []), g.get("msg"), g.get("base", "")
    await _say(context.bot, chat_id, f"🏆 {mention(user.id, user.first_name)} solved it! — "
                                     f"<b>{word.upper()}</b>{also}\n{CUR} {CURN} won: <b>{pts}</b>\n"
                                     f"⏱️ Time: {fmt_time(took)}")
    await _delete(context.bot, chat_id, hints)
    await _reveal(context.bot, chat_id, msg, base, answer_line(word, user, took, also))

    async def gap():
        await asyncio.sleep(SCRAMBLE_GAP)
        await _scramble_next(context, chat_id, g)
    _later(g, gap())


async def _scramble_finish(context, chat_id, g):
    if context.chat_data.get("game") is g:
        context.chat_data.pop("game", None)
    thread = THREADS.get(chat_id)
    game_over(chat_id)
    if not g["scores"]:
        return await _say(context.bot, chat_id, "🌙 Scramble over — the stars kept their secrets this time.",
                          again("g:scr", "🌟 Play again"), thread=thread)
    ranked = sorted(g["scores"].items(), key=lambda kv: -kv[1][1])
    best = ranked[0][1][1]
    for uid, (name, pts) in ranked:
        won = pts == best
        if won:
            db.add_game_points(chat_id, uid, name, 0, win=True, game="scramble")
        db.record_game(uid, "scramble", won=won)
    lines = [f"{['🥇', '🥈', '🥉'][i] if i < 3 else '✨'} {html.escape(n)} — {p} {CUR}"
             for i, (_, (n, p)) in enumerate(ranked[:10])]
    await _say(context.bot, chat_id, "🌟 <b>Scramble complete</b>\n\n" + "\n".join(lines),
               again("g:scr", "🌟 Play again"), thread=thread)


# ---------------------------------------------------------------- 🌟 hourly scramble drops

def next_hour_ist(now: float | None = None) -> int:
    """Unix time of the next full hour in India time (…6:00, 7:00, 8:00…)."""
    t = int(now if now is not None else time.time())
    return ((t + IST) // 3600 + 1) * 3600 - IST


def _gone(e: Exception) -> bool:
    """True when the error means the bot is no longer in that chat (removed, banned, chat deleted)."""
    msg = str(e).lower()
    return isinstance(e, Forbidden) or "chat not found" in msg or "not enough rights to send" in msg


async def drop_star(bot, chat_id: int) -> bool:
    """Post a scramble drop in a group (always in the main chat, never a game topic).
    Returns False only if the bot is gone from that group; a network hiccup just skips this hour."""
    word = pick_word(chat_id)
    base = challenge_text(word)
    text = base + f"\n\n<i>Fades in {DROP_TIMEOUT // 60} minutes</i>"
    try:
        try:
            msg = await _send_card(bot, chat_id, "star", text, thread=None)
        except OSError:
            msg = await bot.send_message(chat_id, text, parse_mode=HTML)
    except TelegramError as e:
        if _gone(e):
            return False
        try:                                  # the photo failed for another reason: try plain text
            msg = await bot.send_message(chat_id, text, parse_mode=HTML)
        except TelegramError as e2:
            return not _gone(e2)
    star = {"answer": word, "posted": time.time(), "msg": msg, "base": base, "hints": []}
    star["task"] = spawn(_drop_timeout(bot, chat_id, star))
    DROPS[chat_id] = star
    return True


async def _reveal(bot, chat_id, msg, base: str, line: str) -> bool:
    """Write the result as the last line of the puzzle message itself (photo caption or text)."""
    if not msg:
        return False
    try:
        if getattr(msg, "photo", None):
            await bot.edit_message_caption(chat_id=chat_id, message_id=msg.message_id,
                                           caption=f"{base}\n\n{line}", parse_mode=HTML)
        else:
            await bot.edit_message_text(f"{base}\n\n{line}", chat_id=chat_id, message_id=msg.message_id,
                                        parse_mode=HTML, link_preview_options=NO_PREVIEW)
        return True
    except TelegramError:
        return False


async def _delete(bot, chat_id, msgs) -> None:
    """Remove hint messages once the puzzle is over."""
    for m in msgs:
        try:
            await bot.delete_message(chat_id, m.message_id)
        except TelegramError:
            pass
    msgs.clear()


def solved_word(guess: str, target: str) -> tuple[str, str]:
    """What to show for a correct answer: the word the player actually typed (SHELF, even if
    Avalon had FLESH in mind). The second value is kept empty: no "also" note."""
    return guess.strip().lower(), ""


def answer_line(word: str, user=None, took: float | None = None, also: str = "") -> str:
    if user:
        return (f"✅ Correct word: <b>{word.upper()}</b>{also} · solved by "
                f"{mention(user.id, user.first_name)} in {fmt_time(took)}")
    return f"🌫 Correct word: <b>{word.upper()}</b> · the star faded unsolved"


def fits_hint(guess: str, target: str, level: int) -> bool:
    """After a hint, a different real word only counts if it matches what the hint shows:
    level 1 = the first letter, level 2 = the first and last letters."""
    guess = guess.strip().lower()
    if guess == target or level <= 0:
        return True
    return guess[0] == target[0] and (level < 2 or guess[-1] == target[-1])


async def _wrong_after_hint(update, target: str, level: int):
    await reply(update, f"❌ Incorrect — the word must match the hint: "
                        f"<code>{hint_pattern(target, last=level >= 2)}</code>")


def hint_pattern(word: str, last: bool = False) -> str:
    middle = ["_"] * (len(word) - 2)
    return " ".join([word[0].upper(), *middle, word[-1].upper() if last else "_"])


async def _drop_timeout(bot, chat_id, star):
    waited = 0
    for i, at in enumerate(DROP_HINTS):
        await asyncio.sleep(at - waited)
        waited = at
        if DROPS.get(chat_id) is not star:
            return
        star["hint_level"] = i + 1
        m = await _say(bot, chat_id, f"💡 <b>Hint:</b> <code>{hint_pattern(star['answer'], last=i > 0)}</code>",
                       thread=None)
        if m:
            star["hints"].append(m)
    await asyncio.sleep(DROP_TIMEOUT - waited)
    if DROPS.get(chat_id) is star:
        DROPS.pop(chat_id, None)
        await _delete(bot, chat_id, star["hints"])
        if not await _reveal(bot, chat_id, star.get("msg"), star["base"], answer_line(star["answer"])):
            await _say(bot, chat_id, f"🌫 Time's up — the word was <b>{star['answer'].upper()}</b>.", thread=None)


async def _drop_guess(update, context, text: str) -> bool:
    chat_id = update.effective_chat.id
    star = DROPS.get(chat_id)
    if not star or not is_answer(text, star["answer"]):
        return False
    level = star.get("hint_level", 0)
    if not fits_hint(text, star["answer"], level):
        await _wrong_after_hint(update, star["answer"], level)
        return True
    if DROPS.pop(chat_id, None) is not star:     # claimed before any await: one winner only
        return False
    star["task"].cancel()
    user = update.effective_user
    took = time.time() - star["posted"]
    pts = speed_reward(took)
    db.add_game_points(chat_id, user.id, user.first_name, pts, game="scramble")
    db.record_game(user.id, "scramble", won=True)
    word, also = solved_word(text, star["answer"])
    await reply(update, f"🏆 {mention(user.id, user.first_name)} solved it! — "
                        f"<b>{word.upper()}</b>{also}\n\n{CUR} {CURN} won: <b>{pts}</b>\n"
                        f"⏱️ Time: {fmt_time(took)}")
    await _delete(context.bot, chat_id, star.get("hints", []))
    await _reveal(context.bot, chat_id, star.get("msg"), star.get("base", ""),
                  answer_line(word, user, took, also))
    return True


async def drop_loop(bot) -> None:
    """Background: at every full hour (IST), drop a scramble in each group with drops on."""
    import logging
    while True:
        await asyncio.sleep(DROP_CHECK_EVERY)
        try:
            now = int(time.time())
            for grp in db.groups_for_drops(now - DROP_ACTIVE_WINDOW):
                due = grp["next_drop"]
                if due is None or due - now > 3600:       # first time, or left over from the old schedule
                    db.set_next_drop(grp["chat_id"], next_hour_ist(now))
                elif now >= due:
                    db.set_next_drop(grp["chat_id"], next_hour_ist(now))
                    if grp["chat_id"] not in DROPS and not await drop_star(bot, grp["chat_id"]):
                        db.group_left(grp["chat_id"])
        except Exception:
            logging.getLogger("avalon").exception("Drop loop failed")


async def notify_interrupted(bot) -> None:
    """After a restart, tell groups whose game was cut off (games live in memory)."""
    for row in db.interrupted_games():
        await _say(bot, row["chat_id"], f"🌙 Avalon restarted, so the {html.escape(row['kind'])} game here was "
                                        "interrupted. Start a new one anytime — /games")


async def drops_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/drops on|off — group admins only."""
    chat, user = update.effective_chat, update.effective_user
    try:
        member = await context.bot.get_chat_member(chat.id, user.id)
        is_admin = member.status in ("administrator", "creator")
    except TelegramError:
        is_admin = False
    db.touch_group(chat.id, chat.title, getattr(chat, "username", None), count_message=False)
    arg = (context.args or [""])[0].lower()
    if arg not in ("on", "off"):
        grp = db.get_group(chat.id)
        state = "on 🌠" if grp and grp["drops_on"] else "off"
        return await update.effective_message.reply_text(f"🌟 Hourly scramble drops are <b>{state}</b> here.\n"
                                                         "<i>Admins: /drops on · /drops off</i>", parse_mode=HTML)
    if not is_admin:
        return await update.effective_message.reply_text("Only group admins can change scramble drops.")
    db.set_drops(chat.id, arg == "on")
    await update.effective_message.reply_text("🌟 Scramble drops are on — a word every hour, on the hour."
                                              if arg == "on" else "🌙 Scramble drops are off for this group.")


# ---------------------------------------------------------------- routing

async def group_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.text:
        return
    chat = update.effective_chat
    db.touch_group(chat.id, chat.title, getattr(chat, "username", None))   # activity count only
    if await _drop_guess(update, context, update.message.text):
        return
    g = _game(context)
    if not g:
        return
    from handlers import wordchain, wordseek
    handler = {"seek": wordseek.on_text, "scr": _scramble_guess, "chain": wordchain.on_text}.get(g["kind"])
    if handler:
        await handler(update, context, g, update.message.text)


WELCOME_GROUP = ("🌙 <b>Hello, everyone</b>\n\nI'm Avalon — gentle word games for this group.\n\n"
                 "🎮 /games · play WordSeek, Word Chain or Scramble\n"
                 "🌟 Every hour a scrambled word drops in — first to solve it wins\n"
                 "❓ /help · how each game works")


async def bot_membership(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """The bot was added to or removed from a group. Telegram always sends this update (unlike the
    'X added Avalon' service message, which groups can hide), so the welcome is sent from here."""
    change = update.my_chat_member
    if not change or change.chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
        return
    old, new = change.old_chat_member.status, change.new_chat_member.status
    if new in ("left", "kicked"):
        db.group_left(change.chat.id)
        DROPS.pop(change.chat.id, None)
    elif old in ("left", "kicked") and new in ("member", "administrator", "restricted"):
        chat = change.chat
        db.touch_group(chat.id, chat.title, getattr(chat, "username", None))
        await _say(context.bot, chat.id, WELCOME_GROUP, menu_markup(), thread=None)


async def group_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _card(context.bot, update.effective_chat.id, "games", MENU_TEXT, menu_markup())


async def added_to_group(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Keep the group's record fresh when the service message arrives (the welcome is sent by
    bot_membership, so it's never posted twice)."""
    if any(m.id == context.bot.id for m in update.message.new_chat_members):
        chat = update.effective_chat
        db.touch_group(chat.id, chat.title, getattr(chat, "username", None))


def register(app):
    app.add_handler(CommandHandler("games", games_cmd))
    app.add_handler(CommandHandler("start", group_start, filters=GROUPS))
    app.add_handler(CommandHandler("scramble", scramble_cmd, filters=GROUPS))
    app.add_handler(CommandHandler("top", leaderboard_cmd))
    app.add_handler(CommandHandler("groups", groups_cmd))
    app.add_handler(CommandHandler(["stardust", "balance"], stardust_cmd))
    app.add_handler(CommandHandler("drops", drops_cmd, filters=GROUPS))
    app.add_handler(CallbackQueryHandler(top_toggle_cb, pattern=r"^g:top:(group|world)$"))
    app.add_handler(ChatMemberHandler(bot_membership, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(CommandHandler("stopgame", stopgame_cmd, filters=GROUPS))
    app.add_handler(CallbackQueryHandler(menu_cb, pattern=r"^g:(mw4|mw5|mw6|scr|chain|lb|menu)$"))
    app.add_handler(MessageHandler(GROUPS & filters.StatusUpdate.NEW_CHAT_MEMBERS, added_to_group))
    app.add_handler(MessageHandler(GROUPS & filters.UpdateType.MESSAGE & filters.TEXT & ~filters.COMMAND,
                                   group_text))
