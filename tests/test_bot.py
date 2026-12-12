"""Avalon v4 tests: privacy (data access), media consent, /link, plus regression of existing flows."""
import os, sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import asyncio, os, re, tempfile, time
import harness

OLD_V2_DB = """
CREATE TABLE users (user_id INTEGER PRIMARY KEY, joined_at INTEGER NOT NULL, banned INTEGER NOT NULL DEFAULT 0,
  inbox_paused INTEGER NOT NULL DEFAULT 0, username TEXT, name TEXT, last_seen INTEGER);
INSERT INTO users VALUES (5, 1, 0, 0, 'olduser5', 'Old Name Five', 1);
CREATE TABLE confessions (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, text TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending', public_no INTEGER UNIQUE, mood TEXT, created_at INTEGER NOT NULL,
  admin_msg_id INTEGER, channel_msg_id INTEGER);
CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, sender_id INTEGER NOT NULL, recipient_id INTEGER NOT NULL,
  text TEXT NOT NULL, reply_to INTEGER, created_at INTEGER NOT NULL, reported INTEGER NOT NULL DEFAULT 0,
  confession_id INTEGER, delivered_msg_id INTEGER, unsent INTEGER NOT NULL DEFAULT 0);
"""
H = harness.setup(os.path.join(tempfile.gettempdir(), "avalon_test.db"), OLD_V2_DB, LOG_MOD_ID="-1001", LOG_CONFESSIONS_ID="-1002",
                  LOG_SYSTEM_ID="-1003", LOG_INBOX_ID="-1004", COMMUNITY_GROUP="AvalonCommunity")
import db, main, texts, logs, config
from handlers import core, confess, browse, anon, admin, router
db.init()
W = harness.World(core)
results = []

def check(name, cond, detail=""):
    results.append((name, bool(cond)))
    print(("  PASS " if cond else "  FAIL ") + name + ("" if cond else f"  <-- {detail}"))

MOD_LOG, CONF_LOG, SYS_LOG, INBOX_LOG, MOD_GROUP = -1001, -1002, -1003, -1004, -100999
STAFF_CHATS = (MOD_LOG, CONF_LOG, SYS_LOG, INBOX_LOG, MOD_GROUP, "@chan")

def leaks_identity(text):
    """Does a staff-facing message contain a name, username, raw ID or profile link of a test user?"""
    return bool(re.search(r"tg://user|@user\d+|User \d+|olduser5|Old Name|<code>\d{1,3}</code>|(?<!total )\b(5|20|21|30|40|41|50|51)\b(?!\s*(report|total|item|min|char))", text or ""))

async def run():
    print("\n[migration]")
    row = db.get_user(5)
    check("old stored name/username wiped on start", row["username"] is None and row["name"] is None)
    cols = {r["name"] for r in db._conn.execute("PRAGMA table_info(messages)")}
    check("messages table migrated (media columns)", {"media_kind", "media_file_id"} <= cols)

    print("\n[privacy text]")
    every_text = " ".join(v for k, v in vars(texts).items() if isinstance(v, str))
    for phrase in ("admin can", "Avalon admin", "is logged", "can see who sent"):
        check(f"no '{phrase}' anywhere in bot text", phrase not in every_text)
    await W.cmd(5, core.start)
    check("/start shows privacy line", "Your identity stays private" in W.last()[2])
    await W.cmd(5, core.rules_cmd)
    check("/rules shows 'Your Privacy Matters' block", "Your Privacy Matters" in W.last()[2] and "/privacy" in W.last()[2])
    await W.cmd(5, core.privacy_cmd)
    p = W.last()[2]
    check("/privacy documents what is stored", "Telegram user ID" in p and "doesn't save your name or username" in p)
    check("/privacy documents unsend/delete retention", "record of it stays" in p)
    await W.cmd(5, core.help_cmd)
    h = W.last()[2]
    check("/help has Avalon Community with configured group", "Avalon Community" in h and "@AvalonCommunity" in h)
    check("/help mentions /link and media consent", "/link" in h and "photos" in h)
    config.COMMUNITY_GROUP = ""
    await W.cmd(5, core.help_cmd)
    check("/help hides community section when not configured", "Avalon Community" not in W.last()[2])
    config.COMMUNITY_GROUP = "@AvalonCommunity"

    print("\n[confession flow + no identity to staff]")
    await W.click(5, "menu:confess", core.menu_cb)
    await W.text(5, "I secretly love the canteen samosas a lot")
    await W.click(5, "cf:mood:love", confess.confirm_cb)
    await W.click(5, "cf:send", confess.confirm_cb)
    check("confession submitted", "Submitted" in W.last()[2])
    check("mod group got review without identity", W.to(MOD_GROUP) and not leaks_identity(W.to(MOD_GROUP)[-1][2]))
    cl = W.to(CONF_LOG)[-1][2]
    check("confession log uses anonymous code, not identity", logs.ref(5) in cl and not leaks_identity(cl), cl)
    await W.click(1, "adm:ok:1", confess.review_cb)
    check("posted to channel", "Confession #1" in W.to("@chan")[-1][2])
    check("system log 'new user' has no identity", all(not leaks_identity(s[2]) for s in W.to(SYS_LOG)))

    print("\n[reply to author: new prompt text]")
    u = W.upd(30); await W.gk(u, 30); await core.start(u, W.ctx(30, ["cr-1"]))
    s = W.last()[2]
    check("reply prompt has new friendly line", texts.ANON_REPLY_NOTE in s)
    check("reply prompt has no admin warning", "admin" not in s.lower() and "Be kind" not in s)
    await W.text(30, "same here honestly")
    dm = W.to(5)[-1]
    check("author receives reply anonymously", "replied to your Confession #1" in dm[2] and not leaks_identity(dm[2]))
    il = W.to(INBOX_LOG)[-1][2]
    check("inbox log is metadata only (no text, no identity)", "same here" not in il and not leaks_identity(il), il)
    mid_reply = db.last_message_between(30, 5)["id"]
    check("block/report buttons still on received message", {f"am:block:{mid_reply}", f"am:report:{mid_reply}"} <= set(dm[3].cbs()))

    print("\n[media consent]")
    code = db.get_or_create_link(20)
    u = W.upd(21); await W.gk(u, 21); await core.start(u, W.ctx(21, [code]))
    await W.media(21, photo="PHOTO_A", caption="look at this")
    prompts = [s for s in W.to(20) if s[3] and any(c and c.startswith("mc:y:") for c in s[3].cbs())]
    check("receiver gets consent prompt, not the photo", len(prompts) == 1 and not [s for s in W.to(20) if s[1] == "photo"])
    check("prompt text matches spec", "Someone wants to share a photo with you anonymously" in prompts[0][2] and "Are you comfortable receiving media?" in prompts[0][2], prompts[0][2])
    check("sender told it's waiting", "Waiting for their OK" in W.last()[2])
    pid = int(prompts[0][3].cbs()[0].split(":")[2])
    # second media queued, no second prompt
    u = W.upd(21); await core.start(u, W.ctx(21, [code])); await W.media(21, video="VIDEO_B")
    prompts = [s for s in W.to(20) if s[3] and any(c and c.startswith("mc:") for c in s[3].cbs())]
    check("multiple pending: only one prompt", len(prompts) == 1)
    q = await W.click(99, f"mc:y:{pid}", anon.consent_cb)
    check("unauthorized user can't answer consent", "isn't for you" in W.alert(q) and not db.media_allowed(21, 20))
    q = await W.click(21, f"mc:y:{pid}", anon.consent_cb)
    check("sender can't approve their own request", "isn't for you" in W.alert(q))
    q = await W.click(20, f"mc:y:{pid}", anon.consent_cb)
    media_out = [s for s in W.to(20) if s[1] in ("photo", "video")]
    check("accept delivers both pending items to recipient only", [s[4] for s in media_out] == ["PHOTO_A", "VIDEO_B"])
    check("delivered to no one else", not [s for s in W.sent if s[1] in ("photo", "video") and s[0] != 20])
    check("delivered media caption anonymous", all(not leaks_identity(s[2]) for s in media_out))
    check("sender told it was accepted", "accepted" in W.to(21)[-1][2])
    q = await W.click(20, f"mc:y:{pid}", anon.consent_cb)
    check("double tap doesn't deliver twice", len([s for s in W.to(20) if s[1] in ("photo", "video")]) == 2)
    check("consent is per conversation", db.media_allowed(21, 20) and not db.media_allowed(20, 21) and not db.media_allowed(40, 20))
    # with consent, next media goes straight through
    u = W.upd(21); await core.start(u, W.ctx(21, [code])); await W.media(21, photo="PHOTO_C")
    check("after consent, media delivered directly", W.to(20)[-1][4] == "PHOTO_C")
    mid_c = db.last_message_between(21, 20)["id"]
    check("media message has Stop media + Block + Report", {f"mw:{mid_c}", f"am:block:{mid_c}", f"am:report:{mid_c}"} <= set(W.to(20)[-1][3].cbs()))
    # different conversation: user 40 -> 20 must ask again
    u = W.upd(40); await W.gk(u, 40); await core.start(u, W.ctx(40, [code])); await W.media(40, photo="PHOTO_X")
    check("other conversation needs its own consent", W.to(20)[-1][4] != "PHOTO_X" and "comfortable" in W.to(20)[-1][2])
    pid_x = int(W.to(20)[-1][3].cbs()[0].split(":")[2])
    q = await W.click(20, f"mc:n:{pid_x}", anon.consent_cb)
    check("decline: nothing delivered", not [s for s in W.to(20) if s[4] == "PHOTO_X"])
    check("decline: sender informed, no identity", "isn't comfortable" in W.to(40)[-1][2] and not leaks_identity(W.to(40)[-1][2]))
    # withdrawal
    q = await W.click(99, f"mw:{mid_c}", anon.stop_media_cb)
    check("outsider can't withdraw consent", "Not available" in W.alert(q) and db.media_allowed(21, 20))
    q = await W.click(20, f"mw:{mid_c}", anon.stop_media_cb)
    check("recipient withdraws consent", not db.media_allowed(21, 20))
    u = W.upd(21); await core.start(u, W.ctx(21, [code])); await W.media(21, photo="PHOTO_D")
    check("after withdrawal, media waits for new consent", W.to(20)[-1][4] != "PHOTO_D" and "comfortable" in W.to(20)[-1][2])
    pid_d = int(W.to(20)[-1][3].cbs()[0].split(":")[2])
    # expiry
    db._run("UPDATE pending_media SET created_at = ? WHERE id = ?", (int(time.time()) - 25 * 3600, pid_d))
    q = await W.click(20, f"mc:y:{pid_d}", anon.consent_cb)
    check("expired request can't be accepted", "expired" in W.alert(q) and not [s for s in W.to(20) if s[4] == "PHOTO_D"])
    check("expired request marked expired", db.get_pending(pid_d)["status"] == "expired")
    # sender withdraws too (either participant)
    db.grant_media(20, 21); mid_any = db.last_message_between(21, 20)["id"]
    q = await W.click(21, f"mw:{mid_any}", anon.stop_media_cb)
    check("sender can also withdraw (either participant)", not db.media_allowed(21, 20))
    # block stops media and prompts
    u = W.upd(21); await core.start(u, W.ctx(21, [code])); await W.media(21, photo="PHOTO_E")
    pid_e = int(W.to(20)[-1][3].cbs()[0].split(":")[2])
    await W.click(20, f"am:block:{mid_c}", anon.inbox_cb)
    q = await W.click(20, f"mc:y:{pid_e}", anon.consent_cb)
    check("block drops pending media; consent can't bypass block", not [s for s in W.to(20) if s[4] == "PHOTO_E"])
    n = len(W.to(20))
    u = W.upd(21); await core.start(u, W.ctx(21, [code])); await W.media(21, photo="PHOTO_F")
    check("blocked sender: no prompt sent, sender not told", len(W.to(20)) == n and "Waiting" in W.last()[2])
    await W.click(20, f"am:unblock:{mid_c}", anon.inbox_cb)
    # ban: consent can't bypass moderation
    db.grant_media(20, 21)
    pidb = db.add_pending_media(21, 20, "photo", "PHOTO_BANNED", "", None, None)
    db.set_ban(21, True)
    await anon._deliver_media(W.ctx(20), db.get_pending(pidb))
    check("banned sender's queued media is never delivered", not [s for s in W.to(20) if s[4] == "PHOTO_BANNED"])
    db.set_ban(21, False)
    # report media -> mods see the media but not who
    await W.click(20, f"am:report:{mid_c}", anon.inbox_cb)
    rep = W.to(MOD_GROUP)[-1]
    check("reported media goes to mods with the media", rep[1] == "photo" and rep[4] == "PHOTO_C")
    check("media report has no identity", not leaks_identity(rep[2]))
    check("all inbox logs: no text/caption, no identity", all("look at this" not in s[2] and not leaks_identity(s[2]) for s in W.to(INBOX_LOG)))
    # non-photo media
    u = W.upd(21); await core.start(u, W.ctx(21, [code]))
    u = W.upd(21); await W.gk(u, 21); await core.non_text(u, W.ctx(21))
    check("other attachment types politely refused", "text, photos and videos" in W.last()[2])

    print("\n[/link]")
    W.ctxs.pop(50, None)
    await W.cmd(50, anon.link_cmd)
    check("/link without a chat explains what to do", "No open chat" in W.last()[2])
    code51 = db.get_or_create_link(51)
    u = W.upd(50); await W.gk(u, 50); await core.start(u, W.ctx(50, [code51])); await W.text(50, "hi there")
    n51 = len(W.to(51))
    await W.cmd(50, anon.link_cmd)
    check("/link asks for confirmation first", "Do you want to share your Telegram profile" in W.last()[2]
          and "no longer be anonymous" in W.last()[2])
    check("nothing shared before confirming", len(W.to(51)) == n51)
    q = await W.click(50, "lk:no", anon.link_cb)
    check("cancel shares nothing", len(W.to(51)) == n51)
    await W.cmd(50, anon.link_cmd)
    q = await W.click(77, "lk:yes", anon.link_cb)
    check("another user can't confirm someone else's /link", len(W.to(51)) == n51)
    q = await W.click(50, "lk:yes", anon.link_cb)
    out = W.to(51)[-1]
    check("partner gets profile message + button", "shared their Telegram profile" in out[2]
          and out[3].urls() == ["https://t.me/user50"])
    check("profile goes only to the conversation partner", not [s for s in W.sent if s[3] and hasattr(s[3], "urls")
          and "https://t.me/user50" in s[3].urls() and s[0] != 51])
    check("profile share log has no identity", not leaks_identity(W.to(INBOX_LOG)[-1][2]) and "user50" not in W.to(INBOX_LOG)[-1][2])
    check("username never stored", db.get_user(50)["username"] is None)
    await W.cmd(52, core.start, username=None)
    u = W.upd(52, username=None); await core.start(u, W.ctx(52, [code51])); await W.text(52, "hello")
    await W.cmd(52, anon.link_cmd, username=None)
    check("no username: graceful message, no invalid link", "No shareable profile" in W.last()[2])
    n51 = len(W.to(51))
    W.ctxs[52].user_data["link_pending"] = 51
    q = await W.click(52, "lk:yes", anon.link_cb, username=None)
    check("no username at confirm time: nothing sent", len(W.to(51)) == n51)

    print("\n[staff tools: no identity access]")
    check("/whois no longer exists", not hasattr(admin, "whois_cmd"))
    await W.cmd(1, admin.ban_cmd, [logs.ref(40)], chat_id=MOD_GROUP)
    check("/ban works with anonymous code", db.is_banned(40))
    check("ban reply in mod group has no identity", not leaks_identity(W.last()[2]))
    await W.cmd(1, admin.unban_cmd, ["c1"], chat_id=MOD_GROUP)
    check("/unban by confession ID works", not db.is_banned(5))
    await W.cmd(1, admin.ban_cmd, ["5"], chat_id=MOD_GROUP)
    check("raw Telegram IDs no longer accepted", not db.is_banned(5))
    check("mod log never shows identity", all(not leaks_identity(s[2]) for s in W.to(MOD_LOG)))
    check("NOTHING sent to any staff chat contains identity",
          all(not leaks_identity(s[2]) for s in W.sent if s[0] in STAFF_CHATS))
    names_in_db = db._one("SELECT COUNT(*) FROM users WHERE username IS NOT NULL OR name IS NOT NULL")[0]
    check("database holds no names/usernames at all", names_in_db == 0)

    print("\n[regression: existing features]")
    await W.click(9, "br:0", browse.browse_cb)
    check("reader works", "Confession #1" in W.last()[2])
    code9 = db.get_or_create_link(9)
    u = W.upd(10); await W.gk(u, 10); await core.start(u, W.ctx(10, [code9])); await W.text(10, "text still works")
    mid10 = db.last_message_between(10, 9)["id"]
    check("text messages still delivered", "text still works" in W.to(9)[-1][2])
    await W.click(9, f"am:reply:{mid10}", anon.inbox_cb); await W.text(9, "reply works")
    check("replies still work", "reply works" in W.to(10)[-1][2])
    await W.click(10, f"un:{mid10}", anon.unsend_cb)
    check("unsend still works", db.get_message(mid10)["unsent"] == 1)
    await W.click(77, "rep:1", confess.report_cb)
    check("confession report still alerts mods", "was reported" in W.to(MOD_GROUP)[-1][2])
    await W.click(5, "menu:mine", core.menu_cb)
    check("my posts still works", "Posted" in W.last()[2])

asyncio.run(run())
for s in W.sent:
    if s[0] in STAFF_CHATS and leaks_identity(s[2]): print("LEAK?", s[0], repr(s[2][:200]))
passed = sum(ok for _, ok in results)
print(f"\n{passed}/{len(results)} checks passed")
raise SystemExit(0 if passed == len(results) else 1)
