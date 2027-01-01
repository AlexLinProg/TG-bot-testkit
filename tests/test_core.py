import httpx
import pytest

from tgtestkit import FakeTelegram


@pytest.fixture
def tg():
    return FakeTelegram()


def test_get_me(tg):
    resp = tg.call("getMe")
    assert resp["ok"]
    assert resp["result"]["id"] == 123456
    assert resp["result"]["is_bot"] is True


def test_method_name_ignores_case(tg):
    assert tg.call("GETME")["ok"]


def test_unknown_method(tg):
    resp = tg.call("sendSomething")
    assert resp == {"ok": False, "error_code": 404, "description": "Not Found"}


def test_bad_token():
    with pytest.raises(ValueError):
        FakeTelegram(token="nope")


def test_updates_and_offset(tg):
    user = tg.user("Вася")
    first = user.send("раз")
    second = user.send("два")
    result = tg.call("getUpdates")["result"]
    assert [u["update_id"] for u in result] == [first["update_id"], second["update_id"]]

    result = tg.call("getUpdates", {"offset": second["update_id"]})["result"]
    assert [u["message"]["text"] for u in result] == ["два"]
    # подтверждённое не возвращается
    assert len(tg.updates) == 1


def test_updates_limit(tg):
    user = tg.user()
    for i in range(5):
        user.send(str(i))
    assert len(tg.call("getUpdates", {"limit": 2})["result"]) == 2


def test_send_message(tg):
    user = tg.user("Вася")
    resp = tg.call("sendMessage", {"chat_id": user.id, "text": "привет"})
    msg = resp["result"]
    assert msg["text"] == "привет"
    assert msg["chat"]["id"] == user.id
    assert msg["from"]["is_bot"]
    assert tg.sent[-1]["text"] == "привет"


def test_send_message_errors(tg):
    user = tg.user()
    assert tg.call("sendMessage", {"chat_id": 1, "text": "x"})["description"] == "Bad Request: chat not found"
    assert tg.call("sendMessage", {"chat_id": user.id, "text": " "})["error_code"] == 400
    assert tg.call("sendMessage", {"text": "x"})["description"] == "Bad Request: chat_id is empty"


def test_message_ids_go_up_in_chat(tg):
    user = tg.user()
    user.send("a")
    msg = tg.call("sendMessage", {"chat_id": user.id, "text": "b"})["result"]
    assert msg["message_id"] == 2


def test_reply_to(tg):
    user = tg.user()
    upd = user.send("вопрос")
    msg = tg.call(
        "sendMessage",
        {"chat_id": user.id, "text": "ответ", "reply_to_message_id": upd["message"]["message_id"]},
    )["result"]
    assert msg["reply_to_message"]["text"] == "вопрос"


def test_reply_markup_from_string(tg):
    user = tg.user()
    markup = '{"inline_keyboard": [[{"text": "Да", "callback_data": "yes"}]]}'
    msg = tg.call("sendMessage", {"chat_id": user.id, "text": "?", "reply_markup": markup})["result"]
    assert msg["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == "yes"


def test_command_entities(tg):
    user = tg.user()
    msg = user.send("/start promo")["message"]
    assert msg["entities"] == [{"type": "bot_command", "offset": 0, "length": 6}]


def test_entities_count_utf16(tg):
    user = tg.user()
    msg = user.send("🙂 /help")["message"]
    assert msg["entities"][0]["offset"] == 3


def test_httpx_transport(tg):
    user = tg.user()
    user.send("/start")
    client = httpx.Client(transport=tg.transport(), base_url=f"https://api.telegram.org/bot{tg.token}")
    upd = client.post("/getUpdates", json={"timeout": 0}).json()["result"][0]
    client.post("/sendMessage", data={"chat_id": upd["message"]["chat"]["id"], "text": "ок"})
    assert tg.sent[-1]["text"] == "ок"


def test_httpx_wrong_token(tg):
    client = httpx.Client(transport=tg.transport())
    resp = client.get("https://api.telegram.org/bot1:wrong/getMe")
    assert resp.status_code == 401
    assert resp.json()["description"] == "Unauthorized"


def test_httpx_error_status(tg):
    client = httpx.Client(transport=tg.transport())
    resp = client.post(f"https://api.telegram.org/bot{tg.token}/sendMessage", json={"chat_id": 5, "text": "x"})
    assert resp.status_code == 400


def _send(tg, chat_id, text="текст", **extra):
    return tg.call("sendMessage", {"chat_id": chat_id, "text": text, **extra})["result"]


def test_edit_message_text(tg):
    user = tg.user()
    msg = _send(tg, user.id, "было")
    resp = tg.call("editMessageText", {"chat_id": user.id, "message_id": msg["message_id"], "text": "стало"})
    assert resp["result"]["text"] == "стало"
    assert "edit_date" in resp["result"]
    assert user.chat.messages[-1]["text"] == "стало"
    assert tg.edits[-1]["text"] == "стало"


def test_edit_not_modified(tg):
    user = tg.user()
    msg = _send(tg, user.id, "одно и то же")
    resp = tg.call("editMessageText", {"chat_id": user.id, "message_id": msg["message_id"], "text": "одно и то же"})
    assert resp["description"].startswith("Bad Request: message is not modified")


def test_edit_errors(tg):
    user = tg.user()
    user.send("моё")
    assert tg.call("editMessageText", {"chat_id": user.id, "message_id": 1, "text": "x"})[
        "description"
    ] == "Bad Request: message can't be edited"
    assert tg.call("editMessageText", {"chat_id": user.id, "message_id": 99, "text": "x"})[
        "description"
    ] == "Bad Request: message to edit not found"


def test_edit_reply_markup(tg):
    user = tg.user()
    kb = {"inline_keyboard": [[{"text": "a", "callback_data": "a"}]]}
    msg = _send(tg, user.id, reply_markup=kb)
    resp = tg.call("editMessageReplyMarkup", {"chat_id": user.id, "message_id": msg["message_id"]})
    assert "reply_markup" not in resp["result"]


def test_delete_message(tg):
    user = tg.user()
    msg = _send(tg, user.id)
    assert tg.call("deleteMessage", {"chat_id": user.id, "message_id": msg["message_id"]})["result"] is True
    assert user.chat.messages == []
    again = tg.call("deleteMessage", {"chat_id": user.id, "message_id": msg["message_id"]})
    assert again["description"] == "Bad Request: message to delete not found"


def test_press_button(tg):
    user = tg.user()
    kb = {"inline_keyboard": [[{"text": "Да", "callback_data": "yes"}, {"text": "Нет", "callback_data": "no"}]]}
    msg = _send(tg, user.id, "уверен?", reply_markup=kb)
    upd = user.press(msg, "Нет")
    q = upd["callback_query"]
    assert q["data"] == "no"
    assert q["message"]["message_id"] == msg["message_id"]
    assert tg.updates[-1] == upd

    assert tg.call("answerCallbackQuery", {"callback_query_id": q["id"], "text": "ок"})["result"] is True
    assert tg.callback_queries[q["id"]]["text"] == "ок"
    # второй раз ответить нельзя
    assert not tg.call("answerCallbackQuery", {"callback_query_id": q["id"]})["ok"]


def test_press_by_callback_data(tg):
    user = tg.user()
    kb = {"inline_keyboard": [[{"text": "Да", "callback_data": "yes"}]]}
    msg = _send(tg, user.id, reply_markup=kb)
    assert user.press(msg, "yes")["callback_query"]["data"] == "yes"


def test_press_missing_button(tg):
    user = tg.user()
    msg = _send(tg, user.id, reply_markup={"inline_keyboard": [[{"text": "Да", "callback_data": "yes"}]]})
    with pytest.raises(ValueError, match="Да"):
        user.press(msg, "Может быть")


def test_press_after_keyboard_removed(tg):
    user = tg.user()
    msg = _send(tg, user.id, reply_markup={"inline_keyboard": [[{"text": "Да", "callback_data": "yes"}]]})
    tg.call("editMessageReplyMarkup", {"chat_id": user.id, "message_id": msg["message_id"]})
    with pytest.raises(ValueError):
        user.press(msg, "Да")


def test_too_long(tg):
    user = tg.user()
    resp = tg.call("sendMessage", {"chat_id": user.id, "text": "а" * 4097})
    assert resp["description"] == "Bad Request: message is too long"
    assert tg.call("sendMessage", {"chat_id": user.id, "text": "а" * 4096})["ok"]


def test_bad_html(tg):
    user = tg.user()
    ok = tg.call("sendMessage", {"chat_id": user.id, "text": "<b>жирный</b> <a href='x'>ссылка</a>", "parse_mode": "HTML"})
    assert ok["ok"]
    resp = tg.call("sendMessage", {"chat_id": user.id, "text": "<div>нет</div>", "parse_mode": "HTML"})
    assert "Unsupported start tag" in resp["description"]
    resp = tg.call("sendMessage", {"chat_id": user.id, "text": "<b>не закрыл", "parse_mode": "HTML"})
    assert "end tag" in resp["description"]
    # без parse_mode теги просто текст
    assert tg.call("sendMessage", {"chat_id": user.id, "text": "<div>"})["ok"]


def test_callback_data_too_long(tg):
    user = tg.user()
    kb = {"inline_keyboard": [[{"text": "x", "callback_data": "я" * 33}]]}
    resp = tg.call("sendMessage", {"chat_id": user.id, "text": "x", "reply_markup": kb})
    assert resp["description"] == "Bad Request: BUTTON_DATA_INVALID"
    # неудачная отправка не съедает message_id
    assert _send(tg, user.id)["message_id"] == 1


def test_blocked_user(tg):
    user = tg.user()
    upd = user.block()
    assert upd["my_chat_member"]["new_chat_member"]["status"] == "kicked"
    resp = tg.call("sendMessage", {"chat_id": user.id, "text": "ты тут?"})
    assert resp == {"ok": False, "error_code": 403, "description": "Forbidden: bot was blocked by the user"}
    assert user.block() is None  # второй раз ничего не происходит

    user.unblock()
    assert tg.call("sendMessage", {"chat_id": user.id, "text": "ты тут?"})["ok"]


def test_fail_next(tg):
    user = tg.user()
    tg.fail_next("sendMessage", 502, "Bad Gateway", times=2)
    assert tg.call("sendMessage", {"chat_id": user.id, "text": "1"})["error_code"] == 502
    assert tg.call("getMe")["ok"]  # другие методы не трогает
    assert tg.call("sendMessage", {"chat_id": user.id, "text": "2"})["error_code"] == 502
    assert tg.call("sendMessage", {"chat_id": user.id, "text": "3"})["ok"]


def test_flood(tg):
    user = tg.user()
    tg.flood(retry_after=3)
    resp = tg.call("sendMessage", {"chat_id": user.id, "text": "1"})
    assert resp["error_code"] == 429
    assert resp["parameters"] == {"retry_after": 3}
    assert tg.sent == []
