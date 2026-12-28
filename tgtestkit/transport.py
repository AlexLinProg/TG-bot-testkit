import httpx

from .wire import handle_http


class FakeTransport(httpx.BaseTransport, httpx.AsyncBaseTransport):
    """Транспорт для httpx: запросы к api.telegram.org уходят не в сеть, а в FakeTelegram.

    Подходит и для httpx.Client, и для httpx.AsyncClient.
    """

    def __init__(self, tg):
        self.tg = tg

    def _respond(self, request):
        body = request.read()
        status, data = handle_http(
            self.tg,
            request.url.path,
            request.url.query.decode("ascii"),
            request.headers.get("content-type"),
            body,
        )
        return httpx.Response(status, content=data, headers={"content-type": "application/json"})

    def handle_request(self, request):
        return self._respond(request)

    async def handle_async_request(self, request):
        await request.aread()
        return self._respond(request)
