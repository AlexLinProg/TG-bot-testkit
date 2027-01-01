class FakeChat:
    def __init__(self, tg, chat_id, type_, title=None, username=None, first_name=None):
        self.tg = tg
        self.id = chat_id
        self.type = type_
        self.title = title
        self.username = username
        self.first_name = first_name
        self.messages = []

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

    def block(self):
        """Пользователь заблокировал бота: дальше отправка ему падает с 403."""
        return self.tg.set_blocked(self, True)

    def unblock(self):
        return self.tg.set_blocked(self, False)

    def __repr__(self):
        return f"<FakeUser {self.id} {self.first_name}>"
