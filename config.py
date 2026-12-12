"""All settings come from environment variables (Railway Variables, or a local .env file)."""
import os

from dotenv import load_dotenv

load_dotenv()


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise SystemExit(f"Missing required environment variable: {name} (see .env.example)")
    return value


def _chat_id(value: str):
    """'-1001234567890' -> int, '@mychannel' -> str."""
    return int(value) if value.lstrip("-").isdigit() else value


BOT_TOKEN = _required("BOT_TOKEN")

# Telegram user IDs of moderators, comma separated: "123,456"
def _ids(name: str) -> set[int]:
    return {int(x) for x in os.getenv(name, "").replace(" ", "").split(",") if x}


# Access levels
#   OWNER_ID  — the bot owner: full logs, identities, conversations, owner-only commands.
#               If unset and ADMIN_IDS holds exactly one ID, that person is the owner.
#   MOD_IDS / ADMIN_IDS — moderators: approve/reject/ban, never see identities or private chats.
_admin_ids = _ids("ADMIN_IDS")
OWNER_ID = int(os.getenv("OWNER_ID", "").strip() or 0) or (next(iter(_admin_ids)) if len(_admin_ids) == 1 else 0)
ADMIN_IDS = _admin_ids | _ids("MOD_IDS") | ({OWNER_ID} if OWNER_ID else set())

# Moderators only see the content of a reported PRIVATE message/photo if the owner allows it.
MODS_SEE_REPORTED_MESSAGES = os.getenv("MODS_SEE_REPORTED_MESSAGES", "false").lower() in ("1", "true", "yes")

# Timestamps in logs (minutes from UTC; 330 = India)
LOG_TZ_OFFSET_MIN = int(os.getenv("LOG_TZ_OFFSET_MIN", "330"))

# Private group where confessions wait for approval and reports arrive
ADMIN_CHAT_ID = _chat_id(_required("ADMIN_CHAT_ID"))

# Public channel where approved confessions are posted (@username or -100... id)
CHANNEL_ID = _chat_id(_required("CHANNEL_ID"))

# On Railway, point this at a volume (e.g. /data/avalon.db) or the DB is wiped on every deploy
DB_PATH = os.getenv("DB_PATH", "avalon.db")

def _optional_chat(name: str):
    value = os.getenv(name, "").strip()
    return _chat_id(value) if value else None


# Logs: set LOG_CHAT_ID to send every log to one group/channel, and optionally
# override single kinds with LOG_CONFESSIONS_ID / LOG_INBOX_ID / LOG_MOD_ID / LOG_SYSTEM_ID.
LOG_CHAT_ID = _optional_chat("LOG_CHAT_ID")
LOG_TARGETS = {
    kind: _optional_chat(f"LOG_{kind.upper()}_ID") or LOG_CHAT_ID
    for kind in ("confessions", "inbox", "mod", "system")
}

CONFESS_COOLDOWN =int(os.getenv("CONFESS_COOLDOWN_MIN", "10")) * 60   # seconds
ANON_PER_HOUR = int(os.getenv("ANON_PER_HOUR", "5"))                   # per sender, per person
REPORT_THRESHOLD = int(os.getenv("REPORT_THRESHOLD", "10"))            # alert mods again at N reports

# Official community group shown in /help, e.g. @AvalonCommunity. Leave unset to hide the section.
COMMUNITY_GROUP = os.getenv("COMMUNITY_GROUP", "").strip()
if COMMUNITY_GROUP and not COMMUNITY_GROUP.startswith("@"):
    COMMUNITY_GROUP = "@" + COMMUNITY_GROUP

# Automatic database backup sent to the owner's DM every N hours (0 = off)
BACKUP_EVERY_HOURS = int(os.getenv("BACKUP_EVERY_HOURS", "24"))

# Game currency (rename freely)
CURRENCY = os.getenv("CURRENCY", "Stardust")
CURRENCY_EMOJI = os.getenv("CURRENCY_EMOJI", "✨")

MIN_LEN = 10
MAX_LEN = 1000
