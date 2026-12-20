from __future__ import annotations

import asyncio
import random
from typing import Any, BinaryIO, Protocol

import httpx

from datagokr._httpx import BorrowedAsyncTransport, send_after_token
from datagokr._ratelimit import AsyncTokenBucket
from datagokr.config import DataGoKrConfig
from datagokr.exceptions import ResponseParseError, TransportError

_SENSITIVE_QUERY_KEYS = frozenset(
    {
        "servicekey",
        "service_key",
        "service-key",
        "apikey",
        "api_key",
        "access_token",
        "refresh_token",
    }
)


def _sanitize_url(url: httpx.URL) -> httpx.URL:
    safe_url = url
    for key in {param_key for param_key, _ in url.params.multi_items()}:
        if key.lower() in _SENSITIVE_QUERY_KEYS:
            safe_url = safe_url.copy_remove_param(key)
    return safe_url


def _is_retryable_status(status_code: int) -> bool:
    return status_code == 429 or status_code >= 500


class AsyncTransport(Protocol):
    async def get(self, path: str, params: dict[str, Any] | None = None) -> bytes: ...

    async def aclose(self) -> None: ...


class AsyncHttpxTransport:
    """재시도와 redirect를 같은 TPS 예산으로 전송하는 비동기 HTTP 계층."""

    def __init__(
        self,
        config: DataGoKrConfig,
        *,
        rate_limiter: AsyncTokenBucket | None = None,
        http_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """``http_transport``: 내부 httpx client가 쓸 transport(예: 호출 로그 래퍼).

        주면 client의 timeout·redirect 설정은 그대로 두고 네트워크 계층만 바꾼다. 빌려 쓰므로
        ``aclose()``가 닫지 않는다 — 수명은 호출자가 관리한다. 생략하면 종전과 같다.
        """
        self.rate_limiter = (
            rate_limiter if rate_limiter is not None else AsyncTokenBucket(config.max_rps)
        )
        self._client: httpx.AsyncClient | None = None
        self._timeout = config.timeout
        self._api_key = config.api_key
        self._base_url = config.base_url.rstrip("/")
        self._http_transport = (
            None if http_transport is None else BorrowedAsyncTransport(http_transport)
        )
        self._closed = False

    async def get(self, path: str, params: dict[str, Any] | None = None) -> bytes:
        return await self._request(path, params)

    async def _request(
        self,
        path: str,
        params: dict[str, Any] | None,
        *,
        sink: BinaryIO | None = None,
        limit: int = 0,
    ) -> bytes:
        if self._closed:
            raise RuntimeError("transport is closed")
        url = _absolute_url(path, self._base_url)
        request_params = dict(params or {})
        if self._api_key and "serviceKey" not in request_params:
            request_params["serviceKey"] = self._api_key
        if self._client is None:
            if self._http_transport is None:
                self._client = httpx.AsyncClient(timeout=self._timeout, follow_redirects=True)
            else:
                self._client = httpx.AsyncClient(
                    timeout=self._timeout,
                    follow_redirects=True,
                    transport=self._http_transport,
                )
        for attempt in range(3):
            try:
                request = self._client.build_request("GET", url, params=request_params)
                await self.rate_limiter.acquire()
                response = await send_after_token(
                    self._client, request, self.rate_limiter, stream=sink is not None
                )
                try:
                    response.raise_for_status()
                    if sink is None:
                        return response.content
                    # 재시도는 이전에 받은 일부 본문을 버리고 시작한다.
                    sink.seek(0)
                    sink.truncate()
                    async for chunk in response.aiter_bytes():
                        if sink.tell() + len(chunk) > limit:
                            raise ResponseParseError("public download exceeds byte limit")
                        sink.write(chunk)
                    return b""
                finally:
                    await response.aclose()
            except httpx.HTTPStatusError as exc:
                status_code = exc.response.status_code
                if _is_retryable_status(status_code) and attempt < 2:
                    await asyncio.sleep(0.5 * (attempt + 1) * random.uniform(0.5, 1.5))
                    continue
                safe_url = _sanitize_url(exc.request.url)
                raise TransportError(
                    f"HTTP {status_code} error for url '{safe_url}'",
                    status_code=status_code,
                ) from None
            except httpx.TransportError:
                if attempt == 2:
                    raise TransportError("HTTP transport failed after 3 attempts") from None
                await asyncio.sleep(0.5 * (attempt + 1) * random.uniform(0.5, 1.5))
            except (httpx.RequestError, httpx.InvalidURL) as exc:
                raise TransportError(f"HTTP request failed: {exc.__class__.__name__}") from None
        raise AssertionError("unreachable")

    async def aclose(self) -> None:
        client = self._client
        self._client = None
        try:
            if client is not None:
                await client.aclose()
        finally:
            self._closed = True


def _absolute_url(path: str, base_url: str) -> str:
    if path.startswith(("http://", "https://")):
        return path
    return f"{base_url}/{path.lstrip('/')}"


async def download_into(
    transport: AsyncTransport, path: str, *, params: dict[str, Any], sink: BinaryIO, limit: int
) -> None:
    if isinstance(transport, AsyncHttpxTransport):
        await transport._request(path, params, sink=sink, limit=limit)
        return
    # 기존 사용자 전송기는 get()의 바이트 반환 계약을 유지한다.
    data = await transport.get(path, params=params)
    if len(data) > limit:
        raise ResponseParseError("public download exceeds byte limit")
    sink.write(data)
