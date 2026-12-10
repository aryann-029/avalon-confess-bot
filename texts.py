"""All user-facing text in one place, so it's easy to edit the bot's voice."""

WELCOME = (
    "🌙 <b>Avalon</b>\n"
    "<i>Say what you can't say out loud.</i>\n\n"
    "🤫 <b>Confess</b> — post anonymously to the Avalon channel\n"
    "🔗 <b>My link</b> — let anyone send you anonymous messages\n"
    "📖 <b>Read</b> — browse confessions by mood, reply to their authors anonymously\n\n"
    "🔒 Nobody sees who you are — not other users, not moderators. Only the Avalon admin can, to stop harassment."
)

RULES = (
    "📜 <b>Avalon rules</b>\n\n"
    "1️⃣  No names, usernames, photos or details that identify real people\n"
    "2️⃣  No harassment, bullying, threats or hate\n"
    "3️⃣  No explicit sexual content\n"
    "4️⃣  No phone numbers, addresses or other personal info\n"
    "5️⃣  No spam, ads or links\n\n"
    "Breaking a rule gets your post rejected or you banned.\n\n"
    "🛡 <b>Privacy:</b> other users and moderators never see who you are. For safety, every "
    "confession and anonymous message is logged, and the Avalon admin can see who sent it."
)

HELP = (
    "❓ <b>How Avalon works</b>\n\n"
    "<b>🤫 Confessions</b>\n"
    "Write a confession, pick a mood → a moderator reviews it → it's posted anonymously in the "
    "channel. Readers can tap 💌 <b>Reply to author</b> to message the writer anonymously.\n"
    "/confess · /latest · /random · /search · /mine · /delete\n\n"
    "<b>🔗 Anonymous inbox</b>\n"
    "Share your link. Anyone who opens it can message you without you seeing who they are. "
    "Reply, block or report any message. Sent something by mistake? ↩️ Unsend it within 48 hours.\n"
    "/mylink · /resetlink · /pause\n\n"
    "/rules · /cancel"
)

CONFESS_PROMPT = (
    "🤫 <b>New confession</b>\n\n"
    "Type it below as one message ({min}–{max} characters).\n\n"
    "💡 <i>Tips: no real names or details that identify someone — those get rejected.</i>"
)

ANON_PROMPT = (
    "✉️ <b>Anonymous message</b>\n\n"
    "Type your message below. The person will <b>not</b> see who you are.\n\n"
    "<i>Be kind — they can block and report you, and the Avalon admin can see who sent it.</i>"
)

MYLINK = (
    "🔗 <b>Your anonymous link</b>\n\n"
    "<code>{link}</code>\n\n"
    "Share it on your story, bio or in groups. Anyone who opens it can message you, "
    "and you'll never see who they are.\n\n"
    "📬 Messages received: <b>{received}</b>\n"
    "Inbox: {status}"
)
