"""Confession moods. Keys are stored in the database — don't rename a key once it's in use;
you can freely change the emoji/label or add new ones."""

MOODS = {
    "love": ("💘", "Love"),
    "crush": ("😳", "Crush"),
    "heartbreak": ("💔", "Heartbreak"),
    "funny": ("😂", "Funny"),
    "regret": ("😔", "Regret"),
    "secret": ("🤫", "Secret"),
    "rant": ("😤", "Rant"),
    "college": ("🎓", "College"),
    "other": ("✨", "Other"),
}


def label(key: str | None) -> str:
    emoji, name = MOODS.get(key or "", ("", ""))
    return f"{emoji} {name}" if name else ""


def hashtag(key: str | None) -> str:
    return f"#{key}" if key in MOODS else ""
