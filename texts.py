"""All user-facing text in one place, so it's easy to edit the bot's voice.

PRIVACY TEXT MUST MATCH THE CODE. What the code actually does:
- other users never see who you are (unless you choose /link)
- moderators never see identities or private chats (mod group shows text + c42/m17 only;
  reported private messages reach moderators only if the owner sets MODS_SEE_REPORTED_MESSAGES)
- the OWNER's private log groups contain identities, full messages and photos/videos
- Telegram ID, username and display name are stored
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
    "📄 <b>What Avalon keeps, and who can see it</b>\n"
    "• <b>Your Telegram account</b> (ID, username, display name) is stored so the bot can deliver "
    "messages and replies, let you manage your posts, and make blocks and bans work.\n"
    "• <b>Confessions, anonymous messages, photos and videos</b> are stored so they can be "
    "delivered, replied to and unsent. Moderators read confessions before posting them.\n\n"
    "👤 <b>Who can see what</b>\n"
    "• Other users: never who you are.\n"
    "• Moderators: never who you are, and not your private messages.\n"
    "• The Avalon owner: can see who sent what and review messages, photos and videos, "
    "to keep the community safe and deal with abuse.\n\n"
    "<i>Deleting a confession or unsending a message removes it from the channel or their chat; "
    "the bot keeps its own record.</i>"
)

WELCOME = (
    "🌙 <b>Avalon</b>\n"
    "<i>Say what you can't say out loud.</i>\n\n"
    "🤫 <b>Confess</b> — post anonymously to the Avalon channel\n"
    "🔗 <b>My link</b> — let anyone send you anonymous messages\n"
    "📖 <b>Read</b> — browse confessions by mood, reply to their authors anonymously\n\n"
    "🔒 Your identity is hidden from other users and moderators."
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

ANON_REPLY_NOTE = "💌 Send your message anonymously — they won't see who you are."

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
