"""Async HTTP base for the coin API clients."""
import asyncio
from typing import Any, ClassVar, Self

import httpx2


class ApiError(httpx2.HTTPError):
    """The API answered, but without usable data (rate limit exhausted, JSON-RPC error)."""


class RpcError(ApiError):
    def __init__(self, method: str, error: dict[str, Any]) -> None:
        super().__init__(f'{method}: {error}')
        self.code: int | None = error.get('code')


class ApiClient:
    """Owns one httpx2.AsyncClient for `BASE_URL`; use as `async with Client() as client:`.

    Subclasses set `BASE_URL` (and optionally `TIMEOUT`, `MAX_RETRIES`, `RETRY_DELAY`)
    and add `get_*` coroutines that return values in whole coins / naive UTC dates.
    """
    BASE_URL: ClassVar[str] = ''
    TIMEOUT: ClassVar[float] = 15
    MAX_RETRIES: ClassVar[int] = 6
    RETRY_DELAY: ClassVar[float] = 1  # seconds before the first 429 retry; doubles each attempt

    def __init__(self) -> None:
        self.http = httpx2.AsyncClient(base_url=self.BASE_URL, timeout=self.TIMEOUT)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.http.aclose()

    async def _request(self, method: str, path: str = '', json: object = None) -> httpx2.Response:
        """Send a request; HTTP 429 is retried with backoff (or the server's Retry-After)."""
        for attempt in range(self.MAX_RETRIES):
            response = await self.http.request(method, path, json=json)
            if response.status_code != 429:
                response.raise_for_status()
                return response
            await asyncio.sleep(float(response.headers.get('Retry-After', self.RETRY_DELAY * 2 ** attempt)))
        raise ApiError(f'{method} {self.BASE_URL}/{path}: still rate limited after {self.MAX_RETRIES} retries')

    async def _get_text(self, path: str) -> str:
        return (await self._request('GET', path)).text.strip()

    async def _get_json(self, path: str) -> Any:  # noqa: ANN401 - raw JSON; typed by the get_* methods
        return (await self._request('GET', path)).json()

    async def _rpc(self, method: str, *params: object) -> Any:  # noqa: ANN401 - raw JSON; typed by the get_* methods
        """JSON-RPC 2.0 call to `BASE_URL`; an error reply raises RpcError."""
        payload = {'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': list(params)}
        body = (await self._request('POST', json=payload)).json()
        if 'error' in body:
            raise RpcError(method, body['error'])
        return body['result']
