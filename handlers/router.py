"""Tiny registry so each feature module can plug into the menu, deep links and text input
without the modules importing each other.

"State" = what the bot is waiting for from a user, e.g. ("confess",) or ("anon", owner_id).
"""

STATE_HANDLERS = {}   # state name -> async fn(update, context, text, *state_args)
MENU_ACTIONS = {}     # menu button key -> async fn(update, context)
DEEP_LINK = {"handler": None}  # async fn(update, context, code) for /start <code>
MEDIA = {"handler": None}      # async fn(update, context, state) for photos/videos in a chat


def on_state(name):
    def deco(fn):
        STATE_HANDLERS[name] = fn
        return fn
    return deco


def on_menu(key):
    def deco(fn):
        MENU_ACTIONS[key] = fn
        return fn
    return deco


def on_deep_link(fn):
    DEEP_LINK["handler"] = fn
    return fn


def on_media(fn):
    MEDIA["handler"] = fn
    return fn


def set_state(context, name, *args):
    context.user_data["state"] = (name, *args)


def get_state(context):
    return context.user_data.get("state")


def clear_state(context):
    context.user_data.pop("state", None)
