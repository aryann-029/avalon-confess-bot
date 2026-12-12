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

**Access levels**

| Who | Sees |
|---|---|
| **Owner** (`OWNER_ID`) | Everything, in 4 private log groups: who sent every message (name, @username, ID), recipient, conversation ID, full text, the actual photos/videos, consent, /link, blocks, reports, moderation. Owner-only commands: `/botstats`, `/backup`, `/whois`, `/convo`, `/checklogs`, `/logqueue` (answer only in your DM with the bot or inside the log groups). |
| **Moderators** (`MOD_IDS`) | Mod group only: confession text with IDs like `c42`/`m17`, approve/reject/ban. Never identities; never private chats (unless the owner sets `MODS_SEE_REPORTED_MESSAGES=true`, and even then without identities). |
| **Users** | Never anyone else's identity (unless that person chooses `/link`). |

Users are told this in `/privacy` (identity hidden from users and moderators; the owner can see
who sent what and review content). **If you change what's stored or shown, update
`texts.PRIVACY` / `texts.PRIVACY_DETAILS`** so the bot never claims more than it does.

**Owner logs** (one group per kind; only meaningful activity, never /start, menus or browsing):

| Variable | What goes there |
|---|---|
| `LOG_CONFESSIONS_ID` | confession submissions (author identity + text), deletions |
| `LOG_INBOX_ID` | every anonymous message/reply with sender, recipient, conversation ID, time and full text; the actual photos/videos; media consent requested/accepted/declined/withdrawn; /link shares; blocks; unsends |
| `LOG_MOD_ID` | moderation actions and reports (with identities and the reported content/media) |
| `LOG_SYSTEM_ID` | errors, log-delivery problems |

Logs go through an outbox table first and are retried (with back-off, honouring Telegram
flood limits) until delivered, so nothing is silently lost. Each log group must contain only
you and the bot: the bot checks this at startup and with `/checklogs`.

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
logs.py              owner-only log chats
wordlists.py         game words + dictionary
handlers/
  router.py          lets modules plug into the menu, /start links and text input
  core.py            step 1 – /start, menu, /help, /rules, /cancel, /id, ban gatekeeper
  confess.py         step 2 – /confess, moderation queue, channel posts, reports
  browse.py          step 3 – /random, /latest, /search, /mine, /delete
  anon.py            step 4 – /mylink, /resetlink, /pause, anonymous messages & replies
  admin.py           step 5 – /stats, /ban, /unban
  owner.py           owner-only tools, backups
  games.py           step 6 – group games, falling stars, /top, /groups
```

The git history has one commit per step, so you can read the project in the order it was built.

## Commands

| Users | | Moderators (in the admin group or DM) | |
|---|---|---|---|
| `/start` | menu (also `/ping` to check the bot is awake) | `/stats` | numbers |
| `/confess` | new confession | `/ban c42` | ban author of confession ID 42 |
| `/random` `/latest` | read | `/ban m17` | ban sender of message m17 (owner can also use a user ID) |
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

## Group games

Add the bot to a group (in @BotFather: `/setjoingroups` → Enable, and either make the bot a group
admin or `/setprivacy` → Disable so it can see guesses), then `/games`.

| Command | What |
|---|---|
| `/moonword` `/moon` `/word` (`4` or `5`) | 🌙 Wordle-style, the whole group guesses, 6 tries each, +4/+5 |
| `/chain [seconds]` | 🔗 Letter Chain: lobby → turns, words start with the last letter, timeouts knock you out, +1 per word, +3 winner |
| `/scramble [rounds]` | ✨ Starlight Scramble rounds on demand, +2 before the hint, +1 after |
| (automatic) | 🌠 Falling stars: a scrambled word drops every 30–60 min in groups active in the last 2 h; fades after 10 min; +3. Admins: `/drops on/off` |
| `/top` | 🏆 this group's leaderboard, with a 🌍 World button (in DMs: world) |
| `/stardust` | your ✨ Stardust here and everywhere, and world rank |
| `/groups` | 10 most active groups in the last 24 h (private groups are never named, except to the owner in DM) |
| `/stopgame` | stop the current game (starter or group admin) |

Wins earn **✨ Stardust** (rename with `CURRENCY` / `CURRENCY_EMOJI`): `/stardust` shows yours (here,
everywhere, world rank). Leaderboards show players' names as Telegram links. Games, leaderboards and
falling stars use original aurora picture cards from `assets/` (re-draw them with `tools/make_cards.py`).

Guesses are checked against `assets/words.txt.gz` (~100k English words from Hunspell en_US, plus
British spellings); answers come from hand-picked calm lists in `wordlists.py`.
Only message *counts* per group per hour are stored (for `/groups` and drops), never content.
Games never write to the owner logs.

## Backups

Railway only backs up volumes on the Pro plan, so the bot backs itself up: every
`BACKUP_EVERY_HOURS` hours (default 24) it sends a consistent copy of the database to the
owner's private chat, and `/backup` sends one on demand. To restore, upload the `.db` file to
the volume at `DB_PATH` (e.g. `/data/avalon.db`) and restart. The file contains everything —
keep it private.

## Tests

```bash
python tests/test_bot.py
```
Runs the real handlers against a fake Telegram (no token or network needed): owner logging,
access control, log reliability, media consent, /link, and regression of the main flows.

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
