"""All user-facing text in one place, so it's easy to edit the bot's voice."""

WELCOME = (
    "🌙 <b>Welcome to Avalon</b>\n"
    "Say what you can't say out loud.\n\n"
    "🤫 <b>Confess</b> — post anonymously to the Avalon channel (after a quick review)\n"
    "🔗 <b>My link</b> — get a secret link; anyone who opens it can message you anonymously\n\n"
    "🔒 Your name is never shown to anyone — not other users, not the people you message, "
    "not the moderators. The bot keeps your Telegram ID only so you can manage your posts "
    "and so abusers can be banned."
)

RULES = (
    "📜 <b>Avalon rules</b>\n\n"
    "1. No names, usernames, photos or details that identify real people.\n"
    "2. No harassment, bullying, threats or hate.\n"
    "3. No explicit sexual content.\n"
    "4. No phone numbers, addresses or other personal info.\n"
    "5. No spam, ads or links.\n\n"
    "Breaking the rules gets your post rejected or you banned. "
    "Reported messages are shown to the moderators."
)

HELP = (
    "❓ <b>Commands</b>\n\n"
    "<b>Confessions</b>\n"
    "/confess — post an anonymous confession\n"
    "/random — a random confession\n"
    "/latest — newest confessions\n"
    "/search <i>word</i> — search confessions\n"
    "/mine — your confessions\n"
    "/delete — delete one of your confessions\n\n"
    "<b>Anonymous inbox</b>\n"
    "/mylink — your anonymous message link\n"
    "/resetlink — new link (old one stops working)\n"
    "/pause — pause or resume your inbox\n\n"
    "/rules — rules\n"
    "/cancel — cancel what you're doing"
)

CONFESS_PROMPT = (
    "🤫 <b>Write your confession</b>\n\n"
    "Send it as one message ({min}–{max} characters).\n"
    "Don't name or identify real people — it'll be rejected."
)

ANON_PROMPT = (
    "✉️ <b>Send an anonymous message</b>\n\n"
    "Type your message below. They will <b>not</b> see who you are.\n"
    "Be kind — they can block and report you."
)

MYLINK = (
    "🔗 <b>Your anonymous link</b>\n\n"
    "{link}\n\n"
    "Share it on your story, bio or in groups. Anyone who opens it can send you a message "
    "without you seeing who they are. You can reply, block or report each message.\n\n"
    "Inbox: {status}"
)
