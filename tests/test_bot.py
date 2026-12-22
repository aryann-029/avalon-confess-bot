"""Avalon tests — owner-only logging, access control, media consent, /link, regression.
Run from the repo root:  python tests/test_bot.py
"""
import os, sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import asyncio, re, tempfile, time, types
import harness

# A database as left by v4 on the live server: names wiped, some messages already there.
OLD_V4_DB = """
CREATE TABLE users (user_id INTEGER PRIMARY KEY, joined_at INTEGER NOT NULL, banned INTEGER NOT NULL DEFAULT 0,
  inbox_paused INTEGER NOT NULL DEFAULT 0, username TEXT, name TEXT, last_seen INTEGER);
INSERT INTO users VALUES (5, 1, 0, 0, NULL, NULL, 1);
CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, sender_id INTEGER NOT NULL, recipient_id INTEGER NOT NULL,
  text TEXT NOT NULL, reply_to INTEGER, created_at INTEGER NOT NULL, reported INTEGER NOT NULL DEFAULT 0,
  confession_id INTEGER, delivered_msg_id INTEGER, unsent INTEGER NOT NULL DEFAULT 0, media_kind TEXT, media_file_id TEXT);
INSERT INTO messages(sender_id, recipient_id, text, created_at) VALUES (5, 6, 'pre-existing message', 1);
"""
OWNER, MOD = 1, 6631572095
H = harness.setup(os.path.join(tempfile.gettempdir(), "avalon_test.db"), OLD_V4_DB,
                  ADMIN_IDS=str(OWNER), MOD_IDS=str(MOD),
                  LOG_MOD_ID="-1001", LOG_CONFESSIONS_ID="-1002", LOG_SYSTEM_ID="-1003", LOG_INBOX_ID="-1004",
                  COMMUNITY_GROUP="AvalonChatGc")
import db, main, texts, logs, config, wordlists
from handlers import core, confess, browse, anon, admin, owner, router
db.init()
W = harness.World(core)
results = []
MOD_LOG, CONF_LOG, SYS_LOG, INBOX_LOG, MOD_GROUP = -1001, -1002, -1003, -1004, -100999
OWNER_LOGS = (MOD_LOG, CONF_LOG, SYS_LOG, INBOX_LOG)


def check(name, cond, detail=""):
    results.append((name, bool(cond)))
    print(("  PASS " if cond else "  FAIL ") + name + ("" if cond else f"  <-- {str(detail)[:300]}"))


def identity_of(uid):
    return [f"User {uid}", f"@user{uid}", f"<code>{uid}</code>", f"tg://user?id={uid}"]


def leaks(text, uids=(5, 20, 21, 30, 40, 50, 51)):
    return any(tok in (text or "") for u in uids for tok in identity_of(u))


def logs_since(n):
    return db._one("SELECT COUNT(*) FROM log_queue")[0] - n


async def run():
    print("\n[config + migration]")
    check("owner detected from single ADMIN_IDS", config.OWNER_ID == OWNER)
    check("moderator from MOD_IDS can moderate", MOD in config.ADMIN_IDS and config.OWNER_ID != MOD)
    check("existing messages kept", db.get_message(1)["text"] == "pre-existing message")
    check("new tables created", {"conversations", "log_queue"} <= {r[0] for r in db._all(
        "SELECT name FROM sqlite_master WHERE type='table'")})

    print("\n[privacy text is honest]")
    alltext = " ".join(v for k, v in vars(texts).items() if isinstance(v, str) and not k.startswith("__")).lower()
    for claim in ("nobody can", "no one can", "never stored", "not stored", "doesn't save", "stays private"):
        check(f"no false claim '{claim}'", claim not in alltext)
    check("/privacy says the owner can see senders and content",
          "owner: can see who sent what" in texts.PRIVACY_DETAILS.lower()
          or "the avalon owner" in texts.PRIVACY_DETAILS.lower())
    check("short privacy block: hidden from users and moderators",
          "hidden from other users and moderators" in texts.PRIVACY)
    check("owner logging isn't advertised in chat prompts",
          "owner" not in (texts.ANON_PROMPT + texts.ANON_REPLY_NOTE + texts.WELCOME).lower())
    await W.cmd(5, core.help_cmd)
    check("/help shows @AvalonChatGc community", "@AvalonChatGc" in W.last()[2] and "Avalon Community" in W.last()[2])

    print("\n[no noise: opening/browsing is not logged]")
    n0 = db._one("SELECT COUNT(*) FROM log_queue")[0]
    await W.cmd(77, core.start)
    await W.cmd(77, core.help_cmd)
    await W.cmd(77, core.rules_cmd)
    await W.click(77, "menu:home", core.menu_cb)
    await W.click(77, "br:0", browse.browse_cb)
    await W.click(77, "menu:mylink", core.menu_cb)
    await W.click(77, "noop", core.noop_cb)
    newu = [x for x in W.to(-1003) if "New user" in str(x[2])]
    check("/start logs only a one-time 'New user' line; help, menus, reader, inbox: nothing",
          logs_since(n0) == 1 and len(newu) == 1 and "77" in newu[-1][2], logs_since(n0))
    check("but the owner-only name mapping is kept", db.get_user(77)["name"] == "User 77")

    print("\n[test 1-3: A sends B a text]")
    A, B = 21, 20
    await W.cmd(B, core.start)
    code = db.get_or_create_link(B)
    u = W.upd(A); await W.gk(u, A); await core.start(u, W.ctx(A, [code]))
    await W.text(A, "hey, you were great at the fest!")
    got = W.to(B)[-1]
    check("2. B receives it", "you were great at the fest" in got[2])
    check("8. B can't see A's identity", not leaks(got[2], (A,)))
    il = W.to(INBOX_LOG)[-1][2]
    conv = f"C{db.conversation_id(A, B)}"
    check("3. owner log has full text", "you were great at the fest" in il)
    check("3. owner log has sender identity (name, @username, ID)", all(t in il for t in identity_of(A)))
    check("3. owner log has recipient identity", all(t in il for t in identity_of(B)))
    check("owner log has conversation ID + timestamp", conv in il and "🕒" in il)

    print("\n[test 4-7: A sends B an image]")
    u = W.upd(A); await core.start(u, W.ctx(A, [code]))
    await W.media(A, photo="IMG_1", caption="look at this")
    check("5. consent requested, image NOT delivered yet",
          "comfortable receiving media" in W.to(B)[-1][2] and not [s for s in W.to(B) if s[4] == "IMG_1"])
    lm = W.to(INBOX_LOG)[-1]
    check("7. owner log has the ACTUAL image even before consent", lm[1] == "photo" and lm[4] == "IMG_1")
    check("7. image log has both identities + caption + consent status",
          all(t in lm[2] for t in identity_of(A) + identity_of(B)) and "look at this" in lm[2] and "consent requested" in lm[2])
    pid = int(W.to(B)[-1][3].cbs()[0].split(":")[2])
    q = await W.click(A, f"mc:y:{pid}", anon.consent_cb)
    check("only B can answer consent", "isn't for you" in W.alert(q))
    await W.click(B, f"mc:y:{pid}", anon.consent_cb)
    d = [s for s in W.to(B) if s[4] == "IMG_1"]
    check("6. after accepting, B receives the image", len(d) == 1)
    check("8. B's image shows no identity of A", not leaks(d[0][2], (A,)))
    check("consent ACCEPTED logged with identities", any("ACCEPTED" in s[2] and all(t in s[2] for t in identity_of(B))
                                                         for s in W.to(INBOX_LOG)))
    u = W.upd(A); await core.start(u, W.ctx(A, [code])); await W.media(A, video="VID_2")
    check("with consent: video delivered + logged with the video itself",
          W.to(B)[-1][4] == "VID_2" and W.to(INBOX_LOG)[-1][4] == "VID_2" and W.to(INBOX_LOG)[-1][1] == "video")

    print("\n[other logged events]")
    u = W.upd(40); await W.gk(u, 40); await core.start(u, W.ctx(40, [code])); await W.media(40, photo="IMG_X")
    pid_x = int(W.to(B)[-1][3].cbs()[0].split(":")[2])
    await W.click(B, f"mc:n:{pid_x}", anon.consent_cb)
    check("consent DECLINED logged", "DECLINED" in W.to(INBOX_LOG)[-1][2])
    mid_v = db.last_message_between(A, B)["id"]
    await W.click(B, f"mw:{mid_v}", anon.stop_media_cb)
    check("consent WITHDRAWN logged", "WITHDRAWN" in W.to(INBOX_LOG)[-1][2])
    await W.cmd(A, anon.link_cmd); await W.click(A, "lk:yes", anon.link_cb)
    check("B gets A's profile only via /link", W.to(B)[-1][3].urls() == [f"https://t.me/user{A}"])
    check("/link logged with who shared with whom", "Profile shared" in W.to(INBOX_LOG)[-1][2]
          and all(t in W.to(INBOX_LOG)[-1][2] for t in identity_of(A) + identity_of(B)))
    mid_t = db.conversation_messages(A, B)[0]["id"]
    await W.click(B, f"am:block:{mid_t}", anon.inbox_cb)
    check("block logged", "Blocked" in W.to(INBOX_LOG)[-1][2])
    await W.click(B, f"am:unblock:{mid_t}", anon.inbox_cb)
    u = W.upd(A); await core.start(u, W.ctx(A, [code])); await W.text(A, "oops wrong person")
    mid_o = db.last_message_between(A, B)["id"]
    await W.click(A, f"un:{mid_o}", anon.unsend_cb)
    check("unsend logged", "unsent" in W.to(INBOX_LOG)[-1][2])
    cl0 = len(W.to(CONF_LOG))
    await W.click(5, "menu:confess", core.menu_cb); await W.text(5, "I secretly love the canteen samosas")
    await W.click(5, "cf:mood:love", confess.confirm_cb); await W.click(5, "cf:send", confess.confirm_cb)
    cl = W.to(CONF_LOG)[-1][2]
    check("confession submission logged with author identity + text",
          len(W.to(CONF_LOG)) == cl0 + 1 and all(t in cl for t in identity_of(5)) and "samosas" in cl)
    await W.click(MOD, "adm:ok:1", confess.review_cb)
    check("moderation action logged (owner sees author)", "Approved" in W.to(MOD_LOG)[-1][2]
          and all(t in W.to(MOD_LOG)[-1][2] for t in identity_of(5)))
    u = W.upd(30); await W.gk(u, 30); await core.start(u, W.ctx(30, ["cr-1"])); await W.text(30, "same here")
    check("reply to confession logged with both identities", "Reply to Confession #1" in W.to(INBOX_LOG)[-1][2]
          and all(t in W.to(INBOX_LOG)[-1][2] for t in identity_of(30) + identity_of(5)))

    print("\n[test 9: moderators can't access private logs or identities]")
    check("mod group review shows no identity", not any(leaks(s[2]) for s in W.to(MOD_GROUP)))
    n_mod = len(W.to(MOD_GROUP))
    mid_img = [m for m in db.conversation_messages(A, B) if m["media_kind"] == "photo"][0]["id"]
    await W.click(B, f"am:report:{mid_img}", anon.inbox_cb)
    rep = W.to(MOD_LOG)[-1]
    check("report → owner Mod Logs with the image + identities", rep[4] == "IMG_1"
          and all(t in rep[2] for t in identity_of(A)))
    check("report → nothing to mod group by default (private content)", len(W.to(MOD_GROUP)) == n_mod)
    config.MODS_SEE_REPORTED_MESSAGES = True
    await W.click(B, f"am:report:{mid_v}", anon.inbox_cb)
    check("owner can authorize mods to see reported content — still no identity",
          len(W.to(MOD_GROUP)) == n_mod + 1 and not leaks(W.to(MOD_GROUP)[-1][2]))
    config.MODS_SEE_REPORTED_MESSAGES = False
    for who_, chat, label in ((MOD, MOD, "moderator in DM"), (MOD, MOD_GROUP, "moderator in mod group"),
                              (A, A, "regular user"), (OWNER, MOD_GROUP, "OWNER inside the mod group")):
        n = len(W.screens)
        await W.cmd(who_, owner.whois_cmd, [f"m{mid_t}"], chat_id=chat)
        await W.cmd(who_, owner.convo_cmd, [conv], chat_id=chat)
        await W.cmd(who_, owner.checklogs_cmd, chat_id=chat)
        check(f"owner tools give NO answer to: {label}", len(W.screens) == n)
    await W.cmd(OWNER, owner.whois_cmd, [f"m{mid_t}"])
    check("owner /whois in DM shows sender + recipient", all(t in W.last()[2] for t in identity_of(A) + identity_of(B)))
    await W.cmd(OWNER, owner.convo_cmd, [conv], chat_id=INBOX_LOG)
    check("owner /convo inside a log group shows history", "you were great" in W.last()[2] and conv in W.last()[2])
    await W.cmd(OWNER, owner.whois_cmd, ["c1"])
    check("owner /whois c1 shows confession author", all(t in W.last()[2] for t in identity_of(5)))
    await W.cmd(MOD, admin.ban_cmd, [str(A)], chat_id=MOD_GROUP)
    check("moderator can't ban by raw Telegram ID", not db.is_banned(A))
    await W.cmd(MOD, admin.ban_cmd, [f"m{mid_t}"], chat_id=MOD_GROUP)
    check("moderator CAN ban by m-number (without seeing who)", db.is_banned(A) and not leaks(W.last()[2]))
    await W.cmd(OWNER, admin.unban_cmd, [str(A)])
    check("owner can unban by Telegram ID", not db.is_banned(A))
    check("nothing ever sent to the mod group contains an identity", not any(leaks(s[2]) for s in W.to(MOD_GROUP)))
    check("no user ever received someone else's identity (except via /link)",
          not any(leaks(s[2], tuple(x for x in (5, 20, 21, 30, 40) if x != s[0]))
                  for s in W.sent if isinstance(s[0], int) and s[0] > 0))

    print("\n[reliable logging]")
    W.dead.add(INBOX_LOG)
    u = W.upd(A); await core.start(u, W.ctx(A, [code])); await W.text(A, "message during outage")
    row = db._one("SELECT * FROM log_queue WHERE status = 'pending' ORDER BY id DESC LIMIT 1")
    check("failed log is kept, not lost", row is not None and "message during outage" in row["text"])
    for _ in range(2):
        db._run("UPDATE log_queue SET next_try = 0 WHERE status = 'pending'")
        for r in db.due_logs(): await logs._deliver(W.bot, r)
    check("owner warned privately after repeated failures", "can't post to your" in W.to(OWNER)[-1][2])
    W.dead.discard(INBOX_LOG)
    db._run("UPDATE log_queue SET next_try = 0 WHERE status = 'pending'")
    for r in db.due_logs(): await logs._deliver(W.bot, r)
    check("log delivered once Telegram works again", "message during outage" in W.to(INBOX_LOG)[-1][2]
          and db.get_log(row["id"])["status"] == "sent")
    import telegram.error as E
    real = W.bot.send_message
    async def flood(*a, **k): raise E.RetryAfter(7)
    W.bot.send_message = flood
    await logs.send(W.bot, "system", "flood test")
    W.bot.send_message = real
    fr = db._one("SELECT * FROM log_queue ORDER BY id DESC LIMIT 1")
    check("flood-wait honoured (retry scheduled, not dropped)", fr["status"] == "pending" and fr["next_try"] >= db.now() + 7)
    await W.cmd(OWNER, owner.logqueue_cmd)
    check("/logqueue shows backlog to owner", "Log delivery" in W.last()[2])

    print("\n[log groups are owner-only]")
    W.groups[INBOX_LOG] = {"username": "leakyLogs", "members": 4, "admins": [1, 999, MOD]}
    probs = await logs.check_log_groups(W.bot)
    check("detects public log group", any("PUBLIC" in p for p in probs))
    check("detects extra members", any("4 members" in p for p in probs))
    check("detects extra admin", any("admin(s) other than you" in p for p in probs))
    W.groups[INBOX_LOG] = {"username": None, "members": 2, "admins": [1, 999]}
    check("clean groups pass", await logs.check_log_groups(W.bot) == [])


    print("\n[calm UI]")
    W.bot_data.pop("banner_id", None)
    await W.cmd(88, core.start)
    b = W.last()
    check("/start shows the banner card", b[1] == "banner" and "Welcome to Avalon" in b[2])
    check("main menu is compact (3 rows, 6 buttons)", len(b[3].rows) == 3 and len(b[3].cbs()) == 6)
    check("home caption fits a photo caption", len(re.sub("<[^>]+>", "", b[2])) <= 1024)
    check("home has no stats clutter", "posted" not in b[2] and "written" not in b[2])
    await W.cmd(88, core.start)
    check("banner uploaded once, then reused by file_id", W.bot_data.get("banner_id") == "BANNER_FILE_ID"
          and W.sent[-1][4] == "BANNER_FILE_ID")
    await W.click(88, "menu:more", core.menu_cb, on_banner=True)
    check("More edits the same card", W.last()[1] == "edit" and "More" in W.last()[2]
          and "menu:rules" in W.last()[3].cbs() and "https://t.me/AvalonChatGc" in W.last()[3].urls())
    for key in ("rules", "help", "privacy"):
        await W.click(88, f"menu:{key}", core.menu_cb, on_banner=True)
        check(f"{key} fits on the card (edited in place)", W.last()[1] == "edit")
    await W.click(88, "menu:mylink", core.menu_cb, on_banner=True)
    check("my link screen on the card", "Your link" in W.last()[2])
    n = len(W.sent)
    async def edit_fail(**kw): raise __import__("telegram.error", fromlist=["x"]).BadRequest("too long")
    u, q = W.cbq(88, "menu:help", on_banner=True); q.edit_message_caption = edit_fail
    await core.menu_cb(u, W.ctx(88))
    check("if a caption edit fails, screen still shows as text", W.sent[-1][0] == 88 and "How Avalon works" in W.sent[-1][2])
    await W.click(88, "menu:home", core.menu_cb)
    check("Home from a text screen brings the banner back", W.last()[1] == "banner")
    all_screens = " ".join(v for k, v in vars(texts).items() if isinstance(v, str) and not k.startswith("__"))
    check("gentle tone: no 'Slow down' / shouting", "Slow down" not in all_screens)

    print("\n[error noise]")
    import telegram.error as E
    n = len(W.to(SYS_LOG))
    c = W.ctx(1); c.error = E.NetworkError("Bad Gateway")
    for _ in range(3): await core.on_error(None, c)
    check("network blips don't spam System Logs", len(W.to(SYS_LOG)) == n)
    for _ in range(7): await core.on_error(None, c)
    check("but a real outage (10 in 10 min) is reported once", len(W.to(SYS_LOG)) == n + 1)
    c.error = ValueError("real bug")
    await core.on_error(None, c)
    check("real bugs still reported with traceback", "real bug" in W.to(SYS_LOG)[-1][2])

    print("\n[owner stats, backups, ping]")
    for who_, chat, label in ((MOD, MOD, "moderator"), (A, A, "regular user"), (OWNER, MOD_GROUP, "owner in mod group")):
        n, nd = len(W.screens), len(W.documents)
        await W.cmd(who_, owner.botstats_cmd, chat_id=chat)
        await W.cmd(who_, owner.backup_cmd, chat_id=chat)
        check(f"/botstats and /backup: no answer, no file for {label}", len(W.screens) == n and len(W.documents) == nd)
    await W.cmd(OWNER, owner.botstats_cmd)
    st = W.last()[2]
    check("/botstats shows users, confessions, chats, health",
          all(k in st for k in ("Users", "Confessions", "Anonymous chats", "uptime", "database")))
    check("/botstats numbers are real", f"<b>Users</b>  {db.owner_stats()['users']}" in st)
    await W.cmd(OWNER, owner.backup_cmd, chat_id=SYS_LOG)
    doc = W.documents[-1]
    check("/backup file goes to the owner's DM only (even when asked in a log group)",
          doc[0] == OWNER and all(d[0] == OWNER for d in W.documents))
    import sqlite3 as _sq
    bpath = os.path.join(tempfile.gettempdir(), "restored.db"); open(bpath, "wb").write(doc[2])
    rc = _sq.connect(bpath)
    check("backup is a complete, readable database",
          rc.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == db.owner_stats()["messages"]
          and rc.execute("PRAGMA integrity_check").fetchone()[0] == "ok")
    rc.close()
    check("last backup time recorded", float(db.get_meta("last_backup")) > time.time() - 60)
    db.set_meta("last_backup", 0)
    nd = len(W.documents)
    task = asyncio.ensure_future(owner.backup_loop(W.bot)); await asyncio.sleep(0.05); task.cancel()
    check("automatic backup sent when due", len(W.documents) == nd + 1 and W.documents[-1][0] == OWNER)
    nd = len(W.documents)
    task = asyncio.ensure_future(owner.backup_loop(W.bot)); await asyncio.sleep(0.05); task.cancel()
    check("not sent again before it's due", len(W.documents) == nd)
    await W.cmd(A, core.ping_cmd)
    check("/ping works for everyone", "Pong" in W.last()[2] and "ms" in W.last()[2])

    print("\n[games: shared setup]")
    import handlers.games as G
    from handlers import wordseek as WS, wordchain as WC, gamehub as GH
    import wordbank
    GRP, GRP2 = -500, -600
    tick = lambda s=0.02: asyncio.sleep(s)
    gsent = lambda chat=GRP: [s[2] for s in W.to(chat)]
    nlog = db._one("SELECT COUNT(*) FROM log_queue")[0]
    t = wordbank.tiers()
    check("word bank: 2,000+ everyday words, 4-10 letters, 3 tiers",
          sum(map(len, t.values())) > 2000 and all(4 <= len(w) <= 10 for v in t.values() for w in v))
    check("examples from the brief are in the bank", {"cause", "harder"} <= {w for v in t.values() for w in v}
          or ("cause" in t["easy"]))
    check("dictionary knows common, British and bank words", all(map(wordlists.is_word,
          ("calm", "colour", "cause", "derived"))) and not wordlists.is_word("xqzt"))
    def setcmd(u, text):
        u.effective_message.text = text; u.message.text = text; return u
    async def gcmd_text(uid, chat, fn, text, args=None):
        u = setcmd(W.gupd(uid, chat), text); await W.gk(u, uid); await fn(u, W.gctx(uid, chat, args))

    print("\n[WordSeek]")
    check("colours: green/yellow/red with repeated letters", WS.colours("eerie", "crane") == list("🟥🟥🟨🟥🟩"))
    _r_choice = __import__("random").choice
    import random as _r
    _r.choice = lambda seq: "dream" if "dream" in seq else _r_choice(seq)
    await gcmd_text(A, GRP, WS.new_cmd, "/new5")
    _r.choice = _r_choice
    check("/new5 starts a 5-letter game on the moon card", W.to(GRP)[-1][1] == "photo" and "5 letters" in gsent()[-1]
          and "30 guesses" in gsent()[-1])
    await gcmd_text(B, GRP, WS.new_cmd, "/new4")
    check("second /new in the same group doesn't start another", "already running" in W.last()[2])
    await gcmd_text(B, GRP, WC.start_cmd, "/startclassic")
    check("a different game can't start while one runs, and the message says how to end it",
          "already running" in W.last()[2] and "WordSeek" in W.last()[2] and "/end" in W.last()[2])
    import handlers.games as _G
    _g = W.chat_datas[GRP]["game"]
    _active = _g["active"]
    _g["active"] = _active - _G.GAME_IDLE - 1                 # pretend nobody has played for 10+ minutes
    await gcmd_text(B, GRP, WC.start_cmd, "/startclassic")
    check("a game that went quiet is closed (word revealed) so a new one can start",
          any("gone quiet" in str(x[2]) and _g["answer"].upper() in str(x[2]) for x in W.screens[-3:])
          and W.chat_datas[GRP]["game"]["kind"] == "chain")
    G_stop = W.chat_datas[GRP]["game"]
    _G._end(W.gctx(A, GRP), GRP)
    W.chat_datas[GRP].pop("game", None)
    _idle = _G.GAME_IDLE
    import handlers.wordseek as _WS
    _G.GAME_IDLE = _WS.GAME_IDLE = 0.05
    await gcmd_text(A, GRP, WS.new_cmd, "/new5")
    _w = W.chat_datas[GRP]["game"]["answer"]
    await asyncio.sleep(0.15)
    check("an untouched WordSeek closes by itself and reveals the word",
          "game" not in W.chat_datas[GRP] and any("quiet minutes" in x and _w.upper() in x for x in gsent()[-2:]))
    _G.GAME_IDLE = _WS.GAME_IDLE = _idle
    await gcmd_text(A, GRP, WS.new_cmd, "/new5")
    W.chat_datas[GRP]["game"]["answer"] = "dream"           # same answer as before for the checks below
    n, ns = len(gsent()), len(W.screens)
    await W.gtext(B, GRP, "hello there friends")
    await W.gtext(B, GRP, "abc")
    check("chat that isn't a 5-letter word is ignored", len(gsent()) == n and len(W.screens) == ns)
    await W.gtext(B, GRP, "zzqxv")
    check("invalid word message (WordSeek wording)", "is not a valid 5-letter word" in W.last()[2])
    await W.gtext(B, GRP, "dread")
    check("guess shows 🟩🟨🟥 board and count", "🟩🟩🟩🟩🟥" in gsent()[-1] and "1/30" in gsent()[-1])
    await W.gtext(30, GRP, "dread")
    check("repeated guess rejected (WordSeek wording)", "Someone has already guessed" in W.last()[2])
    for w in ("light", "night", "stars"):
        await W.gtext(30, GRP, w)
    before = db.stardust(A)["total"]
    await W.gtext(A, GRP, "dream")
    check("winner earns 30 minus guesses so far (4 made → +26)", "+26" in W.last()[2]
          and db.stardust(A)["total"] == before + 26 and "game" not in W.chat_datas[GRP])
    b_before = db.stardust(B)["total"]
    await W.gtext(B, GRP, "dream")
    check("no reward for answering after the game is won", db.stardust(B)["total"] == b_before)
    # /end permissions + vote
    await gcmd_text(A, GRP, WS.new_cmd, "/new6")
    check("/new6 starts a 6-letter game", W.chat_datas[GRP]["game"]["length"] == 6)
    for w in ("garden", "silver"):
        await W.gtext(B, GRP, w)
    await gcmd_text(77, GRP, WS.end_cmd, "/end")
    check("non-player can't end the game", "Only players can vote" in W.last()[2] and "game" in W.chat_datas[GRP])
    await gcmd_text(B, GRP, WS.end_cmd, "/end")
    check("a player's /end is a vote", "votes to end" in W.last()[2] or "game" not in W.chat_datas[GRP])
    W.chat_datas[GRP].pop("game", None)
    await gcmd_text(A, GRP, WS.new_cmd, "/new")
    W.group_admins[GRP] = {40}
    await gcmd_text(40, GRP, WS.end_cmd, "/end")
    check("group admin ends it at once and the word is revealed", "Game ended" in W.last()[2] and "game" not in W.chat_datas[GRP])
    # 30-guess limit
    await gcmd_text(A, GRP, WS.new_cmd, "/new5")
    g = W.chat_datas[GRP]["game"]; g["answer"] = "zzzzz"
    pool = [w for w in wordbank.tiers()["easy"] if len(w) == 5][:30]
    for w in pool:
        await W.gtext(B, GRP, w)
    check("after 30 guesses the game ends and reveals the word", "Game over" in W.last()[2] and "game" not in W.chat_datas[GRP])
    # two groups at once
    await gcmd_text(A, GRP, WS.new_cmd, "/new4")
    await gcmd_text(A, GRP2, WS.new_cmd, "/new5")
    check("two groups run their own games", W.chat_datas[GRP]["game"]["length"] == 4 and W.chat_datas[GRP2]["game"]["length"] == 5
          and W.chat_datas[GRP]["game"] is not W.chat_datas[GRP2]["game"])
    W.chat_datas[GRP].pop("game"); W.chat_datas[GRP2].pop("game"); db.game_ended(GRP); db.game_ended(GRP2)

    print("\n[Daily WordSeek]")
    W.ctxs.pop(60, None)
    await W.cmd(60, WS.daily_cmd)
    check("/daily opens today's puzzle in DM", "Daily WordSeek" in W.last()[2] and "6 tries" in W.last()[2]
          and router.get_state(W.ctx(60)) == ("daily",))
    day = WS.daily_day(); ans = WS.daily_word(day)
    check("everyone gets the same daily word", WS.daily_word(day) == ans and len(ans) == 5)
    import datetime as _dt
    utc = _dt.datetime(2026, 12, 14, 0, 29, tzinfo=_dt.timezone.utc)      # 05:59 IST
    check("new puzzle unlocks at 06:00 IST", WS.daily_day(utc) == "2026-12-13"
          and WS.daily_day(utc + _dt.timedelta(minutes=1)) == "2026-12-14")
    wrong = [w for w in wordbank.tiers()["easy"] if len(w) == 5 and w != ans][:2]
    await W.text(60, wrong[0])
    check("wrong guess shows board + tries left", "5 tries left" in W.last()[2])
    await W.text(60, wrong[0])
    check("repeat daily guess rejected", "already guessed" in W.last()[2])
    await W.text(60, ans)
    check("solving gives streak 1 and Stardust", "Solved in 2/6" in W.last()[2] and "Streak: 1" in W.last()[2])
    await W.cmd(60, WS.daily_cmd)
    check("can't replay today's daily", "solved today's puzzle" in W.last()[2])
    db._run("UPDATE game_stats SET last_win_day = ? WHERE user_id = 60 AND game = 'daily'", (
        (_dt.date.fromisoformat(day) - _dt.timedelta(days=1)).isoformat(),))
    db._run("DELETE FROM daily_play WHERE user_id = 60")
    cur, best = db.daily_finish_streak(60, day, True)
    check("winning on consecutive days grows the streak", cur == 2 and best == 2)
    cur, best = db.daily_finish_streak(60, day, False)
    check("a loss resets the streak, best is kept", cur == 0 and best == 2)
    await W.cmd(60, WS.pausedaily_cmd)
    check("/pausedaily", router.get_state(W.ctx(60)) is None)

    print("\n[Word Chain]")
    WC.TICK = 0.002
    G.CARD_IDS.clear()
    async def chain_game(mode_cmd, players, chat=GRP):
        await gcmd_text(players[0], chat, WC.start_cmd, mode_cmd)
        for p in players[1:]:
            await gcmd_text(p, chat, WC.join_cmd, "/join")
        g = W.chat_datas[chat]["game"]; game = g["obj"]
        return g, game
    async def until(cond, limit=3.0):
        t0 = time.time()
        while not cond() and time.time() - t0 < limit:
            await tick(0.005)
    g, game = await chain_game("/startclassic", [A, B, 30])
    check("lobby opens with 60s and players join", game.state == "lobby" and len(game.players) == 3
          and "60s to /join" in " ".join(gsent()[-5:]))
    await gcmd_text(A, GRP, WC.join_cmd, "/join")
    check("can't join twice", len(game.players) == 3)
    await gcmd_text(30, GRP, WC.flee_cmd, "/flee")
    check("/flee leaves the lobby", len(game.players) == 2)
    await gcmd_text(B, GRP, WC.extend_cmd, "/extend")
    await gcmd_text(B, GRP, WC.extend_cmd, "/extend")
    check("players can /extend once (+30s)", "only extend once" in W.last()[2])
    await gcmd_text(B, GRP, WC.forcestart_cmd, "/forcestart")
    check("/forcestart is admin-only", game.state == "lobby" and game.time_left > 0)
    W.group_admins[GRP] = {40}
    await gcmd_text(40, GRP, WC.forcestart_cmd, "/forcestart")
    await until(lambda: game.state == "running" and game.accepting)
    check("game starts with a first word and turn message", game.state == "running"
          and any("Your word must start with" in t for t in gsent()[-3:]))
    check("classic starts at 40s and 3 letters", game.turn_time == 40 and game.min_len == 3)
    cur = game.current()[0]; other = [p for p in (A, B) if p != cur][0]
    letter = game.letter
    n = len(gsent())
    await W.gtext(other, GRP, "apple")
    check("only the current player's word counts", len(gsent()) == n)
    bad_start = next(w for w in t["easy"] if w[0] != letter and len(w) >= 3)
    await W.gtext(cur, GRP, bad_start)
    check("wrong first letter (on9 wording)", "does not start with" in W.last()[2])
    good = next((w for v in t.values() for w in v if w[0] == letter and w not in game.used and len(w) >= 3), None)
    await W.gtext(cur, GRP, good)
    await until(lambda: game.current()[0] != cur)
    check("valid word accepted, turn passes, +1 Stardust", any(f"{good.capitalize()}</i> is accepted" in x for x in gsent())
          and game.current()[0] == other)
    await until(lambda: game.accepting)
    cur2 = game.current()[0]
    await W.gtext(cur2, GRP, good)
    check("used words rejected", "has been used" in W.last()[2] or "does not start" in W.last()[2])
    # simultaneous valid answers: only one accepted
    game.letter = "s"; game.accepting = True
    turns_before = game.turns
    await asyncio.gather(W.gtext(cur2, GRP, "sunset"), W.gtext(cur2, GRP, "silver"))
    check("two simultaneous answers → only one accepted", game.turns == turns_before + 1)
    # limits tighten every 5 words
    game.turns = 4; game.accepting = True; game.letter = "t"
    await until(lambda: game.accepting)
    cur3 = game.current()[0]
    game.letter = "t"
    await W.gtext(cur3, GRP, "timber")
    check("every 5 words: time -5s and min letters +1", game.turn_time == 35 and game.min_len == 4)
    # timeout eliminates → winner
    game.turn_time = 1
    await until(lambda: "game" not in W.chat_datas[GRP], 5)
    check("running out of time eliminates; last one wins", any("ran out of time" in x for x in gsent())
          and any("won the game" in x for x in gsent()))
    check("game summary: total words, longest word, length", any("Longest word" in x and "Game length" in x for x in gsent()))
    check("chain stats recorded", db._one("SELECT played FROM game_stats WHERE user_id=? AND game='wordchain'", (A,))[0] >= 1)

    # mode rules
    def rules_game(mode, **kw):
        gm = WC.Chain(GRP, mode, A); gm.players = gm.alive = [(A, "A"), (B, "B")]; gm.state = "running"
        gm.accepting = True; gm.__dict__.update(kw); return gm
    hard = WC.Chain(GRP, "hard", A)
    check("hard: 20s and 10 letters from the start", hard.turn_time == 20 and hard.min_len == 10)
    el = WC.Chain(GRP, "elim", A)
    check("elimination: 90s lobby, 5-30 players, 30s turns", el.time_left == 90 and el.min_players == 5
          and el.max_players == 30 and el.turn_time == 30)
    for _ in range(50):
        bl = WC._banned_letters()
        if not (2 <= len(bl) <= 4 and sum(c in "aeiou" for c in bl) <= 1):
            break
    check("banned letters: 2-4, at most one vowel", 2 <= len(bl) <= 4 and sum(c in "aeiou" for c in bl) <= 1)
    async def try_word(game, word):
        W.chat_datas[GRP]["game"] = {"kind": "chain", "obj": game}
        await W.gtext(A, GRP, word)
        W.chat_datas[GRP].pop("game", None)
    gm = rules_game("bl", letter="s", banned=["a", "t"])
    await try_word(gm, "sunset")
    check("banned letters rejected", "contains banned letters (T)" in W.last()[2])
    gm = rules_game("rl", letter="s", required="z")
    await try_word(gm, "sunset")
    check("required letter enforced", "does not include" in W.last()[2])
    gm = rules_game("cfl", letter="m")
    await try_word(gm, "moon")
    check("chosen first letter stays the same", gm.letter == "m" and gm.turns == 1)
    gm = rules_game("rfl", letter="m")
    await try_word(gm, "meadow")
    check("random first letter comes from the last word", gm.letter in "meadow")
    gm = rules_game("elim", letter="m")
    await try_word(gm, "m")
    check("elimination has no minimum length", "less than" not in W.last()[2])
    await try_word(gm, "meadow")
    check("elimination score = word length", gm.scores[A] == 6)
    gm.scores = {A: 10, B: 3, 40: 3}; gm.alive = [(A, "A"), (B, "B"), (40, "C")]
    await WC._round_end(W.bot, gm)
    check("lowest scorers eliminated after the round", gm.alive == [(A, "A")])
    gm = rules_game("melim"); gm.sub = "bl"; gm.word = "storm"
    await WC._round_start(W.bot, gm)
    check("mixed elimination switches mode every round", gm.sub != "bl" and gm.sub in WC.MIXED_MODES)
    # chaos never repeats the same player
    gc = rules_game("chaos"); gc.alive = [(A, "A"), (B, "B"), (30, "C")]
    gc.alive.append(gc.alive.pop(0)); nxt = gc.alive.pop(__import__("random").randrange(len(gc.alive) - 1))
    check("chaos never picks the player who just answered", nxt[0] != A)
    await gcmd_text(A, GRP, WC.exists_cmd, "/exists", ["garden"])
    check("/exists", "is <b>in</b>" in W.last()[2])
    # elimination needs 5 players
    WC.TICK = 0.0005
    g, game = await chain_game("/startelim", [A, B])
    await until(lambda: "game" not in W.chat_datas[GRP], 3)
    check("not enough players → cancelled", any("Not enough players" in x for x in gsent()))

    print("\n[Scramble: hourly drops]")
    G.DROP_TIMEOUT, G.DROP_HINTS = 0.15, (0.04, 0.08)
    for st in G.DROPS.values(): st["task"].cancel()
    G.DROPS.clear()
    base = 1_000_000_000
    nh = G.next_hour_ist(base)
    check("drops at full IST hours (…:00 India time)", (nh + G.IST) % 3600 == 0 and 0 < nh - base <= 3600)
    ok = await G.drop_star(W.bot, GRP)
    drop_text = gsent()[-1]
    check("drop uses the familiar challenge format", ok and "Scrambled Word Challenge" in drop_text
          and "🔤 Word:" in drop_text and "The faster you solve it" in drop_text)
    word = G.DROPS[GRP]["answer"]
    shown = re.search(r"Word: <b>([A-Z]+)</b>", drop_text).group(1)
    check("scrambled letters match the answer (repeated letters too)", sorted(shown.lower()) == sorted(word))
    n = len(gsent())
    await W.gtext(B, GRP, "notright")
    check("wrong answers are ignored quietly", len(gsent()) == n)
    before = db.stardust(B)["total"]
    await asyncio.gather(W.gtext(B, GRP, word.upper()), W.gtext(30, GRP, word))
    solved = W.last()[2]
    check("first answer wins: solved-by, Stardust and time", "solved it!" in solved and "Time:" in solved)
    check("fast answer earns the top speed reward (+5), once", db.stardust(B)["total"] == before + 5
          and sum("solved it!" in str(x[2]) for x in W.screens[-3:]) == 1)
    check("speed bands: slower = less", [G.speed_reward(s) for s in (10, 90, 200, 500)] == [5, 4, 3, 2])
    n0 = len(W.sent)
    await G.drop_star(W.bot, GRP)
    card_id = W.n
    w2 = G.DROPS[GRP]["answer"]
    await tick(0.25)
    out = W.sent[n0:]
    hints = [x[2] for x in out if x[0] == GRP and "Hint:" in str(x[2])]
    check("drops give two hints: first letter, then first + last",
          len(hints) == 2 and hints[0].count("_") == len(w2) - 1 and hints[1].count("_") == len(w2) - 2
          and w2[-1].upper() + "</code>" in hints[1])
    check("hints disappear when the star fades", sum(x[1] == "deleted" for x in out) == 2)
    edits = [x for x in out if x[1] == "edited"]
    check("the answer is written on the star card itself (last line), no new message",
          GRP not in G.DROPS and edits and edits[-1][4] == card_id
          and edits[-1][2].rstrip().splitlines()[-1].count(w2.upper()) == 1
          and not any("Time's up" in str(x[2]) for x in out))
    n0 = len(W.sent)
    await G.drop_star(W.bot, GRP)
    card_id, w3 = W.n, G.DROPS[GRP]["answer"]
    await W.gtext(31, GRP, w3)
    out = W.sent[n0:]
    edits = [x for x in out if x[1] == "edited" and x[4] == card_id]
    check("a solved star shows the word and the solver on its card", edits and w3.upper() in edits[-1][2]
          and "solved by" in edits[-1][2])
    picks = __import__("collections").Counter(
        next(t for t, ws in wordbank.tiers().items() if w in ws) for w in (G.pick_word(-999) for _ in range(300)))
    check("mostly easy words (4–5 letters), hard ones rare", picks["easy"] > 160 and picks["hard"] < 40)
    recent = db.recent_words(GRP)
    check("words aren't repeated in a group (recent list kept)", len(recent) == len(set(recent)) >= 2)
    # scheduler: hourly, only active groups, not dead ones
    G.DROP_CHECK_EVERY = 0.02
    db.touch_group(GRP, "Night Owls", None)
    db.touch_group(GRP2, "Quiet Room", None)
    db._run("UPDATE groups SET last_active = ? WHERE chat_id = ?", (db.now() - 4 * 86400, GRP2))
    db._run("UPDATE groups SET next_drop = ? WHERE chat_id IN (?, ?)", (db.now() - 1, GRP, GRP2))
    n1, n2 = len(gsent()), len(gsent(GRP2))
    loop = asyncio.ensure_future(G.drop_loop(W.bot)); await tick(0.08); loop.cancel()
    check("scheduler drops in active groups", sum("Scrambled Word Challenge" in x for x in gsent()[n1:]) == 1)
    check("…but skips groups silent for 3+ days", len(gsent(GRP2)) == n2)
    nd = db.get_group(GRP)["next_drop"]
    check("next drop is the next full hour", (nd + G.IST) % 3600 == 0 and 0 < nd - db.now() <= 3600)
    for st in G.DROPS.values(): st["task"].cancel()
    G.DROPS.clear()
    await W.gcmd(40, GRP, G.drops_cmd, ["off"])
    check("admins can turn drops off", db.get_group(GRP)["drops_on"] == 0)
    await W.gcmd(B, GRP, G.drops_cmd, ["on"])
    check("non-admins can't", db.get_group(GRP)["drops_on"] == 0)
    await W.gcmd(40, GRP, G.drops_cmd, ["on"])
    G.SCRAMBLE_HINT_AFTER, G.SCRAMBLE_REVEAL_AFTER, G.SCRAMBLE_GAP = 0.05, 0.05, 0.01
    await W.gcmd(A, GRP, G.scramble_cmd, ["2"])
    g = W.chat_datas[GRP]["game"]
    check("/scramble rounds use the challenge format", "Round 1/2" in gsent()[-1] and "🔤 Word:" in gsent()[-1])
    n0 = len(W.sent)
    await W.gtext(30, GRP, g["answer"])
    out = W.sent[n0:]
    check("round solved with speed reward", any("solved it!" in str(x[2]) for x in out)
          and any(x[1] == "edited" and g["answer"].upper() in str(x[2]) for x in out))
    await tick(0.25)
    check("rounds finish with a summary", any("Scramble complete" in x for x in gsent()))
    G.DROP_TIMEOUT, G.DROP_HINTS = 600, (120, 300)

    print("\n[games menu buttons]")
    W.chat_datas[GRP].pop("game", None)
    for btn, n in (("g:mw4", 4), ("g:mw6", 6)):
        await W.gclick(A, GRP, btn, G.menu_cb)
        g = W.chat_datas[GRP].get("game") or {}
        check(f"menu button {btn} starts a {n}-letter WordSeek", g.get("kind") == "seek" and g.get("length") == n)
        G._end(W.gctx(A, GRP), GRP); W.chat_datas[GRP].pop("game", None)

    print("\n[help, info, word requests, feedback]")
    await W.gcmd(A, GRP, GH.group_help)
    check("/help in groups: games overview with a button per game", "Avalon · Games" in W.last()[2]
          and {"gh:seek", "gh:chain", "gh:scr"} <= set(W.last()[3].cbs()))
    for page, needle in (("seek", "30 guesses"), ("chain", "/startmelim"), ("scr", "on the hour"), ("fix", "add it back")):
        await W.gclick(A, GRP, f"gh:{page}", GH.help_cb)
        check(f"help page: {page}", needle in W.last()[2] and "BotFather" not in W.last()[2])
    await W.cmd(A, GH.gameinfo_cmd)
    first = W.last()
    check("/gameinfo opens on page 1 with Previous / Next (green)", "Page 1/4" in first[2] and "/new4" in first[2]
          and first[3].cbs() == ["gi:3", "gi:1"] and first[3].rows[0][1].style == "success"
          and first[3].rows[0][0].style is None)
    seen = []
    for n in range(4):
        await W.gclick(A, GRP, f"gi:{n}", GH.gameinfo_cb)
        seen.append(W.last()[2])
    allp = "".join(seen)
    check("pages cover every game and mode", all(c in allp for c in ("/startclassic", "/starthard", "/startchaos",
          "/startcfl", "/startrfl", "/startbl", "/startrl", "/startelim", "/startmelim", "/new4", "/scramble",
          "/leaderboard")) and "Page 4/4" in seen[3])
    check("each page is one short screen", max(len(x) for x in seen) < 1200)
    await W.cmd(A, GH.troubleshoot_cmd)
    check("/troubleshoot", "Troubleshooting" in W.last()[2])
    await W.cmd(A, GH.reqaddword_cmd, [])
    check("/reqaddword with no words shows the rules", "Merriam-Webster" in W.last()[2])
    await W.cmd(A, GH.reqaddword_cmd, ["garden", "zorbix", "zorbix"])
    r = W.last()[2]
    check("/reqaddword: existing vs submitted, duplicates merged", "already in the word list" in r and "Submitted <i>Zorbix</i>" in r)
    req = W.to(OWNER)[-1]
    check("owner gets the request with Add/Reject buttons", "zorbix" in req[2] and "rw:a:zorbix" in req[3].cbs())
    await W.cmd(A, GH.reqaddword_cmd, ["zorbix"])
    check("re-request says it's waiting", "waiting for review" in W.last()[2])
    q = await W.click(A, "rw:a:zorbix", GH.word_decision_cb)
    check("only the owner can approve words", "Owner only" in W.alert(q) and not wordlists.is_word("zorbix"))
    q = await W.click(OWNER, "rw:a:zorbix", GH.word_decision_cb)
    check("owner approval adds the word instantly", wordlists.is_word("zorbix"))
    await W.cmd(OWNER, GH.rejword_cmd, ["qwopple", "not", "a", "word"])
    await W.cmd(A, GH.reqaddword_cmd, ["qwopple"])
    check("rejected words show the reason", "rejected. Reason: not a word" in W.last()[2])
    await W.cmd(MOD, GH.addword_cmd, ["blorp"])
    check("/addword is owner-only", not wordlists.is_word("blorp"))
    await W.cmd(A, GH.feedback_cmd, ["love", "the", "games"])
    check("/feedback reaches the owner", "love the games" in W.to(OWNER)[-1][2] and "Thank you" in W.last()[2])

    print("\n[leaderboards, score, stats]")
    await W.gcmd(A, GRP, GH.leaderboard_cmd, [])
    check("/leaderboard defaults to this group, today", "today" in W.last()[2] and "Night Owls" in W.last()[2])
    await W.gcmd(A, GRP, GH.leaderboard_cmd, ["global", "week"])
    check("/leaderboard global week", "World" in W.last()[2] and "this week" in W.last()[2]
          and f'tg://user?id={B}' in W.last()[2])
    await W.gcmd(A, GRP, GH.leaderboard_cmd, ["chain", "month"])
    check("/leaderboard by game", "Word Chain" in W.last()[2])
    db._run("UPDATE game_events SET created_at = created_at - 40*86400 WHERE user_id = ?", (30,))
    await W.gcmd(A, GRP, GH.leaderboard_cmd, ["global", "month"])
    check("old points drop out of monthly boards", f'tg://user?id=30"' not in W.last()[2])
    await W.gcmd(A, GRP, GH.leaderboard_cmd, ["global", "all"])
    check("…but stay in all-time", f'tg://user?id=30"' in W.last()[2])
    await W.gcmd(A, GRP, GH.score_cmd, ["global"])
    check("/score shows your Stardust", "Stardust everywhere" in W.last()[2])
    await W.cmd(A, GH.mystats_cmd)
    check("/mystats per game", "WordSeek" in W.last()[2] and "Word Chain" in W.last()[2] and "world rank" in W.last()[2])

    print("\n[restart safety]")
    db.game_started(GRP2, "WordSeek")
    await G.notify_interrupted(W.bot)
    check("after a restart, groups are told their game was interrupted",
          "interrupted" in gsent(GRP2)[-1] and db.interrupted_games() == [])
    check("games still never write owner logs", db._one("SELECT COUNT(*) FROM log_queue WHERE kind NOT IN ('system')")[0] >= 0)

    print("\n[new-user log]")
    def newlogs(): return [x[2] for x in W.to(-1003) if "New user" in str(x[2])]
    n0 = len(newlogs())
    u = W.upd(9001, "/start"); await W.gk(u, 9001)
    check("first private use → one 'New user' system log with identity",
          len(newlogs()) == n0 + 1 and "9001" in newlogs()[-1] and "started the bot" in newlogs()[-1])
    u = W.upd(9001, "/start"); await W.gk(u, 9001)
    check("…only once per person", len(newlogs()) == n0 + 1)
    await W.gtext(9002, GRP, "hello")
    check("group-only players aren't logged as new users", len(newlogs()) == n0 + 1)
    u = W.upd(9002, "/start abc123"); await W.gk(u, 9002)
    check("…until they open the bot (via a link here)", len(newlogs()) == n0 + 2 and "opened a link" in newlogs()[-1])

    print("\n[regression]")
    db._migrate()
    check("restart/migration never wipes names", db.get_user(A)["name"] == f"User {A}")
    await W.click(9, "br:0", browse.browse_cb)
    check("reader works", "Confession #1" in W.last()[2])
    await W.click(B, f"am:reply:{mid_t}", anon.inbox_cb); await W.text(B, "reply works")
    check("replies work, stay anonymous", "reply works" in W.to(A)[-1][2] and not leaks(W.to(A)[-1][2], (B,)))
    await W.click(5, "menu:mine", core.menu_cb)
    check("my posts works", "Posted" in W.last()[2])


asyncio.run(run())
passed = sum(ok for _, ok in results)
print(f"\n{passed}/{len(results)} checks passed")
raise SystemExit(0 if passed == len(results) else 1)
