# 🌙 Avalon — anonymous confessions & anonymous inbox bot

Telegram bot: [@AvalonConfessBot](https://t.me/AvalonConfessBot)

**Features**

- Clean-card channel posts with mood, hashtags and 💌 Reply to author / 🤫 Confess / 🚩 Report
- Moods (💘 😳 💔 😂 😔 🤫 😤 🎓 ✨) picked when confessing; browse confessions by mood
- 💌 Reply to author: readers message a confession's writer anonymously (lands in their inbox)
- ↩️ Unsend: anonymous messages can be deleted from both sides within 48 hours
- 📸 Photos & 🎬 videos in anonymous chats, **only after the recipient agrees** (per conversation;
  either side can stop media again; requests expire after 24h; block/ban always win)
- 🔗 `/link`: voluntarily share your own Telegram profile with the person you're chatting with
- 💬 Community group in /help (set `COMMUNITY_GROUP=@YourGroup`; hidden until set)

**Two main parts**

1. **Confessions** — users send an anonymous confession → moderators approve it in a private
   group → it's posted to a public channel as `Confession #N`. Anyone can report a post; mods are
   alerted on the 1st report and again at 10. Posts are never removed automatically.
2. **Anonymous inbox** — every user gets a secret link (`t.me/AvalonConfessBot?start=xxxx`).
   Anyone who opens it can message them anonymously. The owner can reply (both stay
   anonymous), block, or report each message, pause the inbox, or reset the link.

**Privacy:** nobody using the bot — other users, moderators, or anyone reading the logs — is
shown who wrote a confession or sent a message.
- The bot stores only Telegram **user IDs** (needed for delivery, replies, /mine, blocks and bans).
  Names and usernames are not stored; older databases are wiped of them on startup.
- The mod group shows text with IDs like `c42` / `m17`. Logs show an anonymous code like
  `u-3f9a2c1b` (keyed hash of the user ID), so repeat abusers can be spotted and banned with
  `/ban u-3f9a2c1b` without anyone seeing who they are. There is no `/whois`.
- Inbox Logs hold metadata only (message number, type, status), never text or media.
  Moderators see a private message or photo only when its recipient reports it.
- `/privacy` tells users exactly what's kept. **If you change what's stored or shown, update
  `texts.PRIVACY` / `texts.PRIVACY_DETAILS` so the bot never claims more than it does.**
- Whoever runs the server can still read the database (user IDs, confessions, messages).

**Moderator logs** — everything is logged to one private chat (`LOG_CHAT_ID`) or split by kind:

| Variable | What goes there |
|---|---|
| `LOG_CONFESSIONS_ID` | every confession submitted (with the author's anonymous code), deletions |
| `LOG_INBOX_ID` | anonymous-chat activity: message numbers, type, status (no content, no identities) |
| `LOG_MOD_ID` | approvals, rejections, removals, reports, bans |
| `LOG_SYSTEM_ID` | new-user count, bot errors |

Any of these left empty falls back to `LOG_CHAT_ID`. Leave them all empty to turn logging off.
Add the bot to each log chat (as admin if it's a channel) and send `/id` there to get its ID.

## Project structure

```
main.py              starts the bot, registers every module
moods.py             confession moods (add/edit them here)
config.py            settings from environment variables
db.py                SQLite tables + all queries
texts.py             all user-facing text (edit the bot's voice here)
keyboards.py         all inline buttons
utils.py             formatting, in-place screens, safe send/delete helpers
logs.py              moderator log chats
handlers/
  router.py          lets modules plug into the menu, /start links and text input
  core.py            step 1 – /start, menu, /help, /rules, /cancel, /id, ban gatekeeper
  confess.py         step 2 – /confess, moderation queue, channel posts, reports
  browse.py          step 3 – /random, /latest, /search, /mine, /delete
  anon.py            step 4 – /mylink, /resetlink, /pause, anonymous messages & replies
  admin.py           step 5 – /stats, /ban, /unban
```

The git history has one commit per step, so you can read the project in the order it was built.

## Commands

| Users | | Moderators (in the admin group or DM) | |
|---|---|---|---|
| `/start` | menu | `/stats` | numbers |
| `/confess` | new confession | `/ban c42` | ban author of confession ID 42 |
| `/random` `/latest` | read | `/ban m17` | ban sender of message m17 (or `/ban u-3f9a2c1b`) |
| `/search word` | search | `/unban c42` | undo |
| `/mine` `/delete` | your posts | `/id` | show chat/user ID (setup) |
| `/mylink` `/resetlink` `/pause` | inbox | | |
| `/rules` `/help` `/cancel` | | | |

## Setup (one time)

1. **Bot** — already created with @BotFather. Keep the token secret. In BotFather run
   `/setjoingroups` → keep **Enabled** for now (needed to add it to the admin group), then
   disable it after step 3. Commands are set automatically when the bot starts.
2. **Channel** — create a public channel (e.g. `@AvalonConfessions`). Add the bot as **admin**
   with *Post*, *Edit* and *Delete messages* rights.
3. **Admin group** — create a private group for moderators, add the bot, and send `/id` there.
   The `Chat ID` (starts with `-100`) is your `ADMIN_CHAT_ID`. DM the bot `/id` to get your own
   user ID for `ADMIN_IDS`.
4. **Variables** — copy `.env.example` to `.env` and fill it in.

## Tests

```bash
python tests/test_bot.py
```
Runs the real handlers against a fake Telegram (no token or network needed): privacy and
data-access checks, media consent, /link, and regression of the main flows.

## Run locally

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

Only **one** copy of the bot can run at a time. Stop the local one before deploying, or
Telegram returns a `Conflict` error.

## Deploy on Railway

1. New Project → **Deploy from GitHub repo** → pick this repo.
2. **Variables** tab → add everything from `.env.example`, with `DB_PATH=/data/avalon.db`.
3. **Add a Volume** to the service, mount path `/data`.
   ⚠️ Without a volume the database is wiped on every redeploy.
4. Deploy. `railway.json` already sets the start command (`python main.py`).
   No public domain is needed (the bot uses polling).
5. Check **Deploy Logs** for `Avalon is running as @AvalonConfessBot`.

## Safety notes

- Rules ban naming real people, harassment, explicit content and personal info.
- Every confession is reviewed before posting; channel posts can be reported (one report per
  person per post, mods alerted only on the 1st and 10th report, removal is always a mod's decision).
- Anonymous messages can be blocked (the sender isn't told) and reported to moderators.
- Rate limits: one confession per 10 min, 20 anonymous messages per hour to the same person.
