"""SQLite storage. One shared connection, guarded by a lock (fine for a single bot process)."""
import os
import secrets
import sqlite3
import threading
import time

import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id      INTEGER PRIMARY KEY,
    joined_at    INTEGER NOT NULL,
    banned       INTEGER NOT NULL DEFAULT 0,
    inbox_paused INTEGER NOT NULL DEFAULT 0,
    username     TEXT,                      -- shown to moderators only
    name         TEXT,
    last_seen    INTEGER
);

-- status: pending -> approved | rejected ; approved -> removed | deleted ; pending -> deleted
CREATE TABLE IF NOT EXISTS confessions (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id        INTEGER NOT NULL,
    text           TEXT    NOT NULL,
    status         TEXT    NOT NULL DEFAULT 'pending',
    public_no      INTEGER UNIQUE,          -- number shown in the channel, given on approval
    mood           TEXT,                    -- key from moods.MOODS
    created_at     INTEGER NOT NULL,
    admin_msg_id   INTEGER,
    channel_msg_id INTEGER
);
CREATE INDEX IF NOT EXISTS idx_conf_status ON confessions(status);
CREATE INDEX IF NOT EXISTS idx_conf_user   ON confessions(user_id);

CREATE TABLE IF NOT EXISTS reports (
    confession_id INTEGER NOT NULL,
    reporter_id   INTEGER NOT NULL,
    created_at    INTEGER NOT NULL,
    PRIMARY KEY (confession_id, reporter_id)
);

-- anonymous inbox links
CREATE TABLE IF NOT EXISTS links (
    code       TEXT PRIMARY KEY,
    owner_id   INTEGER NOT NULL,
    active     INTEGER NOT NULL DEFAULT 1,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_links_owner ON links(owner_id);

-- anonymous messages and replies
CREATE TABLE IF NOT EXISTS messages (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    sender_id    INTEGER NOT NULL,
    recipient_id INTEGER NOT NULL,
    text         TEXT    NOT NULL,
    reply_to     INTEGER,
    created_at   INTEGER NOT NULL,
    reported     INTEGER NOT NULL DEFAULT 0,
    confession_id    INTEGER,               -- set when it's a reply to a confession's author
    delivered_msg_id INTEGER,               -- bot's message in the recipient's chat (for unsend)
    unsent       INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_msg_pair ON messages(sender_id, recipient_id, created_at);

CREATE TABLE IF NOT EXISTS blocks (
    blocker_id INTEGER NOT NULL,
    blocked_id INTEGER NOT NULL,
    PRIMARY KEY (blocker_id, blocked_id)
);
"""

_lock = threading.RLock()
_conn: sqlite3.Connection | None = None


def init() -> None:
    global _conn
    folder = os.path.dirname(config.DB_PATH)
    if folder:
        os.makedirs(folder, exist_ok=True)
    _conn = sqlite3.connect(config.DB_PATH, check_same_thread=False)
    _conn.row_factory = sqlite3.Row
    _conn.execute("PRAGMA journal_mode=WAL")
    _conn.executescript(SCHEMA)
    _migrate()
    _conn.commit()


NEW_COLUMNS = {
    "users": (("username", "TEXT"), ("name", "TEXT"), ("last_seen", "INTEGER")),
    "confessions": (("mood", "TEXT"),),
    "messages": (("confession_id", "INTEGER"), ("delivered_msg_id", "INTEGER"),
                 ("unsent", "INTEGER NOT NULL DEFAULT 0")),
}


def _migrate() -> None:
    """Add columns that newer versions need to a database created by an older version."""
    for table, columns in NEW_COLUMNS.items():
        have = {row["name"] for row in _conn.execute(f"PRAGMA table_info({table})")}
        for column, kind in columns:
            if column not in have:
                _conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")


def now() -> int:
    return int(time.time())


def _run(sql, params=()):
    with _lock:
        cur = _conn.execute(sql, params)
        _conn.commit()
        return cur


def _one(sql, params=()):
    with _lock:
        return _conn.execute(sql, params).fetchone()


def _all(sql, params=()):
    with _lock:
        return _conn.execute(sql, params).fetchall()


# ---------------------------------------------------------------- users

def add_user(user_id: int, username: str | None = None, name: str | None = None) -> bool:
    """Register a user (and refresh their name). Returns True the first time we see them."""
    with _lock:
        cur = _conn.execute("INSERT OR IGNORE INTO users(user_id, joined_at) VALUES (?, ?)",
                            (user_id, now()))
        is_new = cur.rowcount > 0
        if name is not None:
            _conn.execute("UPDATE users SET username = ?, name = ?, last_seen = ? WHERE user_id = ?",
                          (username, name, now(), user_id))
        _conn.commit()
        return is_new


def get_user(user_id: int):
    return _one("SELECT * FROM users WHERE user_id = ?", (user_id,))


def user_counts(user_id: int) -> dict:
    return {
        "confessions": _one("SELECT COUNT(*) FROM confessions WHERE user_id = ? AND status != 'deleted'",
                            (user_id,))[0],
        "posted": _one("SELECT COUNT(*) FROM confessions WHERE user_id = ? AND status = 'approved'",
                       (user_id,))[0],
        "received": _one("SELECT COUNT(*) FROM messages WHERE recipient_id = ? AND reply_to IS NULL",
                         (user_id,))[0],
    }


def is_banned(user_id: int) -> bool:
    row = _one("SELECT banned FROM users WHERE user_id = ?", (user_id,))
    return bool(row and row["banned"])


def set_ban(user_id: int, banned: bool) -> None:
    add_user(user_id)
    _run("UPDATE users SET banned = ? WHERE user_id = ?", (int(banned), user_id))


def is_paused(user_id: int) -> bool:
    row = _one("SELECT inbox_paused FROM users WHERE user_id = ?", (user_id,))
    return bool(row and row["inbox_paused"])


def set_paused(user_id: int, paused: bool) -> None:
    add_user(user_id)
    _run("UPDATE users SET inbox_paused = ? WHERE user_id = ?", (int(paused), user_id))


# ---------------------------------------------------------------- confessions

def add_confession(user_id: int, text: str, mood: str | None = None) -> int:
    return _run(
        "INSERT INTO confessions(user_id, text, mood, created_at) VALUES (?, ?, ?, ?)",
        (user_id, text, mood, now()),
    ).lastrowid


def get_confession(cid: int):
    return _one("SELECT * FROM confessions WHERE id = ?", (cid,))


def last_confession_time(user_id: int) -> int | None:
    row = _one(
        "SELECT MAX(created_at) AS t FROM confessions WHERE user_id = ? AND status != 'deleted'",
        (user_id,),
    )
    return row["t"] if row else None


def set_admin_msg(cid: int, msg_id: int) -> None:
    _run("UPDATE confessions SET admin_msg_id = ? WHERE id = ?", (msg_id, cid))


def reserve_approval(cid: int) -> int | None:
    """Mark a pending confession approved and give it the next public number.
    Returns the number, or None if it wasn't pending (e.g. two admins clicked at once)."""
    with _lock:
        row = _conn.execute("SELECT status FROM confessions WHERE id = ?", (cid,)).fetchone()
        if not row or row["status"] != "pending":
            return None
        no = _conn.execute("SELECT COALESCE(MAX(public_no), 0) + 1 FROM confessions").fetchone()[0]
        _conn.execute(
            "UPDATE confessions SET status = 'approved', public_no = ? WHERE id = ?", (no, cid)
        )
        _conn.commit()
        return no


def revert_approval(cid: int) -> None:
    _run("UPDATE confessions SET status = 'pending', public_no = NULL WHERE id = ?", (cid,))


def set_channel_msg(cid: int, msg_id: int) -> None:
    _run("UPDATE confessions SET channel_msg_id = ? WHERE id = ?", (msg_id, cid))


def set_status(cid: int, status: str, only_from: tuple[str, ...] | None = None) -> bool:
    """Change status. If only_from is given, only change it when the current status is in it."""
    if only_from:
        marks = ",".join("?" * len(only_from))
        cur = _run(
            f"UPDATE confessions SET status = ? WHERE id = ? AND status IN ({marks})",
            (status, cid, *only_from),
        )
    else:
        cur = _run("UPDATE confessions SET status = ? WHERE id = ?", (status, cid))
    return cur.rowcount > 0


def approved_count(mood: str | None = None) -> int:
    if mood:
        return _one("SELECT COUNT(*) FROM confessions WHERE status = 'approved' AND mood = ?",
                    (mood,))[0]
    return _one("SELECT COUNT(*) FROM confessions WHERE status = 'approved'")[0]


def approved_at(offset: int, mood: str | None = None):
    """Approved confession number `offset` counting from the newest (0 = newest)."""
    if mood:
        return _one("SELECT * FROM confessions WHERE status = 'approved' AND mood = ? "
                    "ORDER BY public_no DESC LIMIT 1 OFFSET ?", (mood, offset))
    return _one("SELECT * FROM confessions WHERE status = 'approved' "
                "ORDER BY public_no DESC LIMIT 1 OFFSET ?", (offset,))


def random_approved():
    return _one("SELECT * FROM confessions WHERE status = 'approved' ORDER BY RANDOM() LIMIT 1")


def latest(limit: int = 5):
    return _all(
        "SELECT * FROM confessions WHERE status = 'approved' ORDER BY public_no DESC LIMIT ?",
        (limit,),
    )


def search(query: str, limit: int = 8):
    q = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return _all(
        "SELECT * FROM confessions WHERE status = 'approved' AND text LIKE ? ESCAPE '\\' "
        "ORDER BY public_no DESC LIMIT ?",
        (f"%{q}%", limit),
    )


def user_confessions(user_id: int, limit: int = 10):
    return _all(
        "SELECT * FROM confessions WHERE user_id = ? AND status != 'deleted' "
        "ORDER BY id DESC LIMIT ?",
        (user_id, limit),
    )


def add_report(cid: int, reporter_id: int) -> bool:
    """True if this is a new report, False if this user already reported it."""
    cur = _run(
        "INSERT OR IGNORE INTO reports(confession_id, reporter_id, created_at) VALUES (?, ?, ?)",
        (cid, reporter_id, now()),
    )
    return cur.rowcount > 0


def report_count(cid: int) -> int:
    return _one("SELECT COUNT(*) FROM reports WHERE confession_id = ?", (cid,))[0]


# ---------------------------------------------------------------- anonymous links

def _new_code() -> str:
    while True:
        code = secrets.token_urlsafe(6)  # 8 chars, unguessable
        if code.startswith("cr-"):       # reserved for "reply to confession" deep links
            continue
        if not _one("SELECT 1 FROM links WHERE code = ?", (code,)):
            return code


def get_or_create_link(owner_id: int) -> str:
    row = _one("SELECT code FROM links WHERE owner_id = ? AND active = 1", (owner_id,))
    if row:
        return row["code"]
    code = _new_code()
    _run("INSERT INTO links(code, owner_id, created_at) VALUES (?, ?, ?)", (code, owner_id, now()))
    return code


def reset_link(owner_id: int) -> str:
    _run("UPDATE links SET active = 0 WHERE owner_id = ?", (owner_id,))
    return get_or_create_link(owner_id)


def link_owner(code: str) -> int | None:
    row = _one("SELECT owner_id FROM links WHERE code = ? AND active = 1", (code,))
    return row["owner_id"] if row else None


# ---------------------------------------------------------------- anonymous messages

def add_message(sender_id: int, recipient_id: int, text: str, reply_to: int | None = None,
                confession_id: int | None = None) -> int:
    return _run(
        "INSERT INTO messages(sender_id, recipient_id, text, reply_to, confession_id, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (sender_id, recipient_id, text, reply_to, confession_id, now()),
    ).lastrowid


def set_delivered(mid: int, msg_id: int) -> None:
    _run("UPDATE messages SET delivered_msg_id = ? WHERE id = ?", (msg_id, mid))


def mark_unsent(mid: int) -> bool:
    return _run("UPDATE messages SET unsent = 1 WHERE id = ? AND unsent = 0", (mid,)).rowcount > 0


def get_message(mid: int):
    return _one("SELECT * FROM messages WHERE id = ?", (mid,))


def count_recent_messages(sender_id: int, recipient_id: int, since: int) -> int:
    return _one(
        "SELECT COUNT(*) FROM messages WHERE sender_id = ? AND recipient_id = ? AND created_at >= ?",
        (sender_id, recipient_id, since),
    )[0]


def mark_reported(mid: int) -> bool:
    return _run("UPDATE messages SET reported = 1 WHERE id = ? AND reported = 0", (mid,)).rowcount > 0


def block(blocker_id: int, blocked_id: int) -> None:
    _run("INSERT OR IGNORE INTO blocks VALUES (?, ?)", (blocker_id, blocked_id))


def unblock(blocker_id: int, blocked_id: int) -> None:
    _run("DELETE FROM blocks WHERE blocker_id = ? AND blocked_id = ?", (blocker_id, blocked_id))


def is_blocked(blocker_id: int, blocked_id: int) -> bool:
    return bool(_one("SELECT 1 FROM blocks WHERE blocker_id = ? AND blocked_id = ?",
                     (blocker_id, blocked_id)))


# ---------------------------------------------------------------- stats

def stats() -> dict:
    s = {
        "users": _one("SELECT COUNT(*) FROM users")[0],
        "banned": _one("SELECT COUNT(*) FROM users WHERE banned = 1")[0],
        "links": _one("SELECT COUNT(*) FROM links WHERE active = 1")[0],
        "messages": _one("SELECT COUNT(*) FROM messages")[0],
        "messages_24h": _one("SELECT COUNT(*) FROM messages WHERE created_at >= ?",
                             (now() - 86400,))[0],
    }
    for row in _all("SELECT status, COUNT(*) AS n FROM confessions GROUP BY status"):
        s[f"conf_{row['status']}"] = row["n"]
    return s
