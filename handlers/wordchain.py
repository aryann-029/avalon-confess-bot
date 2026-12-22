"""🔗 Word Chain — mechanics modelled on jonowo/on9wordchainbot (GPL-3.0). The rules are
re-implemented from scratch here; no code was copied (so Avalon is not bound by the GPL).

Modes:  /startclassic (/startgame /chain)  /starthard  /startchaos  /startcfl  /startrfl
        /startbl  /startrl  /startelim  /startmelim
Lobby:  /join  /flee  /extend  /forcestart (admins)
Info:   /chaininfo  /exists word

Classic rules: each word starts with the last letter of the previous one, no repeats, real
words only. Turns start at 40s with a 3-letter minimum; every 5 accepted words the time drops
5s (min 20s) and the minimum length rises by 1 (max 10). Run out of time and you're out —
last one standing wins.
"""
import asyncio
import html
import random
import string
import time

from telegram import Update
from telegram.constants import ChatType
from telegram.error import TelegramError
from telegram.ext import CommandHandler, ContextTypes, filters

import config
import db
import wordbank
import wordlists
import logging

from handlers.games import CUR, _say, game_busy, game_over, mention, reply, set_thread, spawn, touch

log = logging.getLogger(__name__)
from utils import HTML

GAME = "wordchain"
GROUPS = filters.ChatType.GROUPS

# settings (same numbers as the reference so players feel at home)
JOIN_SECONDS, MAX_JOIN_SECONDS, EXTEND_BY = 60, 180, 30
MIN_PLAYERS, MAX_PLAYERS = 2, 50
MAX_TURN, MIN_TURN, TURN_STEP = 40, 20, 5
MIN_LEN, MAX_LEN, LEN_STEP, TURNS_PER_CHANGE = 3, 10, 1, 5
ELIM_JOIN_SECONDS, ELIM_MIN_PLAYERS, ELIM_MAX_PLAYERS, ELIM_TURN, ELIM_WORD_CAP = 90, 5, 30, 30, 20
REWARD_WORD, REWARD_WIN, REWARD_LONGEST = 1, 5, 2
TICK = 1.0  # seconds; tests make this tiny

MODES = {
    "classic": "Classic",
    "hard": "Hard mode",
    "chaos": "Chaos",
    "cfl": "Chosen first letter",
    "rfl": "Random first letter",
    "bl": "Banned letters",
    "rl": "Required letter",
    "elim": "Elimination",
    "melim": "Mixed elimination",
}
COMMANDS = {"startclassic": "classic", "startgame": "classic", "chain": "classic", "starthard": "hard",
            "startchaos": "chaos", "startcfl": "cfl", "startrfl": "rfl", "startbl": "bl", "startrl": "rl",
            "startelim": "elim", "startmelim": "melim"}
MIXED_MODES = ["classic", "cfl", "bl", "rl"]

INFO = (
    "🔗 <b>Word Chain</b>\n\n"
    "/startclassic — Classic game\n"
    "Players take turns to send words starting with the last letter of the previous word.\n\n"
    "<b>Variants:</b>\n"
    "/starthard — Hard mode (20s turns, 10+ letters from the start)\n"
    "/startchaos — Chaos (random turn order)\n"
    "/startcfl — Chosen first letter (one letter for the whole game)\n"
    "/startrfl — Random first letter (any letter of the last word)\n"
    "/startbl — Banned letters (words must avoid them)\n"
    "/startrl — Required letter (a new must-use letter every turn)\n\n"
    "/startelim — Elimination\n"
    f"Your score is your total word length ({ELIM_WORD_CAP} max per word). "
    "The lowest score is eliminated after each round.\n\n"
    "/startmelim — Mixed elimination (a new mode every round)\n\n"
    "<b>Lobby:</b> /join · /flee · /extend · /forcestart (admins)\n"
    f"{CUR} +{REWARD_WORD} per word · +{REWARD_WIN} for the win · +{REWARD_LONGEST} for the longest word"
)


def _starting_word(min_len=1, letter=None, banned=()):
    bank = [w for t in wordbank.tiers().values() for w in t]
    pool = [w for w in bank if len(w) >= min(min_len, 8) and (not letter or w[0] == letter)
            and not set(w) & set(banned)]
    return random.choice(pool or bank)


def _banned_letters(exclude: str = "") -> list[str]:
    """2–4 letters, at most one vowel, never the letter players must start with."""
    letters = [c for c in string.ascii_lowercase if c != exclude]
    out = []
    for _ in range(random.randint(2, 4)):
        c = random.choice(letters)
        out.append(c)
        letters = [x for x in letters if x != c and not (c in "aeiou" and x in "aeiou")]
    return sorted(out)


class Chain:
    def __init__(self, chat_id: int, mode: str, starter: int):
        self.chat_id, self.mode, self.starter = chat_id, mode, starter
        elim = mode in ("elim", "melim")
        self.elim = elim
        self.players: list[tuple[int, str]] = []
        self.alive: list[tuple[int, str]] = []
        self.state = "lobby"
        self.time_left = ELIM_JOIN_SECONDS if elim else JOIN_SECONDS
        self.min_players = ELIM_MIN_PLAYERS if elim else MIN_PLAYERS
        self.max_players = ELIM_MAX_PLAYERS if elim else MAX_PLAYERS
        self.extended: set[int] = set()
        self.turn_time = ELIM_TURN if elim else MAX_TURN
        self.min_len = 1 if elim else MIN_LEN
        if mode == "hard":
            self.turn_time, self.min_len = MIN_TURN, MAX_LEN
        self.word = ""            # last accepted word (or, in cfl, the fixed letter)
        self.letter = ""          # letter the next word must start with
        self.banned: list[str] = []
        self.required = ""
        self.sub = mode           # current rules for mixed elimination
        self.used: set[str] = set()
        self.turns = 0
        self.scores: dict[int, int] = {}
        self.words: dict[int, int] = {}
        self.longest: dict[int, str] = {}
        self.best = ("", 0)
        self.round = 1
        self.turns_left_in_round = 0
        self.answered = asyncio.Event()
        self.accepting = False
        self.accepted_note = ""   # "✅ word is accepted" message, sent by the game loop in order
        self.round_words = 0      # words accepted in the current elimination round
        self.started_at = time.time()

    # ---- helpers
    def in_game(self, uid):
        return any(p[0] == uid for p in self.players)

    def current(self):
        return self.alive[0]

    def rules(self):
        return self.sub if self.mode == "melim" else self.mode

    def set_required(self):
        self.required = random.choice([c for c in string.ascii_lowercase if c != self.letter])


async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if chat.type == ChatType.PRIVATE:
        return await update.effective_message.reply_text("🔗 Word Chain is played in groups — add me to one!")
    cmd = (update.effective_message.text or "/startclassic").split()[0].split("@")[0].lstrip("/").lower()
    mode = COMMANDS.get(cmd, "classic")
    await open_lobby(update, context, mode)


async def open_lobby(update, context, mode: str):
    chat, user = update.effective_chat, update.effective_user
    g = context.chat_data.get("game")
    task = g.get("task") if g else None
    if g and g.get("kind") == "chain" and g["obj"].state == "lobby" and task and not task.done():
        return await _join(update, context, g["obj"])     # /startclassic during a lobby = join it
    if await game_busy(update, context):
        return
    game = Chain(chat.id, mode, user.id)
    g = {"kind": "chain", "obj": game, "starter": user.id}
    touch(g)
    context.chat_data["game"] = g
    db.game_started(chat.id, f"Word Chain ({MODES[mode]})")
    set_thread(chat.id, update.effective_message)
    await _say(context.bot, chat.id,
               f"🔗 <b>{MODES[mode]}</b> Word Chain is starting.\n"
               f"{game.min_players}-{game.max_players} players needed · {game.time_left}s to /join.")
    await _join(update, context, game)
    g["task"] = spawn(_main(context, g))


async def _join(update, context, game: Chain, user=None):
    user = user or update.effective_user
    if game.state != "lobby" or game.in_game(user.id) or len(game.players) >= game.max_players:
        return
    game.players.append((user.id, user.first_name))
    n = len(game.players)
    await _say(context.bot, game.chat_id, f"{mention(user.id, user.first_name)} joined. "
                                          f"There {'is' if n == 1 else 'are'} now {n} player{'' if n == 1 else 's'}.")
    if n >= game.max_players:
        game.time_left = 0


def _game(context):
    g = context.chat_data.get("game")
    return g["obj"] if g and g.get("kind") == "chain" else None


async def join_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    game = _game(context)
    if game:
        await _join(update, context, game)


async def flee_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    game, user = _game(context), update.effective_user
    if not game or game.state != "lobby" or not game.in_game(user.id):
        return
    game.players = [p for p in game.players if p[0] != user.id]
    n = len(game.players)
    await _say(context.bot, game.chat_id, f"{mention(user.id, user.first_name)} fled. "
                                          f"There {'is' if n == 1 else 'are'} now {n} player{'' if n == 1 else 's'}.")


async def _is_admin(context, chat_id, uid) -> bool:
    if uid == config.OWNER_ID:
        return True
    try:
        m = await context.bot.get_chat_member(chat_id, uid)
        return m.status in ("administrator", "creator")
    except TelegramError:
        return False


async def extend_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    game, user = _game(context), update.effective_user
    if not game or game.state != "lobby":
        return
    admin = await _is_admin(context, game.chat_id, user.id)
    if not admin and not game.in_game(user.id):
        return await update.effective_message.reply_text("Join the game first to extend it.")
    n = EXTEND_BY
    if admin and context.args and context.args[0].lstrip("-").isdigit():
        n = int(context.args[0])
    elif not admin:
        if user.id in game.extended:
            return await update.effective_message.reply_text("You can only extend once.")
        game.extended.add(user.id)
    if n < 0:
        game.time_left = max(0, game.time_left + n)
        return await _say(context.bot, game.chat_id, f"⏩ Joining phase reduced by {-n}s. {game.time_left}s left to /join.")
    added = max(0, min(n, MAX_JOIN_SECONDS - game.time_left))
    game.time_left += added
    await _say(context.bot, game.chat_id, f"⏳ Joining phase extended by {added}s. {game.time_left}s left to /join.")


async def forcestart_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    game = _game(context)
    if game and game.state == "lobby" and await _is_admin(context, game.chat_id, update.effective_user.id):
        game.time_left = 0


async def exists_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    word = " ".join(context.args or []).strip().lower()
    if not word.isalpha():
        return await update.effective_message.reply_text("Usage: /exists word — check if a word is in my dictionary.\n"
                                                         "Missing a word? /reqaddword")
    yes = wordlists.is_word(word)
    await update.effective_message.reply_text(f"<i>{word.capitalize()}</i> is <b>{'' if yes else 'not '}in</b> "
                                              "my dictionary.", parse_mode=HTML)


async def chaininfo_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(INFO, parse_mode=HTML)


# ---------------------------------------------------------------- the game loop

def _leaderboard(game: Chain, highlight=None) -> str:
    ranked = sorted(game.alive, key=lambda p: (-game.scores.get(p[0], 0), p[0]))
    return "\n".join(f"{'› ' if p[0] == highlight else ''}{i}. {html.escape(p[1])}: {game.scores.get(p[0], 0)}"
                     for i, p in enumerate(ranked[:10], 1))


async def _main(context, g):
    game: Chain = g["obj"]
    bot = context.bot
    try:
        while game.time_left > 0:
            await asyncio.sleep(TICK)
            touch(g)
            game.time_left -= 1
            if game.time_left in (15, 30, 60):
                await _say(bot, game.chat_id, f"{game.time_left}s left to /join.")
        if len(game.players) < game.min_players:
            await _say(bot, game.chat_id, "🌫 Not enough players. Game cancelled.")
            return _finish(context, g, announce=False)
        game.state = "running"
        random.shuffle(game.players)
        game.alive = list(game.players)
        await _init(bot, game)
        while True:
            touch(g)                       # a running game is never "quiet" — turns time out on their own
            uid, name = game.current()
            game.answered.clear()
            game.accepting = True          # open before the prompt, so a very fast answer isn't lost
            await _turn_message(bot, game)
            try:
                await asyncio.wait_for(game.answered.wait(), timeout=game.turn_time * TICK)
            except asyncio.TimeoutError:
                pass
            game.accepting = False
            # on_text sets this synchronously when it accepts a word, so it's the source of truth even
            # if the timeout fired in the same instant
            answered = game.answered.is_set()
            if answered and game.accepted_note:
                await _say(bot, game.chat_id, game.accepted_note)
                game.accepted_note = ""
            if game.elim:
                if not answered:
                    await _say(bot, game.chat_id, f"⌛ {mention(uid, name)} ran out of time!")
                game.alive.append(game.alive.pop(0))
                game.turns_left_in_round -= 1
                if game.turns_left_in_round <= 0:
                    if not await _round_end(bot, game) or len(game.alive) <= 1:
                        break
                    await _round_start(bot, game)
                continue
            if answered:
                game.alive.append(game.alive.pop(0))
                if game.mode == "chaos" and len(game.alive) > 1:
                    nxt = game.alive.pop(random.randrange(len(game.alive) - 1))   # never the same player twice
                    game.alive.insert(0, nxt)
            else:
                await _say(bot, game.chat_id, f"⌛ {mention(uid, name)} ran out of time! They have been eliminated.")
                game.alive.pop(0)
                if len(game.alive) <= 1:
                    break
                if game.mode == "chaos":
                    game.alive.insert(0, game.alive.pop(random.randrange(len(game.alive))))
        await _end(context, g)
    except asyncio.CancelledError:
        raise
    except Exception:                       # never leave the group stuck with a dead game
        log.exception("Word Chain crashed in %s", game.chat_id)
        await _say(bot, game.chat_id, "🌫 Something went wrong, so this Word Chain game ended. "
                                      "Start a new one anytime — /startclassic")
        _finish(context, g)


async def _init(bot, game: Chain):
    rules = game.rules()
    if game.mode == "melim":
        game.sub = random.choice(MIXED_MODES)
        rules = game.sub
    if rules == "bl":
        game.banned = _banned_letters()
    if rules == "cfl":
        game.letter = random.choice("abcdefghilmnoprstw")
        game.word = game.letter
        intro = f"The chosen first letter is <i>{game.letter.upper()}</i>."
    else:
        game.word = _starting_word(game.min_len, banned=game.banned)
        game.used.add(game.word)
        game.letter = random.choice(game.word) if rules == "rfl" else game.word[-1]
        intro = f"The first word is <i>{game.word.capitalize()}</i>."
        if rules == "rfl":
            intro += f"\nNext word starts with <i>{game.letter.upper()}</i>."
    if rules == "rl":
        game.set_required()
    if game.banned:
        intro += f"\nBanned letters: <i>{', '.join(c.upper() for c in game.banned)}</i>"
    order = "" if game.mode == "chaos" else "\n\nTurn order:\n" + "\n".join(mention(u, n) for u, n in game.alive)
    await _say(bot, game.chat_id, "🔗 <b>Game is starting!</b>\n" + intro + order)
    if game.elim:
        await _round_start(bot, game, first=True)


async def _turn_message(bot, game: Chain):
    uid, name = game.current()
    rules = game.rules()
    nxt = "" if game.mode == "chaos" or len(game.alive) < 2 or (game.elim and game.turns_left_in_round <= 1) \
        else f" (Next: {html.escape(game.alive[1][1])})"
    need = f"start with <i>{game.letter.upper()}</i>"
    if rules == "bl":
        need += f", <b>exclude</b> <i>{', '.join(c.upper() for c in game.banned)}</i>"
    if rules == "rl":
        need += f", <b>include</b> <i>{game.required.upper()}</i>"
    if not game.elim:
        need += f" and include <b>at least {game.min_len} letters</b>"
    text = (f"🔗 Turn: {mention(uid, name)}{nxt}\nYour word must {need}.\n"
            f"You have <b>{game.turn_time}s</b> to answer.\n")
    if game.elim:
        text += "\nLeaderboard:\n" + _leaderboard(game, uid)
    else:
        text += f"Players remaining: {len(game.alive)}/{len(game.players)} · Total words: {game.turns}"
    await _say(bot, game.chat_id, text)


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE, g: dict, text: str):
    game: Chain = g["obj"]
    if game.state != "running" or not game.accepting:
        return
    user = update.effective_user
    if user.id != game.current()[0]:
        return
    word = text.strip().lower()
    if not word.isalpha() or len(word) > 100:
        return
    rules = game.rules()
    problem = None
    if not word.startswith(game.letter):
        problem = f"does not start with <i>{game.letter.upper()}</i>"
    elif not game.elim and len(word) < game.min_len:
        problem = f"has less than {game.min_len} letters"
    elif word in game.used:
        problem = "has been used"
    elif not wordlists.is_word(word):
        problem = "is not in my list of words"
    elif rules == "bl" and set(word) & set(game.banned):
        bad = ", ".join(sorted(c.upper() for c in set(word) & set(game.banned)))
        problem = f"contains banned letters ({bad})"
    elif rules == "rl" and game.required not in word:
        problem = f"does not include <i>{game.required.upper()}</i>"
    if problem:
        return await reply(update, f"<i>{word.capitalize()}</i> {problem}.")
    if not game.accepting:          # the turn ended while we were replying
        return
    game.accepting = False          # claimed — no double processing
    game.used.add(word)
    game.turns += 1
    game.words[user.id] = game.words.get(user.id, 0) + 1
    if len(word) > len(game.longest.get(user.id, "")):
        game.longest[user.id] = word
    if len(word) > len(game.best[0]):
        game.best = (word, user.id)
    db.add_game_points(game.chat_id, user.id, user.first_name, REWARD_WORD, game=GAME)
    note = ""
    if game.elim:
        game.scores[user.id] = game.scores.get(user.id, 0) + min(len(word), ELIM_WORD_CAP)
        if len(word) > ELIM_WORD_CAP:
            note = f"\nThat's a long word! It only counts for {ELIM_WORD_CAP} points."
    if rules != "cfl":
        game.word = word
        game.letter = random.choice(word) if rules == "rfl" else word[-1]
    if rules == "rl":
        game.set_required()
    if not game.elim and game.turns % TURNS_PER_CHANGE == 0:
        if game.turn_time > MIN_TURN:
            game.turn_time -= TURN_STEP
            note += f"\nTime limit decreased to <b>{game.turn_time}s</b>."
        if game.min_len < MAX_LEN:
            game.min_len += LEN_STEP
            note += f"\nMinimum letters per word increased to <b>{game.min_len}</b>."
    game.round_words += 1
    # everything above is synchronous: the game loop sends this note before the next turn
    game.accepted_note = f"✅ <i>{word.capitalize()}</i> is accepted. +{REWARD_WORD} {CUR}{note}"
    game.answered.set()


async def _round_start(bot, game: Chain, first: bool = False):
    if not first:
        game.round += 1
    game.turns_left_in_round = len(game.alive)
    game.round_words = 0
    text = f"🔁 <b>Round {game.round}</b> is starting…"
    if game.mode == "melim" and not first:
        game.sub = random.choice([m for m in MIXED_MODES if m != game.sub])
        game.banned = _banned_letters(exclude=game.word[-1:]) if game.sub == "bl" else []
        if game.sub == "cfl":
            game.letter = game.word[-1]
        elif game.sub == "rl":
            game.letter = game.word[-1]
            game.set_required()
        else:
            game.letter = game.word[-1]
    if game.mode == "melim":
        text += f"\nMode: <b>{MODES[game.sub]}</b>"
        if game.sub == "cfl":
            text += f" — every word starts with <i>{game.letter.upper()}</i>"
        if game.banned:
            text += f"\nBanned letters: <i>{', '.join(c.upper() for c in game.banned)}</i>"
    await _say(bot, game.chat_id, text + "\n\nLeaderboard:\n" + _leaderboard(game))


async def _round_end(bot, game: Chain) -> bool:
    """Eliminate the lowest score(s). Returns False if the game should stop (nobody is playing)."""
    low = min(game.scores.get(u, 0) for u, _ in game.alive)
    out = [p for p in game.alive if game.scores.get(p[0], 0) == low]
    head = f"🏁 Round {game.round} completed.\n\nLeaderboard:\n{_leaderboard(game)}\n\n"
    if len(out) == len(game.alive):
        if game.round_words == 0:          # nobody answered a single word: stop instead of looping forever
            await _say(bot, game.chat_id, head + "No one played a word this round, so the game ends here.")
            return False
        await _say(bot, game.chat_id, head + f"Everyone is tied on {low}, so no one is eliminated.")
        return True
    names = ", ".join(mention(u, n) for u, n in out)
    await _say(bot, game.chat_id, head + f"{names} {'is' if len(out) == 1 else 'are'} eliminated for having the "
                                         f"lowest score of {low}.")
    game.alive = [p for p in game.alive if p not in out]
    return True


async def _end(context, g):
    game: Chain = g["obj"]
    bot = context.bot
    secs = int(time.time() - game.started_at)
    winner = game.alive[0] if len(game.alive) == 1 else None
    if winner:
        db.add_game_points(game.chat_id, winner[0], winner[1], REWARD_WIN, win=True, game=GAME)
    if game.best[0]:
        who = dict(game.players).get(game.best[1], "someone")
        db.add_game_points(game.chat_id, game.best[1], who, REWARD_LONGEST, game=GAME)
    for uid, _ in game.players:
        db.record_game(uid, GAME, won=bool(winner and uid == winner[0]), words=game.words.get(uid, 0),
                       longest=game.longest.get(uid))
    text = (f"🏆 {mention(*winner)} won the game out of {len(game.players)} players! +{REWARD_WIN} {CUR}\n"
            if winner else f"🌫 No one won this time — {len(game.players)} players.\n")
    text += f"Total words: {game.turns}\n"
    if game.best[0]:
        text += (f"Longest word: <i>{game.best[0].capitalize()}</i> from "
                 f"{html.escape(dict(game.players).get(game.best[1], 'someone'))} +{REWARD_LONGEST} {CUR}\n")
    text += f"Game length: <code>{secs // 3600:02}:{secs % 3600 // 60:02}:{secs % 60:02}</code>"
    await _say(bot, game.chat_id, text)
    _finish(context, g, announce=False)


def _finish(context, g, announce=True):
    g["obj"].state = "over"
    if context.chat_data.get("game") is g:
        context.chat_data.pop("game", None)
        game_over(g["obj"].chat_id)


def register(app):
    app.add_handler(CommandHandler(list(COMMANDS), start_cmd))
    app.add_handler(CommandHandler("join", join_cmd, filters=GROUPS))
    app.add_handler(CommandHandler("flee", flee_cmd, filters=GROUPS))
    app.add_handler(CommandHandler("extend", extend_cmd, filters=GROUPS))
    app.add_handler(CommandHandler("forcestart", forcestart_cmd, filters=GROUPS))
    app.add_handler(CommandHandler(["exists", "exist"], exists_cmd))
    app.add_handler(CommandHandler("chaininfo", chaininfo_cmd))
