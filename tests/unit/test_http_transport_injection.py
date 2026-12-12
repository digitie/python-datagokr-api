from __future__ import annotations

import httpx
import pytest

from datagokr import DataGoKrClient
from datagokr.transport import AsyncHttpxTransport

pytestmark = pytest.mark.filterwarnings("ignore::datagokr.SchemaDriftWarning")


def _page() -> dict[str, object]:
    return {"response": {"header": {"resultCode": "00"}, "body": {
        "pageNo": 1, "numOfRows": 1, "totalCount": 1,
        "items": [{"fcltyNm": "박물관"}],
    }}}


class _RecordingTransport(httpx.AsyncBaseTransport):
    def __init__(self, handler: httpx.MockTransport) -> None:
        self.inner = handler
        self.requests: list[httpx.Request] = []
        self.closed = False

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return await self.inner.handle_async_request(request)

    async def aclose(self) -> None:
        self.closed = True


async def test_injected_transport_carries_calls_and_is_not_closed() -> None:
    transport = _RecordingTransport(
        httpx.MockTransport(lambda request: httpx.Response(200, json=_page()))
    )
    async with DataGoKrClient(
        schema_drift="warn", api_key="test-secret", http_transport=transport
    ) as client:
        page = await client.museum_art.list()
    assert page.items[0].fclty_nm == "박물관"
    assert len(transport.requests) == 1
    assert transport.requests[0].url.params["serviceKey"] == "test-secret"
    assert not transport.closed


async def test_injected_transport_follows_redirects_through_same_transport() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/moved"):
            return httpx.Response(200, content=b"ok")
        return httpx.Response(302, headers={"location": "https://www.data.go.kr/moved"})

    transport = _RecordingTransport(httpx.MockTransport(handler))
    http = AsyncHttpxTransport(
        DataGoKrClient(api_key="k").config, http_transport=transport
    )
    assert await http.get("https://www.data.go.kr/start") == b"ok"
    await http.aclose()
    assert [r.url.path for r in transport.requests] == ["/start", "/moved"]
    assert not transport.closed


async def test_default_client_has_no_injected_transport() -> None:
    client = DataGoKrClient(api_key="k")
    assert client._transport._http_transport is None
    assert client._public_transport._http_transport is None
    await client.aclose()
