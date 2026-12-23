"""Fake Telegram layer so the real handlers can run without network access."""
import os, sys, types, sqlite3
from unittest.mock import MagicMock, AsyncMock

def setup(db_path, old_schema_sql=None, **env):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if os.path.exists(db_path): os.remove(db_path)
    if old_schema_sql:
        c = sqlite3.connect(db_path); c.executescript(old_schema_sql); c.commit(); c.close()
    os.environ.update({**dict(BOT_TOKEN="123:secret", ADMIN_IDS="1", ADMIN_CHAT_ID="-100999",
                               CHANNEL_ID="@chan", DB_PATH=db_path), **env})
    tg = types.ModuleType("telegram")
    class Btn:
        def __init__(self, text, callback_data=None, url=None, style=None, api_kwargs=None):
            self.text, self.cb, self.url, self.style = text, callback_data, url, style
    class Markup:
        def __init__(self, rows): self.rows = rows
        def cbs(self): return [b.cb for r in self.rows for b in r]
        def urls(self): return [b.url for r in self.rows for b in r if b.url]
    for n in ["Update","BotCommand","BotCommandScopeAllPrivateChats","BotCommandScopeAllGroupChats","BotCommandScopeChat","LinkPreviewOptions"]: setattr(tg, n, MagicMock())
    tg.InlineKeyboardButton, tg.InlineKeyboardMarkup = Btn, Markup
    const = types.ModuleType("telegram.constants")
    const.ParseMode = types.SimpleNamespace(HTML="HTML"); const.ChatType = types.SimpleNamespace(PRIVATE="private")
    err = types.ModuleType("telegram.error")
    class TelegramError(Exception): pass
    class NetworkError(TelegramError): pass
    class BadRequest(NetworkError): pass          # same hierarchy as python-telegram-bot
    class RetryAfter(TelegramError):
        def __init__(self, retry_after): super().__init__("flood"); self.retry_after = retry_after
    class Forbidden(TelegramError): pass
    err.TelegramError, err.BadRequest, err.RetryAfter, err.NetworkError = TelegramError, BadRequest, RetryAfter, NetworkError
    err.Forbidden = Forbidden
    ext = types.ModuleType("telegram.ext")
    class Stop(Exception): pass
    ext.ApplicationHandlerStop = Stop
    for n in ["CallbackQueryHandler","CommandHandler","MessageHandler","TypeHandler","Application","filters","ChatMemberHandler"]:
        setattr(ext, n, MagicMock())
    ext.ContextTypes = types.SimpleNamespace(DEFAULT_TYPE=object)
    sys.modules.update({"telegram": tg, "telegram.constants": const, "telegram.error": err, "telegram.ext": ext})
    return types.SimpleNamespace(Stop=Stop, TelegramError=TelegramError)


class World:
    """Records every message the bot sends, per chat."""
    def __init__(self, core):
        self.core = core; self.sent = []; self.screens = []; self.ctxs = {}; self.n = 1000
        self.dead = set()          # chats that refuse messages (stopped bot / bot removed)
        self.groups = {}           # chat_id -> dict(username, members, admins)
        self.documents = []        # (chat, filename, bytes, caption)
        self.group_admins = {}     # chat_id -> {user ids}
        self.chat_datas = {}       # chat_id -> chat_data dict (shared by everyone in that chat)
        w = self
        class Bot:
            username = "AvalonConfessBot"
            async def send_message(self, chat, text, **kw): return w._out(chat, "text", text, kw)
            async def send_photo(self, chat, file_id, caption=None, **kw): return w._out(chat, "photo", caption, kw, file_id)
            async def send_video(self, chat, file_id, caption=None, **kw): return w._out(chat, "video", caption, kw, file_id)
            async def send_document(self, chat, f, filename=None, caption=None, **kw):
                data = f.read()
                w.documents.append((chat, filename, data, caption))
                return w._out(chat, "document", caption, kw)
            async def delete_message(self, chat, mid): w.sent.append((chat, "deleted", f"<deleted {mid}>", None, None))
            async def edit_message_text(self, text, chat_id=None, message_id=None, **k):
                w.sent.append((chat_id, "edited", text, None, message_id))
            async def edit_message_caption(self, chat_id=None, message_id=None, caption=None, **k):
                w.sent.append((chat_id, "edited", caption, None, message_id))
            async def get_me(self): return types.SimpleNamespace(id=999)
            async def get_chat(self, chat):
                return types.SimpleNamespace(id=chat, username=w.groups.get(chat, {}).get("username"))
            async def get_chat_member_count(self, chat): return w.groups.get(chat, {}).get("members", 2)
            async def get_chat_administrators(self, chat):
                return [types.SimpleNamespace(user=types.SimpleNamespace(id=i))
                        for i in w.groups.get(chat, {}).get("admins", [1, 999])]
            async def get_chat_member(self, chat, uid):
                return types.SimpleNamespace(status="administrator" if uid in w.group_admins.get(chat, ()) else "member")
        self.bot = Bot()
    def _out(self, chat, kind, text, kw, file_id=None):
        import telegram.error as E
        if chat in self.dead: raise E.TelegramError("Forbidden: bot was blocked by the user")
        self.n += 1; self.sent.append((chat, kind, text or "", kw.get("reply_markup"), file_id))
        if kind == "photo" and not isinstance(file_id, str):      # banner upload (file object)
            self.screens.append((chat, "banner", text or "", kw.get("reply_markup")))
            file_id = "BANNER_FILE_ID"
        elif kind == "photo" and file_id == "BANNER_FILE_ID":
            self.screens.append((chat, "banner", text or "", kw.get("reply_markup")))
        return types.SimpleNamespace(message_id=self.n, photo=[types.SimpleNamespace(file_id=file_id)])
    def ctx(self, uid, args=None):
        self.bot_data = getattr(self, "bot_data", {})
        c = self.ctxs.setdefault(uid, types.SimpleNamespace(user_data={}, bot=self.bot, bot_data=self.bot_data))
        c.args = args; return c
    def user(self, uid, username="auto"):
        return types.SimpleNamespace(id=uid, is_bot=False, first_name=f"U{uid}", full_name=f"User {uid}",
                                     username=(f"user{uid}" if username == "auto" else username))
    def _msg(self, uid, text=None, photo=None, video=None, caption=None):
        m = MagicMock(); m.text = text; m.caption = caption; m.reply_to_message = None
        m.photo = [types.SimpleNamespace(file_id=photo + "_small"), types.SimpleNamespace(file_id=photo)] if photo else []
        m.video = types.SimpleNamespace(file_id=video) if video else None
        async def rt(t, **kw):
            self.screens.append((uid, "new", t, kw.get("reply_markup")))
            sent = MagicMock()
            async def edit_text(t2, **kw2): self.screens.append((uid, "edit", t2, kw2.get("reply_markup")))
            sent.edit_text = edit_text
            return sent
        m.reply_text = rt; m.delete = AsyncMock(); return m
    def upd(self, uid, text=None, chat_id=None, username="auto", **media):
        m = self._msg(uid, text, **media)
        return types.SimpleNamespace(effective_user=self.user(uid, username), effective_message=m, message=m,
                                     callback_query=None,
                                     effective_chat=types.SimpleNamespace(type="private", id=chat_id or uid))
    def cbq(self, uid, data, username="auto", on_banner=False):
        q = MagicMock(); q.data = data; q.from_user = self.user(uid, username); q.message = self._msg(uid)
        if on_banner: q.message.photo = [types.SimpleNamespace(file_id="BANNER_FILE_ID")]
        q.message.text_html = "orig"; q.answer = AsyncMock(); q.edit_message_reply_markup = AsyncMock()
        async def edit(t, **kw): self.screens.append((uid, "edit", t, kw.get("reply_markup")))
        q.edit_message_text = edit
        async def edit_cap(caption=None, **kw): self.screens.append((uid, "edit", caption, kw.get("reply_markup")))
        q.edit_message_caption = edit_cap
        q.get_bot = lambda: self.bot
        def _frozen(_self, _v): raise AttributeError("Attribute `text` of class `Message` can't be set!")
        type(q.message).text = property(lambda _self: None, _frozen)   # like real Telegram Messages
        return types.SimpleNamespace(effective_user=q.from_user, effective_message=q.message, message=None,
                                     callback_query=q, effective_chat=types.SimpleNamespace(type="private", id=uid)), q
    async def gk(self, u, uid): await self.core.gatekeeper(u, self.ctx(uid))
    async def text(self, uid, t):
        u = self.upd(uid, t); await self.gk(u, uid); await self.core.text_input(u, self.ctx(uid))
    async def media(self, uid, **media):
        u = self.upd(uid, **media); await self.gk(u, uid); await self.core.non_text(u, self.ctx(uid))
    async def click(self, uid, data, fn, username="auto", on_banner=False):
        u, q = self.cbq(uid, data, username, on_banner); await self.gk(u, uid); await fn(u, self.ctx(uid)); return q
    async def cmd(self, uid, fn, args=None, chat_id=None, username="auto"):
        u = self.upd(uid, chat_id=chat_id, username=username); await self.gk(u, uid); await fn(u, self.ctx(uid, args)); return u
    # ---- group chats
    def gctx(self, uid, chat, args=None):
        c = self.ctx(uid, args)
        c.chat_data = self.chat_datas.setdefault(chat, {})
        return c
    def gupd(self, uid, chat, text=None):
        m = self._msg(uid, text)
        return types.SimpleNamespace(effective_user=self.user(uid), effective_message=m, message=m, callback_query=None,
                                     effective_chat=types.SimpleNamespace(type="supergroup", id=chat, title="Night Owls"))
    async def gtext(self, uid, chat, text):
        u = self.gupd(uid, chat, text); await self.gk(u, uid)
        import handlers.games as G; await G.group_text(u, self.gctx(uid, chat))
    async def gcmd(self, uid, chat, fn, args=None):
        u = self.gupd(uid, chat); await self.gk(u, uid); await fn(u, self.gctx(uid, chat, args))
    async def gclick(self, uid, chat, data, fn):
        u, q = self.cbq(uid, data)
        u.effective_chat = types.SimpleNamespace(type="supergroup", id=chat, title="Night Owls")
        await self.gk(u, uid); await fn(u, self.gctx(uid, chat)); return q
    def last(self): return self.screens[-1]
    def to(self, chat): return [s for s in self.sent if s[0] == chat]
    def alert(self, q): return q.answer.call_args[0][0] if q.answer.call_args and q.answer.call_args[0] else ""
