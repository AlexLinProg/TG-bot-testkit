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
