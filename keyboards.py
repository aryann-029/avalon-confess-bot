from urllib.parse import quote

import moods

from telegram import InlineKeyboardButton as Btn
from telegram import InlineKeyboardMarkup as Markup


def home_btn():
    return Btn("🌙 Home", callback_data="menu:home")


def home():
    return Markup([[home_btn()]])


def main_menu():
    return Markup([
        [Btn("🕊 Confess", callback_data="menu:confess"),
         Btn("💌 My link", callback_data="menu:mylink")],
        [Btn("📖 Read", callback_data="br:0"),
         Btn("🔍 Search", callback_data="menu:search")],
        [Btn("🗂 My posts", callback_data="menu:mine"),
         Btn("✨ More", callback_data="menu:more")],
    ])


def more(channel_url: str | None, community_url: str | None):
    rows = [[Btn("📜 Rules", callback_data="menu:rules"), Btn("❓ Help", callback_data="menu:help")],
            [Btn("🔒 Privacy", callback_data="menu:privacy"), Btn("🎲 Group games", callback_data="menu:games")],
            [Btn("📖 Game guides", callback_data="menu:gamehelp"), Btn("🌙 Daily puzzle", callback_data="menu:daily")]]
    links = []
    if channel_url:
        links.append(Btn("📣 Channel", url=channel_url))
    if community_url:
        links.append(Btn("💬 Community", url=community_url))
    if links:
        rows.append(links)
    rows.append([home_btn()])
    return Markup(rows)


def back_more():
    return Markup([[Btn("‹ Back", callback_data="menu:more"), home_btn()]])


def cancel():
    return Markup([[Btn("✖️ Cancel", callback_data="cancel")]])


# ---------------------------------------------------------------- confessions

def _mood_grid(prefix: str):
    items = [Btn(f"{e} {n}", callback_data=f"{prefix}{key}") for key, (e, n) in moods.MOODS.items()]
    return [items[i:i + 3] for i in range(0, len(items), 3)]


def pick_mood():
    return Markup(_mood_grid("cf:mood:") + [
        [Btn("✏️ Rewrite", callback_data="cf:edit"), Btn("🗑 Discard", callback_data="cf:cancel")],
    ])


def confirm_confession():
    return Markup([
        [Btn("✅ Submit for review", callback_data="cf:send")],
        [Btn("🎭 Change mood", callback_data="cf:pick"),
         Btn("✏️ Rewrite", callback_data="cf:edit")],
        [Btn("🗑 Discard", callback_data="cf:cancel")],
    ])


def submitted():
    return Markup([[Btn("📂 My posts", callback_data="menu:mine"), home_btn()]])


def admin_review(cid: int):
    return Markup([
        [Btn("✅ Approve", callback_data=f"adm:ok:{cid}"),
         Btn("❌ Reject", callback_data=f"adm:no:{cid}")],
        [Btn("🔨 Reject + ban author", callback_data=f"adm:ban:{cid}")],
    ])


def report_review(cid: int):
    return Markup([
        [Btn("🗑 Remove post", callback_data=f"adm:rm:{cid}"),
         Btn("🔨 Remove + ban", callback_data=f"adm:rmban:{cid}")],
    ])


def channel_post(cid: int, bot_username: str):
    return Markup([
        [Btn("💌 Reply to author", url=f"https://t.me/{bot_username}?start=cr-{cid}"),
         Btn("🤫 Confess", url=f"https://t.me/{bot_username}")],
        [Btn("🚩 Report", callback_data=f"rep:{cid}")],
    ])


def view_post(url: str | None):
    return Markup([[Btn("👀 View post", url=url)]]) if url else None


def browse(offset: int, total: int, cid: int, mood: str | None = None):
    m = f":{mood}" if mood else ""
    nav = []
    if offset > 0:
        nav.append(Btn("⬅️ Newer", callback_data=f"br:{offset - 1}{m}"))
    nav.append(Btn(f"{offset + 1} / {total}", callback_data="noop"))
    if offset + 1 < total:
        nav.append(Btn("Older ➡️", callback_data=f"br:{offset + 1}{m}"))
    return Markup([
        nav,
        [Btn("💌 Reply to author", callback_data=f"cr:{cid}"),
         Btn("🚩 Report", callback_data=f"rep:{cid}")],
        [Btn("🎲 Random", callback_data=f"br:rand{m}"),
         Btn(f"🎭 {moods.label(mood) or 'Moods'}", callback_data="brmoods")],
        [Btn("🤫 Confess", callback_data="menu:confess"), home_btn()],
    ])


def browse_moods():
    return Markup([[Btn("📖 All confessions", callback_data="br:0")]] + _mood_grid("br:0:") +
                  [[home_btn()]])


def empty_feed():
    return Markup([[Btn("🤫 Be the first", callback_data="menu:confess")],
                   [Btn("🎭 Other moods", callback_data="brmoods"), home_btn()]])


def search_done():
    return Markup([[Btn("🔍 New search", callback_data="menu:search"), home_btn()]])


def mine(rows):
    buttons = []
    for c in rows:
        if c["status"] in ("pending", "approved"):
            label = f"#{c['public_no']}" if c["public_no"] else f"ID {c['id']} (pending)"
            buttons.append([Btn(f"🗑 Delete {label}", callback_data=f"del:{c['id']}")])
    buttons.append([Btn("🤫 New confession", callback_data="menu:confess"), home_btn()])
    return Markup(buttons)


def confirm_delete(cid: int):
    return Markup([[Btn("🗑 Yes, delete", callback_data=f"delok:{cid}"),
                    Btn("↩️ Keep it", callback_data="menu:mine")]])


# ---------------------------------------------------------------- anonymous inbox

def mylink(link: str, paused: bool):
    share = f"https://t.me/share/url?url={quote(link)}&text={quote('Send me an anonymous message 👀')}"
    return Markup([
        [Btn("📤 Share my link", url=share)],
        [Btn("▶️ Resume inbox" if paused else "⏸ Pause inbox", callback_data="inbox:toggle"),
         Btn("🔄 New link", callback_data="inbox:reset")],
        [home_btn()],
    ])


def inbox(mid: int, blocked: bool = False, media: bool = False):
    block_btn = (Btn("✅ Unblock", callback_data=f"am:unblock:{mid}") if blocked
                 else Btn("🚫 Block", callback_data=f"am:block:{mid}"))
    rows = [] if blocked else [[Btn("💬 Reply anonymously", callback_data=f"am:reply:{mid}")]]
    if media and not blocked:
        rows.append([Btn("🚫 Stop media in this chat", callback_data=f"mw:{mid}")])
    rows.append([block_btn, Btn("🚩 Report", callback_data=f"am:report:{mid}")])
    return Markup(rows)


def media_consent(pid: int):
    return Markup([[Btn("✅ Yes, I'm comfortable", callback_data=f"mc:y:{pid}")],
                   [Btn("❌ No, thanks", callback_data=f"mc:n:{pid}")]])


def confirm_link():
    return Markup([[Btn("✅ Share my profile", callback_data="lk:yes")],
                   [Btn("❌ Cancel", callback_data="lk:no")]])


def view_profile(username: str):
    return Markup([[Btn("👤 View Telegram Profile", url=f"https://t.me/{username}")]])


def after_send(mid: int | None, again: bool = True, unsend: bool = True, stop_media: bool = False):
    rows = []
    if mid and unsend:
        rows.append([Btn("↩️ Unsend", callback_data=f"un:{mid}")])
    if mid and stop_media:
        rows.append([Btn("🚫 Stop media in this chat", callback_data=f"mw:{mid}")])
    if mid and again:
        rows.append([Btn("✉️ Send another", callback_data=f"anon:again:{mid}")])
    rows.append([Btn("🔗 Get your own link", callback_data="menu:mylink"), home_btn()])
    return Markup(rows)


def message_report(mid: int):
    return Markup([[Btn("🔨 Ban sender", callback_data=f"adm:banm:{mid}")]])
