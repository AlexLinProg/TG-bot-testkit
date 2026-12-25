import re

from .errors import TelegramError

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

    def call(self, method, params=None):
        """Вызвать метод как будто через api.telegram.org. Возвращает dict ответа."""
        params = dict(params or {})
        self.calls.append((method, params))
        # телега не смотрит на регистр: getMe, getme и GETME - одно и то же
        handler = self._methods().get(method.lower())
        if handler is None:
            return TelegramError(404, "Not Found").to_response()
        try:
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

    def _m_get_me(self, p):
        return dict(self.bot)
