import itertools
import re
import threading
import time

from .errors import TelegramError, bad_request
from .models import FakeChat, FakeUser

TOKEN_RE = re.compile(r"^(\d+):[\w-]+$")


class FakeTelegram:
    def __init__(self, token="123456:TEST-TOKEN", username="test_bot", first_name="Test Bot"):
        m = TOKEN_RE.match(token)
        if not m:
            raise ValueError("токен должен быть вида 123456:ABC")
        self.token = token
        self.bot = {
            "id": int(m.group(1)),
            "is_bot": True,
            "first_name": first_name,
            "username": username,
            "can_join_groups": True,
            "can_read_all_group_messages": False,
            "supports_inline_queries": False,
        }
        self.calls = []
        self.chats = {}
        self.users = {}
        self.updates = []
        self._lock = threading.RLock()
        self._update_ids = itertools.count(1)
        self._user_ids = itertools.count(1001)
        self._message_ids = {}

    # --- то, чем пользуется тест ---

    def user(self, first_name="Тест", username=None, language_code="ru", user_id=None):
        with self._lock:
            uid = user_id or next(self._user_ids)
            u = FakeUser(self, uid, first_name, username=username, language_code=language_code)
            self.users[uid] = u
            self.chats[uid] = u.chat
            return u

    def user_message(self, user, text, chat=None):
        chat = chat or user.chat
        with self._lock:
            msg = {
                "message_id": self._next_message_id(chat),
                "from": user.to_dict(),
                "chat": chat.to_dict(),
                "date": int(time.time()),
                "text": text,
            }
            chat.messages.append(msg)
            return self.push_update({"message": msg})

    def push_update(self, payload):
        """Положить сырое обновление в очередь getUpdates."""
        with self._lock:
            update = {"update_id": next(self._update_ids), **payload}
            self.updates.append(update)
            return update

    # --- вызов методов ---

    def call(self, method, params=None):
        """Вызвать метод как будто через api.telegram.org. Возвращает dict ответа."""
        params = dict(params or {})
        with self._lock:
            self.calls.append((method, params))
        # телега не смотрит на регистр: getMe, getme и GETME - одно и то же
        handler = self._methods().get(method.lower())
        if handler is None:
            return TelegramError(404, "Not Found").to_response()
        try:
            with self._lock:
                result = handler(params)
        except TelegramError as e:
            return e.to_response()
        return {"ok": True, "result": result}

    def _methods(self):
        return {
            name[3:].replace("_", ""): getattr(self, name)
            for name in dir(self)
            if name.startswith("_m_")
        }

    def _next_message_id(self, chat):
        n = self._message_ids.get(chat.id, 0) + 1
        self._message_ids[chat.id] = n
        return n

    def _m_get_me(self, p):
        return dict(self.bot)

    def _m_get_updates(self, p):
        offset = _int(p.get("offset"), 0)
        limit = min(max(_int(p.get("limit"), 100), 1), 100)
        if offset:
            # как в телеге: всё, что меньше offset, считается прочитанным и удаляется
            self.updates = [u for u in self.updates if u["update_id"] >= offset]
        return self.updates[:limit]


def _int(value, default=None):
    if value is None or value == "":
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        raise bad_request(f"invalid integer value: {value!r}")
