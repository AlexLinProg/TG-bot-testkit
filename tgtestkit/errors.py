class TelegramError(Exception):
    """Ошибка в том виде, в каком её вернула бы телега."""

    def __init__(self, code, description, parameters=None):
        super().__init__(f"{code}: {description}")
        self.code = code
        self.description = description
        self.parameters = parameters

    def to_response(self):
        resp = {"ok": False, "error_code": self.code, "description": self.description}
        if self.parameters:
            resp["parameters"] = self.parameters
        return resp


def bad_request(text):
    return TelegramError(400, f"Bad Request: {text}")
