"""End-to-end checks with the REAL python-telegram-bot library and a fake Telegram server.

The unit tests (test_bot.py) use a lightweight stand-in for Telegram objects. This file instead
feeds real `Update` JSON through a real `Application`, so it catches mistakes the stand-in can't
(read-only attributes, edited messages, handler order, filters, callback patterns…).

Run:  PYTHONPATH=<python-telegram-bot>/src:<httpx>:<httpcore> python tests/real_ptb.py
"""
import asyncio
import json
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
DB = os.path.join(tempfile.mkdtemp(), "real.db")
OWNER, MOD, ALICE, BOB, CAROL = 1001, 1002, 2001, 2002, 2003
ADMIN_CHAT, CHANNEL, GROUP = -100500, -100600, -100700
LOGS = {"MOD": -100801, "CONFESSIONS": -100802, "SYSTEM": -100803, "INBOX": -100804}
os.environ.update(BOT_TOKEN="123:REALTEST", OWNER_ID=str(OWNER), ADMIN_IDS=f"{OWNER},{MOD}",
                  ADMIN_CHAT_ID=str(ADMIN_CHAT), CHANNEL_ID=str(CHANNEL), DB_PATH=DB,
                  CONFESS_COOLDOWN_MIN="0", BACKUP_EVERY_HOURS="0",
                  **{f"LOG_{k}_ID": str(v) for k, v in LOGS.items()})

from telegram import Update                       # noqa: E402
from telegram.ext import Application              # noqa: E402
from telegram.request import BaseRequest          # noqa: E402

import db                                          # noqa: E402
import main                                        # noqa: E402
from handlers import games, wordchain              # noqa: E402

BOT = {"id": 999, "is_bot": True, "first_name": "Avalon", "username": "AvalonTestBot",
       "can_join_groups": True, "can_read_all_group_messages": True, "supports_inline_queries": False}
SENT: list[tuple[str, dict]] = []                  # every API call: (method, params)
FAIL_NEXT: dict[str, tuple[int, str]] = {}         # api -> (http status, description) for the next call
MSG_ID = [5000]
FAILS = []
GROUP_ADMINS = {OWNER}


def user(uid, name=None):
    return {"id": uid, "is_bot": False, "first_name": name or f"User{uid}", "username": f"u{uid}"}


def chat(cid):
    if cid > 0:
        return {"id": cid, "type": "private", "first_name": f"User{cid}"}
    if cid == CHANNEL:
        return {"id": cid, "type": "channel", "title": "Channel"}
    return {"id": cid, "type": "supergroup", "title": f"Group{cid}"}


class FakeTelegram(BaseRequest):
    """Answers Bot API calls like Telegram would (just enough for these tests)."""
    async def initialize(self): pass
    async def shutdown(self): pass

    @property
    def read_timeout(self):
        return None

    async def do_request(self, url, method, request_data=None, read_timeout=None, write_timeout=None,
                         connect_timeout=None, pool_timeout=None):
        api = url.rsplit("/", 1)[-1]
        params = dict(request_data.parameters) if request_data else {}
        SENT.append((api, params))
        if api in FAIL_NEXT:
            code, desc = FAIL_NEXT.pop(api)
            return code, json.dumps({"ok": False, "error_code": code, "description": desc}).encode()
        result = self.result(api, params)
        return 200, json.dumps({"ok": True, "result": result}).encode()

    def result(self, api, p):
        if api == "getMe":
            return BOT
        if api in ("sendMessage", "sendPhoto", "sendVideo", "sendDocument", "editMessageText",
                   "editMessageCaption", "editMessageReplyMarkup"):
            MSG_ID[0] += 1
            cid = int(p.get("chat_id", 0)) if str(p.get("chat_id", "0")).lstrip("-").isdigit() else 0
            m = {"message_id": int(p.get("message_id", MSG_ID[0])), "date": int(time.time()),
                 "chat": chat(cid), "from": BOT}
            if api in ("sendPhoto",):
                m["photo"] = [{"file_id": "PHOTO", "file_unique_id": "u", "width": 1, "height": 1}]
                m["caption"] = p.get("caption", "")
            elif api == "sendDocument":
                m["document"] = {"file_id": "DOC", "file_unique_id": "d"}
            else:
                m["text"] = p.get("text", p.get("caption", "")) or "x"
            return m
        if api == "getChatMember":
            uid = int(p["user_id"])
            return {"status": "administrator" if uid in GROUP_ADMINS else "member", "user": user(uid),
                    "can_be_edited": False, "can_manage_chat": True, "can_change_info": True,
                    "can_delete_messages": True, "can_invite_users": True, "can_restrict_members": True,
                    "can_pin_messages": True, "can_promote_members": False, "can_manage_video_chats": True,
                    "is_anonymous": False, "can_post_stories": False, "can_edit_stories": False,
                    "can_delete_stories": False} if uid in GROUP_ADMINS else {"status": "member", "user": user(uid)}
        if api == "getChat":
            return {**chat(int(p["chat_id"])), "accent_color_id": 0, "max_reaction_count": 1,
                    "accepted_gift_types": {"unlimited_gifts": False, "limited_gifts": False,
                                            "unique_gifts": False, "premium_subscription": False}}
        if api == "getChatMemberCount":
            return 2
        if api == "getChatAdministrators":
            return []
        return True


UPDATE_ID = [1]


def thread_of(p):
    return p.get("message_thread_id")


def _msg(uid, cid, text=None, **extra):
    MSG_ID[0] += 1
    m = {"message_id": MSG_ID[0], "date": int(time.time()), "chat": chat(cid), "from": user(uid)}
    if text is not None:
        m["text"] = text
        if text.startswith("/"):
            m["entities"] = [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}]
    m.update(extra)
    return m


async def feed(app, kind, payload):
    UPDATE_ID[0] += 1
    await app.process_update(Update.de_json({"update_id": UPDATE_ID[0], kind: payload}, app.bot))


async def say(app, uid, cid, text, **extra):
    await feed(app, "message", _msg(uid, cid, text, **extra))


async def click(app, uid, cid, data, photo=False):
    m = _msg(BOT["id"], cid, None if photo else "screen")
    m["from"] = BOT
    if photo:
        m["photo"] = [{"file_id": "P", "file_unique_id": "u", "width": 1, "height": 1}]
        m["caption"] = "card"
    UPDATE_ID[0] += 1
    await feed(app, "callback_query", {"id": str(UPDATE_ID[0]), "from": user(uid), "chat_instance": "ci",
                                       "data": data, "message": m})


def check(name, ok, detail=""):
    print(("  PASS " if ok else "  FAIL ") + name + ("" if ok else f"  <-- {detail}"))
    if not ok:
        FAILS.append(name)


def texts_to(cid, since=0):
    out = []
    for api, p in SENT[since:]:
        if str(p.get("chat_id")) == str(cid):
            out.append(str(p.get("text") or p.get("caption") or ""))
    return out


def errors_since(n):
    return [t for t in texts_to(LOGS["SYSTEM"], n) if "Error" in t]


async def run():
    db.init()
    app = Application.builder().token("123:REALTEST").request(FakeTelegram()) \
        .get_updates_request(FakeTelegram()).build()
    for module in main.MODULES:
        module.register(app)
    await app.initialize()
    wordchain.TICK = 0.01

    print("\n[private chat]")
    n = len(SENT)
    await say(app, ALICE, ALICE, "/start")
    check("/start sends the banner card", any(a == "sendPhoto" for a, _ in SENT[n:]))
    check("first /start logs one 'New user'", sum("New user" in t for t in texts_to(LOGS["SYSTEM"], n)) == 1)
    n = len(SENT)
    await feed(app, "edited_message", {**_msg(ALICE, ALICE, "edited text"), "edit_date": int(time.time())})
    check("editing a message in private doesn't crash or open the menu",
          not errors_since(n) and not any(a == "sendPhoto" for a, _ in SENT[n:]), errors_since(n))
    n = len(SENT)
    await click(app, ALICE, ALICE, "menu:confess", photo=True)
    await say(app, ALICE, ALICE, "This is my confession, long enough to pass.")
    await click(app, ALICE, ALICE, "cf:mood:love")
    await click(app, ALICE, ALICE, "cf:send")
    review = [p for a, p in SENT[n:] if str(p.get("chat_id")) == str(ADMIN_CHAT)]
    check("confession reaches the mod group with no identity", review and "User2001" not in review[-1]["text"]
          and "u2001" not in review[-1]["text"])
    cid = db._one("SELECT MAX(id) FROM confessions")[0]
    n = len(SENT)
    await click(app, MOD, ADMIN_CHAT, f"adm:ok:{cid}")
    check("approve posts to the channel", any(str(p.get("chat_id")) == str(CHANNEL) for _, p in SENT[n:]))
    check("no errors in the confession flow", not errors_since(0), errors_since(0))

    print("\n[/pending: a confession that never reached the review group]")
    await click(app, BOB, BOB, "menu:confess", photo=True)
    await say(app, BOB, BOB, "A confession whose review message got lost on the way.")
    FAIL_NEXT["sendMessage"] = (502, "Bad Gateway")               # the review message is lost
    await click(app, BOB, BOB, "cf:send")
    lost = db._one("SELECT MAX(id) FROM confessions")[0]
    check("it stays pending", db.get_confession(lost)["status"] == "pending")
    check("the owner is warned in System Logs",
          any(f"ID {lost} couldn't reach" in t for t in texts_to(LOGS["SYSTEM"])))
    n = len(SENT)
    await say(app, ALICE, ADMIN_CHAT, "/pending")
    check("regular users can't use /pending", not texts_to(ADMIN_CHAT, n))
    await say(app, MOD, ADMIN_CHAT, "/pending")
    resent = [p for a, p in SENT[n:] if str(p.get("chat_id")) == str(ADMIN_CHAT) and "Still waiting" in str(p.get("text"))]
    check("/pending re-sends it with Approve/Reject buttons",
          resent and f"adm:ok:{lost}" in json.dumps(resent[-1].get("reply_markup")))
    n = len(SENT)
    await click(app, MOD, ADMIN_CHAT, f"adm:ok:{lost}")
    check("approving the re-sent one posts it", db.get_confession(lost)["status"] == "approved"
          and any(str(p.get("chat_id")) == str(CHANNEL) for _, p in SENT[n:]))
    n = len(SENT)
    await say(app, MOD, ADMIN_CHAT, "/pending")
    check("nothing left waiting", any("No confessions are waiting" in t for t in texts_to(ADMIN_CHAT, n)))
    n = len(SENT)
    await say(app, OWNER, OWNER, f"/whois c{lost}")
    check("/whois c… shows the confession's status", any("posted" in t for t in texts_to(OWNER, n)))

    n = len(SENT)
    UPDATE_ID[0] += 1
    await feed(app, "callback_query", {"id": "old1", "from": user(ALICE), "chat_instance": "ci", "data": "menu:home",
                                       "message": {"chat": chat(ALICE), "message_id": 1, "date": 0}})
    check("tapping a button on a very old message still works", not errors_since(n)
          and any(a == "sendPhoto" for a, _ in SENT[n:]), errors_since(n))

    print("\n[group games]")
    n = len(SENT)
    await say(app, ALICE, GROUP, "/new")
    g = app.chat_data[GROUP].get("game")
    check("/new starts WordSeek", g and g["kind"] == "seek")
    await say(app, BOB, GROUP, g["answer"])
    check("plain-text answer wins", "game" not in app.chat_data[GROUP])
    await click(app, ALICE, GROUP, "g:mw4", photo=True)
    g = app.chat_data[GROUP].get("game")
    check("menu button WordSeek 4 starts a game", g and g["length"] == 4)
    await say(app, OWNER, GROUP, "/stopgame")
    check("/stopgame ends it", "game" not in app.chat_data[GROUP])
    n = len(SENT)
    await say(app, ALICE, GROUP, "/gameinfo")
    await click(app, ALICE, GROUP, "gi:1")
    check("/gameinfo pages", any("Word Chain" in t for t in texts_to(GROUP, n)))
    sent_btn = [p for a, p in SENT[n:] if a == "sendMessage" and "reply_markup" in p]
    check("Next button is green (style=success)", sent_btn and "success" in json.dumps(sent_btn[0]["reply_markup"]))
    print("\n[word chain]")
    import wordlists
    words = sorted(wordlists.dictionary())

    def a_word(game):
        for w in words:
            if (w[0] == game.letter and len(w) >= max(game.min_len, 3) and w not in game.used and w.isalpha()
                    and not any(c in game.banned for c in w) and (not game.required or game.required in w)):
                return w

    async def wait_turn(game, n=500):
        for _ in range(n):
            if game.state == "over" or (game.state == "running" and game.accepting):
                return
            await asyncio.sleep(0.005)

    wordchain.TICK = 0.05                          # 40-second turns → 2 seconds
    await say(app, ALICE, GROUP, "/startclassic")
    await say(app, BOB, GROUP, "/join")
    await say(app, OWNER, GROUP, "/forcestart")
    game = app.chat_data[GROUP]["game"]["obj"]
    await wait_turn(game)
    check("Word Chain starts", game.state == "running")
    order_ok = True
    for _ in range(4):
        await wait_turn(game)
        uid = game.current()[0]
        n = len(SENT)
        w = a_word(game)
        await say(app, uid, GROUP, w)
        await wait_turn(game)
        out = texts_to(GROUP, n)
        acc = next((i for i, t in enumerate(out) if "is accepted" in t), None)
        turn = next((i for i, t in enumerate(out) if "Your word must start" in t or "Turn:" in t), None)
        if acc is None or (turn is not None and turn < acc):
            order_ok = False
    check("each word is accepted before the next turn is announced", order_ok)
    check("all four words were used", len(game.used) >= 5, len(game.used))
    n = len(SENT)
    for _ in range(400):                         # nobody answers: one timeout ends a 2-player game
        if "game" not in app.chat_data[GROUP]:
            break
        await asyncio.sleep(0.01)
    check("a timeout eliminates and the game ends with a winner",
          "game" not in app.chat_data[GROUP] and any("won the game" in t for t in texts_to(GROUP, n)))

    print("\n[elimination: nobody plays]")
    wordchain.TICK = 0.002
    await say(app, ALICE, GROUP, "/startelim")
    for p in (BOB, CAROL, OWNER, MOD):
        await say(app, p, GROUP, "/join")
    await say(app, OWNER, GROUP, "/forcestart")
    for _ in range(1500):
        if "game" not in app.chat_data[GROUP]:
            break
        await asyncio.sleep(0.01)
    check("an elimination game where no one plays ends instead of looping forever",
          "game" not in app.chat_data[GROUP])

    print("\n[forum topics]")
    n = len(SENT)
    await say(app, ALICE, GROUP, "/new", message_thread_id=77, is_topic_message=True)
    g = app.chat_data[GROUP]["game"]
    await say(app, BOB, GROUP, "zzzzz" if g["answer"] != "zzzzz" else "aaaaa", message_thread_id=77, is_topic_message=True)
    await say(app, BOB, GROUP, g["answer"], message_thread_id=77, is_topic_message=True)
    sends = [p for a, p in SENT[n:] if a in ("sendMessage", "sendPhoto") and str(p.get("chat_id")) == str(GROUP)]
    check("a game started in a topic stays in that topic", sends and all(thread_of(p) == 77 for p in sends),
          [thread_of(p) for p in sends])
    n = len(SENT)
    await games.drop_star(app.bot, GROUP)
    drop = [p for a, p in SENT[n:] if a in ("sendMessage", "sendPhoto")]
    check("hourly drops go to the main chat, not the last game's topic", drop and not thread_of(drop[-1]))
    games.DROPS.pop(GROUP)["task"].cancel()

    print("\n[drops: hints vanish, answer on the card]")
    games.DROP_HINTS, games.DROP_TIMEOUT = (0.05, 0.1), 0.2
    n = len(SENT)
    await games.drop_star(app.bot, GROUP)
    word = games.DROPS[GROUP]["answer"]
    await asyncio.sleep(0.4)
    calls = SENT[n:]
    caps = [p for a, p in calls if a == "editMessageCaption"]
    check("the star card's caption gets the correct word as its last line",
          caps and caps[-1]["caption"].rstrip().splitlines()[-1].count(word.upper()) == 1, caps)
    check("both hint messages are deleted", sum(a == "deleteMessage" for a, _ in calls) == 2)
    check("no separate 'Time's up' message", not any("Time's up" in str(p.get("text")) for _, p in calls))
    games.DROP_HINTS, games.DROP_TIMEOUT = (120, 300), 600

    print("\n[another real word with the same letters]")
    n = len(SENT)
    await games.drop_star(app.bot, GROUP)
    games.DROPS[GROUP]["answer"] = "flesh"                       # Avalon had FLESH in mind…
    await say(app, CAROL, GROUP, "Shelf")                         # …the player finds SHELF
    out = texts_to(GROUP, n)
    caps = [p["caption"] for a, p in SENT[n:] if a == "editMessageCaption"]
    won = [t for t in out if "solved it!" in t]
    check("the win message shows the player's own word, not Avalon's",
          won and "SHELF" in won[-1] and "FLESH" not in won[-1], won)
    check("the star card shows it too", caps and "Correct word: <b>SHELF</b>" in caps[-1]
          and "FLESH" not in caps[-1].split("Correct word")[-1], caps)

    print("\n[after a hint, other words must match it]")
    await games.drop_star(app.bot, GROUP)
    games.DROPS[GROUP]["answer"] = "flesh"
    games.DROPS[GROUP]["hint_level"] = 1                          # hint showed F _ _ _ _
    n = len(SENT)
    await say(app, CAROL, GROUP, "Shelf")
    check("a word that contradicts the hint is quietly ignored and the star stays up",
          not texts_to(GROUP, n) and GROUP in games.DROPS, texts_to(GROUP, n))
    await say(app, CAROL, GROUP, "flesh")
    check("the word that matches the hint still wins", GROUP not in games.DROPS)
    check("words that match a first-letter hint count", games.fits_hint("parrot", "parrot", 1)
          and not games.fits_hint("raptor", "parrot", 1) and games.fits_hint("pratro", "parrot", 0))
    check("two-letter hint checks the last letter too", not games.fits_hint("stale", "steal", 2)
          and games.fits_hint("stale", "steal", 1))

    print("\n[drops and Telegram errors]")
    FAIL_NEXT["sendPhoto"] = (502, "Bad Gateway")
    FAIL_NEXT["sendMessage"] = (502, "Bad Gateway")
    check("a network hiccup doesn't mark the group as left", await games.drop_star(app.bot, GROUP) is True)
    if GROUP in games.DROPS:
        games.DROPS.pop(GROUP)["task"].cancel()
    FAIL_NEXT["sendPhoto"] = (403, "Forbidden: bot was kicked from the supergroup chat")
    check("being removed does", await games.drop_star(app.bot, GROUP) is False)
    check("no errors in group games", not errors_since(0), errors_since(0))

    print("\n[error reporting]")
    from types import SimpleNamespace
    from telegram.error import BadRequest, NetworkError
    from handlers import core
    for err, should_report, name in [
            (BadRequest("Can't parse entities: unclosed tag"), True, "a Bad Request (a real bug) is reported"),
            (BadRequest("Not enough rights to send text messages to the chat"), False,
             "a group muting Avalon is not reported"),
            (NetworkError("Bad Gateway"), False, "a one-off network blip is not reported")]:
        n = len(SENT)
        await core.on_error(None, SimpleNamespace(error=err, bot=app.bot))
        check(name, bool(errors_since(n)) == should_report, errors_since(n))

    print("\n[added to a group]")
    NEWG = -100900

    def member_update(old, new):
        return {"chat": chat(NEWG), "from": user(ALICE), "date": int(time.time()),
                "old_chat_member": {"status": old, "user": BOT},
                "new_chat_member": {"status": new, "user": BOT, **({"until_date": 0} if new == "kicked" else {})}}
    n = len(SENT)
    await feed(app, "my_chat_member", member_update("left", "member"))
    await feed(app, "message", {**_msg(ALICE, NEWG, None), "new_chat_members": [BOT]})
    welcomes = [t for t in texts_to(NEWG, n) if "Hello, everyone" in t]
    check("adding Avalon to a group posts the welcome exactly once", len(welcomes) == 1, texts_to(NEWG, n))
    check("the welcome doesn't mention BotFather", welcomes and "BotFather" not in welcomes[0])
    check("the group is recorded", db.get_group(NEWG) is not None)
    n = len(SENT)
    await feed(app, "edited_message", {**_msg(ALICE, NEWG, None), "new_chat_members": [user(5555)],
                                       "edit_date": int(time.time())})
    check("a 'joined' update that isn't a normal message doesn't crash", not errors_since(n), errors_since(n))
    await feed(app, "my_chat_member", member_update("member", "kicked"))
    check("removing Avalon marks the group as left", db.get_group(NEWG)["left_at"] is not None)

    print("\n[privacy: group chatter]")
    await say(app, 7777, GROUP, "just chatting here")
    check("people who only chat in a group aren't stored as users", db.get_user(7777) is None)

    print("\n[owner tools]")
    n = len(SENT)
    for cmd in ("/botstats", "/whois c1", "/convo C1", "/logqueue", "/checklogs"):
        await say(app, OWNER, OWNER, cmd)
    check("owner commands answer without errors", not errors_since(n), errors_since(n))
    n = len(SENT)
    await say(app, MOD, ADMIN_CHAT, "/botstats")
    check("owner commands stay silent for moderators", not texts_to(ADMIN_CHAT, n))
    # a long conversation: /convo must not cut HTML in half
    pair = db.conversation_id(CAROL, BOB)
    for i in range(40):
        db.add_message(CAROL, BOB, ("long message & <tag> " * 12) + str(i))
    n = len(SENT)
    await say(app, OWNER, OWNER, f"/convo C{pair} 50")
    out = [p for a, p in SENT[n:] if str(p.get("chat_id")) == str(OWNER)]
    ok = out and len(out[-1]["text"]) < 4096 and out[-1]["text"].count("<b>") == out[-1]["text"].count("</b>")
    check("/convo stays under Telegram's limit with whole HTML tags", ok and not errors_since(n), errors_since(n))
    n = len(SENT)
    await say(app, OWNER, OWNER, f"/whois C{pair}")
    check("/whois C… means a conversation (capital C)", "Conversation" in texts_to(OWNER, n)[-1])
    await say(app, OWNER, OWNER, f"/whois c{cid}")
    check("/whois c… means a confession", "Confession" in texts_to(OWNER, n)[-1] or "c" + str(cid) in texts_to(OWNER, n)[-1])

    print("\n[word requests]")
    n = len(SENT)
    many = [w for w in ("qwertyb", "zzyzxab", "blorpic", "snarfle", "glimbot", "thwackle")]
    await say(app, CAROL, GROUP, "/reqaddword " + " ".join(many))
    owner_msgs = [p for a, p in SENT[n:] if str(p.get("chat_id")) == str(OWNER)]
    check("a word request reaches the owner as ONE message", len(owner_msgs) == 1, len(owner_msgs))
    for i in range(4):
        await say(app, CAROL, GROUP, "/reqaddword " + " ".join(f"xq{'abcd'[i]}{c}wordz" for c in "abcdef"))
    check("max 20 requested words per person per day",
          db._one("SELECT COUNT(*) FROM word_requests WHERE user_id = ?", (CAROL,))[0] == 20)

    print("\n[photos with long captions]")
    link = db.get_or_create_link(ALICE)
    await say(app, BOB, BOB, f"/start {link}")
    n = len(SENT)
    await feed(app, "message", _msg(BOB, BOB, None, caption="x" * 900,
                                   photo=[{"file_id": "PH", "file_unique_id": "ph", "width": 1, "height": 1}]))
    check("a caption too long for Telegram is refused politely",
          any("Caption too long" in t for t in texts_to(BOB, n)), texts_to(BOB, n))

    for t in list(games.DROPS.values()):
        t["task"].cancel()
    games.spawn(games.drop_loop(app.bot))
    await main.post_shutdown(app)
    left = [t for t in asyncio.all_tasks() if t is not asyncio.current_task() and not t.done()]
    check("shutdown leaves no game timers running", not [t for t in games.TASKS if not t.done()], left)
    await app.shutdown()
    print(f"\n{'ALL PASSED' if not FAILS else f'{len(FAILS)} FAILED: {FAILS}'}")
    return not FAILS


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(run()) else 1)
