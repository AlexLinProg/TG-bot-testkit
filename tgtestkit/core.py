import copy
import itertools
import json
import re
import threading
import time

from .checks import check_markup, check_text
from .entities import parse_entities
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
        self._cond = threading.Condition(self._lock)
        self._update_ids = itertools.count(1)
        self._user_ids = itertools.count(1001)
        self._message_ids = {}
        self._failures = []
        self.sent = []  # всё, что отправил бот, по порядку
        self.edits = []
        self.callback_queries = {}  # id -> ответ бота (None, пока не ответил)
        self._query_ids = itertools.count(1)
        self.deleted = []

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
            entities = parse_entities(text)
            if entities:
                msg["entities"] = entities
            chat.messages.append(msg)
            return self.push_update({"message": msg})

    def user_press(self, user, message, button):
        with self._lock:
            chat = self.chats.get(message["chat"]["id"])
            current = chat and self._find_message(chat, message["message_id"])
            if current is None:
                raise ValueError("сообщение уже удалено или не из этого чата")
            rows = (current.get("reply_markup") or {}).get("inline_keyboard") or []
            found = None
            for row in rows:
                for b in row:
                    if button in (b.get("text"), b.get("callback_data")):
                        found = b
                        break
                if found:
                    break
            if found is None:
                labels = [b.get("text") for row in rows for b in row]
                raise ValueError(f"нет кнопки {button!r}, есть: {labels}")
            if "callback_data" not in found:
                raise ValueError(f"кнопка {button!r} без callback_data, бот её нажатие не получит")
            query_id = str(next(self._query_ids))
            self.callback_queries[query_id] = None
            return self.push_update(
                {
                    "callback_query": {
                        "id": query_id,
                        "from": user.to_dict(),
                        "message": copy.deepcopy(current),
                        "chat_instance": str(chat.id),
                        "data": found["callback_data"],
                    }
                }
            )

    def set_blocked(self, user, blocked):
        with self._lock:
            if user.blocked == blocked:
                return None
            user.blocked = blocked
            old, new = ("member", "kicked") if blocked else ("kicked", "member")
            # телега в этот момент присылает боту my_chat_member, многие боты по нему чистят базу
            return self.push_update(
                {
                    "my_chat_member": {
                        "chat": user.chat.to_dict(),
                        "from": user.to_dict(),
                        "date": int(time.time()),
                        "old_chat_member": {"user": self._bot_user(), "status": old},
                        "new_chat_member": {"user": self._bot_user(), "status": new, **({"until_date": 0} if blocked else {})},
                    }
                }
            )

    def push_update(self, payload):
        """Положить сырое обновление в очередь getUpdates."""
        with self._lock:
            update = {"update_id": next(self._update_ids), **payload}
            self.updates.append(update)
            self._cond.notify_all()
            return update

    def fail_next(self, method, code=500, description="Internal Server Error", times=1, parameters=None):
        """Следующие times вызовов method вернут ошибку. Удобно проверять, как бот переживает сбои."""
        with self._lock:
            self._failures.append([method.lower(), TelegramError(code, description, parameters), times])

    def flood(self, method="sendMessage", retry_after=5, times=1):
        """Флуд-контроль: 429 с retry_after, как при слишком частой отправке."""
        self.fail_next(
            method,
            429,
            f"Too Many Requests: retry after {retry_after}",
            times=times,
            parameters={"retry_after": retry_after},
        )

    def chat(self, chat_id):
        chat = self.chats.get(_int(chat_id))
        if chat is None:
            raise KeyError(f"нет чата {chat_id}")
        return chat

    def transport(self):
        """httpx-транспорт: httpx.Client(transport=tg.transport())."""
        from .transport import FakeTransport

        return FakeTransport(self)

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
                self._maybe_fail(method.lower())
                result = handler(params)
        except TelegramError as e:
            return e.to_response()
        # копия, чтобы бот не мог случайно поменять наше состояние
        return {"ok": True, "result": copy.deepcopy(result)}

    def _maybe_fail(self, method):
        for item in self._failures:
            if item[0] == method:
                item[2] -= 1
                if item[2] <= 0:
                    self._failures.remove(item)
                raise item[1]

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

    def _get_chat(self, p):
        if "chat_id" not in p:
            raise bad_request("chat_id is empty")
        chat_id = p["chat_id"]
        if isinstance(chat_id, str) and chat_id.startswith("@"):
            for chat in self.chats.values():
                if chat.username and "@" + chat.username.lower() == chat_id.lower():
                    return chat
            raise bad_request("chat not found")
        chat = self.chats.get(_int(chat_id))
        if chat is None:
            raise bad_request("chat not found")
        user = self.users.get(chat.id)
        if chat.type == "private" and user is not None and user.blocked:
            raise TelegramError(403, "Forbidden: bot was blocked by the user")
        return chat

    def _bot_message(self, chat, p, **content):
        markup = _json(p.get("reply_markup"))
        check_markup(markup)
        msg = {
            "message_id": self._next_message_id(chat),
            "from": self._bot_user(),
            "chat": chat.to_dict(),
            "date": int(time.time()),
            **content,
        }
        if markup:
            msg["reply_markup"] = markup
        reply_to = _int(p.get("reply_to_message_id"))
        if reply_to is None:
            reply_to = _int((_json(p.get("reply_parameters")) or {}).get("message_id"))
        if reply_to is not None:
            original = next((m for m in chat.messages if m["message_id"] == reply_to), None)
            if original is not None:
                msg["reply_to_message"] = original
        chat.messages.append(msg)
        chat.replies.append(msg)
        self.sent.append(msg)
        self._cond.notify_all()
        return msg

    def _m_send_message(self, p):
        chat = self._get_chat(p)
        text = p.get("text")
        if text is None or str(text).strip() == "":
            raise bad_request("message text is empty")
        check_text(str(text), p.get("parse_mode"))
        return self._bot_message(chat, p, text=str(text))

    def _find_message(self, chat, message_id):
        for msg in chat.messages:
            if msg["message_id"] == message_id:
                return msg
        return None

    def _editable(self, p):
        if p.get("inline_message_id"):
            raise bad_request("inline messages are not supported yet")
        chat = self._get_chat(p)
        message_id = _int(p.get("message_id"))
        if message_id is None:
            raise bad_request("message identifier is not specified")
        msg = self._find_message(chat, message_id)
        if msg is None:
            raise bad_request("message to edit not found")
        if msg["from"]["id"] != self.bot["id"]:
            raise bad_request("message can't be edited")
        return msg

    def _apply_edit(self, msg, **changes):
        markup = changes.pop("reply_markup", None)
        check_markup(markup)
        new = dict(msg, **changes)
        if markup:
            new["reply_markup"] = markup
        else:
            new.pop("reply_markup", None)
        if new == msg:
            raise bad_request(
                "message is not modified: specified new message content and reply markup are exactly "
                "the same as a current content and reply markup of the message"
            )
        msg.clear()
        msg.update(new)
        msg["edit_date"] = int(time.time())
        self.edits.append(copy.deepcopy(msg))
        return msg

    def _m_edit_message_text(self, p):
        msg = self._editable(p)
        text = p.get("text")
        if text is None or str(text).strip() == "":
            raise bad_request("message text is empty")
        if "text" not in msg:
            raise bad_request("there is no text in the message to edit")
        check_text(str(text), p.get("parse_mode"))
        return self._apply_edit(msg, text=str(text), reply_markup=_json(p.get("reply_markup")))

    def _m_edit_message_reply_markup(self, p):
        msg = self._editable(p)
        return self._apply_edit(msg, reply_markup=_json(p.get("reply_markup")))

    def _m_delete_message(self, p):
        chat = self._get_chat(p)
        msg = self._find_message(chat, _int(p.get("message_id")))
        if msg is None:
            raise bad_request("message to delete not found")
        chat.messages.remove(msg)
        self.deleted.append(msg)
        return True

    def _m_answer_callback_query(self, p):
        query_id = str(p.get("callback_query_id", ""))
        if query_id not in self.callback_queries or self.callback_queries[query_id] is not None:
            raise bad_request("query is too old and response timeout expired or query ID is invalid")
        self.callback_queries[query_id] = {
            "text": p.get("text"),
            "show_alert": str(p.get("show_alert", "")).lower() in ("1", "true"),
            "url": p.get("url"),
        }
        return True

    def _bot_user(self):
        return {k: self.bot[k] for k in ("id", "is_bot", "first_name", "username")}

    def _m_get_me(self, p):
        return dict(self.bot)

    def _m_get_updates(self, p):
        offset = _int(p.get("offset"), 0)
        limit = min(max(_int(p.get("limit"), 100), 1), 100)
        if offset:
            # как в телеге: всё, что меньше offset, считается прочитанным и удаляется
            self.updates = [u for u in self.updates if u["update_id"] >= offset]
        return self.updates[:limit]


def _json(value):
    # из form-data и query приходят строки, из json - уже объекты
    if isinstance(value, (str, bytes)):
        if not value:
            return None
        try:
            return json.loads(value)
        except ValueError:
            raise bad_request("can't parse JSON")
    return value


def _int(value, default=None):
    if value is None or value == "":
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        raise bad_request(f"invalid integer value: {value!r}")
