"""Разбор HTTP-запросов к Bot API. Общий для httpx-транспорта и локального сервера."""
import json
import re
from urllib.parse import parse_qsl, unquote

from .errors import TelegramError

PATH_RE = re.compile(r"^/bot(?P<token>[^/]+)/(?P<method>[A-Za-z]+)/?$")


def parse_body(content_type, body):
    content_type = (content_type or "").lower()
    if not body:
        return {}
    if content_type.startswith("application/json"):
        data = json.loads(body)
        return data if isinstance(data, dict) else {}
    if content_type.startswith("application/x-www-form-urlencoded"):
        return dict(parse_qsl(body.decode("utf-8"), keep_blank_values=True))
    return {}


def handle_http(tg, path, query, content_type, body):
    """Возвращает (статус, байты json-ответа)."""
    m = PATH_RE.match(unquote(path))
    if not m:
        return 404, _dump(TelegramError(404, "Not Found").to_response())
    if m.group("token") != tg.token:
        return 401, _dump(TelegramError(401, "Unauthorized").to_response())
    params = dict(parse_qsl(query, keep_blank_values=True))
    try:
        params.update(parse_body(content_type, body))
    except (ValueError, UnicodeDecodeError):
        return 400, _dump(TelegramError(400, "Bad Request: can't parse request body").to_response())
    resp = tg.call(m.group("method"), params)
    status = 200 if resp["ok"] else resp["error_code"]
    return status, _dump(resp)


def _dump(data):
    return json.dumps(data, ensure_ascii=False).encode("utf-8")
