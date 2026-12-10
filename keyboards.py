from urllib.parse import quote

from telegram import InlineKeyboardButton as Btn
from telegram import InlineKeyboardMarkup as Markup


def home_btn():
    return Btn("🏠 Menu", callback_data="menu:home")


def home():
    return Markup([[home_btn()]])


def main_menu(channel_url: str | None = None):
    rows = [
        [Btn("🤫 Confess", callback_data="menu:confess"),
         Btn("🔗 My link", callback_data="menu:mylink")],
        [Btn("📖 Read confessions", callback_data="br:0")],
        [Btn("🔍 Search", callback_data="menu:search"),
         Btn("📂 My posts", callback_data="menu:mine")],
        [Btn("📜 Rules", callback_data="menu:rules"),
         Btn("❓ Help", callback_data="menu:help")],
    ]
    if channel_url:
        rows.append([Btn("📣 Open the channel", url=channel_url)])
    return Markup(rows)


def cancel():
    return Markup([[Btn("✖️ Cancel", callback_data="cancel")]])


# ---------------------------------------------------------------- confessions

def confirm_confession():
    return Markup([
        [Btn("✅ Submit for review", callback_data="cf:send")],
        [Btn("✏️ Rewrite", callback_data="cf:edit"),
         Btn("🗑 Discard", callback_data="cf:cancel")],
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
    return Markup([[Btn("🚩 Report", callback_data=f"rep:{cid}"),
                    Btn("🤫 Confess anonymously", url=f"https://t.me/{bot_username}")]])


def view_post(url: str | None):
    return Markup([[Btn("👀 View post", url=url)]]) if url else None


def browse(offset: int, total: int, cid: int):
    nav = []
    if offset > 0:
        nav.append(Btn("⬅️ Newer", callback_data=f"br:{offset - 1}"))
    nav.append(Btn(f"{offset + 1} / {total}", callback_data="noop"))
    if offset + 1 < total:
        nav.append(Btn("Older ➡️", callback_data=f"br:{offset + 1}"))
    return Markup([
        nav,
        [Btn("🎲 Random", callback_data="br:rand"),
         Btn("🚩 Report", callback_data=f"rep:{cid}")],
        [Btn("🤫 Confess", callback_data="menu:confess"), home_btn()],
    ])


def empty_feed():
    return Markup([[Btn("🤫 Be the first", callback_data="menu:confess"), home_btn()]])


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


def inbox(mid: int, blocked: bool = False):
    block_btn = (Btn("✅ Unblock", callback_data=f"am:unblock:{mid}") if blocked
                 else Btn("🚫 Block", callback_data=f"am:block:{mid}"))
    rows = [] if blocked else [[Btn("💬 Reply anonymously", callback_data=f"am:reply:{mid}")]]
    rows.append([block_btn, Btn("🚩 Report", callback_data=f"am:report:{mid}")])
    return Markup(rows)


def after_send(mid: int | None):
    rows = []
    if mid:
        rows.append([Btn("✉️ Send another", callback_data=f"anon:again:{mid}")])
    rows.append([Btn("🔗 Get your own link", callback_data="menu:mylink"), home_btn()])
    return Markup(rows)


def message_report(mid: int):
    return Markup([[Btn("🔨 Ban sender", callback_data=f"adm:banm:{mid}")]])
