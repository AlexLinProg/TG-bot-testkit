import asyncio
import copy
import time


class NoReply(AssertionError):
    pass


class FakeChat:
    def __init__(self, tg, chat_id, type_, title=None, username=None, first_name=None):
        self.tg = tg
        self.id = chat_id
        self.type = type_
        self.title = title
        self.username = username
        self.first_name = first_name
        self.messages = []
        self.replies = []  # сообщения бота в этот чат, включая удалённые
        self._cursor = 0

    @property
    def last_reply(self):
        return self.replies[-1] if self.replies else None

    def next_reply(self, timeout=1.0):
        """Следующее непрочитанное сообщение бота. Ждёт до timeout секунд, потом падает."""
        deadline = time.monotonic() + timeout
        with self.tg._cond:
            while self._cursor >= len(self.replies):
                left = deadline - time.monotonic()
                if left <= 0:
                    raise NoReply(f"бот ничего не ответил в чат {self.id} за {timeout} с")
                self.tg._cond.wait(left)
            return self._take()

    async def next_reply_async(self, timeout=1.0):
        """То же самое для async-ботов: не блокирует event loop, пока бот работает."""
        deadline = time.monotonic() + timeout
        while True:
            with self.tg._lock:
                if self._cursor < len(self.replies):
                    return self._take()
            if time.monotonic() >= deadline:
                raise NoReply(f"бот ничего не ответил в чат {self.id} за {timeout} с")
            await asyncio.sleep(0.005)

    def no_reply(self, wait=0.1):
        """Проверить, что бот промолчал."""
        time.sleep(wait)
        with self.tg._lock:
            if self._cursor < len(self.replies):
                raise AssertionError(f"бот ответил, хотя не должен был: {self.replies[self._cursor].get('text')!r}")

    def _take(self):
        msg = self.replies[self._cursor]
        self._cursor += 1
        return copy.deepcopy(msg)

    def to_dict(self):
        d = {"id": self.id, "type": self.type}
        if self.title:
            d["title"] = self.title
        if self.username:
            d["username"] = self.username
        if self.first_name:
            d["first_name"] = self.first_name
        return d

    def __repr__(self):
        return f"<FakeChat {self.id} {self.type}>"


class FakeUser:
    def __init__(self, tg, user_id, first_name, username=None, language_code="ru"):
        self.tg = tg
        self.id = user_id
        self.first_name = first_name
        self.username = username
        self.language_code = language_code
        self.chat = FakeChat(tg, user_id, "private", username=username, first_name=first_name)
        self.blocked = False

    def to_dict(self):
        d = {"id": self.id, "is_bot": False, "first_name": self.first_name}
        if self.username:
            d["username"] = self.username
        if self.language_code:
            d["language_code"] = self.language_code
        return d

    def send(self, text, chat=None):
        """Пользователь пишет боту. Возвращает созданный update."""
        return self.tg.user_message(self, text, chat=chat)

    def press(self, message, button):
        """Нажать inline-кнопку под сообщением бота. button - текст кнопки или её callback_data."""
        return self.tg.user_press(self, message, button)

    def next_reply(self, timeout=1.0):
        return self.chat.next_reply(timeout)

    async def next_reply_async(self, timeout=1.0):
        return await self.chat.next_reply_async(timeout)

    def no_reply(self, wait=0.1):
        return self.chat.no_reply(wait)

    @property
    def last_reply(self):
        return self.chat.last_reply

    def block(self):
        """Пользователь заблокировал бота: дальше отправка ему падает с 403."""
        return self.tg.set_blocked(self, True)

    def unblock(self):
        return self.tg.set_blocked(self, False)

    def __repr__(self):
        return f"<FakeUser {self.id} {self.first_name}>"
