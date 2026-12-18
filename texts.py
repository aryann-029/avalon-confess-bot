"""All user-facing text in one place, so it's easy to edit the bot's voice.

PRIVACY TEXT MUST MATCH THE CODE. What the code actually does:
- other users never see who you are (unless you choose /link)
- moderators never see identities or private chats (mod group shows text + c42/m17 only;
  reported private messages reach moderators only if the owner sets MODS_SEE_REPORTED_MESSAGES)
- the OWNER's private log groups contain identities, full messages and photos/videos
- Telegram ID, username and display name are stored (for people who open the bot; in groups only
  game scores with first names, and per-hour message COUNTS — never group message text)
PRIVACY_DETAILS says this plainly. If you change what is stored or shown, update it.
Never claim "nobody can read your messages", "messages are never stored" or similar.
"""

PRIVACY = (
    "🔒 <b>Your Privacy Matters</b>\n\n"
    "Your identity is hidden from other users and moderators. The people you message don't "
    "see who you are, unless you choose to share your profile with /link."
)

PRIVACY_DETAILS = (
    PRIVACY + "\n\n"
    "📄 <b>What Avalon keeps</b>\n"
    "• Your Telegram account (ID, username, name), so messages, replies, blocks and bans work\n"
    "• Your confessions, messages, photos and videos, so they can be delivered, replied to "
    "and unsent\n"
    "• In groups: your game scores and first name for the leaderboards. Avalon reads group "
    "messages to check answers, but only keeps how many messages a group sends per hour\n\n"
    "👤 <b>Who can see what</b>\n"
    "• Other users: never who you are\n"
    "• Moderators: never who you are, and not your private messages\n"
    "• The Avalon owner: who sent what, and messages and media, to keep everyone safe\n\n"
    "<i>Deleting or unsending removes it from the channel or their chat; "
    "the bot keeps its own record.</i>"
)

WELCOME = (
    "🌙 <b>Welcome to Avalon</b>\n"
    "<i>a quiet place for unsaid words</i>\n\n"
    "Set down what you've been carrying —\n"
    "gently, and without a name.\n\n"
    "🕊 <b>Confess</b> · share it with the night\n"
    "💌 <b>My link</b> · let others reach you\n"
    "📖 <b>Read</b> · you're not alone"
)
WELCOME_INBOX = "\n\n💌 <i>{n} message(s) have found you so far</i>"
WELCOME_FOOT = "\n\n🔒 <i>Hidden from other users and moderators</i>"

MORE = "✨ <b>More</b>\n\n<i>Everything else lives here.</i>"

RULES = (
    "📜 <b>A few gentle rules</b>\n\n"
    "🤍 Be kind — no bullying, threats or hate\n"
    "🙈 Keep others anonymous — no names or details\n"
    "🔞 No explicit content\n"
    "📵 No numbers, addresses or links\n"
    "🚫 No spam or ads\n\n"
    "<i>Posts that break these are declined; repeated harm leads to a ban.</i>\n\n"
    "🔒 Hidden from other users and moderators · /privacy"
)

HELP = (
    "❓ <b>How Avalon works</b>\n\n"
    "🕊 <b>Confess</b>\n"
    "Write it, pick a mood, and after a gentle review it's posted anonymously. "
    "Others can reply to you without knowing who you are.\n\n"
    "💌 <b>Your link</b>\n"
    "Share it anywhere — people can write to you without a name. Reply, block, report "
    "or unsend anytime. Photos and videos only arrive if you say yes, and /link shares "
    "your profile only if you choose.\n\n"
    "🎲 <b>Group games</b>\n"
    "Add Avalon to a group and type /games — WordSeek, Word Chain and Scramble.\n\n"
    "<i>/confess · /latest · /mylink · /link · /games · /privacy</i>"
)

COMMUNITY = (
    "💬 <b>Avalon Community</b>\n"
    "Join our official group chat: {group}\n"
    "Chat with other members, connect with the community, and discuss confessions."
)

CONFESS_PROMPT = (
    "🕊 <b>Take a breath</b>\n\n"
    "Write what's on your heart, in one message ({min}–{max} characters).\n\n"
    "<i>Please keep others anonymous — no names or details that point to someone.</i>"
)

ANON_REPLY_NOTE = "💌 Send your message anonymously — they won't see who you are."

CHAT_TIPS = (
    "<i>Text, a photo or a video (only delivered if they agree) — "
    "or /link if you'd like to share your profile.</i>"
)

ANON_PROMPT = "💌 <b>Write your message</b>\n\n" + ANON_REPLY_NOTE + "\n\n" + CHAT_TIPS

MEDIA_CONSENT_PROMPT = (
    "📸 <b>Someone wants to share {what} with you anonymously.</b>\n\n"
    "Are you comfortable receiving media?\n\n"
    "<i>Nothing is shown unless you say yes, and you can stop it anytime.</i>"
)

MEDIA_WAITING = (
    "🕊 <b>Waiting for their OK</b>\n\n"
    "Photos and videos only arrive once they agree. I'll let you know when they answer."
)

LINK_NO_CHAT = (
    "🔗 <b>No open chat yet</b>\n\n"
    "Open someone's link, reply to a confession, or tap 💬 Reply on a message — then /link."
)

LINK_NO_USERNAME = (
    "🔗 <b>No profile to share</b>\n\n"
    "You don't have a public Telegram username, so there's no link to send. "
    "Add one in Telegram → Settings → Username, then try /link again."
)

LINK_CONFIRM = (
    "🔗 <b>Do you want to share your Telegram profile with this person?</b>\n\n"
    "Your profile will no longer be anonymous to them."
)

CONFESS_ANON_LINE = "🕊 anonymous"

MYLINK = (
    "💌 <b>Your link</b>\n\n"
    "<code>{link}</code>\n\n"
    "Share it anywhere — people can write to you without a name.\n\n"
    "📬 {received} received · inbox {status}"
)
