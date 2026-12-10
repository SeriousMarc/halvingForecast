import asyncio
import time
from datetime import UTC, datetime
from typing import ClassVar, TypedDict, override

import httpx2

from common.http import ApiClient

MIN_INTERVAL = 10  # seconds between requests

# Only transaction blocks (about one in three) carry a timestamp, so to date a
# given height we walk forward to the next transaction block.
MAX_TIMESTAMP_SCAN = 32


class Block(TypedDict):
    """The fields of Spacescan's block JSON that we use."""
    number: str
    timestamp: str | None  # unix seconds as a string; null on non-transaction blocks


class Client(ApiClient):
    # Spacescan free tier: no key, but heavily rate limited (roughly one request
    # every ~10 s), so requests are serialised MIN_INTERVAL apart and 429s retried.
    BASE_URL: ClassVar[str] = 'https://api.spacescan.io'
    MAX_RETRIES: ClassVar[int] = 5
    RETRY_DELAY: ClassVar[float] = MIN_INTERVAL

    def __init__(self) -> None:
        super().__init__()
        self._lock = asyncio.Lock()
        self._last_request = 0.0

    @override
    async def _request(self, method: str, path: str = '', json: object = None) -> httpx2.Response:
        async with self._lock:
            wait = self._last_request + MIN_INTERVAL - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            try:
                return await super()._request(method, path, json)
            finally:
                self._last_request = time.monotonic()

    async def get_peak_height(self) -> int:
        return int((await self._get_json('block/peak'))['data']['number'])

    async def get_block(self, height: int) -> Block:
        return (await self._get_json(f'block/{height}'))['data']

    async def get_block_time(self, height: int) -> datetime:
        """Time of the first transaction block at or after `height` (naive UTC)."""
        for h in range(height, height + MAX_TIMESTAMP_SCAN):
            try:
                timestamp = (await self.get_block(h))['timestamp']
            except httpx2.HTTPStatusError as error:
                # Spacescan has no block 0 (genesis is dated by block 1).
                if error.response.status_code == 404:
                    continue
                raise
            if timestamp:
                return datetime.fromtimestamp(float(timestamp), UTC).replace(tzinfo=None)
        raise LookupError(f'No transaction block within {MAX_TIMESTAMP_SCAN} blocks of {height}')
