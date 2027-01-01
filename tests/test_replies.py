import asyncio
import threading
import time

import httpx
import pytest

from tgtestkit import FakeTelegram, NoReply


@pytest.fixture
def tg():
    return FakeTelegram()


def _later(delay, fn):
    t = threading.Timer(delay, fn)
    t.start()
    return t


def test_next_reply_in_order(tg):
    user = tg.user()
    for text in ("раз", "два"):
        tg.call("sendMessage", {"chat_id": user.id, "text": text})
    assert user.next_reply()["text"] == "раз"
    assert user.next_reply()["text"] == "два"
    assert user.last_reply["text"] == "два"


def test_next_reply_waits(tg):
    user = tg.user()
    _later(0.05, lambda: tg.call("sendMessage", {"chat_id": user.id, "text": "чуть позже"}))
    assert user.next_reply(timeout=2)["text"] == "чуть позже"


def test_next_reply_timeout(tg):
    user = tg.user()
    start = time.monotonic()
    with pytest.raises(NoReply):
        user.next_reply(timeout=0.1)
    assert time.monotonic() - start < 1


def test_no_reply(tg):
    user = tg.user()
    user.no_reply(wait=0.01)
    tg.call("sendMessage", {"chat_id": user.id, "text": "упс"})
    with pytest.raises(AssertionError, match="упс"):
        user.no_reply(wait=0.01)


def test_replies_are_per_chat(tg):
    a, b = tg.user("А"), tg.user("Б")
    tg.call("sendMessage", {"chat_id": b.id, "text": "для Б"})
    with pytest.raises(NoReply):
        a.next_reply(timeout=0.05)
    assert b.next_reply()["text"] == "для Б"


def test_next_reply_async(tg):
    user = tg.user()

    async def bot():
        async with httpx.AsyncClient(transport=tg.transport()) as client:
            await asyncio.sleep(0.05)
            await client.post(f"https://api.telegram.org/bot{tg.token}/sendMessage",
                              json={"chat_id": user.id, "text": "из async"})

    async def main():
        task = asyncio.create_task(bot())
        reply = await user.next_reply_async(timeout=2)
        await task
        return reply

    assert asyncio.run(main())["text"] == "из async"
