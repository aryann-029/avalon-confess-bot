"""Avalon tests — owner-only logging, access control, media consent, /link, regression.
Run from the repo root:  python tests/test_bot.py
"""
import os, sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import asyncio, re, tempfile, time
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
import db, main, texts, logs, config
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
    check("/start, /help, menus, reader, inbox open: zero log entries", logs_since(n0) == 0, logs_since(n0))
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
