"""All user-facing text in one place, so it's easy to edit the bot's voice.

PRIVACY TEXT MUST MATCH THE CODE. Every claim below is backed by the implementation:
- names/usernames are not stored (db.add_user takes only the ID; old values are wiped on start)
- the mod group, channel and logs never show a Telegram identity (logs use anonymous u- codes)
- there is no moderator command that reveals who someone is
- inbox logs contain metadata only; message text/media reach moderators only when reported
If you change what is stored or shown, update PRIVACY and PRIVACY_DETAILS too.
"""

PRIVACY = (
    "🔒 <b>Your Privacy Matters</b>\n\n"
    "Your identity stays private. Other users and moderators cannot see who you are. Your "
    "messages are anonymous, and your personal identity is not displayed to recipients."
)

PRIVACY_DETAILS = (
    PRIVACY + "\n\n"
    "📄 <b>What Avalon keeps, and why</b>\n"
    "• <b>Your Telegram user ID</b> — so the bot can deliver replies, let you manage your posts, "
    "and make blocks and bans work. It's never shown to other users or moderators.\n"
    "• <b>Your confessions</b> — moderators read them before they're posted.\n"
    "• <b>Your anonymous messages, photos and videos</b> — so they can be delivered, replied to "
    "and unsent. Moderators only see one if the person who received it reports it.\n\n"
    "Avalon doesn't save your name or username. Your profile is only shared if you choose "
    "to with /link.\n\n"
    "<i>Deleting a confession or unsending a message removes it from the channel or their chat; "
    "the bot's own record of it stays in its database, which lives on the server that runs Avalon.</i>"
)

WELCOME = (
    "🌙 <b>Avalon</b>\n"
    "<i>Say what you can't say out loud.</i>\n\n"
    "🤫 <b>Confess</b> — post anonymously to the Avalon channel\n"
    "🔗 <b>My link</b> — let anyone send you anonymous messages\n"
    "📖 <b>Read</b> — browse confessions by mood, reply to their authors anonymously\n\n"
    "🔒 Your identity stays private — other users and moderators can't see who you are."
)

RULES = (
    "📜 <b>Avalon rules</b>\n\n"
    "1️⃣  No names, usernames, photos or details that identify real people\n"
    "2️⃣  No harassment, bullying, threats or hate\n"
    "3️⃣  No explicit sexual content\n"
    "4️⃣  No phone numbers, addresses or other personal info\n"
    "5️⃣  No spam, ads or links\n\n"
    "Breaking a rule gets your post rejected or you banned.\n\n"
    + PRIVACY + "\n<i>Details: /privacy</i>"
)

HELP = (
    "❓ <b>How Avalon works</b>\n\n"
    "<b>🤫 Confessions</b>\n"
    "Write a confession, pick a mood → a moderator reviews it → it's posted anonymously in the "
    "channel. Readers can tap 💌 <b>Reply to author</b> to message the writer anonymously.\n"
    "/confess · /latest · /random · /search · /mine · /delete\n\n"
    "<b>🔗 Anonymous chats</b>\n"
    "Share your link. Anyone who opens it can message you without you seeing who they are. "
    "In a chat you can send text, share 📸 photos and 🎬 videos (only delivered if the other "
    "person agrees), and use /link to show your Telegram profile if you want to. Reply, block "
    "or report any message, and ↩️ unsend within 48 hours.\n"
    "/mylink · /resetlink · /pause · /link\n\n"
    "/rules · /privacy · /cancel"
)

COMMUNITY = (
    "💬 <b>Avalon Community</b>\n"
    "Join our official group chat: {group}\n"
    "Chat with other members, connect with the community, and discuss confessions."
)

CONFESS_PROMPT = (
    "🤫 <b>New confession</b>\n\n"
    "Type it below as one message ({min}–{max} characters).\n\n"
    "💡 <i>Tips: no real names or details that identify someone — those get rejected.</i>"
)

ANON_REPLY_NOTE = "💌 Send your message anonymously. Your identity stays private."

CHAT_TIPS = (
    "<i>You can send text, 📸 photos or 🎬 videos (delivered only if they agree to receive media), "
    "or type /link to share your Telegram profile — only if you want to.</i>"
)

ANON_PROMPT = "✉️ <b>Anonymous message</b>\n\n" + ANON_REPLY_NOTE + "\n\n" + CHAT_TIPS

MEDIA_CONSENT_PROMPT = (
    "📸 <b>Someone wants to share {what} with you anonymously.</b>\n\n"
    "Are you comfortable receiving media?\n\n"
    "<i>Nothing is shown unless you say yes. You can stop media again anytime.</i>"
)

MEDIA_WAITING = (
    "📨 <b>Waiting for their OK</b>\n\n"
    "Photos and videos are only delivered once they agree to receive media. "
    "You'll get a message when they answer."
)

LINK_NO_CHAT = (
    "🔗 <b>No open chat</b>\n\n"
    "Open someone's link, reply to a confession's author, or tap 💬 Reply on a message first — "
    "then type /link."
)

LINK_NO_USERNAME = (
    "🔗 <b>No shareable profile</b>\n\n"
    "You don't have a public Telegram username, so there's no profile link to share. "
    "Set one in Telegram → Settings → Username, then try /link again."
)

LINK_CONFIRM = (
    "🔗 <b>Do you want to share your Telegram profile with this person?</b>\n\n"
    "Your profile will no longer be anonymous to them."
)

CONFESS_ANON_LINE = "🕊 anonymous"

MYLINK = (
    "🔗 <b>Your anonymous link</b>\n\n"
    "<code>{link}</code>\n\n"
    "Share it on your story, bio or in groups. Anyone who opens it can message you, "
    "and you'll never see who they are.\n\n"
    "📬 Messages received: <b>{received}</b>\n"
    "Inbox: {status}"
)
