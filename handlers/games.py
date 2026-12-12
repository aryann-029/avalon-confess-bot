"""Step 6: group mini-games — 🌙 Moonword, 🔗 Letter Chain, ✨ Starlight Scramble, 🌠 falling stars.

Add the bot to a group, then /games. One game per group at a time; /stopgame ends it
(group admins or whoever started it).

🌠 Falling stars: in active groups a scrambled word drops by itself every 30–60 minutes and
fades after 10 minutes if nobody solves it. Admins: /drops off (or on).

Points: /top shows this group's leaderboard and the 🌍 world leaderboard. /groups lists the
10 most active groups in the last 24 hours (private groups are never named publicly).

For the bot to see guesses (normal messages) in a group, either make it a group admin or
turn privacy mode off in @BotFather (/setprivacy → Disable).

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
from telegram.error import TelegramError
from telegram.ext import (CallbackQueryHandler, ChatMemberHandler, CommandHandler, ContextTypes,
                          MessageHandler, filters)

import config
import db
import keyboards as kb
import wordlists
from handlers import router
from utils import HTML, NO_PREVIEW, respond

# Timings (seconds) — module constants so they're easy to tune
MOONWORD_TIME = 300
MOONWORD_TRIES = 6
SCRAMBLE_HINT_AFTER = 20
SCRAMBLE_REVEAL_AFTER = 25
SCRAMBLE_GAP = 3
CHAIN_LOBBY = 45
CHAIN_TURN = 20
CHAIN_MIN_TURN = 10
DROP_EVERY = (30 * 60, 60 * 60)   # a falling star every 30–60 minutes…
DROP_TIMEOUT = 10 * 60            # …that fades after 10 minutes
DROP_ACTIVE_WINDOW = 2 * 3600     # only in groups where someone spoke in the last 2 hours
DROP_POINTS = 3
DROP_CHECK_EVERY = 60
DROPS: dict[int, dict] = {}       # chat_id -> active falling star

GROUPS = filters.ChatType.GROUPS
CUR = config.CURRENCY_EMOJI          # ✨
CURN = config.CURRENCY               # Stardust

# Aurora cards (assets/*.jpg); uploaded once, then reused by Telegram file_id
_ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
CARD_IDS: dict[str, str] = {}


async def _card(bot, chat_id, key: str, caption: str, markup=None):
    """Send an aurora picture card with a caption; falls back to plain text."""
    try:
        if key in CARD_IDS:
            return await bot.send_photo(chat_id, CARD_IDS[key], caption=caption, parse_mode=HTML,
                                        reply_markup=markup)
        with open(os.path.join(_ASSETS, f"{key}.jpg"), "rb") as f:
            msg = await bot.send_photo(chat_id, f, caption=caption, parse_mode=HTML, reply_markup=markup)
        CARD_IDS[key] = msg.photo[-1].file_id
        return msg
    except (TelegramError, OSError):
        return await _say(bot, chat_id, caption, markup)


# ---------------------------------------------------------------- helpers

def mention(user_id: int, name: str) -> str:
    return f'<a href="tg://user?id={user_id}">{html.escape(name or "someone")}</a>'


def _game(context):
    return context.chat_data.get("game")


def _end(context):
    g = context.chat_data.pop("game", None)
    t = g.get("task") if g else None
    if t and not t.done() and t is not asyncio.current_task():
        t.cancel()
    return g


def _later(g, coro):
    """Run coro in the background, replacing the game's current timer."""
    old = g.get("task")
    if old and not old.done() and old is not asyncio.current_task():
        old.cancel()
    g["task"] = asyncio.get_running_loop().create_task(coro)


async def _say(bot, chat_id, text, markup=None):
    try:
        return await bot.send_message(chat_id, text, parse_mode=HTML, reply_markup=markup)
    except TelegramError:
        return None


def menu_markup():
    return Markup([
        [Btn("🌙 Moonword · 4", callback_data="g:mw4"), Btn("🌙 Moonword · 5", callback_data="g:mw5")],
        [Btn("✨ Scramble", callback_data="g:scr"), Btn("🔗 Letter Chain", callback_data="g:chain")],
        [Btn("🏆 Leaderboards", callback_data="g:lb")],
    ])


def again(callback: str, label: str):
    return Markup([[Btn(label, callback_data=callback), Btn("🎲 Games", callback_data="g:menu")]])


MENU_TEXT = (
    "🎲 <b>Avalon · Games</b>\n"
    "<i>gentle games for the night</i>\n\n"
    "🌙 <b>Moonword</b> · guess the hidden 4 or 5 letter word together\n"
    "🔗 <b>Letter Chain</b> · each word starts where the last one ended\n"
    "✨ <b>Starlight Scramble</b> · unscramble the letters first\n"
    "🌠 <b>Falling stars</b> · words drop by themselves — catch them!\n\n"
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
            "🌙 Moonword · ✨ Starlight Scramble · 🔗 Letter Chain\n\n"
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
        if query.message and query.message.photo:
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
            f"{CUR} <b>No {CURN} yet</b>\n\nCatch a 🌠 falling star or win a game to earn some.", parse_mode=HTML)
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
    _end(context)
    reveal = f" The word was <b>{g['answer'].upper()}</b>." if g.get("answer") else ""
    await _say(context.bot, update.effective_chat.id, f"🌫 Game stopped.{reveal}", menu_markup())


async def menu_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if update.effective_chat.type == ChatType.PRIVATE:
        return await query.answer("Games are played in groups 🌙", show_alert=True)
    action = query.data.split(":")[1]
    if action not in ("menu", "lb") and _game(context):
        return await query.answer("A game is already running — /stopgame to end it.", show_alert=True)
    await query.answer()
    if action == "menu":
        return await _card(context.bot, update.effective_chat.id, "games", MENU_TEXT, menu_markup())
    if action == "lb":
        return await leaderboard_cmd(update, context)
    if action in ("mw4", "mw5"):
        await start_moonword(update, context, int(action[2]))
    elif action == "scr":
        await start_scramble(update, context, 5)
    elif action == "chain":
        await start_chain(update, context, CHAIN_TURN)


# ---------------------------------------------------------------- 🌙 Moonword

def score_guess(guess: str, answer: str) -> list[str]:
    """Wordle colouring, handling repeated letters correctly."""
    result, left = ["⬛"] * len(answer), {}
    for i, (g, a) in enumerate(zip(guess, answer)):
        if g == a:
            result[i] = "🟩"
        else:
            left[a] = left.get(a, 0) + 1
    for i, g in enumerate(guess):
        if result[i] != "🟩" and left.get(g, 0) > 0:
            result[i] = "🟨"
            left[g] -= 1
    return result


async def moonword_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if _game(context):
        return await update.effective_message.reply_text("🌙 A game is already running — /stopgame to end it.")
    length = 4 if (context.args or [""])[0] == "4" else 5
    await start_moonword(update, context, length)


async def start_moonword(update, context, length: int):
    answer = random.choice(wordlists.moonword_answers(length))
    g = {"kind": "moon", "answer": answer, "length": length, "guesses": [], "tries": {},
         "starter": update.effective_user.id, "board": None, "absent": set()}
    context.chat_data["game"] = g
    blank = " ".join("_" * length)
    await _card(context.bot, update.effective_chat.id, "moon",
               f"🌙 <b>Moonword</b> · {length} letters\n\n"
               f"A word is hiding in the night sky. Type any {length}-letter word to guess — "
               f"everyone plays together, {MOONWORD_TRIES} guesses each.\n\n"
               f"<code>{blank}</code>\n\n"
               f"🟩 right spot · 🟨 in the word · ⬛ not in it\n⏳ {MOONWORD_TIME // 60} minutes")
    _later(g, _moonword_timeout(context, update.effective_chat.id, g))


async def _moonword_timeout(context, chat_id, g):
    await asyncio.sleep(MOONWORD_TIME)
    if context.chat_data.get("game") is g:
        context.chat_data.pop("game", None)
        await _say(context.bot, chat_id, f"🌫 The night ends… the word was <b>{g['answer'].upper()}</b>.",
                   again(f"g:mw{g['length']}", "🌙 Play again"))


async def _moonword_guess(update, context, g, text: str):
    word = text.strip().lower()
    if len(word) != g["length"] or not word.isalpha():
        return
    user = update.effective_user
    if not wordlists.is_word(word):
        return await update.message.reply_text("🤔 not a word I know")
    if any(w == word for w, *_ in g["guesses"]):
        return
    used = g["tries"].get(user.id, 0)
    if used >= MOONWORD_TRIES:
        return await update.message.reply_text(f"🌙 You've used your {MOONWORD_TRIES} guesses — cheer the others on!")
    g["tries"][user.id] = used + 1
    colours = score_guess(word, g["answer"])
    g["guesses"].append((word, colours, user.first_name))
    g["absent"].update(ch for ch, c in zip(word, colours) if c == "⬛" and ch not in g["answer"])
    chat_id = update.effective_chat.id

    if word == g["answer"]:
        context.chat_data.pop("game", None)
        t = g.get("task")
        if t:
            t.cancel()
        pts = 4 if g["length"] == 4 else 5
        db.add_game_points(chat_id, user.id, user.first_name, pts, win=True)
        return await _say(context.bot, chat_id,
                          f"{''.join(colours)}\n\n✨ {mention(user.id, user.first_name)} found it — "
                          f"<b>{word.upper()}</b>! <b>+{pts}</b> {CUR}\n"
                          f"<i>{len(g['guesses'])} guesses from the group</i>",
                          again(f"g:mw{g['length']}", "🌙 Play again"))

    rows = "\n".join(f"{''.join(c)}  <code>{' '.join(w.upper())}</code>  {html.escape(n)}"
                     for w, c, n in g["guesses"][-8:])
    absent = " ".join(sorted(ch.upper() for ch in g["absent"]))
    board = rows + (f"\n\n⬛ <i>not in it:</i> {absent}" if absent else "")
    old = g.get("board")
    g["board"] = await _say(context.bot, chat_id, board)
    if old:
        try:
            await old.delete()
        except (TelegramError, AttributeError):
            pass


# ---------------------------------------------------------------- ✨ Starlight Scramble

def scramble(word: str) -> str:
    letters = list(word)
    for _ in range(20):
        random.shuffle(letters)
        if "".join(letters) != word:
            break
    return " ".join(letters).upper()


async def scramble_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if _game(context):
        return await update.effective_message.reply_text("🌙 A game is already running — /stopgame to end it.")
    arg = (context.args or [""])[0]
    rounds = max(1, min(15, int(arg))) if arg.isdigit() else 5
    await start_scramble(update, context, rounds)


async def start_scramble(update, context, rounds: int):
    pool = wordlists.scramble_answers()
    random.shuffle(pool)
    g = {"kind": "scr", "pool": pool[:rounds], "round": 0, "rounds": rounds, "answer": None,
         "scores": {}, "starter": update.effective_user.id, "solved": True}
    context.chat_data["game"] = g
    await _card(context.bot, update.effective_chat.id, "star",
               f"✨ <b>Starlight Scramble</b> · {rounds} rounds\n\n"
               "Unscramble the letters — the first right answer wins the round.\n"
               f"<i>+2 {CUR} before the hint, +1 {CUR} after.</i>")
    await _scramble_next(context, update.effective_chat.id, g)


async def _scramble_next(context, chat_id, g):
    if context.chat_data.get("game") is not g:
        return
    if g["round"] >= g["rounds"]:
        return await _scramble_finish(context, chat_id, g)
    category, word = g["pool"][g["round"]]
    g["round"] += 1
    g.update(answer=word, category=category, solved=False, hinted=False)
    await _say(context.bot, chat_id,
               f"✨ <b>Round {g['round']}/{g['rounds']}</b> · {category}\n\n"
               f"<b>{scramble(word)}</b>\n\n<i>{len(word)} letters</i>")
    _later(g, _scramble_timer(context, chat_id, g, g["round"]))


async def _scramble_timer(context, chat_id, g, round_no):
    await asyncio.sleep(SCRAMBLE_HINT_AFTER)
    if context.chat_data.get("game") is not g or g["round"] != round_no or g["solved"]:
        return
    g["hinted"] = True
    w = g["answer"]
    await _say(context.bot, chat_id, f"🌠 <b>Hint:</b> <code>{w[0].upper()} {' '.join('_' * (len(w) - 1))}</code>")
    await asyncio.sleep(SCRAMBLE_REVEAL_AFTER)
    if context.chat_data.get("game") is not g or g["round"] != round_no or g["solved"]:
        return
    g["solved"] = True
    await _say(context.bot, chat_id, f"🌫 It was <b>{w.upper()}</b>.")
    await asyncio.sleep(SCRAMBLE_GAP)
    await _scramble_next(context, chat_id, g)


async def _scramble_guess(update, context, g, text: str):
    if g["solved"] or not g["answer"]:
        return
    word = text.strip().lower()
    target = g["answer"]
    # accept the answer or any real word made of exactly the same letters
    if word != target and not (sorted(word) == sorted(target) and wordlists.is_word(word)):
        return
    g["solved"] = True
    user = update.effective_user
    pts = 1 if g["hinted"] else 2
    name, total = g["scores"].get(user.id, (user.first_name, 0))
    g["scores"][user.id] = (user.first_name, total + pts)
    db.add_game_points(update.effective_chat.id, user.id, user.first_name, pts)
    chat_id = update.effective_chat.id
    await _say(context.bot, chat_id, f"✨ {mention(user.id, user.first_name)} — <b>{target.upper()}</b>! <b>+{pts}</b> {CUR}")

    async def gap():
        await asyncio.sleep(SCRAMBLE_GAP)
        await _scramble_next(context, chat_id, g)
    _later(g, gap())


async def _scramble_finish(context, chat_id, g):
    context.chat_data.pop("game", None)
    if not g["scores"]:
        return await _say(context.bot, chat_id, "🌙 Scramble over — the stars kept their secrets this time.",
                          again("g:scr", "✨ Play again"))
    ranked = sorted(g["scores"].items(), key=lambda kv: -kv[1][1])
    best = ranked[0][1][1]
    for uid, (name, pts) in ranked:
        if pts == best:
            db.add_game_points(chat_id, uid, name, 0, win=True)
    lines = [f"{['🥇', '🥈', '🥉'][i] if i < 3 else '✨'} {html.escape(n)} — {p}"
             for i, (_, (n, p)) in enumerate(ranked[:10])]
    await _say(context.bot, chat_id, "✨ <b>Scramble complete</b>\n\n" + "\n".join(lines),
               again("g:scr", "✨ Play again"))


# ---------------------------------------------------------------- 🔗 Letter Chain

async def chain_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if _game(context):
        return await update.effective_message.reply_text("🌙 A game is already running — /stopgame to end it.")
    arg = (context.args or [""])[0]
    secs = max(CHAIN_MIN_TURN, min(60, int(arg))) if arg.isdigit() else CHAIN_TURN
    await start_chain(update, context, secs)


def _lobby_markup():
    return Markup([[Btn("🔗 Join", callback_data="gch:join"), Btn("▶️ Start", callback_data="gch:go")]])


def _lobby_text(g):
    names = ", ".join(html.escape(n) for _, n in g["players"]) or "—"
    return (f"🔗 <b>Letter Chain</b> · {g['secs']}s per turn\n\n"
            "Each word must start with the last letter of the word before. "
            "No repeats, 3+ letters, real words only. Run out of time and you're out — "
            "last one standing wins.\n\n"
            f"👥 <b>Players:</b> {names}\n\n<i>Tap Join · starts in {CHAIN_LOBBY}s or when the starter taps Start</i>")


async def start_chain(update, context, secs: int):
    user = update.effective_user
    g = {"kind": "chain", "phase": "lobby", "secs": secs, "players": [(user.id, user.first_name)],
         "starter": user.id, "used": set(), "turn": 0, "words": {}, "lobby_msg": None}
    context.chat_data["game"] = g
    g["lobby_msg"] = await _say(context.bot, update.effective_chat.id, _lobby_text(g), _lobby_markup())
    _later(g, _chain_autostart(context, update.effective_chat.id, g))


async def _chain_autostart(context, chat_id, g):
    await asyncio.sleep(CHAIN_LOBBY)
    if context.chat_data.get("game") is g and g["phase"] == "lobby":
        await _chain_begin(context, chat_id, g)


async def chain_lobby_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    g = _game(context)
    if not g or g["kind"] != "chain" or g["phase"] != "lobby":
        return await query.answer("This lobby has closed.")
    user = query.from_user
    if query.data == "gch:join":
        if any(uid == user.id for uid, _ in g["players"]):
            return await query.answer("You're already in 🔗")
        g["players"].append((user.id, user.first_name))
        await query.answer("Joined 🔗")
        try:
            await query.edit_message_text(_lobby_text(g), parse_mode=HTML, reply_markup=_lobby_markup())
        except TelegramError:
            pass
    else:  # gch:go
        if user.id != g["starter"]:
            return await query.answer("Only the person who opened the lobby can start it.", show_alert=True)
        await query.answer()
        await _chain_begin(context, update.effective_chat.id, g)


async def _chain_begin(context, chat_id, g):
    if len(g["players"]) < 2:
        context.chat_data.pop("game", None)
        return await _say(context.bot, chat_id, "🔗 Letter Chain needs at least 2 players — try again soon 🌙",
                          again("g:chain", "🔗 Open a new lobby"))
    g["phase"] = "play"
    random.shuffle(g["players"])
    g["alive"] = list(g["players"])
    g["letter"] = random.choice("abcdefghilmnoprstw")
    g["idx"] = 0
    order = " → ".join(html.escape(n) for _, n in g["alive"])
    await _say(context.bot, chat_id, f"🔗 <b>Let's begin!</b>\n<i>Order:</i> {order}")
    await _chain_prompt(context, chat_id, g)


async def _chain_prompt(context, chat_id, g):
    uid, name = g["alive"][g["idx"]]
    g["turn"] += 1
    secs = _turn_secs(g)
    await _say(context.bot, chat_id, f"🔗 {mention(uid, name)}, your turn — a word starting with "
                                     f"<b>{g['letter'].upper()}</b> · {secs}s")
    _later(g, _chain_timeout(context, chat_id, g, g["turn"], secs))


def _turn_secs(g):
    """Turns get 2s shorter each full round, down to CHAIN_MIN_TURN."""
    rounds_done = (g["turn"] - 1) // max(1, len(g["alive"]))
    return max(CHAIN_MIN_TURN, g["secs"] - 2 * rounds_done)


async def _chain_timeout(context, chat_id, g, turn, secs):
    await asyncio.sleep(secs)
    if context.chat_data.get("game") is not g or g["turn"] != turn:
        return
    uid, name = g["alive"].pop(g["idx"])
    await _say(context.bot, chat_id, f"⌛ {html.escape(name)} ran out of time — out of the chain.")
    if len(g["alive"]) == 1:
        return await _chain_finish(context, chat_id, g)
    g["idx"] %= len(g["alive"])
    await _chain_prompt(context, chat_id, g)


async def _chain_guess(update, context, g, text: str):
    if g["phase"] != "play":
        return
    user = update.effective_user
    uid, name = g["alive"][g["idx"]]
    if user.id != uid:
        return
    word = text.strip().lower()
    if not word.isalpha():
        return
    reason = None
    if not word.startswith(g["letter"]):
        reason = f"it has to start with <b>{g['letter'].upper()}</b>"
    elif len(word) < 3:
        reason = "at least 3 letters"
    elif word in g["used"]:
        reason = "already used in this game"
    elif not wordlists.is_word(word):
        reason = "not a word I know"
    if reason:
        return await update.message.reply_text(f"🤔 {reason} — try another", parse_mode=HTML)
    g["used"].add(word)
    g["words"][uid] = g["words"].get(uid, 0) + 1
    db.add_game_points(update.effective_chat.id, uid, user.first_name, 1)
    last = word[-1]
    if last in "xqzj" and len(word) > 1:
        last = word[-2]
    g["letter"] = last
    g["idx"] = (g["idx"] + 1) % len(g["alive"])
    await _say(context.bot, update.effective_chat.id, f"✅ <b>{word.upper()}</b> · +1 {CUR}")
    await _chain_prompt(context, update.effective_chat.id, g)


async def _chain_finish(context, chat_id, g):
    context.chat_data.pop("game", None)
    uid, name = g["alive"][0]
    db.add_game_points(chat_id, uid, name, 3, win=True)
    await _say(context.bot, chat_id,
               f"🏆 {mention(uid, name)} is the last one standing! <b>+3</b> {CUR}\n"
               f"<i>{len(g['used'])} words in the chain</i>",
               again("g:chain", "🔗 Play again"))


# ---------------------------------------------------------------- 🌠 falling stars

async def drop_star(bot, chat_id: int) -> bool:
    """Post a falling-star scramble in a group. Returns False if the bot can't post there."""
    category, word = random.choice(wordlists.scramble_answers())
    msg = await _card(bot, chat_id, "star",
                     "🌠 <b>A falling star!</b>\n\nUnscramble it before it fades:\n\n"
                     f"<b>{scramble(word)}</b>\n\n<i>{category} · {len(word)} letters · "
                     f"{DROP_TIMEOUT // 60} minutes · +{DROP_POINTS} {CUR}</i>")
    if not msg:
        return False
    star = {"answer": word, "posted": time.time()}
    star["task"] = asyncio.get_running_loop().create_task(_drop_timeout(bot, chat_id, star))
    DROPS[chat_id] = star
    return True


async def _drop_timeout(bot, chat_id, star):
    await asyncio.sleep(DROP_TIMEOUT)
    if DROPS.get(chat_id) is star:
        DROPS.pop(chat_id, None)
        await _say(bot, chat_id, f"🌫 The star faded… it was <b>{star['answer'].upper()}</b>.")


async def _drop_guess(update, context, text: str) -> bool:
    chat_id = update.effective_chat.id
    star = DROPS.get(chat_id)
    if not star:
        return False
    word, target = text.strip().lower(), star["answer"]
    if word != target and not (sorted(word) == sorted(target) and wordlists.is_word(word)):
        return False
    DROPS.pop(chat_id, None)
    star["task"].cancel()
    user = update.effective_user
    db.add_game_points(chat_id, user.id, user.first_name, DROP_POINTS)
    secs = int(time.time() - star["posted"])
    await _say(context.bot, chat_id, f"🌠 {mention(user.id, user.first_name)} caught the star — "
                                     f"<b>{target.upper()}</b>! <b>+{DROP_POINTS}</b> {CUR} {CURN}\n<i>in {secs}s</i>")
    return True


async def drop_loop(bot) -> None:
    """Background: every minute, drop a star in each active group whose time has come."""
    import logging
    while True:
        await asyncio.sleep(DROP_CHECK_EVERY)
        try:
            now = int(time.time())
            for grp in db.groups_for_drops(now - DROP_ACTIVE_WINDOW):
                if grp["next_drop"] is None:
                    db.set_next_drop(grp["chat_id"], now + random.randint(*DROP_EVERY))
                elif now >= grp["next_drop"] and grp["chat_id"] not in DROPS:
                    if not await drop_star(bot, grp["chat_id"]):
                        db.group_left(grp["chat_id"])
                    db.set_next_drop(grp["chat_id"], now + random.randint(*DROP_EVERY))
        except Exception:
            logging.getLogger("avalon").exception("Drop loop failed")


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
        return await update.effective_message.reply_text(f"🌠 Falling stars are <b>{state}</b> here.\n"
                                                         "<i>Admins: /drops on · /drops off</i>", parse_mode=HTML)
    if not is_admin:
        return await update.effective_message.reply_text("Only group admins can change falling stars.")
    db.set_drops(chat.id, arg == "on")
    await update.effective_message.reply_text("🌠 Falling stars are on — words will drop every 30–60 minutes."
                                              if arg == "on" else "🌙 Falling stars are off for this group.")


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
    handler = {"moon": _moonword_guess, "scr": _scramble_guess, "chain": _chain_guess}.get(g["kind"])
    if handler:
        await handler(update, context, g, update.message.text)


async def bot_membership(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Track when the bot is removed from a group (no more drops there)."""
    change = update.my_chat_member
    if change and change.new_chat_member.status in ("left", "kicked"):
        db.group_left(change.chat.id)
        DROPS.pop(change.chat.id, None)


async def group_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _card(context.bot, update.effective_chat.id, "games", MENU_TEXT, menu_markup())


async def added_to_group(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if any(m.id == context.bot.id for m in update.message.new_chat_members):
        chat = update.effective_chat
        db.touch_group(chat.id, chat.title, getattr(chat, "username", None))
        await _say(context.bot, update.effective_chat.id,
                   "🌙 <b>Hello, everyone</b>\n\nI'm Avalon. I bring a few gentle word games to this group — "
                   "type /games to play. Now and then a 🌠 falling star will drop a word for you to catch.\n\n"
                   "<i>Admins: make me an admin (or turn off my privacy mode in "
                   "@BotFather) so I can see everyone's guesses.</i>", menu_markup())


def register(app):
    app.add_handler(CommandHandler("games", games_cmd))
    app.add_handler(CommandHandler("start", group_start, filters=GROUPS))
    app.add_handler(CommandHandler(["moonword", "moon", "word"], moonword_cmd, filters=GROUPS))
    app.add_handler(CommandHandler("scramble", scramble_cmd, filters=GROUPS))
    app.add_handler(CommandHandler("chain", chain_cmd, filters=GROUPS))
    app.add_handler(CommandHandler(["top", "leaderboard"], leaderboard_cmd))
    app.add_handler(CommandHandler("groups", groups_cmd))
    app.add_handler(CommandHandler(["stardust", "balance"], stardust_cmd))
    app.add_handler(CommandHandler("drops", drops_cmd, filters=GROUPS))
    app.add_handler(CallbackQueryHandler(top_toggle_cb, pattern=r"^g:top:(group|world)$"))
    app.add_handler(ChatMemberHandler(bot_membership, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(CommandHandler("stopgame", stopgame_cmd, filters=GROUPS))
    app.add_handler(CallbackQueryHandler(menu_cb, pattern=r"^g:(mw4|mw5|scr|chain|lb|menu)$"))
    app.add_handler(CallbackQueryHandler(chain_lobby_cb, pattern=r"^gch:(join|go)$"))
    app.add_handler(MessageHandler(GROUPS & filters.StatusUpdate.NEW_CHAT_MEMBERS, added_to_group))
    app.add_handler(MessageHandler(GROUPS & filters.TEXT & ~filters.COMMAND, group_text))
