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
    username     TEXT,                      -- owner-only (logs / owner commands)
    name         TEXT,                      -- owner-only (logs / owner commands)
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
    unsent       INTEGER NOT NULL DEFAULT 0,
    media_kind   TEXT,                      -- 'photo' / 'video' for media messages
    media_file_id TEXT                      -- Telegram file_id (the bot never downloads media)
);

-- media consent per conversation (= pair of users, stored low id / high id).
-- lo_ok = the lower-id user agreed to RECEIVE media from the other one, hi_ok likewise.
CREATE TABLE IF NOT EXISTS media_consent (
    user_lo INTEGER NOT NULL,
    user_hi INTEGER NOT NULL,
    lo_ok   INTEGER NOT NULL DEFAULT 0,
    hi_ok   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_lo, user_hi)
);

-- photos/videos waiting for the recipient's consent
-- status: pending -> delivered | declined | expired | failed | dropped
CREATE TABLE IF NOT EXISTS pending_media (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    sender_id     INTEGER NOT NULL,
    recipient_id  INTEGER NOT NULL,
    kind          TEXT    NOT NULL,
    file_id       TEXT    NOT NULL,
    caption       TEXT,
    reply_to      INTEGER,
    confession_id INTEGER,
    created_at    INTEGER NOT NULL,
    status        TEXT    NOT NULL DEFAULT 'pending',
    prompt_msg_id INTEGER
);
CREATE INDEX IF NOT EXISTS idx_pending_pair ON pending_media(sender_id, recipient_id, status);

-- one row per pair of users who have exchanged anything: gives each chat a short ID (C12)
CREATE TABLE IF NOT EXISTS conversations (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_lo    INTEGER NOT NULL,
    user_hi    INTEGER NOT NULL,
    created_at INTEGER NOT NULL,
    UNIQUE (user_lo, user_hi)
);

-- outbox for log messages: nothing is lost if Telegram fails, it's retried until delivered
-- status: pending -> sent | dead (after too many attempts; still kept here)
CREATE TABLE IF NOT EXISTS log_queue (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id    TEXT    NOT NULL,
    kind       TEXT    NOT NULL,
    text       TEXT    NOT NULL,
    media_kind TEXT,
    file_id    TEXT,
    created_at INTEGER NOT NULL,
    attempts   INTEGER NOT NULL DEFAULT 0,
    next_try   INTEGER NOT NULL,
    status     TEXT    NOT NULL DEFAULT 'pending',
    last_error TEXT
);
CREATE INDEX IF NOT EXISTS idx_logq ON log_queue(status, next_try);

CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);

-- every Stardust award, for today/week/month/year leaderboards (game_scores keeps all-time totals)
CREATE TABLE IF NOT EXISTS game_events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id    INTEGER NOT NULL,
    user_id    INTEGER NOT NULL,
    name       TEXT,
    game       TEXT    NOT NULL,
    points     INTEGER NOT NULL,
    win        INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_gev_time ON game_events(created_at);
CREATE INDEX IF NOT EXISTS idx_gev_chat ON game_events(chat_id, created_at);

-- personal stats per game
CREATE TABLE IF NOT EXISTS game_stats (
    user_id      INTEGER NOT NULL,
    game         TEXT    NOT NULL,
    played       INTEGER NOT NULL DEFAULT 0,
    wins         INTEGER NOT NULL DEFAULT 0,
    words        INTEGER NOT NULL DEFAULT 0,
    longest_word TEXT,
    cur_streak   INTEGER NOT NULL DEFAULT 0,
    best_streak  INTEGER NOT NULL DEFAULT 0,
    last_win_day TEXT,
    PRIMARY KEY (user_id, game)
);

-- /daily: one puzzle per day per person
CREATE TABLE IF NOT EXISTS daily_play (
    user_id INTEGER NOT NULL,
    day     TEXT    NOT NULL,
    guesses TEXT    NOT NULL DEFAULT '',
    done    INTEGER NOT NULL DEFAULT 0,
    won     INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, day)
);

-- /reqaddword
CREATE TABLE IF NOT EXISTS word_requests (
    word       TEXT PRIMARY KEY,
    user_id    INTEGER,
    status     TEXT NOT NULL DEFAULT 'pending',   -- pending | accepted | rejected
    reason     TEXT,
    created_at INTEGER NOT NULL
);

-- games running right now (so a restart can tell those groups their game was interrupted)
CREATE TABLE IF NOT EXISTS active_games (
    chat_id    INTEGER PRIMARY KEY,
    kind       TEXT NOT NULL,
    started_at INTEGER NOT NULL
);

-- groups the bot is in (for falling-star drops and /groups)
CREATE TABLE IF NOT EXISTS groups (
    chat_id     INTEGER PRIMARY KEY,
    title       TEXT,
    username    TEXT,
    added_at    INTEGER NOT NULL,
    last_active INTEGER,
    drops_on    INTEGER NOT NULL DEFAULT 1,
    next_drop   INTEGER,
    left_at     INTEGER
);
-- messages per group per hour (only counts, never content)
CREATE TABLE IF NOT EXISTS group_activity (
    chat_id INTEGER NOT NULL,
    hour    INTEGER NOT NULL,
    count   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (chat_id, hour)
);

-- group game leaderboard, separate per group
CREATE TABLE IF NOT EXISTS game_scores (
    chat_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    name    TEXT,
    points  INTEGER NOT NULL DEFAULT 0,
    wins    INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (chat_id, user_id)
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
    "users": (("username", "TEXT"), ("name", "TEXT"), ("last_seen", "INTEGER"), ("started_at", "INTEGER")),
    "confessions": (("mood", "TEXT"),),
    "groups": (("recent_words", "TEXT"),),
    "messages": (("confession_id", "INTEGER"), ("delivered_msg_id", "INTEGER"),
                 ("unsent", "INTEGER NOT NULL DEFAULT 0"), ("media_kind", "TEXT"),
                 ("media_file_id", "TEXT")),
}


def _migrate() -> None:
    """Add columns that newer versions need to a database created by an older version."""
    for table, columns in NEW_COLUMNS.items():
        have = {row["name"] for row in _conn.execute(f"PRAGMA table_info({table})")}
        for column, kind in columns:
            if column not in have:
                _conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
                if (table, column) == ("users", "started_at"):
                    # people already in the database aren't "new" — don't announce them all at once
                    _conn.execute("UPDATE users SET started_at = joined_at")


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
    """Register a user and refresh their name/username (owner-only data).
    Returns True the first time we see them."""
    with _lock:
        is_new = _conn.execute("INSERT OR IGNORE INTO users(user_id, joined_at) VALUES (?, ?)",
                               (user_id, now())).rowcount > 0
        if name is not None:
            _conn.execute("UPDATE users SET username = ?, name = ?, last_seen = ? WHERE user_id = ?",
                          (username, name, now(), user_id))
        _conn.commit()
        return is_new


def refresh_user(user_id: int, username: str | None, name: str | None) -> None:
    """Update the name of someone already known; never adds a new person (used in groups)."""
    _run("UPDATE users SET username = ?, name = ?, last_seen = ? WHERE user_id = ?",
         (username, name, now(), user_id))


def mark_started(user_id: int) -> bool:
    """True the first time this person uses the bot in private chat (not just a group game)."""
    return _run("UPDATE users SET started_at = ? WHERE user_id = ? AND started_at IS NULL",
                (now(), user_id)).rowcount > 0


def started_count() -> int:
    return _one("SELECT COUNT(*) FROM users WHERE started_at IS NOT NULL")[0]


def all_user_ids() -> list[int]:
    return [r[0] for r in _all("SELECT user_id FROM users")]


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


def pending_confessions(limit: int = 10):
    """Confessions still waiting for a moderator, oldest first."""
    return _all("SELECT * FROM confessions WHERE status = 'pending' ORDER BY id LIMIT ?", (limit,))


def count_pending_confessions() -> int:
    return _one("SELECT COUNT(*) FROM confessions WHERE status = 'pending'")[0]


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
                confession_id: int | None = None, media_kind: str | None = None,
                media_file_id: str | None = None) -> int:
    return _run(
        "INSERT INTO messages(sender_id, recipient_id, text, reply_to, confession_id, "
        "media_kind, media_file_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (sender_id, recipient_id, text, reply_to, confession_id, media_kind, media_file_id, now()),
    ).lastrowid


def last_message_between(a: int, b: int):
    return _one("SELECT * FROM messages WHERE ((sender_id = ? AND recipient_id = ?) OR "
                "(sender_id = ? AND recipient_id = ?)) AND unsent = 0 ORDER BY id DESC LIMIT 1",
                (a, b, b, a))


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


# ---------------------------------------------------------------- media consent

def _pair(a: int, b: int) -> tuple[int, int]:
    return (a, b) if a < b else (b, a)


def media_allowed(sender_id: int, recipient_id: int) -> bool:
    """Has the recipient agreed to receive media in this conversation?"""
    lo, hi = _pair(sender_id, recipient_id)
    row = _one("SELECT lo_ok, hi_ok FROM media_consent WHERE user_lo = ? AND user_hi = ?", (lo, hi))
    if not row:
        return False
    return bool(row["lo_ok"] if recipient_id == lo else row["hi_ok"])


def grant_media(recipient_id: int, sender_id: int) -> None:
    lo, hi = _pair(sender_id, recipient_id)
    col = "lo_ok" if recipient_id == lo else "hi_ok"
    with _lock:
        _conn.execute("INSERT OR IGNORE INTO media_consent(user_lo, user_hi) VALUES (?, ?)", (lo, hi))
        _conn.execute(f"UPDATE media_consent SET {col} = 1 WHERE user_lo = ? AND user_hi = ?", (lo, hi))
        _conn.commit()


def withdraw_media(a: int, b: int) -> None:
    """Either participant withdrawing stops media in BOTH directions."""
    lo, hi = _pair(a, b)
    _run("UPDATE media_consent SET lo_ok = 0, hi_ok = 0 WHERE user_lo = ? AND user_hi = ?", (lo, hi))


def add_pending_media(sender_id, recipient_id, kind, file_id, caption, reply_to, confession_id) -> int:
    return _run(
        "INSERT INTO pending_media(sender_id, recipient_id, kind, file_id, caption, reply_to, "
        "confession_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (sender_id, recipient_id, kind, file_id, caption, reply_to, confession_id, now()),
    ).lastrowid


def get_pending(pid: int):
    return _one("SELECT * FROM pending_media WHERE id = ?", (pid,))


def pending_between(sender_id: int, recipient_id: int):
    return _all("SELECT * FROM pending_media WHERE sender_id = ? AND recipient_id = ? "
                "AND status = 'pending' ORDER BY id", (sender_id, recipient_id))


def open_prompt(sender_id: int, recipient_id: int, since: int):
    """A consent prompt already shown to the recipient and still fresh."""
    return _one("SELECT * FROM pending_media WHERE sender_id = ? AND recipient_id = ? AND "
                "status = 'pending' AND prompt_msg_id IS NOT NULL AND created_at >= ? "
                "ORDER BY id LIMIT 1", (sender_id, recipient_id, since))


def set_prompt(pid: int, msg_id: int) -> None:
    _run("UPDATE pending_media SET prompt_msg_id = ? WHERE id = ?", (msg_id, pid))


def claim_pending(pid: int, new_status: str) -> bool:
    """Move one pending item to new_status exactly once (safe against double taps)."""
    return _run("UPDATE pending_media SET status = ? WHERE id = ? AND status = 'pending'",
                (new_status, pid)).rowcount > 0


def count_recent_pending(sender_id: int, recipient_id: int, since: int) -> int:
    return _one("SELECT COUNT(*) FROM pending_media WHERE sender_id = ? AND recipient_id = ? "
                "AND created_at >= ? AND status != 'delivered'", (sender_id, recipient_id, since))[0]


# ---------------------------------------------------------------- conversations (owner-only mapping)

def conversation_id(a: int, b: int) -> int:
    lo, hi = _pair(a, b)
    with _lock:
        _conn.execute("INSERT OR IGNORE INTO conversations(user_lo, user_hi, created_at) VALUES (?, ?, ?)",
                      (lo, hi, now()))
        _conn.commit()
        return _conn.execute("SELECT id FROM conversations WHERE user_lo = ? AND user_hi = ?",
                             (lo, hi)).fetchone()[0]


def get_conversation(conv_id: int):
    return _one("SELECT * FROM conversations WHERE id = ?", (conv_id,))


def conversation_messages(a: int, b: int, limit: int = 20):
    rows = _all("SELECT * FROM messages WHERE (sender_id = ? AND recipient_id = ?) OR "
                "(sender_id = ? AND recipient_id = ?) ORDER BY id DESC LIMIT ?", (a, b, b, a, limit))
    return list(reversed(rows))


# ---------------------------------------------------------------- log outbox

def enqueue_log(chat_id, kind: str, text: str, media_kind=None, file_id=None) -> int:
    return _run("INSERT INTO log_queue(chat_id, kind, text, media_kind, file_id, created_at, next_try) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (str(chat_id), kind, text, media_kind, file_id, now(), now())).lastrowid


def get_log(qid: int):
    return _one("SELECT * FROM log_queue WHERE id = ?", (qid,))


def due_logs(limit: int = 20):
    return _all("SELECT * FROM log_queue WHERE status = 'pending' AND next_try <= ? ORDER BY id LIMIT ?",
                (now(), limit))


def log_sent(qid: int) -> None:
    _run("UPDATE log_queue SET status = 'sent', attempts = attempts + 1, text = '', "
         "file_id = NULL WHERE id = ?", (qid,))


def log_failed(qid: int, delay: int, error: str, max_attempts: int) -> int:
    with _lock:
        _conn.execute("UPDATE log_queue SET attempts = attempts + 1, next_try = ?, last_error = ? WHERE id = ?",
                      (now() + delay, error[:300], qid))
        _conn.execute("UPDATE log_queue SET status = 'dead' WHERE id = ? AND attempts >= ?", (qid, max_attempts))
        _conn.commit()
        return _conn.execute("SELECT attempts FROM log_queue WHERE id = ?", (qid,)).fetchone()[0]


def log_queue_stats() -> dict:
    return {r["status"]: r["n"] for r in _all("SELECT status, COUNT(*) AS n FROM log_queue GROUP BY status")}


def revive_dead_logs() -> int:
    return _run("UPDATE log_queue SET status = 'pending', attempts = 0, next_try = ? WHERE status = 'dead'",
                (now(),)).rowcount


# ---------------------------------------------------------------- group games

def add_game_points(chat_id: int, user_id: int, name: str, points: int, win: bool = False,
                    game: str = "misc") -> None:
    """The ONE place Stardust is awarded: all-time totals + a dated event for period boards."""
    with _lock:
        _conn.execute("INSERT INTO game_scores(chat_id, user_id, name, points, wins) VALUES (?, ?, ?, ?, ?) "
                      "ON CONFLICT(chat_id, user_id) DO UPDATE SET name = excluded.name, "
                      "points = points + excluded.points, wins = wins + excluded.wins",
                      (chat_id, user_id, name, points, int(win)))
        _conn.execute("INSERT INTO game_events(chat_id, user_id, name, game, points, win, created_at) "
                      "VALUES (?, ?, ?, ?, ?, ?, ?)", (chat_id, user_id, name, game, points, int(win), now()))
        _conn.commit()


PERIOD_DAYS = {"today": 1, "week": 7, "month": 30, "year": 365}


def _period_start(period: str) -> int:
    """Start of the period in IST: today = since local midnight, week/month/year = rolling."""
    ist = 330 * 60
    if period == "today":
        return ((now() + ist) // 86400) * 86400 - ist
    return now() - PERIOD_DAYS.get(period, 0) * 86400


def period_leaderboard(scope: str, period: str, chat_id: int | None, game: str | None = None, limit: int = 10):
    if period == "all" and not game:
        return game_leaderboard(chat_id, limit) if scope == "group" else world_leaderboard(limit)
    where, args = ["created_at >= ?"], [_period_start(period) if period != "all" else 0]
    if scope == "group":
        where.append("chat_id = ?"); args.append(chat_id)
    if game:
        where.append("game = ?"); args.append(game)
    return _all(f"SELECT user_id, MAX(name) AS name, SUM(points) AS points, SUM(win) AS wins FROM game_events "
                f"WHERE {' AND '.join(where)} GROUP BY user_id HAVING SUM(points) > 0 "
                f"ORDER BY points DESC, wins DESC LIMIT ?", (*args, limit))


def user_period_score(user_id: int, scope: str, period: str, chat_id: int | None) -> dict:
    where, args = ["user_id = ?", "created_at >= ?"], [user_id, _period_start(period) if period != "all" else 0]
    if scope == "group":
        where.append("chat_id = ?"); args.append(chat_id)
    row = _one(f"SELECT COALESCE(SUM(points),0) AS p, COALESCE(SUM(win),0) AS w FROM game_events "
               f"WHERE {' AND '.join(where)}", args)
    return {"points": row["p"], "wins": row["w"]}


def record_game(user_id: int, game: str, won: bool = False, words: int = 0, longest: str | None = None,
                played: bool = True) -> None:
    """Personal stats per game. Win streak = consecutive games won."""
    with _lock:
        _conn.execute("INSERT OR IGNORE INTO game_stats(user_id, game) VALUES (?, ?)", (user_id, game))
        row = _conn.execute("SELECT * FROM game_stats WHERE user_id = ? AND game = ?", (user_id, game)).fetchone()
        cur = row["cur_streak"] + 1 if won else (0 if played else row["cur_streak"])
        best = max(row["best_streak"], cur)
        longest_word = row["longest_word"] or ""
        if longest and len(longest) > len(longest_word):
            longest_word = longest
        _conn.execute("UPDATE game_stats SET played = played + ?, wins = wins + ?, words = words + ?, "
                      "longest_word = ?, cur_streak = ?, best_streak = ? WHERE user_id = ? AND game = ?",
                      (int(played), int(won), words, longest_word or None, cur, best, user_id, game))
        _conn.commit()


def user_game_stats(user_id: int):
    return _all("SELECT * FROM game_stats WHERE user_id = ? ORDER BY game", (user_id,))


# ---- /daily
def daily_get(user_id: int, day: str):
    return _one("SELECT * FROM daily_play WHERE user_id = ? AND day = ?", (user_id, day))


def daily_save(user_id: int, day: str, guesses: list[str], done: bool, won: bool) -> None:
    _run("INSERT INTO daily_play(user_id, day, guesses, done, won) VALUES (?, ?, ?, ?, ?) "
         "ON CONFLICT(user_id, day) DO UPDATE SET guesses = excluded.guesses, done = excluded.done, "
         "won = excluded.won", (user_id, day, ",".join(guesses), int(done), int(won)))


def daily_finish_streak(user_id: int, day: str, won: bool) -> tuple[int, int]:
    """Daily streak: +1 if yesterday was also won, reset to 0 on a loss."""
    import datetime as _dt
    with _lock:
        _conn.execute("INSERT OR IGNORE INTO game_stats(user_id, game) VALUES (?, 'daily')", (user_id,))
        row = _conn.execute("SELECT * FROM game_stats WHERE user_id = ? AND game = 'daily'", (user_id,)).fetchone()
        yesterday = (_dt.date.fromisoformat(day) - _dt.timedelta(days=1)).isoformat()
        if won:
            cur = row["cur_streak"] + 1 if row["last_win_day"] == yesterday else 1
        else:
            cur = 0
        best = max(row["best_streak"], cur)
        _conn.execute("UPDATE game_stats SET played = played + 1, wins = wins + ?, cur_streak = ?, best_streak = ?, "
                      "last_win_day = CASE WHEN ? THEN ? ELSE last_win_day END WHERE user_id = ? AND game = 'daily'",
                      (int(won), cur, best, int(won), day, user_id))
        _conn.commit()
        return cur, best


# ---- word requests
def word_request_status(word: str):
    return _one("SELECT * FROM word_requests WHERE word = ?", (word,))


def word_requests_since(user_id: int, since: int) -> int:
    return _one("SELECT COUNT(*) FROM word_requests WHERE user_id = ? AND created_at >= ?", (user_id, since))[0]


def add_word_request(word: str, user_id: int) -> None:
    _run("INSERT OR IGNORE INTO word_requests(word, user_id, created_at) VALUES (?, ?, ?)", (word, user_id, now()))


def decide_word(word: str, accept: bool, reason: str | None = None) -> None:
    _run("INSERT INTO word_requests(word, status, reason, created_at) VALUES (?, ?, ?, ?) "
         "ON CONFLICT(word) DO UPDATE SET status = excluded.status, reason = excluded.reason",
         (word, "accepted" if accept else "rejected", reason, now()))


def approved_words() -> list[str]:
    return [r[0] for r in _all("SELECT word FROM word_requests WHERE status = 'accepted'")]


# ---- running games (restart safety)
def game_started(chat_id: int, kind: str) -> None:
    _run("INSERT OR REPLACE INTO active_games(chat_id, kind, started_at) VALUES (?, ?, ?)", (chat_id, kind, now()))


def game_ended(chat_id: int) -> None:
    _run("DELETE FROM active_games WHERE chat_id = ?", (chat_id,))


def interrupted_games():
    rows = _all("SELECT * FROM active_games")
    _run("DELETE FROM active_games")
    return rows


# ---- scramble: don't repeat words in a group
def recent_words(chat_id: int) -> list[str]:
    row = _one("SELECT recent_words FROM groups WHERE chat_id = ?", (chat_id,))
    return (row["recent_words"] or "").split(",") if row and row["recent_words"] else []


def push_recent_word(chat_id: int, word: str, keep: int = 400) -> None:
    words = [w for w in recent_words(chat_id) if w and w != word][-(keep - 1):] + [word]
    _run("UPDATE groups SET recent_words = ? WHERE chat_id = ?", (",".join(words), chat_id))


def world_leaderboard(limit: int = 10):
    return _all("SELECT user_id, SUM(points) AS points, SUM(wins) AS wins, "
                "(SELECT name FROM game_scores g2 WHERE g2.user_id = g.user_id ORDER BY rowid DESC LIMIT 1) AS name "
                "FROM game_scores g GROUP BY user_id HAVING SUM(points) > 0 OR SUM(wins) > 0 "
                "ORDER BY points DESC, wins DESC LIMIT ?", (limit,))


def stardust(user_id: int, chat_id: int | None = None) -> dict:
    total = _one("SELECT COALESCE(SUM(points), 0) AS p, COALESCE(SUM(wins), 0) AS w FROM game_scores "
                 "WHERE user_id = ?", (user_id,))
    rank = _one("SELECT COUNT(*) + 1 FROM (SELECT user_id, SUM(points) AS p FROM game_scores GROUP BY user_id) "
                "WHERE p > ?", (total["p"],))[0]
    here = _one("SELECT points, wins FROM game_scores WHERE chat_id = ? AND user_id = ?",
                (chat_id, user_id)) if chat_id else None
    return {"total": total["p"], "wins": total["w"], "world_rank": rank,
            "here": here["points"] if here else 0}


def touch_group(chat_id: int, title: str | None, username: str | None, count_message: bool = True) -> None:
    hour = now() // 3600
    with _lock:
        _conn.execute("INSERT OR IGNORE INTO groups(chat_id, added_at) VALUES (?, ?)", (chat_id, now()))
        _conn.execute("UPDATE groups SET title = ?, username = ?, left_at = NULL"
                      + (", last_active = ?" if count_message else "") + " WHERE chat_id = ?",
                      (title, username, now(), chat_id) if count_message else (title, username, chat_id))
        if count_message:
            _conn.execute("INSERT INTO group_activity(chat_id, hour, count) VALUES (?, ?, 1) "
                          "ON CONFLICT(chat_id, hour) DO UPDATE SET count = count + 1", (chat_id, hour))
        _conn.commit()


def group_left(chat_id: int) -> None:
    _run("UPDATE groups SET left_at = ? WHERE chat_id = ?", (now(), chat_id))


def get_group(chat_id: int):
    return _one("SELECT * FROM groups WHERE chat_id = ?", (chat_id,))


def set_drops(chat_id: int, on: bool) -> None:
    _run("UPDATE groups SET drops_on = ?, next_drop = NULL WHERE chat_id = ?", (int(on), chat_id))


def set_next_drop(chat_id: int, when: int) -> None:
    _run("UPDATE groups SET next_drop = ? WHERE chat_id = ?", (when, chat_id))


def groups_for_drops(active_since: int):
    """Groups with drops on, bot still inside, and someone talking recently."""
    return _all("SELECT * FROM groups WHERE drops_on = 1 AND left_at IS NULL AND last_active >= ?",
                (active_since,))


def most_active_groups(hours: int = 24, limit: int = 10):
    since = now() // 3600 - hours
    return _all("SELECT g.chat_id, g.title, g.username, SUM(a.count) AS messages FROM group_activity a "
                "JOIN groups g ON g.chat_id = a.chat_id WHERE a.hour > ? AND g.left_at IS NULL "
                "GROUP BY a.chat_id ORDER BY messages DESC LIMIT ?", (since, limit))


def game_leaderboard(chat_id: int, limit: int = 10):
    return _all("SELECT user_id, name, points, wins FROM game_scores WHERE chat_id = ? AND (points > 0 OR wins > 0) "
                "ORDER BY points DESC, wins DESC LIMIT ?", (chat_id, limit))


# ---------------------------------------------------------------- meta + backups

def get_meta(key: str, default=None):
    row = _one("SELECT value FROM meta WHERE key = ?", (key,))
    return row["value"] if row else default


def set_meta(key: str, value) -> None:
    _run("INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
         (key, str(value)))


def snapshot(path: str) -> int:
    """Consistent copy of the whole database (safe while the bot is running). Returns bytes."""
    with _lock:
        dest = sqlite3.connect(path)
        _conn.backup(dest)
        dest.close()
    return os.path.getsize(path)


def owner_stats() -> dict:
    day, week = now() - 86400, now() - 7 * 86400
    one = lambda sql, p=(): _one(sql, p)[0]
    return {
        "users": one("SELECT COUNT(*) FROM users WHERE started_at IS NOT NULL"),
        "group_only": one("SELECT COUNT(*) FROM users WHERE started_at IS NULL"),
        "new_24h": one("SELECT COUNT(*) FROM users WHERE started_at >= ?", (day,)),
        "active_24h": one("SELECT COUNT(*) FROM users WHERE last_seen >= ?", (day,)),
        "active_7d": one("SELECT COUNT(*) FROM users WHERE last_seen >= ?", (week,)),
        "banned": one("SELECT COUNT(*) FROM users WHERE banned = 1"),
        "conf": {r["status"]: r["n"] for r in _all("SELECT status, COUNT(*) AS n FROM confessions GROUP BY status")},
        "conf_24h": one("SELECT COUNT(*) FROM confessions WHERE created_at >= ?", (day,)),
        "conf_reports": one("SELECT COUNT(*) FROM reports"),
        "links": one("SELECT COUNT(*) FROM links WHERE active = 1"),
        "conversations": one("SELECT COUNT(*) FROM conversations"),
        "messages": one("SELECT COUNT(*) FROM messages"),
        "messages_24h": one("SELECT COUNT(*) FROM messages WHERE created_at >= ?", (day,)),
        "media": one("SELECT COUNT(*) FROM messages WHERE media_kind IS NOT NULL"),
        "media_waiting": one("SELECT COUNT(*) FROM pending_media WHERE status = 'pending'"),
        "media_declined": one("SELECT COUNT(*) FROM pending_media WHERE status = 'declined'"),
        "msg_reports": one("SELECT COUNT(*) FROM messages WHERE reported = 1"),
        "unsent": one("SELECT COUNT(*) FROM messages WHERE unsent = 1"),
        "blocks": one("SELECT COUNT(*) FROM blocks"),
        "db_bytes": os.path.getsize(config.DB_PATH) if os.path.exists(config.DB_PATH) else 0,
    }


# ---------------------------------------------------------------- stats

def stats() -> dict:
    s = {
        "users": _one("SELECT COUNT(*) FROM users WHERE started_at IS NOT NULL")[0],
        "banned": _one("SELECT COUNT(*) FROM users WHERE banned = 1")[0],
        "links": _one("SELECT COUNT(*) FROM links WHERE active = 1")[0],
        "messages": _one("SELECT COUNT(*) FROM messages")[0],
        "messages_24h": _one("SELECT COUNT(*) FROM messages WHERE created_at >= ?",
                             (now() - 86400,))[0],
    }
    for row in _all("SELECT status, COUNT(*) AS n FROM confessions GROUP BY status"):
        s[f"conf_{row['status']}"] = row["n"]
    return s
